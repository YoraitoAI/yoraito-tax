"""The client's SSN, address and spouse can be entered in the web app and reach page 1 of the Form 1040."""

from fastapi.testclient import TestClient
from pypdf import PdfReader

from yoraito_tax.forms import HEADER_FIELDS
from yoraito_tax.report import official_1040
from yoraito_tax.storage import TaxStore
from yoraito_tax.web.app import app

client = TestClient(app)


def _new(**extra):
    data = {"first_name": "Ana", "last_name": "Diaz", "filing_status": "married_filing_jointly", "state": "OK", **extra}
    r = client.post("/api/taxpayer", data=data)
    assert r.status_code == 200, r.text
    tid = r.json()["id"]
    rid = client.post("/api/return", data={"taxpayer_id": tid, "year": 2025}).json()["id"]
    return tid, rid


def _page1(rid, tmp_path):
    store = TaxStore()
    try:
        done = official_1040(store, rid, str(tmp_path / "f.pdf"))
    finally:
        store.close()
    values = {k: v.get("/V") for k, v in PdfReader(done["path"]).get_fields().items()}
    root = "topmostSubform[0]."
    return {k: values.get(path if path in values else root + path) for k, path in HEADER_FIELDS[2025].items()}, done["to_complete"]


def test_details_typed_at_creation_reach_the_1040(tmp_path):
    tid, rid = _new(ssn="400 00 1111", address="12 Elm St", city="Tulsa", zip_code="74103",
                    spouse_first_name="Luis", spouse_last_name="Diaz", spouse_ssn="400-00-2222")
    page1, to_complete = _page1(rid, tmp_path)
    assert (page1["ssn"], page1["address"], page1["city"], page1["zip"]) == ("400001111", "12 Elm St", "Tulsa", "74103")
    assert (page1["spouse_first_name"], page1["spouse_ssn"]) == ("Luis", "400002222")        # stored before, never exported
    assert not any("social security number" in t for t in to_complete)
    store = TaxStore()
    try:
        stored = store.conn.execute("SELECT ssn_encrypted, spouse_ssn_encrypted FROM taxpayers WHERE id = ?", [tid]).fetchone()
    finally:
        store.close()
    assert "1111" not in stored[0] and "2222" not in stored[1]                                # encrypted at rest


def test_details_can_be_added_later_and_ssns_are_only_shown_masked(tmp_path):
    tid, rid = _new()
    assert any("Your social security number" in t for t in _page1(rid, tmp_path)[1])
    form = {"first_name": "Ana", "last_name": "Diaz-Ruiz", "ssn": "400001111", "address": "12 Elm St", "city": "Tulsa",
            "state": "ok", "zip_code": "74103", "spouse_first_name": "Luis", "spouse_last_name": "Diaz", "spouse_ssn": "400002222"}
    got = client.post(f"/api/taxpayers/{tid}", data=form).json()
    assert got["ssn_masked"] == "***-**-1111" and got["spouse_ssn_masked"] == "***-**-2222" and got["state"] == "OK"
    assert "400001111" not in str(got) and "400-00-1111" not in str(got)
    again = client.post(f"/api/taxpayers/{tid}", data={**form, "ssn": "", "spouse_ssn": "", "address": "9 Oak Ave"}).json()
    assert again["ssn_masked"] == "***-**-1111" and again["address"] == "9 Oak Ave"           # a blank SSN keeps the stored one
    page1, to_complete = _page1(rid, tmp_path)
    assert (page1["last_name"], page1["ssn"], page1["address"], page1["spouse_ssn"]) == ("Diaz-Ruiz", "400001111", "9 Oak Ave", "400002222")
    assert client.get(f"/api/returns/{rid}").json()["name"] == "Ana Diaz-Ruiz"


def test_a_wrong_ssn_or_zip_is_refused_not_stored():
    assert client.post("/api/taxpayer", data={"first_name": "A", "last_name": "B", "ssn": "12345"}).status_code == 400
    assert client.post("/api/taxpayer", data={"first_name": "A", "last_name": "B", "zip_code": "7410"}).status_code == 400
    tid, _ = _new()
    r = client.post(f"/api/taxpayers/{tid}", data={"first_name": "Ana", "last_name": "Diaz", "spouse_ssn": "4000022"})
    assert r.status_code == 400 and "Spouse" in r.json()["detail"]
    assert client.get(f"/api/taxpayers/{tid}").json()["spouse_ssn_masked"] == ""
    assert client.post("/api/taxpayers/nope", data={"first_name": "A", "last_name": "B"}).status_code == 404
