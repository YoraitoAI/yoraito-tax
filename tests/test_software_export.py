"""Data for the firm's tax software: the input sheet (every box, the screen it goes on in Lacerte, ProConnect, Drake
and UltraTax CS, the 1040 lines to tie out to), the source documents PDF in form order with bookmarks, and the Form
8949 sales file; per return and in bulk, from the web, the CLI and MCP. Payer names and 1099-B descriptions and dates
are read from the documents."""

import csv
import io
import json
import zipfile
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from pypdf import PdfReader

from yoraito_tax import cli, mcp_server
from yoraito_tax.extract import extract_boxes
from yoraito_tax.web.app import app

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
DOCS = EXAMPLES / "documents"


@pytest.fixture
def client():
    with patch("yoraito_tax.parser.get_llm_call", return_value=None):
        yield TestClient(app)


def _season(client) -> dict:
    with open(EXAMPLES / "clients-2025.xlsx", "rb") as fh:
        client.post("/api/bulk/clients/import", files={"file": ("clients-2025.xlsx", fh)}, data={"year": "2025"})
    client.post("/api/bulk/upload", files=[("files", (p.name, p.read_bytes(), "application/pdf"))
                                           for p in sorted(DOCS.glob("*.pdf")) if not p.name.startswith("lee")],
                data={"year": "2025"})
    for doc in client.get("/api/bulk/queue").json():
        if doc["file"] != "rivera-1099-int.pdf":                         # one left unreviewed on purpose
            client.post(f"/api/documents/{doc['doc_id']}/review", json={"corrections": {}})
    return {r["name"]: r["id"] for r in client.get("/api/returns").json()}


def test_payer_names_and_sale_details_are_read():
    assert extract_boxes(str(DOCS / "rivera-w2-jordan.pdf"), "w2")["employer"]["value"] == "Prairie Health Systems"
    assert extract_boxes(str(DOCS / "rivera-1099-g.pdf"), "1099_g")["payer"]["value"] == \
        "Prairie State Employment Agency"                                 # the address after the name is dropped
    sale = extract_boxes(str(DOCS / "chen-1099-b.pdf"), "1099_b")
    assert {k: sale[k]["value"] for k in ("payer", "description", "date_acquired", "date_sold")} == {
        "payer": "Liberty Point Brokerage", "description": "200 sh Lakeshore Index Fund",
        "date_acquired": "03/14/2016", "date_sold": "06/02/2025"}


def test_the_input_sheet(client):
    ids = _season(client)
    reply = client.get(f"/api/returns/{ids['Jordan Rivera']}/software/input-sheet")
    assert reply.headers["content-disposition"].endswith('Jordan_Rivera_2025 input sheet.xlsx"')
    wb = load_workbook(io.BytesIO(reply.content))
    assert wb.sheetnames == ["Client", "Where to enter", "W-2", "1099-INT", "1099-DIV", "1099-G", "1098",
                             "Form 1040 to tie out"]
    sheet = {r[0]: r[1] for r in wb["Client"].iter_rows(values_only=True)}
    assert sheet["Taxpayer"] == "Jordan Rivera" and sheet["SSN"] == "***-**-3401" and sheet["Spouse SSN"] == "***-**-3402"
    assert sheet["Unreviewed documents"] == "rivera-1099-int.pdf"
    w2 = list(wb["W-2"].iter_rows(values_only=True))
    assert w2[0][0].startswith("W-2: enter in Lacerte: Screen 10 (Wages, Salaries, Tips) | Drake Tax: Screen W2")
    assert w2[2][:5] == ("Source file", "Reviewed", "Employer (box c)", "Employer EIN (box b)",
                         "Box 1 Wages, tips, other compensation")
    rows = {r[0]: r for r in w2[3:]}
    assert rows["rivera-w2-jordan.pdf"][2:5] == ("Prairie Health Systems", "00-1234567", 82400)
    assert rows["rivera-w2-casey.pdf"][4] == 54300
    assert list(wb["1099-INT"].iter_rows(values_only=True))[3][:5] == \
        ("rivera-1099-int.pdf", "NO", "First Midwest Credit Union", "00-3456789", 640)
    where = {r[0]: r for r in wb["Where to enter"].iter_rows(values_only=True) if r and r[0]}
    assert where["1099-G"][1:5] == ("Screen 14.2 (State Refunds & Unemployment Comp)",
                                    "Income > Tax Refunds, Unemployment Comp/1099-G", "Screen 99G",
                                    "(not in the vendor's help)")
    tie = {r[0]: r[1] for r in wb["Form 1040 to tie out"].iter_rows(min_row=4, values_only=True) if r and r[0]}
    assert tie["1a"] == 136700 and tie["37"] == 1374 and tie["Illinois tax"] == 6801
    blob = json.dumps([list(ws.iter_rows(values_only=True)) for ws in wb], default=str)
    assert "000-12-340" not in blob                                     # never a full SSN


