"""Tests for yoraito-tax calculator."""

import sys
from pathlib import Path

sys.path.insert(0, "src")

from yoraito_tax.calculator import (
    calculate_federal_tax, calculate_standard_deduction,
    calculate_self_employment_tax, calculate_ctc, calculate_eitc,
    calculate_full_return, calculate_effective_rate,
)


def test_federal_tax_single():
    tax, rate, breakdown = calculate_federal_tax(50000, "single")
    assert tax > 0
    assert rate == 0.22
    assert len(breakdown) >= 3


def test_federal_tax_zero():
    tax, rate, breakdown = calculate_federal_tax(0, "single")
    assert tax == 0


def test_standard_deduction_single():
    # P.L. 119-21 raised the 2025 amounts from $15,000 / $30,000 (Rev. Proc. 2025-32 section 3.01).
    assert calculate_standard_deduction("single") == 15750


def test_standard_deduction_mfj():
    assert calculate_standard_deduction("married_filing_jointly") == 31500


def test_standard_deduction_age_65():
    assert calculate_standard_deduction("single", age_65_plus=True) == 17750


def test_self_employment_tax():
    se_tax, se_ded = calculate_self_employment_tax(50000)
    assert se_tax > 0
    assert se_ded == se_tax / 2


def test_ctc():
    assert calculate_ctc(2, 100000, "single") == 4400   # $2,200 per child for 2025 (P.L. 119-21)
    assert calculate_ctc(1, 250000, "single") == 0  # 1 child, $250K AGI → fully phased out
    assert calculate_ctc(1, 300000, "single") == 0  # 1 child, $300K AGI → fully phased out


def test_eitc():
    assert calculate_eitc(15000, "single", 1) > 0
    assert calculate_eitc(100000, "single", 1) == 0  # above phase-out


def test_full_return_simple():
    income_items = [{"type": "wages", "amount": 75000}]
    result = calculate_full_return("single", income_items, [], [], use_standard=True)
    assert result["total_income"] == 75000
    assert result["agi"] == 75000
    assert result["taxable_income"] == 59250  # 75000 - 15750 (2025 standard deduction)
    assert result["federal_tax"] > 0
    assert result["refund_or_owed"] < 0  # owes money (no withholding)


def test_full_return_with_withholding():
    income_items = [{"type": "wages", "amount": 75000}, {"type": "withholding", "amount": 12000}]
    result = calculate_full_return("single", income_items, [], [], use_standard=True)
    assert result["total_payments"] == 12000
    assert result["refund_or_owed"] > 0  # refund


def test_effective_rate():
    assert calculate_effective_rate(8500, 75000) == 11.33
    assert calculate_effective_rate(0, 0) == 0.0


def test_full_return_with_state():
    income_items = [{"type": "wages", "amount": 75000}]
    result = calculate_full_return("single", income_items, [], [], use_standard=True, state="CA")
    assert result["total_income"] == 75000
    assert result["state_tax"] > 0
    assert result["state_info"]["name"] == "California"


def test_full_return_no_state_tax():
    income_items = [{"type": "wages", "amount": 75000}]
    result = calculate_full_return("single", income_items, [], [], use_standard=True, state="TX")
    assert result["state_tax"] == 0.0
    assert result["state_info"]["type"] == "none"


def test_full_return_state_tax_all_states():
    """State tax calculation should work for all 50 states + DC."""
    from yoraito_tax.state_tax import get_all_states
    income_items = [{"type": "wages", "amount": 80000}]
    for state in get_all_states():
        result = calculate_full_return("single", income_items, [], [], use_standard=True, state=state["code"])
        assert result["state_tax"] >= 0, f"Negative state tax for {state['code']}"


def test_full_return_with_itemized():
    income_items = [{"type": "wages", "amount": 100000}]
    result = calculate_full_return("single", income_items, [], [], use_standard=False, use_itemized=True,
                                  medical_expenses=5000, salt=10000, mortgage_interest=8000, charitable_cash=3000)
    assert result["total_income"] == 100000
    assert result["itemized_deduction"] > 0
    assert result["itemized_breakdown"] is not None


def test_full_return_with_capital_gains():
    income_items = [{"type": "wages", "amount": 75000}]
    result = calculate_full_return("single", income_items, [], [], use_standard=True,
                                  short_term_gains=5000, short_term_losses=1000, long_term_gains=3000, long_term_losses=0)
    assert result["total_income"] > 75000  # capital gains added
    assert result["capital_gains"]["is_gain"] is True


def test_full_return_with_self_employment():
    income_items = [{"type": "wages", "amount": 50000}]
    result = calculate_full_return("single", income_items, [], [], use_standard=True,
                                  se_gross_receipts=30000, se_expenses=5000)
    assert result["self_employment"]["net_profit"] == 25000.0
    assert result["self_employment"]["se_tax"] > 0
    assert result["total_income"] > 50000  # SE income added


def test_full_return_with_rental():
    income_items = [{"type": "wages", "amount": 75000}]
    result = calculate_full_return("single", income_items, [], [], use_standard=True,
                                  rental_income=24000, rental_expenses=10000)
    assert result["total_income"] == 89000  # 75000 + 14000


def test_full_return_with_above_the_line():
    income_items = [{"type": "wages", "amount": 75000}]
    result = calculate_full_return("single", income_items, [], [], use_standard=True,
                                  student_loan_interest=2500, educator_expenses=300, hsa_contributions=4000)
    assert result["above_the_line"] > 0
    assert result["agi"] < 75000  # AGI reduced by adjustments
