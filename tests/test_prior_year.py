"""Last year's return starts this year's: the 2024 Form 1040 PDFs in examples/prior-year (flattened, as tax software
prints them) and the app's own filled 2025 form are read; clients are found or created with their details; this year's
checklist says what to expect and what has arrived."""

import io
import json
import zipfile
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas

from yoraito_tax import cli, mcp_server
from yoraito_tax.prior_year import PriorYearError, _ssn, read_prior_year
from yoraito_tax.storage import TaxStore
from yoraito_tax.web.app import app

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
PRIOR = EXAMPLES / "prior-year"
DOCS = EXAMPLES / "documents"


@pytest.fixture
def client():
    with patch("yoraito_tax.parser.get_llm_call", return_value=None):
        yield TestClient(app)


def test_the_riveras_2024_return():
    f = read_prior_year(str(PRIOR / "rivera-2024-return.pdf"))
    assert f["tax_year"] == 2024 and f["filing_status"] == "married_filing_jointly"
    assert (f["first_name"], f["last_name"], f["ssn"]) == ("Jordan", "Rivera", "000-12-3401")
    assert (f["spouse_first_name"], f["spouse_last_name"], f["spouse_ssn"]) == ("Casey", "Rivera", "000-12-3402")
    assert (f["address"], f["city"], f["state"], f["zip"]) == ("48 Oak Ridge Dr", "Springfield", "IL", "62704")
    assert f["lines"] == {"1a": 131100, "1z": 131100, "2b": 730, "3a": 860, "3b": 1180, "7": 280, "9": 133290,
                          "11": 133290, "12": 29200, "14": 29200, "15": 104090, "16": 12926, "18": 12926, "22": 12926,
                          "24": 12926, "25a": 11900, "25d": 11900, "33": 11900, "37": 1026}
    assert f["interest_payers"] == [{"name": "First Midwest Credit Union", "amount": 610},
                                    {"name": "Prairie Savings Bank", "amount": 120}]
    assert f["dividend_payers"] == [{"name": "Lakeshore Index Fund", "amount": 1180}]


def test_the_chen_and_okafor_returns():
    chen = read_prior_year(str(PRIOR / "chen-2024-return.pdf"))
    assert chen["filing_status"] == "single" and chen["schedules"] == ["schedule_1", "schedule_d", "schedule_e"]
    assert {k: chen["lines"][k] for k in ("5a", "6a", "6b", "7", "8", "26", "37")} == \
        {"5a": 34000, "6a": 27600, "6b": 23460, "7": 4200, "8": 15400, "26": 3000, "37": 2100}
    assert chen["properties"] == [{"address": "88 Bayshore Rd, Sarasota, FL 34236"}]
    assert chen["partnerships"] == [{"name": "Maple Street Partners LP", "ein": "00-5566778"}]
    assert chen["schedule_d"] == {"15": 4200, "16": 4200}
    okafor = read_prior_year(str(PRIOR / "okafor-2024-return.pdf"))
    assert okafor["schedule_1"] == {"3": 42850, "10": 42850, "21": 1700, "26": 4727}
    assert okafor["businesses"] == [{"name": "Okafor Design Studio", "activity": "Graphic design",
                                     "gross_receipts": 46000, "net_profit": 42850}]
    assert "form_8863" in okafor["schedules"] and okafor["lines"]["29"] == 1000


