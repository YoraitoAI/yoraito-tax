"""Form 8962: the premium tax credit and the repayment of excess advance payments."""

import pytest

from yoraito_tax.calculator import _poverty_line, applicable_figure, calculate_full_return, premium_tax_credit


@pytest.mark.parametrize("year,size,state,expected", [
    (2025, 1, "", 15060), (2025, 4, "CA", 31200), (2025, 3, "AK", 32270), (2025, 2, "Hawaii", 23500),
    (2026, 1, "", 15650), (2026, 8, "", 54150), (2026, 3, "HI", 30650), (2026, 11, "", 70650),
])
def test_poverty_line_uses_the_prior_year_guidelines(year, size, state, expected):
    # 2025 returns use the 2024 HHS guidelines, 2026 returns the 2025 guidelines (Federal Register tables)
    assert _poverty_line(year, size, state) == expected


@pytest.mark.parametrize("year,percent,expected", [
    (2025, 120, "0.0000"), (2025, 151, "0.0004"), (2025, 201, "0.0204"), (2025, 301, "0.0603"),
    (2025, 303, "0.0608"), (2025, 353, "0.0733"), (2025, 400, "0.0850"), (2025, 650, "0.0850"),
    (2026, 132, "0.0210"), (2026, 133, "0.0314"), (2026, 287, "0.0956"), (2026, 400, "0.0996"),
])
def test_applicable_figure_matches_table_2(year, percent, expected):
    # 2025 values are the ones printed in Table 2 of the 2025 Form 8962 instructions
    assert str(applicable_figure(percent, year)) == expected


def test_no_credit_above_400_percent_from_2026():
    assert applicable_figure(401, 2026) is None


def test_net_credit_is_paid_when_advance_payments_were_too_low():
    r = premium_tax_credit(30000, 1, 6000, 7000, 5800, "single", 2025)
    # 30,000 / 15,060 = 199%; figure 0.0196; contribution 588; credit min(6,000, 7,000 - 588) = 6,000
    assert (r["fpl_percent"], r["annual_contribution"], r["premium_tax_credit"]) == (199, 588, 6000)
    assert (r["net_premium_tax_credit"], r["repayment"]) == (200, 0)


def test_2025_repayment_is_limited():
    r = premium_tax_credit(45000, 1, 6000, 6500, 5500, "single", 2025)
    # 298%: figure 0.0592, contribution 2,664; credit 3,836; excess 1,664, limited to $975 (single, 200% to 300%)
    assert (r["fpl_percent"], r["annual_contribution"], r["premium_tax_credit"]) == (298, 2664, 3836)
    assert (r["excess_advance_payments"], r["repayment_limit"], r["repayment"]) == (1664, 975, 975)


def test_2026_repayment_is_not_limited():
    r = premium_tax_credit(45000, 1, 6000, 6500, 5500, "single", 2026)
    # 287% of 15,650: figure 0.0956, contribution 4,302; credit 2,198; all 3,302 excess is repaid
    assert (r["fpl_percent"], r["annual_contribution"], r["premium_tax_credit"]) == (287, 4302, 2198)
    assert (r["repayment_limit"], r["repayment"]) == (None, 3302)


def test_above_400_percent():
    r2025 = premium_tax_credit(70000, 1, 7000, 8000, 3000, "single", 2025)
    # 464%: 8.5% of 70,000 = 5,950; credit 2,050; the 950 excess is repaid in full (no limit at 400% and above)
    assert (r2025["annual_contribution"], r2025["premium_tax_credit"], r2025["repayment"]) == (5950, 2050, 950)
    r2026 = premium_tax_credit(70000, 1, 7000, 8000, 3000, "single", 2026)
    assert (r2026["eligible"], r2026["premium_tax_credit"], r2026["repayment"]) == (False, 0, 3000)


def test_married_filing_separately_repays_unless_relief_applies():
    r = premium_tax_credit(25000, 1, 6000, 7000, 4000, "married_filing_separately", 2025)
    assert (r["premium_tax_credit"], r["repayment_limit"], r["repayment"]) == (0, 750, 750)
    assert premium_tax_credit(25000, 1, 6000, 7000, 4000, "married_filing_separately", 2025,
                              mfs_relief=True)["premium_tax_credit"] == 6000


def test_monthly_amounts_for_part_year_coverage():
    six = [500] * 6 + [0] * 6
    r = premium_tax_credit(40000, 2, six, [600] * 6 + [0] * 6, [520] * 6 + [0] * 6, "married_filing_jointly", 2025)
    # 195% of 20,440: figure 0.0180, 8a 720, 8b 60; each month min(500, 600 - 60) = 500
    assert (r["fpl_percent"], r["annual_contribution"], r["premium_tax_credit"]) == (195, 720, 3000)
    assert (r["advance_payments"], r["repayment_limit"], r["repayment"]) == (3120, 750, 120)


def test_on_the_return():
    coverage = {"enrollment_premium": 6000, "slcsp": 7000, "advance_payments": 5800}
    r = calculate_full_return("single", [{"type": "wages", "amount": 30000}], [], [], tax_year=2025,
                              marketplace_coverage=coverage)
    assert r["premium_tax_credit"]["net_premium_tax_credit"] == 200
    assert any(c["line"] == "31" for c in r["calculations"])
    # Household income adds tax-exempt interest and the like: 30,000 + 10,000 = 40,000, 265%
    r = calculate_full_return("single", [{"type": "wages", "amount": 30000}], [], [], tax_year=2025,
                              marketplace_coverage=coverage, household_income_additions=10000)
    assert r["premium_tax_credit"]["fpl_percent"] == 265
