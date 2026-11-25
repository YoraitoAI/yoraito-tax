"""QBI (Form 8995) and Schedule 1 adjustments by tax year and filing status."""

import pytest

from yoraito_tax.calculator import calculate_full_return, qualified_business_income_deduction
from yoraito_tax.deductions import calculate_above_the_line


def test_qbi_is_limited_by_taxable_income_less_capital_gain():
    r = qualified_business_income_deduction(46467.61, 30717.61, 0, "single", 2025)
    assert (r["component"], r["income_limit"], r["deduction"]) == (9293.52, 6143.52, 6143.52)
    assert qualified_business_income_deduction(10000, 50000, 45000, "single", 2025)["deduction"] == 1000   # 20% of 5,000


def test_qbi_phases_down_over_the_threshold_with_no_wages_or_property():
    middle = qualified_business_income_deduction(300000, 222300, 0, "single", 2025)   # halfway: 197,300 to 247,300
    assert middle["deduction"] == pytest.approx(30000)
    assert qualified_business_income_deduction(300000, 260000, 0, "single", 2025)["deduction"] == 0
    assert qualified_business_income_deduction(300000, 400000, 0, "married_filing_jointly", 2026)["deduction"] == pytest.approx(60000)


def test_the_2026_minimum_qbi_deduction():
    assert qualified_business_income_deduction(1500, 100000, 0, "single", 2026)["deduction"] == 400   # 20% would be 300
    assert qualified_business_income_deduction(1500, 100000, 0, "single", 2025)["deduction"] == 300
    assert qualified_business_income_deduction(900, 100000, 0, "single", 2026)["deduction"] == 180    # under $1,000 of QBI


@pytest.mark.parametrize("status,magi,year,expected", [
    ("single", 92500, 2025, 1250.0),                    # halfway through 85,000-100,000
    ("married_filing_jointly", 185000, 2025, 1250.0),   # halfway through 170,000-200,000
    ("married_filing_jointly", 190000, 2026, 1250.0),   # halfway through 175,000-205,000
    ("married_filing_separately", 30000, 2025, 0.0),    # not allowed when married filing separately
    ("single", 100000, 2025, 0.0),
])
def test_student_loan_interest_phases_out_by_status_and_year(status, magi, year, expected):
    r = calculate_above_the_line(student_loan_interest=3000, agi=magi, filing_status=status, tax_year=year)
    assert r["student_loan_interest"] == pytest.approx(expected)


def test_hsa_ira_and_educator_limits_by_year():
    r = calculate_above_the_line(hsa_contributions=10000, ira_contributions=9000, educator_expenses=1000, tax_year=2026,
                                 hsa_family_coverage=True, age_55_plus=True, age_50_plus=True,
                                 filing_status="married_filing_jointly", educators=2)
    assert (r["hsa"], r["ira"], r["educator_expenses"]) == (9750, 8600, 700)
    r = calculate_above_the_line(hsa_contributions=10000, ira_contributions=9000, educator_expenses=1000, tax_year=2025)
    assert (r["hsa"], r["ira"], r["educator_expenses"]) == (4300, 7000, 300)
    assert r["ira_phaseout_not_applied"] is True


def test_the_student_loan_phase_out_uses_income_after_the_other_adjustments():
    # 98,000 of wages less the 8,000 IRA deduction: MAGI 90,000, a third of the way through 85,000-100,000
    r = calculate_full_return("single", [{"type": "wages", "amount": 98000}], [], [], student_loan_interest=2500,
                              ira_contributions=8000, age_50_plus=True)
    assert r["schedule_1"]["student_loan_interest"] == pytest.approx(2500 * (1 - 5000 / 15000), abs=0.01)
