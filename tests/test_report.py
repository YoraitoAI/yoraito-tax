"""Tests for yoraito-tax report generation."""

import sys
from pathlib import Path

sys.path.insert(0, "src")

from yoraito_tax.storage import TaxStore
from yoraito_tax.report import generate_report, generate_1040_pdf, generate_evidence_pack
from yoraito_tax.models import Taxpayer, TaxReturn, IncomeItem


def _setup_store(tmp_path):
    store = TaxStore(str(tmp_path / "test.duckdb"))
    taxpayer = Taxpayer(id="t1", first_name="John", last_name="Doe", filing_status="single")
    store.save_taxpayer(taxpayer)
    from datetime import datetime
    import uuid
    yid = str(uuid.uuid4())[:8]
    store.conn.execute("INSERT INTO tax_years (id, year, status, created_at) VALUES (?, ?, ?, ?)",
                       [yid, 2025, "draft", datetime.now().isoformat()])
    rid = "r1"
    tr = TaxReturn(id=rid, taxpayer_id="t1", tax_year_id=yid, filing_status="single")
    store.save_return(tr)
    item = IncomeItem(id="i1", return_id=rid, type="wages", amount=75000.0, description="Wages")
    store.save_income_item(item)
    return store, rid


def test_generate_report(tmp_path):
    store, rid = _setup_store(tmp_path)
    report = generate_report(store, rid)
    store.close()
    assert "TAX RETURN REPORT" in report
    assert "John Doe" in report
    assert "wages" in report


def test_generate_pdf(tmp_path):
    store, rid = _setup_store(tmp_path)
    path = str(tmp_path / "test.pdf")
    generate_1040_pdf(store, rid, path)
    store.close()
    assert Path(path).exists()
    assert Path(path).stat().st_size > 0


def test_generate_evidence_pack(tmp_path):
    store, rid = _setup_store(tmp_path)
    zip_path = generate_evidence_pack(store, rid, str(tmp_path / "evidence"))
    store.close()
    assert Path(zip_path).exists()
    import zipfile, json
    with zipfile.ZipFile(zip_path) as zf:
        # yoraito-core's EvidencePack keeps the files under files/, with manifest.json and verify.py
        assert {"manifest.json", "verify.py", "files/evidence.json"} <= set(zf.namelist())
        data = json.loads(zf.read("files/evidence.json"))
        assert data["integrity"]["income_count"] == 1
    from yoraito_core.evidence import EvidencePack
    assert EvidencePack.verify(zip_path)["ok"] is True
