"""Child tax credit, credit for other dependents and ACTC (Schedule 8812); earned income credit; their order on the 1040."""

import pytest

from yoraito_tax.calculator import (additional_child_tax_credit, calculate_full_return, child_credits,
                                    earned_income_credit)


def test_the_phase_out_counts_each_1000_or_fraction():
    # $1 over $200,000 already takes $50 (§ 24(b)(1): "or fraction thereof")
    assert child_credits(2, 0, 200001, "single")["child_tax_credit"] == 4350
    assert child_credits(2, 0, 400000, "married_filing_jointly")["child_tax_credit"] == 4400


def test_the_phase_out_reduces_the_child_credit_before_the_other_dependent_credit():
    r = child_credits(1, 1, 245000, "single")          # 45 x $50 = $2,250 against $2,200 + $500
    assert (r["child_tax_credit"], r["other_dependent_credit"]) == (0, 450)


def test_actc_is_limited_by_earned_income_and_the_per_child_cap():
    assert additional_child_tax_credit(1, 2200, 10000) == 1125         # 15% of (10,000 - 2,500)
    assert additional_child_tax_credit(1, 2200, 50000) == 1700         # $1,700 per child
    assert additional_child_tax_credit(2, 500, 50000) == 500           # only what the tax did not use


@pytest.mark.parametrize("earned,agi,status,kids,expected", [
    (20000, 20000, "head_of_household", 2, 7152.00),   # on the plateau
    (5000, 5000, "single", 0, 382.50),                  # phase-in: 7.65% x 5,000
    (30000, 30000, "single", 1, 3265.33),               # 4,328 - 15.98% x (30,000 - 23,350)
    (20000, 30000, "single", 1, 3265.33),               # AGI over the threshold and higher than earned income
    (40000, 40000, "married_filing_jointly", 1, 2805.11),  # 4,328 - 15.98% x (40,000 - 30,470)
    (70000, 70000, "single", 3, 0.0),                   # past the completed phase-out
])
def test_earned_income_credit_2025(earned, agi, status, kids, expected):
    assert earned_income_credit(earned, agi, status, kids, 2025) == pytest.approx(expected, abs=0.01)


def test_no_earned_income_credit_when_married_separately_or_investment_income_is_too_high():
    assert earned_income_credit(20000, 20000, "married_filing_separately", 2) == 0
    assert earned_income_credit(20000, 20000, "single", 2, 2025, investment_income=11951) == 0
    assert earned_income_credit(20000, 20000, "single", 2, 2026, investment_income=11951) > 0   # 2026 limit is $12,200


def test_nonrefundable_credits_never_reduce_self_employment_tax():
    r = calculate_full_return("single", [], [], [], se_gross_receipts=30000, num_qualifying_children=1)
    assert r["total_tax"] >= r["self_employment_tax"]
    assert r["credits"]["nonrefundable_child_credits"] <= r["federal_tax"]
    assert r["credits"]["additional_child_tax_credit"] > 0          # the unused child credit is refundable


def test_refundable_credits_are_payments():
    r = calculate_full_return("head_of_household", [{"type": "wages", "amount": 20000}, {"type": "withholding", "amount": 500}],
                              [], [], num_qualifying_children=2)
    assert r["total_tax"] == 0
    assert r["total_payments"] == pytest.approx(500 + 7152 + 2625)
    assert r["refund_or_owed"] == pytest.approx(10277)


def test_a_given_credit_replaces_the_computed_one_and_others_are_nonrefundable():
    items = [{"type": "wages", "amount": 60000}]
    r = calculate_full_return("single", items, [], [{"type": "ctc", "amount": 1000}, {"type": "education", "amount": 50000}],
                              num_qualifying_children=1)
    assert r["credits"]["child_tax_credit"] == 1000
    assert r["total_tax"] == 0                                       # nonrefundable: down to zero, not below
