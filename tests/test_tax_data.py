"""The tax-year tables: each year is internally consistent with its source, and the calculator reads them by year."""

from decimal import Decimal

import pytest

from yoraito_tax import tax_data
from yoraito_tax.calculator import calculate_federal_tax, calculate_full_return, calculate_standard_deduction, calculate_ctc
from yoraito_tax.storage import TaxStore
from yoraito_tax.tax_data import MFJ, MFS, HOH, QSS, SINGLE, bracket_tax, validate_tax_data, year_data


@pytest.mark.parametrize("year", [2025, 2026])
def test_the_bracket_base_taxes_the_revenue_procedure_states_match_the_brackets(year):
    # Rev. Proc. 2024-40 and 2025-32 print the tax at the top of each bracket; the tables must reproduce every one.
    assert validate_tax_data(year)["valid"], validate_tax_data(year).get("problems")


def test_a_wrong_figure_is_caught_by_the_check(monkeypatch):
    monkeypatch.setitem(tax_data.TAX_YEAR_DATA[2026]["brackets"], SINGLE, [12400, 50400, 105700, 201775, 256225, 640000])
    result = validate_tax_data(2026)
    assert not result["valid"] and "single: tax at $640,000" in result["problems"][0]


def test_the_2025_figures_follow_the_july_2025_law():
    data = year_data(2025)
    assert data["standard_deduction"] == {SINGLE: 15750, MFJ: 31500, MFS: 15750, HOH: 23625}
    assert data["child_tax_credit"]["per_child"] == 2200 and data["child_tax_credit"]["refundable_max"] == 1700
    assert data["salt"]["cap"] == {MFS: 20000, "other": 40000}


def test_the_2026_figures_are_the_rev_proc_2025_32_figures():
    data = year_data(2026)
    assert data["standard_deduction"] == {SINGLE: 16100, MFJ: 32200, MFS: 16100, HOH: 24150}
    assert data["brackets"][MFJ][0] == 24800 and data["brackets"][SINGLE][-1] == 640600
    assert data["eitc"]["max_credit"] == {0: 664, 1: 4427, 2: 7316, 3: 8231}
    assert data["capital_gains"][SINGLE] == [49450, 545500]
    assert data["social_security_wage_base"] == 184500


@pytest.mark.parametrize("year,income,status,tax", [
    (2025, 59250, SINGLE, "7949.00"),     # 1,192.50 + 12% x 36,550 + 22% x 10,775
    (2025, 100000, MFJ, "11828.00"),      # 11,157 + 22% x 3,050
    (2026, 50400, SINGLE, "5800.00"),     # the top of the 12% bracket, as stated
    (2026, 100000, QSS, "11504.00"),      # a surviving spouse uses the joint table: 2,480 + 12% x 75,200
    (2025, 0, HOH, "0"),
])
def test_bracket_tax(year, income, status, tax):
    assert bracket_tax(income, status, year) == Decimal(tax)
    assert calculate_federal_tax(income, status, year)[0] == float(tax)


def test_standard_deduction_counts_each_age_and_blindness_item_for_both_spouses():
    assert calculate_standard_deduction(SINGLE, age_65_plus=True, blind=True) == 15750 + 2 * 2000
    assert calculate_standard_deduction(MFJ, age_65_plus=True, spouse_65_plus=True, tax_year=2026) == 32200 + 2 * 1650
    assert calculate_standard_deduction(MFS, blind=True, spouse_blind=True) == 15750 + 1600   # no spouse items on MFS


def test_the_return_year_chooses_the_tables():
    items = [{"type": "wages", "amount": 75000}]
    r2025 = calculate_full_return(SINGLE, items, [], [], tax_year=2025)
    r2026 = calculate_full_return(SINGLE, items, [], [], tax_year=2026)
    assert (r2025["taxable_income"], r2026["taxable_income"]) == (59250, 58900)
    assert r2026["tax_year"] == 2026 and r2026["federal_tax"] < r2025["federal_tax"]
    assert calculate_ctc(1, 50000, SINGLE, 2026) == 2200


def test_an_unsupported_year_is_refused_with_the_supported_years():
    with pytest.raises(ValueError, match="no tax tables for 2024; supported years: 2025, 2026"):
        calculate_full_return(SINGLE, [{"type": "wages", "amount": 1}], [], [], tax_year=2024)
    with pytest.raises(ValueError, match="unknown filing status"):
        bracket_tax(1000, "married", 2025)


def test_a_returns_year_comes_from_its_tax_year_row():
    store = TaxStore()
    store.conn.execute("INSERT INTO tax_years (id, year, status) VALUES ('y26', 2026, 'draft')")
    store.conn.execute("INSERT INTO tax_returns (id, taxpayer_id, tax_year_id, filing_status) VALUES ('r1', 't1', 'y26', 'single')")
    assert store.return_year("r1") == 2026 and store.return_year("nope") is None
    store.close()


@pytest.mark.parametrize("income,status,year,expected", [
    (59250, SINGLE, 2025, 7955),     # row 59,250-59,300: tax on 59,275 = 7,954.50, rounded up
    (24250, SINGLE, 2025, 2675),     # tax on 24,275 = 2,674.50
    (87800, MFJ, 2026, 10043),       # tax on 87,825 = 10,043
    (4, SINGLE, 2025, 0), (10, SINGLE, 2025, 1), (30, SINGLE, 2025, 4),   # $5, $10 and $25 rows at the bottom
    (2990, HOH, 2025, 299),          # last $25 row, 2,975-3,000: tax on 2,987.50 = 298.75
])
def test_the_tax_table(income, status, year, expected):
    from yoraito_tax.tax_data import tax_table_tax
    assert tax_table_tax(income, status, year) == expected


def test_the_tax_table_stops_at_100000_and_line_16_switches_to_the_worksheet():
    from yoraito_tax.tax_data import regular_tax, tax_table_tax
    with pytest.raises(ValueError):
        tax_table_tax(100000, SINGLE, 2025)
    assert regular_tax(100000, SINGLE, 2025) == bracket_tax(100000, SINGLE, 2025)
