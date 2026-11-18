"""Tests for yoraito-tax storage."""

import sys
from pathlib import Path

sys.path.insert(0, "src")

from yoraito_tax.storage import TaxStore
from yoraito_tax.models import Taxpayer, FilingStatus, TaxReturn, ReturnStatus


def test_save_and_get_taxpayer(tmp_path):
    store = TaxStore(str(tmp_path / "test.duckdb"))
    taxpayer = Taxpayer(id="t1", first_name="John", last_name="Doe", filing_status="single")
    store.save_taxpayer(taxpayer)
    taxpayers = store.get_taxpayers()
    assert len(taxpayers) == 1
    assert taxpayers[0]["first_name"] == "John"
    store.close()


def test_save_and_get_return(tmp_path):
    store = TaxStore(str(tmp_path / "test.duckdb"))
    taxpayer = Taxpayer(id="t1", first_name="John", last_name="Doe", filing_status="single")
    store.save_taxpayer(taxpayer)
    tax_return = TaxReturn(id="r1", taxpayer_id="t1", tax_year_id="y1", filing_status="single")
    store.save_return(tax_return)
    returns = store.get_returns("t1")
    assert len(returns) == 1
    assert returns[0]["id"] == "r1"
    store.close()


def test_save_income_item(tmp_path):
    store = TaxStore(str(tmp_path / "test.duckdb"))
    from yoraito_tax.models import IncomeItem
    item = IncomeItem(id="i1", return_id="r1", type="wages", amount=75000.0, description="Wages")
    store.save_income_item(item)
    items = store.get_income_items("r1")
    assert len(items) == 1
    assert items[0]["amount"] == 75000.0
    store.close()


def test_save_deduction(tmp_path):
    store = TaxStore(str(tmp_path / "test.duckdb"))
    from yoraito_tax.models import Deduction
    ded = Deduction(id="d1", return_id="r1", type="standard", amount=15000.0)
    store.save_deduction(ded)
    deductions = store.get_deductions("r1")
    assert len(deductions) == 1
    assert deductions[0]["amount"] == 15000.0
    store.close()


def test_query(tmp_path):
    store = TaxStore(str(tmp_path / "test.duckdb"))
    taxpayer = Taxpayer(id="t1", first_name="John", last_name="Doe", filing_status="single")
    store.save_taxpayer(taxpayer)
    result = store.query("SELECT first_name FROM taxpayers")
    assert result[0]["first_name"] == "John"
    store.close()
