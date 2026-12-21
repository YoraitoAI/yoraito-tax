"""The web journey: returns list, a return with its lines and sources, documents and review, questions answered and
carried to the IRS form, the classic page kept; the filing status default."""

import json
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas

from yoraito_tax import cli, mcp_server
from yoraito_tax.storage import TaxStore
from yoraito_tax.web.app import app


def _w2(path):
    c = canvas.Canvas(str(path), pagesize=(612, 792))
    c.setFont("Helvetica", 7)
    c.drawString(40, 770, "Form W-2 Wage and Tax Statement 2025")
    for n, (label, value) in enumerate([("1 Wages, tips, other compensation", "64,000.00"),
                                        ("2 Federal income tax withheld", "6,100.00")]):
        c.drawString(40 + 280 * n, 730, label)
        c.drawString(45 + 280 * n, 719, value)
    c.save()
    return str(path)


@pytest.fixture
def client():
    with patch("yoraito_tax.parser.get_llm_call", return_value=None):
        yield TestClient(app)


def _new_return(client, status="head_of_household"):
    tp = client.post("/api/taxpayer", data={"first_name": "Dana", "last_name": "Example", "filing_status": status}).json()
    ret = client.post("/api/return", data={"taxpayer_id": tp["id"], "year": "2025"}).json()     # no status given
    return tp["id"], ret


def test_a_new_return_takes_the_taxpayer_s_filing_status(client):
    _, ret = _new_return(client)
    assert ret["filing_status"] == "head_of_household"                     # used to be the ZIP column


def test_the_journey_from_upload_to_drill_down(client, tmp_path):
    tid, ret = _new_return(client)
    with open(_w2(tmp_path / "w2.pdf"), "rb") as f:
        done = client.post("/api/ingest", files={"file": ("w2.pdf", f, "application/pdf")},
                           data={"taxpayer_id": tid, "year": "2025"}).json()
    listed = client.get("/api/returns").json()
    assert listed[0]["id"] == ret["id"] and listed[0]["to_review"] == 1 and listed[0]["name"] == "Dana Example"
    detail = client.get(f"/api/returns/{ret['id']}").json()
    assert detail["form_1040"]["1a"]["amount"] == 64000
    assert detail["form_1040"]["1a"]["from"] == [f"Wages from payer ({done['doc_id']})"]     # drill-down to the document
    assert detail["documents"] == [{"doc_id": done["doc_id"], "type": "w2", "review": "to_review", "file": "w2.pdf",
                                    "form_year": 2025}]
    assert [q["key"] for q in detail["questions"]] == ["digital_assets"]
    client.post(f"/api/documents/{done['doc_id']}/review", json={"corrections": {"wages": 64100}})
    after = client.get(f"/api/returns/{ret['id']}").json()
    assert after["form_1040"]["1a"]["amount"] == 64100 and after["documents"][0]["review"] == "reviewed"


def test_answers_are_kept_and_reach_the_irs_form(client, tmp_path):
    tid, ret = _new_return(client)
    assert client.post(f"/api/returns/{ret['id']}/answers", json={"digital_assets": False, "nonsense": 1}).json() == \
        {"digital_assets": False}
    detail = client.get(f"/api/returns/{ret['id']}").json()
    assert detail["questions"][0]["answer"] is False
    assert not any("Digital assets" in n for n in detail["to_complete"])
    pdf = client.post("/api/export-pdf", data={"return_id": ret["id"]})
    path = tmp_path / "r.pdf"
    path.write_bytes(pdf.content)
    from pypdf import PdfReader
    values = {k: v.get("/V") for k, v in PdfReader(str(path)).get_fields().items()}
    assert values["topmostSubform[0].Page1[0].c1_10[1]"] == "/2"            # digital assets: No


def test_the_page_and_the_classic_page(client):
    page = client.get("/").text
    assert "yoraito-tax" in page and 'id="returns"' in page and "Ask Yoraito AI" in page
    assert "Taxpayer ID" in client.get("/classic").text                     # the earlier page is kept


def test_cli_and_mcp_create_return_take_the_taxpayer_s_status(capsys):
    from yoraito_tax.models import Taxpayer
    store = TaxStore()
    store.save_taxpayer(Taxpayer(id="t9", first_name="A", last_name="B", filing_status="married_filing_jointly",
                                 zip_code="62701"))
    store.close()
    cli.main(["return", "create", "t9", "2025"])
    assert json.loads(mcp_server.tax_create_return("t9", 2025))["filing_status"] == "married_filing_jointly"
    store = TaxStore()
    statuses = {r[0] for r in store.conn.execute("SELECT filing_status FROM tax_returns WHERE taxpayer_id = 't9'").fetchall()}
    store.close()
    assert statuses == {"married_filing_jointly"}


def test_cli_return_create_runs(capsys):
    # A local "from .models import TaxReturn" further down main() made TaxReturn unbound here
    from yoraito_tax.models import Taxpayer
    store = TaxStore()
    store.save_taxpayer(Taxpayer(id="t8", first_name="A", last_name="B"))
    store.close()
    cli.main(["return", "create", "t8", "2025"])
    assert "Created return:" in capsys.readouterr().out
