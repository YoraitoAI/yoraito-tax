"""Deductions under P.L. 119-21: the SALT cap and its MAGI reduction, Schedule 1-A; the mortgage debt limit and the
dependent standard deduction."""

import pytest

from yoraito_tax.calculator import calculate_full_return, calculate_standard_deduction
from yoraito_tax.deductions import calculate_itemized_deductions, schedule_1a


@pytest.mark.parametrize("agi,status,year,expected", [
    (550000, "single", 2025, 25000.0),                    # 40,000 - 30% x 50,000
    (600000, "single", 2025, 10000.0),                    # reduced to the floor
    (100000, "married_filing_separately", 2025, 20000.0),
    (505000, "married_filing_jointly", 2026, 40400.0),    # the 2026 cap and threshold, +1%
])
def test_salt_cap_by_year_status_and_magi(agi, status, year, expected):
    assert calculate_itemized_deductions(salt=60000, agi=agi, filing_status=status, tax_year=year)["salt"] == expected


def test_mortgage_interest_is_limited_to_the_share_on_the_debt_limit():
    assert calculate_itemized_deductions(mortgage_interest=50000, mortgage_debt=1000000)["mortgage"] == 37500
    assert calculate_itemized_deductions(mortgage_interest=50000, mortgage_debt=1000000, mortgage_grandfathered=True)["mortgage"] == 50000
    assert calculate_itemized_deductions(mortgage_interest=30000, mortgage_debt=500000,
                                         filing_status="married_filing_separately")["mortgage"] == 22500
    assert calculate_itemized_deductions(mortgage_interest=30000)["mortgage"] == 30000          # no balance given


@pytest.mark.parametrize("earned,expected", [(0, 1350), (3000, 3450), (20000, 15750)])
def test_dependent_standard_deduction(earned, expected):
    assert calculate_standard_deduction("single", dependent_earned_income=earned) == expected


def test_schedule_1a_tips_overtime_car_loan_and_seniors():
    assert schedule_1a(qualified_tips=30000, magi=100000)["tips"] == 25000
    assert schedule_1a(qualified_tips=30000, magi=160000)["tips"] == 24000                    # 10 x $100
    assert schedule_1a(qualified_tips=30000, magi=100000, filing_status="married_filing_separately")["tips"] == 0
    assert schedule_1a(qualified_overtime=30000, magi=200000, filing_status="married_filing_jointly")["overtime"] == 25000
    # $200 for each $1,000 or part of $1,000 (Schedule 1-A line 28 rounds up): 5,500 over -> 6 x $200
    assert schedule_1a(car_loan_interest=12000, magi=105500)["car_loan_interest"] == 8800
    # each senior's $6,000 less 6% of the 10,000 over $150,000 (lines 35, 36a, 36b): 2 x 5,400
    assert schedule_1a(seniors=2, magi=160000, filing_status="married_filing_jointly")["seniors"] == pytest.approx(10800)


def test_schedule_1a_is_taken_with_the_standard_deduction():
    r = calculate_full_return("single", [{"type": "wages", "amount": 60000}], [], [], age_65_plus=True, qualified_tips=5000)
    # 60,000 - (15,750 + 2,000 for 65) - 6,000 senior - 5,000 tips
    assert r["taxable_income"] == 31250 and r["schedule_1a"]["total"] == 11000


def test_a_dependent_gets_the_limited_standard_deduction_on_the_return():
    r = calculate_full_return("single", [{"type": "wages", "amount": 4000}], [], [], claimed_as_dependent=True)
    assert r["standard_deduction"] == 4450 and r["taxable_income"] == 0
