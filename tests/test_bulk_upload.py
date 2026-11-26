"""Bulk upload for CPA firms: the client list (Excel or CSV) fills in each client and creates the return; a season's
documents (PDFs or a ZIP) are sorted to their clients by the SSN or name on each; unmatched ones are held back."""

import io
import json
import zipfile
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from yoraito_tax import cli, mcp_server
from yoraito_tax.bulk_upload import age_65_or_older, read_client_list
from yoraito_tax.storage import TaxStore
from yoraito_tax.web.app import app

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
DOCS = EXAMPLES / "documents"
SAMPLE_CLIENTS = ["chen", "okafor", "rivera"]


@pytest.fixture
def client():
    with patch("yoraito_tax.parser.get_llm_call", return_value=None):
        yield TestClient(app)


def _import(client, name="clients-2025.xlsx"):
    with open(EXAMPLES / name, "rb") as fh:
        return client.post("/api/bulk/clients/import", files={"file": (name, fh)}, data={"year": "2025"}).json()


def _zip_of_all_documents() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        for pdf in sorted(DOCS.glob("*.pdf")):
            z.write(pdf, f"season-2025/{pdf.name}")
    return buffer.getvalue()


@pytest.mark.parametrize("name", ["clients-2025.xlsx", "clients-2025.csv"])
def test_the_client_list_creates_clients_and_returns(client, name):
    r = _import(client, name)
    assert [(i["name"], i["filing_status"], i["state"], i["status"]) for i in r["imported"]] == [
        ("Jordan Rivera", "married_filing_jointly", "IL", "created"), ("Sam Okafor", "single", "CA", "created"),
        ("Margaret Chen", "single", "FL", "created")]
    assert r["errors"] == [] and "Spouse SSN" in r["columns"]
    returns = {x["name"]: x for x in client.get("/api/returns").json()}
    assert set(returns) == {"Jordan Rivera", "Sam Okafor", "Margaret Chen"}
    assert returns["Jordan Rivera"]["filing_status"] == "married_filing_jointly"
    store = TaxStore()
    try:
        tid = returns_tid = store.conn.execute("SELECT id FROM taxpayers WHERE last_name = 'Rivera'").fetchone()[0]
        details = store.get_taxpayer_details(returns_tid)
        assert details["spouse_first_name"] == "Casey" and details["date_of_birth"] == "1986-03-14"
        assert "000-12-3402" not in str(details["spouse_ssn_encrypted"])          # encrypted, as the taxpayer's SSN
        assert store.conn.execute("SELECT city, zip FROM taxpayers WHERE id = ?", [tid]).fetchone() == \
            ("Springfield", "62704")
    finally:
        store.close()
    again = _import(client, name)                                       # importing twice adds nobody
    assert {i["status"] for i in again["imported"]} == {"existing"}
    assert len(client.get("/api/returns").json()) == 3


def test_a_zip_of_the_season_is_sorted_to_clients(client):
    _import(client)
    done = client.post("/api/bulk/upload", files={"files": ("season-2025.zip", _zip_of_all_documents())},
                       data={"year": "2025"}).json()
    by_file = {r["file"]: r for r in done["results"]}
    assert done["matched"] == 15 and done["unmatched"] == 1
    for name, r in by_file.items():
        if name.startswith(tuple(SAMPLE_CLIENTS)):
            want = {"rivera": "Jordan Rivera", "okafor": "Sam Okafor", "chen": "Margaret Chen"}[name.split("-")[0]]
            assert r["client"] == want, name
    assert by_file["rivera-w2-casey.pdf"]["matched_by"] == "the spouse's SSN ending 3402 on the document"
    assert by_file["rivera-w2-jordan.pdf"]["matched_by"] == "the SSN ending 3401 on the document"
    lee = by_file["lee-1099-int.pdf"]
    assert lee["status"] == "unmatched" and lee["reason"] == "no client's SSN or name is on it"
    clients = {c["name"]: c for c in client.get("/api/bulk/clients").json()}
    assert clients["Jordan Rivera"]["to_review"] == 6 and clients["Margaret Chen"]["to_review"] == 5
    # Assigned by hand, it is read into that client's return
    people = {p["name"]: p["id"] for p in client.get("/api/taxpayers").json()}
    given = client.post("/api/bulk/assign", json={"token": lee["token"], "taxpayer_id": people["Sam Okafor"],
                                                  "year": 2025, "file": "lee-1099-int.pdf"}).json()
    assert given["client"] == "Sam Okafor" and given["matched_by"] == "assigned by hand"
    assert client.post("/api/bulk/assign", json={"token": "../../secret", "taxpayer_id": people["Sam Okafor"]}
                       ).status_code == 404


def test_bulk_uploaded_returns_come_out_as_the_examples_say(client):
    _import(client)
    client.post("/api/bulk/upload", files=[("files", (p.name, p.read_bytes(), "application/pdf"))
                                           for p in sorted(DOCS.glob("*.pdf")) if not p.name.startswith("lee")],
                data={"year": "2025"})
    for doc in client.get("/api/bulk/queue").json():
        client.post(f"/api/documents/{doc['doc_id']}/review", json={"corrections": {}})
    lines = {r["name"]: r["refund_or_owed"] for r in client.get("/api/returns").json()}
    assert lines == {"Jordan Rivera": -1374, "Sam Okafor": -6858, "Margaret Chen": -5519}


