"""The sample documents in examples/: each is read as filled in, and all three sample clients come out as
examples/README.md says."""

from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from yoraito_tax.extract import extract_boxes
from yoraito_tax.web.app import app

DOCS = Path(__file__).resolve().parent.parent / "examples" / "documents"

EXPECTED = {
    "rivera-w2-jordan": ("w2", {"wages": 82400, "federal_withheld": 7900, "ss_wages": 82400, "ss_withheld": 5108.80,
                                "medicare_wages": 82400, "medicare_withheld": 1194.80, "state_wages": 82400,
                                "state_withheld": 4078.80, "employer_ein": "00-1234567"}),
    "rivera-w2-casey": ("w2", {"wages": 54300, "federal_withheld": 4600, "state_withheld": 2687.85,
                               "employer_ein": "00-2345678"}),
    "rivera-1099-g": ("1099_g", {"unemployment": 4200, "federal_withheld": 420, "payer_tin": "00-8901234"}),
    "rivera-1099-int": ("1099_int", {"interest": 640, "payer_tin": "00-3456789"}),
    "rivera-1099-div": ("1099_div", {"total_dividends": 1250, "qualified_dividends": 900,
                                     "capital_gain_distributions": 300, "payer_tin": "00-4567890"}),
    "rivera-1098": ("1098", {"mortgage_interest": 11800, "outstanding_principal": 248000}),
    "okafor-1099-nec": ("1099_nec", {"nonemployee_compensation": 48000, "payer_tin": "00-6789012"}),
    "okafor-1099-int": ("1099_int", {"interest": 210, "payer_tin": "00-7890123"}),
    "okafor-1098-e": ("1098_e", {"student_loan_interest": 1850}),
    "okafor-1098-t": ("1098_t", {"tuition_payments": 3200}),
    "chen-ssa-1099": ("ssa_1099", {"net_benefits": 28400, "benefits_paid": 28400}),
    "chen-1099-r": ("1099_r", {"gross_distribution": 36000, "taxable_amount": 36000, "federal_withheld": 3600}),
    "chen-1099-b": ("1099_b", {"proceeds": 15000, "cost_basis": 9000, "payer_tin": "00-3344556"}),
    "chen-1099-misc": ("1099_misc", {"rents": 9600, "payer_tin": "00-4455667"}),
    "chen-k1-1065": ("k1", {"ordinary_business_income": 6500}),
}


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_each_sample_reads_as_filled_in(name):
    doc_type, values = EXPECTED[name]
    found = extract_boxes(str(DOCS / f"{name}.pdf"), doc_type)
    for field, value in values.items():
        assert found[field]["value"] == value, (name, field)


def test_a_printed_number_on_the_label_line_is_not_the_amount():
    # "2a Total capital gain distr. 2b Unrecap. Sec. 1250 gain": the 1250 belongs to box 2b's label
    found = extract_boxes(str(DOCS / "rivera-1099-div.pdf"), "1099_div")
    assert found["capital_gain_distributions"]["value"] == 300


def test_document_types_and_the_1099_b_term():
    from yoraito_tax.parser import parse_pdf
    with patch("yoraito_tax.parser.get_llm_call", return_value=None):
        for name, (doc_type, _) in EXPECTED.items():
            kind, data = parse_pdf(str(DOCS / f"{name}.pdf"))
            assert data.get("_document_type", kind.value) == doc_type, name     # the K-1 used to read as a 1099-INT
        _, data = parse_pdf(str(DOCS / "chen-1099-b.pdf"))
    assert data["_term"] == "long"                                         # box 2 checkbox on the official form


@pytest.fixture
def client():
    with patch("yoraito_tax.parser.get_llm_call", return_value=None):
        yield TestClient(app)


def _client_return(client, first, last, status, state, files):
    tp = client.post("/api/taxpayer", data={"first_name": first, "last_name": last, "filing_status": status,
                                             "state": state}).json()
    ret = client.post("/api/return", data={"taxpayer_id": tp["id"], "year": "2025"}).json()
    for name in files:
        with open(DOCS / f"{name}.pdf", "rb") as fh:
            done = client.post("/api/ingest", files={"file": (f"{name}.pdf", fh, "application/pdf")},
                               data={"taxpayer_id": tp["id"], "year": "2025"}).json()
        assert done["type"] == EXPECTED[name][0]
        client.post(f"/api/documents/{done['doc_id']}/review", json={"corrections": {}})
    client.post(f"/api/returns/{ret['id']}/answers", json={"digital_assets": False, "qof_disposal": False})
    return client.get(f"/api/returns/{ret['id']}").json()


