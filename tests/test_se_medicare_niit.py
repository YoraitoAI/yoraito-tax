"""Schedule SE with the Social Security wage base, Form 8959 and Form 8960."""

import pytest

from yoraito_tax.calculator import (additional_medicare_tax, calculate_full_return, net_investment_income_tax,
                                    schedule_se)


def test_social_security_tax_stops_at_the_wage_base_less_w2_wages():
    se = schedule_se(100000, 2025, social_security_wages=150000)
    # earnings 92,350; room 176,100 - 150,000 = 26,100 at 12.4%; Medicare 2.9% on all 92,350
    assert se["social_security"] == pytest.approx(3236.40) and se["medicare"] == pytest.approx(2678.15)
    assert se["tax"] == pytest.approx(5914.55) and se["deduction"] == pytest.approx(2957.275)
    assert schedule_se(300000, 2026)["social_security"] == pytest.approx(184500 * 0.124)   # 2026 wage base


def test_no_se_tax_on_net_earnings_under_400():
    assert schedule_se(400, 2025)["tax"] == 0          # 400 x 92.35% = 369.40


def test_1099_nec_income_gets_its_se_deduction_and_all_items_count():
    one = calculate_full_return("single", [{"type": "self_employment", "amount": 50000}], [], [])
    assert one["agi"] == pytest.approx(50000 - 3532.39, abs=0.01)
    two = calculate_full_return("single", [{"type": "self_employment", "amount": 20000}] * 2, [], [])
    assert two["self_employment_tax"] == pytest.approx(schedule_se(40000)["tax"])


@pytest.mark.parametrize("wages,se,status,expected", [
    (150000, 0, "married_filing_separately", 225.0),     # 0.9% x (150,000 - 125,000)
    (150000, 100000, "single", 450.0),                    # SE over what is left of 200,000 after wages: 50,000
    (260000, 0, "married_filing_jointly", 90.0),          # 0.9% x 10,000
    (100000, 0, "single", 0.0),
])
def test_additional_medicare_tax(wages, se, status, expected):
    assert additional_medicare_tax(wages, se, status) == pytest.approx(expected)


def test_niit_is_on_the_smaller_of_investment_income_and_magi_over_the_threshold():
    assert net_investment_income_tax(80000, 300000, "married_filing_jointly") == pytest.approx(1900)   # 3.8% x 50,000
    assert net_investment_income_tax(20000, 300000, "single") == pytest.approx(760)                     # 3.8% x 20,000
    assert net_investment_income_tax(20000, 150000, "single") == 0


def test_w2_boxes_3_and_5_are_used_but_are_not_income():
    items = [{"type": "wages", "amount": 240000}, {"type": "medicare_wages", "amount": 250000},
             {"type": "social_security_wages", "amount": 176100}]
    r = calculate_full_return("single", items, [], [], se_gross_receipts=20000)
    assert r["total_income"] == 260000 and r["medicare_wages"] == 250000
    assert r["schedule_se"]["social_security"] == 0                   # the wage base is used up by the W-2
    assert r["additional_medicare"] == pytest.approx(0.009 * (50000 + 20000 * 0.9235))
