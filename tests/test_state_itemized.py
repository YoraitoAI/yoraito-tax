"""Tests for state tax itemized deductions."""

import sys
from pathlib import Path

sys.path.insert(0, "src")

from yoraito_tax.state_tax import calculate_state_tax


def test_state_tax_standard_deduction():
    result = calculate_state_tax("CA", 100000, "SINGLE")
    assert result["tax"] > 0
    assert result["deduction_type"] == "standard"


def test_state_tax_itemized_greater():
    result = calculate_state_tax("CA", 100000, "SINGLE", itemized_deductions=20000)
    assert result["deduction_type"] == "itemized"
    assert result["deduction_used"] == 20000


def test_state_tax_itemized_less_than_standard():
    result = calculate_state_tax("CA", 100000, "SINGLE", itemized_deductions=5000)
    assert result["deduction_type"] == "standard"


def test_state_tax_no_income_tax():
    result = calculate_state_tax("TX", 100000, "SINGLE")
    assert result["tax"] == 0.0
    assert result["type"] == "none"
