"""Tests for yoraito-tax self-employment."""

import sys
from pathlib import Path

sys.path.insert(0, "src")

from yoraito_tax.self_employment import calculate_schedule_c, calculate_rental_income, calculate_retirement_distribution


def test_schedule_c_basic():
    result = calculate_schedule_c(gross_receipts=100000, advertising=5000, supplies=3000)
    assert result["gross_receipts"] == 100000.0
    assert result["gross_income"] == 100000.0
    assert result["expenses"]["total"] == 8000.0  # 5000 + 3000
    assert result["net_profit"] == 92000.0


def test_schedule_c_with_cogs():
    result = calculate_schedule_c(gross_receipts=100000, cost_of_goods_sold=40000, supplies=5000)
    assert result["gross_income"] == 60000.0
    assert result["net_profit"] == 55000.0


def test_schedule_c_loss():
    result = calculate_schedule_c(gross_receipts=10000, supplies=15000)
    assert result["net_profit"] == -5000.0
    assert result["net_loss"] == 5000.0


def test_schedule_c_meals_50pct():
    result = calculate_schedule_c(gross_receipts=100000, meals=10000)
    assert result["expenses"]["meals_50pct"] == 5000.0  # 50% deductible


def test_rental_income():
    result = calculate_rental_income(rents_received=24000, mortgage_interest=12000, taxes=3000, repairs=1000)
    assert result["rents_received"] == 24000.0
    assert result["net_income"] == 8000.0  # 24000 - 16000


def test_rental_loss():
    result = calculate_rental_income(rents_received=10000, mortgage_interest=15000)
    assert result["net_income"] == -5000.0
    assert result["net_loss"] == 5000.0


def test_retirement_distribution_normal():
    result = calculate_retirement_distribution(gross_distribution=10000, taxable_amount=10000, federal_withheld=1000)
    assert result["gross_distribution"] == 10000.0
    assert result["taxable_amount"] == 10000.0
    assert result["early_withdrawal_penalty"] == 0.0


def test_retirement_distribution_early():
    result = calculate_retirement_distribution(gross_distribution=10000, taxable_amount=10000, distribution_type="early")
    assert result["early_withdrawal_penalty"] == 1000.0  # 10% of 10000