def _with_dependents(src: Path) -> bytes:
    """The Riveras' return with two dependents written in, as tax software prints them."""
    writer = PdfWriter(clone_from=PdfReader(str(src)))
    first = writer.pages[0]
    h = float(first.mediabox.height)
    mark = io.BytesIO()
    c = canvas.Canvas(mark, pagesize=(612, h))
    c.setFont("Helvetica-Bold", 8)
    for i, (name, last, ssn, rel) in enumerate([("Mia", "Rivera", "000123409", "Daughter"),
                                                ("Leo", "Rivera", "000123410", "Son")]):
        y = h - 378 - 12 * i - 8
        c.drawString(96, y, name)
        c.drawString(160, y, last)
        c.drawString(270, y, " ".join(ssn))
        c.drawString(356, y, rel)
    c.save()
    first.merge_page(PdfReader(mark).pages[0])
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def test_dependents_and_ssn_forms(tmp_path):
    path = tmp_path / "with-kids.pdf"
    path.write_bytes(_with_dependents(PRIOR / "rivera-2024-return.pdf"))
    deps = read_prior_year(str(path))["dependents"]
    assert deps == [{"first_name": "Mia", "last_name": "Rivera", "ssn": "000-12-3409", "relationship": "Daughter"},
                    {"first_name": "Leo", "last_name": "Rivera", "ssn": "000-12-3410", "relationship": "Son"}]
    assert _ssn("0 0 0 1 2 3 4 0 1") == "000-12-3401" and _ssn("XXX-XX-3401") == "XXX-XX-3401" and _ssn("n/a") == ""
    with pytest.raises(PriorYearError):
        read_prior_year(str(DOCS / "rivera-w2-jordan.pdf"))                  # not a Form 1040


def test_the_app_s_own_2025_form_reads_back(client):
    tp = client.post("/api/taxpayer", data={"first_name": "Jordan", "last_name": "Rivera",
                                             "filing_status": "married_filing_jointly", "state": "IL"}).json()
    ret = client.post("/api/return", data={"taxpayer_id": tp["id"], "year": "2025"}).json()
    for name in ("rivera-w2-jordan", "rivera-w2-casey", "rivera-1099-g", "rivera-1099-div"):
        with open(DOCS / f"{name}.pdf", "rb") as fh:
            done = client.post("/api/ingest", files={"file": (f"{name}.pdf", fh, "application/pdf")},
                               data={"taxpayer_id": tp["id"], "year": "2025"}).json()
        client.post(f"/api/documents/{done['doc_id']}/review", json={"corrections": {}})
    pdf = client.post("/api/export-pdf", data={"return_id": ret["id"]}).content
    path = Path(TaxStore().db_path).parent / "rivera-2025.pdf"
    path.write_bytes(pdf)
    f = read_prior_year(str(path))                                         # a filled, not flattened, 2025 form
    assert f["tax_year"] == 2025 and f["filing_status"] == "married_filing_jointly"
    assert (f["first_name"], f["last_name"]) == ("Jordan", "Rivera")
    assert {k: f["lines"].get(k) for k in ("1a", "3a", "3b", "7a", "8", "25a", "25b")} == \
        {"1a": 136700, "3a": 900, "3b": 1250, "7a": 300, "8": 4200, "25a": 12500, "25b": 420}


def _zip(paths) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        for p in paths:
            z.write(p, p.name)
    return buffer.getvalue()


