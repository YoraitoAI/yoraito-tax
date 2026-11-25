"""SSNs encrypted at rest with yoraito-core's envelope cipher, masked when shown, in clear only on the IRS form."""

import os
from pathlib import Path
from unittest.mock import patch

import pytest
from reportlab.pdfgen import canvas
from yoraito_core.secretstore import MemorySecretStore

from yoraito_tax import secure
from yoraito_tax.models import Dependent, IncomeItem, TaxReturn, Taxpayer
from yoraito_tax.secure import KeychainKeyProvider, SSNKeyError, mask_ssn, protect_ssn, reveal_ssn
from yoraito_tax.storage import TaxStore


def _setup(store):
    store.save_taxpayer(Taxpayer(id="t1", first_name="Dana", last_name="Example", ssn_encrypted="400-00-1234",
                                 address="12 Sample Lane"))
    store.save_dependent(Dependent(id="k1", taxpayer_id="t1", first_name="Ava", ssn_encrypted="400009999",
                                   date_of_birth="2015-01-01"))
    store.conn.execute("INSERT INTO tax_years (id, year, status, created_at) VALUES ('y1', 2025, 'draft', now())")
    store.save_return(TaxReturn(id="r1", taxpayer_id="t1", tax_year_id="y1", filing_status="single"))
    store.save_income_item(IncomeItem(id="i1", return_id="r1", type="wages", amount=50000, description="Wages"))


def test_ssns_are_stored_encrypted_and_never_in_clear(tmp_path):
    store = TaxStore()
    _setup(store)
    stored = store.conn.execute("SELECT ssn_encrypted FROM taxpayers WHERE id = 't1'").fetchone()[0]
    dep = store.conn.execute("SELECT ssn_encrypted FROM dependents WHERE id = 'k1'").fetchone()[0]
    path = store.conn.execute("SELECT path FROM duckdb_databases() WHERE database_name = current_database()").fetchone()[0]
    store.close()
    assert stored.startswith("enc:") and dep.startswith("enc:")
    assert reveal_ssn(stored) == "400-00-1234" and reveal_ssn(dep) == "400009999"
    raw = Path(path).read_bytes()
    assert b"400-00-1234" not in raw and b"400001234" not in raw and b"400009999" not in raw
    assert protect_ssn(stored) == stored                                   # not encrypted twice


def test_ssns_saved_before_encryption_are_encrypted_on_open():
    store = TaxStore()
    store.conn.execute("INSERT INTO taxpayers (id, ssn_encrypted, first_name, last_name, filing_status) "
                       "VALUES ('old', '400-00-5555', 'Old', 'Row', 'single')")
    store.close()
    store = TaxStore()
    value = store.conn.execute("SELECT ssn_encrypted FROM taxpayers WHERE id = 'old'").fetchone()[0]
    store.close()
    assert value.startswith("enc:") and reveal_ssn(value) == "400-00-5555"


def test_without_a_key_an_ssn_is_refused_not_stored_in_clear(monkeypatch):
    monkeypatch.delenv("YORAITO_DATA_KEY")
    with patch.object(secure, "KeychainKeyProvider", side_effect=RuntimeError("no keyring backend")):
        with pytest.raises(SSNKeyError, match="YORAITO_DATA_KEY"):
            protect_ssn("400-00-1234")


def test_the_keychain_key_is_created_once_and_reused(monkeypatch):
    monkeypatch.delenv("YORAITO_DATA_KEY")
    keys = MemorySecretStore()
    with patch.object(secure, "KeychainKeyProvider", lambda: KeychainKeyProvider(keys)):
        sealed = protect_ssn("400-00-1234")
        first = keys.get(secure.KEYCHAIN_ENTRY)
        assert reveal_ssn(sealed) == "400-00-1234" and keys.get(secure.KEYCHAIN_ENTRY) == first


def test_masked_when_shown():
    assert mask_ssn("400-00-1234") == "***-**-1234" and mask_ssn(protect_ssn("400001234")) == "***-**-1234"
    assert mask_ssn("") == ""


def test_the_irs_form_gets_the_ssn_and_efile_shows_it_masked(tmp_path):
    store = TaxStore()
    _setup(store)
    store.save_taxpayer(Taxpayer(id="t2", first_name="Other", last_name="Person", ssn_encrypted="400-00-7777"))
    store.conn.execute("INSERT INTO documents (id, taxpayer_id, tax_year_id, type) VALUES ('d2', 't2', 'y1', 'w2')")
    from yoraito_tax.report import official_1040
    done = official_1040(store, "r1", str(tmp_path / "f.pdf"))
    store.close()
    from pypdf import PdfReader
    values = {k: v.get("/V") for k, v in PdfReader(done["path"]).get_fields().items()}
    assert values["topmostSubform[0].Page1[0].f1_16[0]"] == "400001234"
    assert values["topmostSubform[0].Page1[0].Table_Dependents[0].Row3[0].f1_39[0]"] == "400009999"
    from yoraito_tax.efile import prepare_efile_package
    package = prepare_efile_package("r1")
    assert package["taxpayer"]["ssn"] == "***-**-1234"
    assert "SSN is required for e-file" not in package["errors"]
    assert package["document_count"] == 0                                   # not the other taxpayer's W-2


def test_ssns_in_a_document_preview_are_redacted(tmp_path):
    path = tmp_path / "letter.pdf"
    c = canvas.Canvas(str(path))
    c.drawString(40, 700, "Letter about account for SSN 400-00-1234")
    c.save()
    from yoraito_tax.parser import parse_pdf
    with patch("yoraito_tax.parser.get_llm_call", return_value=None):
        _, data = parse_pdf(str(path))
    assert "400-00-1234" not in data["raw_text"] and "[SSN]" in data["raw_text"]
