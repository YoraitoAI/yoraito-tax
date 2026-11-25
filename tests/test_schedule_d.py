"""Schedule D and the Qualified Dividends and Capital Gain Tax Worksheet."""

import pytest

from yoraito_tax.calculator import calculate_full_return, qualified_dividends_capital_gain_tax
from yoraito_tax.deductions import calculate_capital_gains
from yoraito_tax.ingest import items_from_document


def test_the_worksheet_uses_0_and_15_percent():
    w = qualified_dividends_capital_gain_tax(74250, 0, 50000, "single", 2025)
    # ordinary 24,250 -> 1,192.50 + 12% x 12,325 = 2,671.50; 24,100 at 0%; 25,900 at 15% = 3,885
    assert (w["taxed_at_0"], w["taxed_at_15"], w["taxed_at_20"]) == (24100, 25900, 0)
    assert w["tax"] == pytest.approx(2671.50 + 3885)


def test_the_worksheet_uses_20_percent_above_the_15_percent_amount():
    w = qualified_dividends_capital_gain_tax(700000, 0, 200000, "single", 2025)
    # ordinary 500,000 -> 144,547.25; 33,400 at 15% = 5,010 (up to 533,400); 166,600 at 20% = 33,320
    assert (w["taxed_at_15"], w["taxed_at_20"]) == (33400, 166600)
    assert w["tax"] == pytest.approx(144547.25 + 5010 + 33320)
    assert w["tax_without_worksheet"] == pytest.approx(216020.25)


def test_the_worksheet_never_charges_more_than_the_ordinary_rates():
    # A tiny gain on top of income already in the 10% bracket: 0% applies, so the worksheet tax is lower.
    w = qualified_dividends_capital_gain_tax(10000, 0, 1000, "married_filing_jointly", 2026)
    assert w["tax"] <= w["tax_without_worksheet"] and w["taxed_at_0"] == 1000


def test_the_2026_amounts_apply_to_2026_returns():
    assert qualified_dividends_capital_gain_tax(49450, 0, 49450, "single", 2026)["taxed_at_0"] == 49450
    assert qualified_dividends_capital_gain_tax(49450, 0, 49450, "single", 2025)["taxed_at_0"] == 48350


@pytest.mark.parametrize("status,limit", [("single", 3000), ("married_filing_jointly", 3000), ("married_filing_separately", 1500)])
def test_a_loss_is_limited_and_the_rest_carries_over(status, limit):
    r = calculate_capital_gains(long_term_losses=10000, filing_status=status)
    assert r["schedule_d_line"] == -limit and r["carryover"] == -(10000 - limit) and r["net_capital_gain"] == 0


def test_a_short_term_loss_reduces_the_long_term_gain_taxed_at_capital_gain_rates():
    r = calculate_capital_gains(short_term_losses=4000, long_term_gains=10000)
    assert (r["schedule_d_line"], r["net_capital_gain"]) == (6000, 6000)
    r = calculate_capital_gains(short_term_gains=8000, long_term_gains=2000)
    assert (r["schedule_d_line"], r["net_capital_gain"]) == (10000, 2000)   # short-term gain is ordinary income


def test_qualified_dividends_and_distributions_from_a_1099_div():
    items = items_from_document({"total_dividends": 1200, "qualified_dividends": 900, "capital_gain_distributions": 300}, "r", "d")
    rows = [{"type": i.type, "amount": i.amount} for i in items]
    result = calculate_full_return("single", [{"type": "wages", "amount": 40000}] + rows, [], [])
    # income: wages 40,000 + dividends 1,200 + Schedule D 300 (distributions); qualified dividends are part of the 1,200
    assert result["total_income"] == 41500 and result["qualified_dividends"] == 900
    assert result["capital_gains"]["net_capital_gain"] == 300
    assert result["capital_gain_tax_worksheet"]["taxed_at_0"] == 1200
