"""Tests for yoraito-tax deductions."""

import sys
from pathlib import Path

sys.path.insert(0, "src")

from yoraito_tax.deductions import calculate_itemized_deductions, calculate_above_the_line, calculate_capital_gains


def test_itemized_basic():
    result = calculate_itemized_deductions(
        medical_expenses=10000, agi=80000,
        salt=12000, mortgage_interest=8000,
        charitable_cash=3000,
    )
    assert result["medical"] == 4000.0  # 10000 - 80000*0.075
    assert result["salt"] == 12000.0  # under the 2025 cap of $40,000 (P.L. 119-21)
    assert result["mortgage"] == 8000.0
    assert result["charitable_cash"] == 3000.0
    assert result["total_itemized"] > 0


def test_itemized_salt_cap():
    # 2025 cap is $40,000 under P.L. 119-21 (was $10,000)
    result = calculate_itemized_deductions(salt=15000, agi=100000)
    assert result["salt"] == 15000.0
    assert result["salt_uncapped"] == 15000.0
    assert calculate_itemized_deductions(salt=50000, agi=100000)["salt"] == 40000.0


def test_itemized_medical_threshold():
    result = calculate_itemized_deductions(medical_expenses=5000, agi=80000)
    assert result["medical"] == 0.0  # below 7.5% threshold (6000)


def test_above_the_line_student_loan():
    result = calculate_above_the_line(student_loan_interest=3000, agi=50000)
    assert result["student_loan_interest"] == 2500.0  # capped at 2500


def test_above_the_line_educator():
    result = calculate_above_the_line(educator_expenses=500, agi=50000)
    assert result["educator_expenses"] == 300.0  # capped at 300


def test_above_the_line_total():
    result = calculate_above_the_line(
        student_loan_interest=2500, educator_expenses=300,
        hsa_contributions=4000, ira_contributions=7000, agi=50000
    )
    assert result["total_above_the_line"] > 0


def test_capital_gains_short_term():
    result = calculate_capital_gains(short_term_gains=5000, short_term_losses=1000)
    assert result["net_short_term"] == 4000.0
    assert result["total_net"] == 4000.0
    assert result["is_gain"] is True


def test_capital_gains_loss_deduction():
    result = calculate_capital_gains(short_term_gains=0, short_term_losses=5000)
    assert result["total_net"] == -5000.0
    assert result["deductible_loss"] == -3000.0  # max $3000
    assert result["carryover"] == -2000.0


def test_capital_gains_no_activity():
    result = calculate_capital_gains()
    assert result["total_net"] == 0.0
    assert result["deductible_loss"] == 0.0