def test_sales_and_source_documents(client):
    ids = _season(client)
    rid = ids["Margaret Chen"]
    sale_rows = list(csv.reader(io.StringIO(client.get(f"/api/returns/{rid}/software/sales-csv").text)))
    assert sale_rows == [["Description of property", "Date acquired", "Date sold", "Proceeds", "Cost or other basis",
                          "Adjustment code", "Adjustment amount", "Gain or (loss)", "Term", "Form 8949 box", "Payer",
                          "Source file"],
                         ["200 sh Lakeshore Index Fund", "03/14/2016", "06/02/2025", "15000.0", "9000.0", "", "",
                          "6000.0", "Long-term", "D", "Liberty Point Brokerage", "chen-1099-b.pdf"]]
    wb = load_workbook(io.BytesIO(client.get(f"/api/returns/{rid}/software/sales").content))
    assert wb.sheetnames == ["Form 8949 sales"]                         # the first sheet is the one importers read
    pdf = PdfReader(io.BytesIO(client.get(f"/api/returns/{rid}/software/source-documents").content))
    assert [o.title for o in pdf.outline] == [
        "1099-B: Liberty Point Brokerage (chen-1099-b.pdf)", "1099-R: Keystone Teachers Pension Fund (chen-1099-r.pdf)",
        "SSA-1099 (chen-ssa-1099.pdf)", "1099-MISC: Harbor Property Management (chen-1099-misc.pdf)",
        "K-1 (1065): Maple Street Partners LP (chen-k1-1065.pdf)"]
    assert len(pdf.pages) == 5
    assert client.get(f"/api/returns/{ids['Sam Okafor']}/software/sales").status_code == 404   # no sales


def test_bulk_cli_and_mcp(client, tmp_path, capsys):
    ids = _season(client)
    reply = client.post("/api/bulk/software-export", json={"return_ids": list(ids.values())})
    names = set(zipfile.ZipFile(io.BytesIO(reply.content)).namelist())
    assert {"Jordan_Rivera_2025/Jordan_Rivera_2025 input sheet.xlsx", "Jordan_Rivera_2025/Jordan_Rivera_2025 source documents.pdf",
            "Margaret_Chen_2025/Margaret_Chen_2025 Form 8949 sales.csv", "Sam_Okafor_2025/Sam_Okafor_2025 input sheet.xlsx",
            "README.txt"} <= names
    assert not any(n.startswith("Sam_Okafor_2025/") and "8949" in n for n in names)
    assert client.post("/api/bulk/software-export", json={}).status_code == 400
    cli.main(["software-export", ids["Sam Okafor"], "--out", str(tmp_path)])
    assert (tmp_path / "Sam_Okafor_2025" / "Sam_Okafor_2025 input sheet.xlsx").exists()
    assert "Sam_Okafor_2025 source documents.pdf" in capsys.readouterr().out
    done = json.loads(mcp_server.tax_software_export(ids["Margaret Chen"]))
    assert len(done["files"]) == 4 and all(Path(f).exists() for f in done["files"])
    page = client.get("/").text + client.get("/static/app.js").text
    assert 'id="software-selected"' in page