def test_last_years_returns_start_the_season(client):
    done = client.post("/api/bulk/prior-year", files={"files": ("returns-2024.zip", _zip(sorted(PRIOR.glob("*.pdf"))))},
                       data={"year": "2025"}).json()["results"]
    by_name = {r["name"]: r for r in done}
    assert set(by_name) == {"Jordan Rivera", "Margaret Chen", "Sam Okafor"} and {r["client"] for r in done} == {"created"}
    assert by_name["Jordan Rivera"]["filing_status"] == "married_filing_jointly"
    assert [by_name[n]["expected"] for n in ("Jordan Rivera", "Margaret Chen", "Sam Okafor")] == [5, 6, 4]
    store = TaxStore()
    try:
        tid = by_name["Jordan Rivera"]["taxpayer_id"]
        assert store.conn.execute("SELECT address, city, state, zip FROM taxpayers WHERE id = ?", [tid]).fetchone() == \
            ("48 Oak Ridge Dr", "Springfield", "IL", "62704")
        assert store.get_taxpayer_details(tid)["spouse_first_name"] == "Casey"
        answers = json.dumps(store.get_answers(by_name["Jordan Rivera"]["return_id"]))
        assert "000-12-3401" not in answers and '"ssn_last4": "3401"' in answers   # SSNs only on the client, encrypted
    finally:
        store.close()
    # The client list then finds them all; the season's documents arrive and the checklist fills in
    with open(EXAMPLES / "clients-2025.xlsx", "rb") as fh:
        listed = client.post("/api/bulk/clients/import", files={"file": ("clients-2025.xlsx", fh)},
                             data={"year": "2025"}).json()
    assert {i["status"] for i in listed["imported"]} <= {"existing", "updated"}
    client.post("/api/bulk/upload", files=[("files", (p.name, p.read_bytes(), "application/pdf"))
                                           for p in sorted(DOCS.glob("*.pdf"))], data={"year": "2025"})
    stages = {c["name"]: c for c in client.get("/api/bulk/clients").json()}
    assert stages["Jordan Rivera"]["expected_missing"] == 1                  # Prairie Savings Bank: account closed?
    assert stages["Margaret Chen"]["expected_missing"] == 0 and stages["Sam Okafor"]["expected_missing"] == 0
    rivera = client.get(f"/api/returns/{by_name['Jordan Rivera']['return_id']}").json()
    items = {i["what"]: i for i in rivera["expected_documents"]["items"]}
    assert items["Form 1099-INT from Prairie Savings Bank"]["status"] == "expected"
    assert items["Form 1099-INT from First Midwest Credit Union"]["received"][0]["file"] == "rivera-1099-int.pdf"
    assert len(items["Form W-2 from each employer"]["received"]) == 2
    assert items["Form 1099-DIV with capital gain distributions"]["status"] == "received"
    assert {u["file"] for u in rivera["expected_documents"]["unexpected"]} == {"rivera-1099-g.pdf", "rivera-1098.pdf"}
    assert rivera["checks"][0].startswith("1 document(s) expected from the 2024 return have not arrived: "
                                          "Form 1099-INT from Prairie Savings Bank")
    chen = client.get(f"/api/returns/{by_name['Margaret Chen']['return_id']}").json()["expected_documents"]["items"]
    assert {i["what"]: i["status"] for i in chen}["Records of this year's estimated tax payments"] == "ask the client"
    assert {i["what"]: i["status"] for i in chen}["Schedule K-1 from Maple Street Partners LP"] == "received"
    assert {i["what"]: i["status"] for i in chen}[
        "Rent and expense records for 88 Bayshore Rd, Sarasota, FL 34236"] == "received"    # the 1099-MISC rents


def test_one_return_upload_cli_and_mcp(client, capsys, monkeypatch):
    tp = client.post("/api/taxpayer", data={"first_name": "Sam", "last_name": "Okafor", "filing_status": "single"}).json()
    ret = client.post("/api/return", data={"taxpayer_id": tp["id"], "year": "2025"}).json()
    with open(PRIOR / "okafor-2024-return.pdf", "rb") as fh:
        done = client.post(f"/api/returns/{ret['id']}/prior-year", files={"file": ("okafor-2024-return.pdf", fh)}).json()
    assert done["client"] == "existing" and done["taxpayer_id"] == tp["id"] and done["expected"] == 4
    with open(DOCS / "rivera-w2-jordan.pdf", "rb") as fh:
        refused = client.post(f"/api/returns/{ret['id']}/prior-year", files={"file": ("w2.pdf", fh)})
    assert refused.status_code == 422
    cli.main(["prior-year", "import", str(PRIOR / "chen-2024-return.pdf")])
    cli.main(["prior-year", "checklist", ret["id"]])
    out = capsys.readouterr().out
    assert "chen-2024-return.pdf -> Margaret Chen (created, single): 6 document(s) expected" in out
    assert "[expected] Form 1098-E for student loan interest (2024 Schedule 1 line 21: $1,700)" in out
    monkeypatch.setenv("YORAITO_TAX_INGEST_DIRS", str(EXAMPLES))
    again = json.loads(mcp_server.tax_prior_year_import(str(PRIOR / "rivera-2024-return.pdf")))
    assert again["name"] == "Jordan Rivera"
    listed = json.loads(mcp_server.tax_expected_documents(again["return_id"]))
    assert listed["from_year"] == 2024 and listed["missing"] == 5
