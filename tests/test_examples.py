"""The sample documents in examples/: each is read as filled in, and both sample clients come out as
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
    "rivera-1099-int": ("1099_int", {"interest": 640, "payer_tin": "00-3456789"}),
    "rivera-1099-div": ("1099_div", {"total_dividends": 1250, "qualified_dividends": 900,
                                     "capital_gain_distributions": 300, "payer_tin": "00-4567890"}),
    "rivera-1098": ("1098", {"mortgage_interest": 11800, "outstanding_principal": 248000}),
    "okafor-1099-nec": ("1099_nec", {"nonemployee_compensation": 48000, "payer_tin": "00-6789012"}),
    "okafor-1099-int": ("1099_int", {"interest": 210, "payer_tin": "00-7890123"}),
}


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_each_sample_reads_as_filled_in(name):
    doc_type, values = EXPECTED[name]
    found = extract_boxes(str(DOCS / f"{name}.pdf"), doc_type)
    for field, value in values.items():
        assert found[field]["value"] == value, (name, field)
        assert found[field]["method"] == "form_field"


def test_a_printed_number_on_the_label_line_is_not_the_amount():
    # "2a Total capital gain distr. 2b Unrecap. Sec. 1250 gain": the 1250 belongs to box 2b's label
    found = extract_boxes(str(DOCS / "rivera-1099-div.pdf"), "1099_div")
    assert found["capital_gain_distributions"]["value"] == 300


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


def test_the_rivera_return(client):
    r = _client_return(client, "Jordan", "Rivera", "married_filing_jointly", "IL",
                       ["rivera-w2-jordan", "rivera-w2-casey", "rivera-1099-int", "rivera-1099-div", "rivera-1098"])
    lines = {k: v["amount"] for k, v in r["form_1040"].items()}
    assert {k: lines[k] for k in ("1a", "2b", "3a", "3b", "7a", "9", "11a", "12e", "15", "16", "25a", "37")} == {
        "1a": 136700, "2b": 640, "3a": 900, "3b": 1250, "7a": 300, "9": 138890, "11a": 138890, "12e": 31500,
        "15": 107390, "16": 13370, "25a": 12500, "37": 870}
    assert r["state"]["code"] == "IL" and r["state"]["status"] == "verified"
    assert r["state"]["tax"] == pytest.approx((138890 - 2 * 2850) * .0495, abs=.01)
    assert all(d["review"] == "reviewed" for d in r["documents"]) and len(r["documents"]) == 5


def test_the_okafor_return(client):
    r = _client_return(client, "Sam", "Okafor", "single", "CA", ["okafor-1099-nec", "okafor-1099-int"])
    lines = {k: v["amount"] for k, v in r["form_1040"].items()}
    assert {k: lines[k] for k in ("8", "10", "11a", "12e", "13a", "15", "16", "23", "37")} == {
        "8": 48000, "10": 3392, "11a": 44818, "12e": 15750, "13a": 5814, "15": 23254, "16": 2555, "23": 6783,
        "37": 9338}
    assert {"schedule_c", "schedule_se", "form_8995"} <= set(r["schedules"])
    assert r["state"]["code"] == "CA" and r["state"]["tax"] == pytest.approx(775.45, abs=.01)
    assert any("Tax is owed" in c for c in r["checks"])


def test_each_document_keeps_its_file_name(client):
    r = _client_return(client, "Sam", "Okafor", "single", "CA", ["okafor-1099-nec", "okafor-1099-int"])
    assert sorted(d["file"] for d in r["documents"]) == ["okafor-1099-int.pdf", "okafor-1099-nec.pdf"]
    doc = r["documents"][0]
    assert client.get(f"/api/documents/{doc['doc_id']}").json()["file"] == doc["file"]