def test_a_client_list_with_mistakes_says_which_rows():
    csv_text = ("First Name,Surname,Social Security Number,DOB,Status,State,ZIP\n"
                "Ana,Diaz,12345678,01/31/1990,head of household,ny,2134\n"
                "Bo,Ng,000-00-12,1990-01-01,Single,NY,10001\n"
                "Cy,Ode,000-00-0003,1990-01-01,Widow,NY,10001\n"
                ",Nameless,000-00-0004,,Single,NY,10001\n"
                "Di,Ray,000-00-0005,1955-06-01,MFJ,XX,10001\n")
    sheet = read_client_list(csv_text.encode(), "list.csv")
    ana = sheet["clients"][0]
    assert ana["ssn"] == "012-34-5678" and ana["filing_status"] == "head_of_household" and ana["state"] == "NY"
    assert ana["date_of_birth"] == "1990-01-31"
    assert [e["row"] for e in sheet["errors"]] == [3, 4, 5, 6]
    assert "not nine digits" in sheet["errors"][0]["error"] and "state 'XX'" in sheet["errors"][3]["error"]


def test_excel_numbers_keep_their_leading_zeros(tmp_path):
    from openpyxl import Workbook
    wb = Workbook()
    wb.active.append(["First name", "Last name", "SSN", "ZIP", "Filing status"])
    wb.active.append(["Ana", "Diaz", 123401, 2134, "S"])                 # 000-12-3401 and 02134 typed as numbers
    buffer = io.BytesIO()
    wb.save(buffer)
    ana = read_client_list(buffer.getvalue(), "list.xlsx")["clients"][0]
    assert ana["ssn"] == "000-12-3401" and ana["zip"] == "02134"


def test_dates_of_birth_give_the_65_or_older_rules(client):
    assert age_65_or_older("1961-01-01", 2025) and not age_65_or_older("1961-01-02", 2025)
    csv_text = "First name,Last name,Date of birth,Filing status\nOlive,Old,1950-02-02,Single\n"
    client.post("/api/bulk/clients/import", files={"file": ("old.csv", csv_text.encode())}, data={"year": "2025"})
    rid = client.get("/api/returns").json()[0]["id"]
    detail = client.get(f"/api/returns/{rid}").json()
    assert detail["form_1040"]["12e"]["amount"] == 15750 + 2000      # the additional standard deduction for 65+


def test_template_cli_and_mcp(client, tmp_path, capsys, monkeypatch):
    template = client.get("/api/bulk/template")
    assert template.status_code == 200 and template.content[:2] == b"PK"
    assert read_client_list(template.content, "t.xlsx")["clients"][0]["first_name"] == "Alex"
    cli.main(["bulk", "template", str(tmp_path / "list.xlsx")])
    cli.main(["bulk", "import-clients", str(EXAMPLES / "clients-2025.csv")])
    cli.main(["bulk", "upload", str(DOCS)])
    out = capsys.readouterr().out
    assert "3 client(s) imported" in out and "15 sorted to clients, 1 not matched" in out
    monkeypatch.setenv("YORAITO_TAX_INGEST_DIRS", str(EXAMPLES))
    imported = json.loads(mcp_server.tax_bulk_import_clients(str(EXAMPLES / "clients-2025.xlsx")))
    assert {i["status"] for i in imported["imported"]} == {"existing"}
    with pytest.raises(PermissionError):
        mcp_server.tax_bulk_upload(str(tmp_path))


def test_older_bulk_paths_keep_status_and_file_names(client):
    # CLI "bulk create" made every return single; the per-client batch upload lost the file names
    from yoraito_tax.models import Taxpayer
    store = TaxStore()
    store.save_taxpayer(Taxpayer(id="tq", first_name="Q", last_name="R", filing_status="head_of_household"))
    store.close()
    cli.main(["bulk", "create", "Q batch", "--files", str(DOCS / "okafor-1099-int.pdf"), "--taxpayer-ids", "tq",
              "--year", "2025"])
    store = TaxStore()
    assert store.conn.execute("SELECT filing_status FROM tax_returns WHERE taxpayer_id = 'tq'").fetchone()[0] == \
        "head_of_household"
    store.close()
    with open(DOCS / "okafor-1099-int.pdf", "rb") as fh:
        done = client.post("/api/ingest/batch", files=[("files", ("okafor-1099-int.pdf", fh, "application/pdf"))],
                           data={"taxpayer_id": "tq", "year": "2025"}).json()
    assert client.get(f"/api/documents/{done['results'][0]['doc_id']}").json()["file"] == "okafor-1099-int.pdf"


def test_a_return_with_nothing_on_it_shows_no_refund(client):
    _import(client)
    assert {r["refund_or_owed"] for r in client.get("/api/returns").json()} == {None}      # was "refund $0"
    assert {c["refund_or_owed"] for c in client.get("/api/bulk/clients").json()} == {None}
