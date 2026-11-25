"""From a document's extracted fields to return items: income, and withholding as a payment."""

from yoraito_tax import batch_ingest
from yoraito_tax.calculator import calculate_full_return
from yoraito_tax.ingest import amount, items_from_document
from yoraito_tax.models import DocumentType
from yoraito_tax.storage import TaxStore


def kinds(items):
    return {(i.type, i.amount) for i in items}


def test_a_w2_gives_wages_and_a_withholding_payment():
    items = items_from_document({"wages": 75000, "federal_withheld": "12,000.00", "employer": "Acme"}, "r1", "d1")
    assert kinds(items) == {("wages", 75000.0), ("withholding", 12000.0)}
    assert all(i.source_doc_id == "d1" and i.return_id == "r1" for i in items)
    assert "Acme" in items[1].description


def test_dividends_are_taken_once_and_nec_is_self_employment():
    items = items_from_document({"total_dividends": 900, "dividends": 900, "nonemployee_compensation": "$5,000",
                                 "federal_tax_withheld": 0}, "r1", "d1")
    assert kinds(items) == {("dividends", 900.0), ("self_employment", 5000.0)}


def test_amounts_that_are_not_numbers_are_skipped():
    assert amount("n/a") is None and amount(None) is None and amount(True) is None and amount("$1,234.50") == 1234.5
    assert items_from_document({"wages": "unreadable", "interest": None}, "r1", "d1") == []


def test_withholding_is_a_payment_and_never_income():
    items = [{"type": "wages", "amount": 75000}, {"type": "withholding", "amount": 12000},
             {"type": "estimated_payment", "amount": 1000}]
    result = calculate_full_return("single", items, [], [])
    assert result["total_income"] == 75000 and result["total_payments"] == 13000


def test_batch_ingest_saves_withholding_with_the_wages(tmp_path, monkeypatch):
    store = TaxStore()
    store.conn.execute("INSERT INTO tax_years (id, year, status) VALUES ('y25', 2025, 'draft')")
    store.conn.execute("INSERT INTO tax_returns (id, taxpayer_id, tax_year_id, filing_status) VALUES ('r1', 'tp1', 'y25', 'single')")
    store.close()
    monkeypatch.setattr(batch_ingest, "parse_pdf", lambda path: (DocumentType.W2, {"wages": 75000, "federal_withheld": 12000,
                                                                                   "_document_type": "w2"}))
    w2 = tmp_path / "w2.pdf"
    w2.write_bytes(b"%PDF-1.4")
    result = batch_ingest.ingest_batch([str(w2)], "tp1", 2025)
    assert result[0]["error"] is None and result[0]["income_created"]
    store = TaxStore()
    saved = {(i["type"], i["amount"]) for i in store.get_income_items("r1")}
    store.close()
    assert saved == {("wages", 75000.0), ("withholding", 12000.0)}
