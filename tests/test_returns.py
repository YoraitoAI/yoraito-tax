"""One path from documents to a return: the CLI, MCP server, web app and batch ingest give the same return from the
same documents; the review step; documents' deductions and dependents in the calculation."""

import json
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas

from yoraito_tax import cli, mcp_server
from yoraito_tax.models import Dependent, TaxReturn, Taxpayer
from yoraito_tax.returns import calculate_stored_return, ingest_document, review_document
from yoraito_tax.storage import TaxStore
from yoraito_tax.web.app import app


def _pdf(path, title, boxes):
    c = canvas.Canvas(str(path), pagesize=(612, 792))
    c.setFont("Helvetica", 7)
    c.drawString(40, 770, title)
    for n, (label, value) in enumerate(boxes):
        x, y = (40 if n % 2 == 0 else 320), 730 - (n // 2) * 40
        c.drawString(x, y, label)
        if value:
            c.drawString(x + 5, y - 11, value)
    c.save()
    return str(path)


W2 = ("Form W-2 Wage and Tax Statement 2025",
      [("1 Wages, tips, other compensation", "82,000.00"), ("2 Federal income tax withheld", "9,400.00"),
       ("3 Social security wages", "82,000.00"), ("5 Medicare wages and tips", "82,000.00"),
       ("17 State income tax", "4,100.00")])


def _taxpayer(store, tid, status="single"):
    store.save_taxpayer(Taxpayer(id=tid, first_name="Dana", last_name=f"Example{tid}", filing_status=status))
    import uuid
    from datetime import datetime
    year_id = store.conn.execute("SELECT id FROM tax_years WHERE year = 2025").fetchone()
    if not year_id:
        year_id = (uuid.uuid4().hex[:8],)
        store.conn.execute("INSERT INTO tax_years (id, year, status, created_at) VALUES (?, ?, ?, ?)",
                           [year_id[0], 2025, "draft", datetime.now().isoformat()])
    store.save_return(TaxReturn(id=f"r{tid}", taxpayer_id=tid, tax_year_id=year_id[0], filing_status=status))
    return f"r{tid}"


@pytest.fixture
def no_model():
    with patch("yoraito_tax.parser.get_llm_call", return_value=None):
        yield


def test_cli_mcp_web_and_batch_give_the_same_return(tmp_path, no_model, capsys):
    w2 = _pdf(tmp_path / "w2.pdf", *W2)
    store = TaxStore()
    for tid in ("1", "2", "3", "4"):
        _taxpayer(store, tid)
    store.close()
    cli.main(["ingest", w2, "--taxpayer-id", "1", "--year", "2025"])
    json.loads(mcp_server.tax_ingest_document(w2, "2", 2025))
    with open(w2, "rb") as f:
        assert TestClient(app).post("/api/ingest", files={"file": ("w2.pdf", f, "application/pdf")},
                                    data={"taxpayer_id": "3", "year": "2025"}).status_code == 200
    from yoraito_tax.batch_ingest import ingest_batch
    assert ingest_batch([w2], "4", 2025)[0]["error"] is None
    totals = []
    store = TaxStore()
    totals.append(calculate_stored_return(store, "r1")["total_tax"])
    store.close()
    totals.append(json.loads(mcp_server.tax_calculate("r2"))["total_tax"])
    totals.append(TestClient(app).post("/api/calculate", data={"return_id": "r3"}).json()["total_tax"])
    store = TaxStore()
    totals.append(calculate_stored_return(store, "r4")["total_tax"])
    items = sorted((i["type"], i["amount"]) for i in store.get_income_items("r4"))
    deductions = [(d["type"], d["amount"]) for d in store.get_deductions("r4")]
    store.close()
    assert len(set(totals)) == 1 and totals[0] > 0
    assert items == [("medicare_wages", 82000.0), ("social_security_wages", 82000.0), ("wages", 82000.0),
                     ("withholding", 9400.0)]
    assert deductions == [("state_local_income_tax", 4100.0)]                     # W-2 box 17, for Schedule A
    assert "to review" in capsys.readouterr().out


def test_the_review_step(tmp_path):
    path = _pdf(tmp_path / "int.pdf", "Form 1099-INT Interest Income 2025",
                [("1 Interest income", ""), ("4 Federal income tax withheld", "120.00")]
                + [("Box 1 shows taxable interest of $1,234.56", "")])
    llm = MagicMock(return_value=json.dumps({"interest": {"value": 1234.56, "quote": "taxable interest of $1,234.56"}}))
    store = TaxStore()
    rid = _taxpayer(store, "9")
    with patch("yoraito_tax.parser.get_llm_call", return_value=llm):
        done = ingest_document(store, path, "9", 2025)
    assert done["review_status"] == "to_review" and "interest" in done["proposed"]
    assert sorted(i["type"] for i in store.get_income_items(rid)) == ["withholding"]
    assert calculate_stored_return(store, rid)["unreviewed_documents"] == [{"doc_id": done["doc_id"], "type": "1099_int"}]
    reviewed = review_document(store, done["doc_id"], accept=["interest"], corrections={"federal_withheld": 125.0})
    assert reviewed["review_status"] == "reviewed" and reviewed["corrections"]["federal_withheld"]["value"] == 125.0
    assert sorted((i["type"], i["amount"]) for i in store.get_income_items(rid)) == [("interest", 1234.56),
                                                                                    ("withholding", 125.0)]
    assert calculate_stored_return(store, rid)["unreviewed_documents"] == []
    store.close()


def test_a_box_the_reader_missed_can_be_entered_at_review(tmp_path, no_model):
    blank = _pdf(tmp_path / "blank.pdf", W2[0], [(label, "") for label, _ in W2[1]])     # labels, no amounts
    store = TaxStore()
    rid = _taxpayer(store, "7")
    store.close()
    client = TestClient(app)
    done = client.post("/api/ingest", files={"file": ("blank.pdf", open(blank, "rb"), "application/pdf")},
                       data={"taxpayer_id": "7", "year": "2025"}).json()
    seen = client.get(f"/api/documents/{done['doc_id']}").json()
    assert seen["values"] == {}
    assert ["wages", "1 Wages, tips, other compensation"] in seen["boxes"]
    assert ["employer", "c Employer's name, address, and ZIP code"] in seen["boxes"]
    client.post(f"/api/documents/{done['doc_id']}/review",
                json={"corrections": {"wages": 82000, "federal_withheld": 9400, "employer": "Harbor Labs"}})
    store = TaxStore()
    assert sorted((i["type"], i["amount"]) for i in store.get_income_items(rid)) == [("wages", 82000.0),
                                                                                    ("withholding", 9400.0)]
    store.close()
    again = client.get(f"/api/documents/{done['doc_id']}").json()                # shown again on the next visit
    assert {f: c["value"] for f, c in again["corrections"].items()} == {"wages": 82000, "federal_withheld": 9400,
                                                                         "employer": "Harbor Labs"}
    assert again["review_status"] == "reviewed"


def test_reading_warnings_reach_the_review(tmp_path, no_model):
    blank = _pdf(tmp_path / "blank.pdf", W2[0], [(label, "") for label, _ in W2[1]])
    store = TaxStore()
    _taxpayer(store, "6")
    done = ingest_document(store, blank, "6", 2025)
    store.close()
    assert done["warnings"] == ["No amounts could be read from this W-2. Nothing from it counts in the return until "
                                "each box is entered."]
    assert TestClient(app).get(f"/api/documents/{done['doc_id']}").json()["warnings"] == done["warnings"]


def test_review_over_the_web_and_mcp(tmp_path, no_model):
    w2 = _pdf(tmp_path / "w2.pdf", *W2)
    store = TaxStore()
    _taxpayer(store, "5")
    store.close()
    done = json.loads(mcp_server.tax_ingest_document(w2, "5", 2025))
    client = TestClient(app)
    seen = client.get(f"/api/documents/{done['doc_id']}").json()
    assert seen["review_status"] == "to_review" and seen["values"]["wages"]["quote"].endswith("82,000.00")
    reviewed = client.post(f"/api/documents/{done['doc_id']}/review", json={"corrections": {"wages": 81000}}).json()
    assert reviewed["review_status"] == "reviewed"
    assert json.loads(mcp_server.tax_review_document("nope"))["error"] == "Document nope not found"
    assert client.get("/api/documents/nope").status_code == 404


def test_documents_deductions_and_dependents_reach_the_calculation(tmp_path, no_model):
    store = TaxStore()
    rid = _taxpayer(store, "7", "married_filing_jointly")
    store.save_dependent(Dependent(id="k1", taxpayer_id="7", first_name="Ava", date_of_birth="2015-04-02", months_lived=12))
    store.save_dependent(Dependent(id="k2", taxpayer_id="7", first_name="Max", date_of_birth="2004-09-10", months_lived=12))
    ingest_document(store, _pdf(tmp_path / "w2.pdf", *W2), "7", 2025)
    ingest_document(store, _pdf(tmp_path / "m.pdf", "Form 1098 Mortgage Interest Statement 2025",
                                [("1 Mortgage interest received from payer(s)/borrower(s)", "29,800.00")]), "7", 2025)
    result = calculate_stored_return(store, rid)
    store.close()
    # Schedule A: 29,800 mortgage interest + 4,100 state income tax = 33,900, more than the 31,500 joint standard
    assert result["deduction_choice"] == "itemized" and result["itemized_deduction"] == pytest.approx(33900)
    # Ava (10 at the end of 2025) is a qualifying child; Max (21) another dependent
    assert result["credits"]["child_tax_credit"] == 2200 and result["credits"]["other_dependent_credit"] == 500


def test_the_web_upload_never_reads_a_server_path(tmp_path, no_model):
    w2 = _pdf(tmp_path / "w2.pdf", *W2)
    store = TaxStore()
    _taxpayer(store, "8")
    store.close()
    with open(w2, "rb") as f:
        done = TestClient(app).post("/api/ingest", files={"file": ("../../etc/passwd.pdf", f, "application/pdf")},
                                    data={"taxpayer_id": "8", "year": "2025"}).json()
    assert done["values"]["wages"]["value"] == 82000.0                 # read from the uploaded bytes
    store = TaxStore()
    path = store.get_document(done["doc_id"])["file_path"]
    store.close()
    assert "passwd" not in path and path.endswith(".pdf")


def test_cli_review(tmp_path, no_model, capsys):
    store = TaxStore()
    _taxpayer(store, "6")
    store.close()
    w2 = _pdf(tmp_path / "w2.pdf", *W2)
    cli.main(["ingest", w2, "--taxpayer-id", "6", "--year", "2025"])
    doc_id = capsys.readouterr().out.split("(id: ")[1].split(",")[0]
    cli.main(["review", doc_id, "--set", "wages=81,500"])
    assert f"Reviewed document {doc_id} (w2)" in capsys.readouterr().out
    store = TaxStore()
    assert ("wages", 81500.0) in [(i["type"], i["amount"]) for i in store.get_income_items("r6")]
    store.close()