def _lines(r, keys):
    lines = {k: v["amount"] for k, v in r["form_1040"].items()}
    return {k: lines.get(k) for k in keys}


RIVERA = ["rivera-w2-jordan", "rivera-w2-casey", "rivera-1099-g", "rivera-1099-int", "rivera-1099-div", "rivera-1098"]
OKAFOR = ["okafor-1099-nec", "okafor-1099-int", "okafor-1098-e", "okafor-1098-t"]
CHEN = ["chen-ssa-1099", "chen-1099-r", "chen-1099-b", "chen-1099-misc", "chen-k1-1065"]


def test_the_rivera_return(client):
    r = _client_return(client, "Jordan", "Rivera", "married_filing_jointly", "IL", RIVERA)
    assert _lines(r, ["1a", "2b", "3a", "3b", "7a", "8", "9", "11a", "12e", "15", "16", "25a", "25b", "25d", "37"]) == {
        "1a": 136700, "2b": 640, "3a": 900, "3b": 1250, "7a": 300, "8": 4200, "9": 143090, "11a": 143090,
        "12e": 31500, "15": 111590, "16": 14294, "25a": 12500, "25b": 420, "25d": 12920, "37": 1374}
    assert r["state"]["code"] == "IL" and r["state"]["status"] == "verified"
    assert r["state"]["tax"] == pytest.approx((143090 - 2 * 2850) * .0495, abs=.01)
    assert all(d["review"] == "reviewed" for d in r["documents"]) and len(r["documents"]) == 6


def test_the_okafor_return(client):
    r = _client_return(client, "Sam", "Okafor", "single", "CA", OKAFOR)
    assert _lines(r, ["8", "10", "11a", "12e", "13a", "15", "16", "20", "23", "29", "37"]) == {
        "8": 48000, "10": 5242, "11a": 42968, "12e": 15750, "13a": 5444, "15": 21774, "16": 2375, "20": 1380,
        "23": 6783, "29": 920, "37": 6858}
    assert {"schedule_c", "schedule_se", "form_8995", "form_8863"} <= set(r["schedules"])
    assert r["state"]["code"] == "CA" and r["state"]["tax"] == pytest.approx(701.45, abs=.01)
    assert any("Tax is owed" in c for c in r["checks"])


def test_the_chen_return(client):
    r = _client_return(client, "Margaret", "Chen", "single", "FL", CHEN)
    assert _lines(r, ["5b", "6a", "6b", "7a", "8", "9", "15", "16", "25a", "25b", "37"]) == {
        "5b": 36000, "6a": 28400, "6b": 24140, "7a": 6000, "8": 16100, "9": 82240, "15": 66490, "16": 9119,
        "25a": None, "25b": 3600, "37": 5519}
    assert {"schedule_d", "schedule_e", "form_8949"} <= set(r["schedules"])
    assert r["state"]["tax"] == 0 and r["state"]["status"] == "verified"


def test_each_document_keeps_its_file_name(client):
    r = _client_return(client, "Sam", "Okafor", "single", "CA", OKAFOR)
    assert sorted(d["file"] for d in r["documents"]) == sorted(f"{n}.pdf" for n in OKAFOR)
    doc = r["documents"][0]
    assert client.get(f"/api/documents/{doc['doc_id']}").json()["file"] == doc["file"]


def test_official_forms_give_no_raw_field_proposals_and_ask_no_model():
    # Before: every filled field was proposed under its raw name ("topmostSubform[0].CopyA[0]...", checkbox "/Off"),
    # and a model was asked about every empty box (W-2 boxes 7 to 14) on every document
    from unittest.mock import MagicMock
    from yoraito_tax.parser import parse_pdf
    llm = MagicMock(return_value="{}")
    with patch("yoraito_tax.parser.get_llm_call", return_value=llm):
        for name in EXPECTED:
            _, data = parse_pdf(str(DOCS / f"{name}.pdf"))
            assert not any("[" in f or str(p.get("value", "")).startswith("/")
                           for f, p in (data.get("_proposed") or {}).items()), name
    assert not llm.called


def test_a_bulk_export_marks_the_return_exported(client):
    r = _client_return(client, "Jordan", "Rivera", "married_filing_jointly", "IL", RIVERA)
    stage = {c["return_id"]: c["stage"] for c in client.get("/api/bulk/clients").json()}
    assert stage[r["id"]] == "ready"
    assert client.post("/api/bulk/export", json={"return_ids": [r["id"]]}).status_code == 200
    stage = {c["return_id"]: c["stage"] for c in client.get("/api/bulk/clients").json()}
    assert stage[r["id"]] == "exported"         # the web view's lines and the PDF's lines are now the same
