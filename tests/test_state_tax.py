"""Tests for yoraito-tax state tax calculation."""

import sys
from pathlib import Path

sys.path.insert(0, "src")

from yoraito_tax.state_tax import (
    STATE_TAX_DATA, get_state_info, calculate_state_tax,
    get_all_states, get_states_with_income_tax, get_states_without_income_tax,
)


def test_all_50_states_plus_dc():
    """Ensure all 50 states + DC are covered."""
    assert len(STATE_TAX_DATA) == 51
    states = get_all_states()
    assert len(states) == 51
    codes = [s["code"] for s in states]
    # Check all 50 states
    expected = ["AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA",
                "HI", "ID", "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD",
                "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ",
                "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC",
                "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY", "DC"]
    for code in expected:
        assert code in codes, f"Missing state: {code}"


def test_no_income_tax_states():
    """9 states have no income tax."""
    no_tax = get_states_without_income_tax()
    assert len(no_tax) == 9
    for code in ["AK", "FL", "NV", "NH", "SD", "TN", "TX", "WA", "WY"]:
        assert code in no_tax


def test_income_tax_states():
    """42 states + DC have income tax."""
    with_tax = get_states_with_income_tax()
    assert len(with_tax) == 42


def test_calculate_no_tax_state():
    result = calculate_state_tax("TX", 100000, "single")
    assert result["type"] == "none"
    assert result["tax"] == 0.0


def test_calculate_flat_tax_state():
    result = calculate_state_tax("CO", 100000, "single")
    assert result["type"] == "flat"
    assert result["tax"] > 0
    assert result["rate"] == 0.044          # 2025 (Book 104); 4.25% was a 2024-only reduction


def test_calculate_progressive_state():
    result = calculate_state_tax("CA", 100000, "single")
    assert result["type"] == "progressive"
    assert result["tax"] > 0
    assert result["taxable_income"] > 0


def test_calculate_unknown_state():
    result = calculate_state_tax("XX", 100000, "single")
    assert "error" in result


def test_all_states_calculate():
    """Every state should calculate without error."""
    for state in get_all_states():
        result = calculate_state_tax(state["code"], 80000, "single")
        assert "error" not in result, f"Error for {state['code']}: {result.get('error')}"
        assert result["tax"] >= 0


def test_state_tax_never_negative():
    """State tax should never be negative."""
    for state in get_all_states():
        result = calculate_state_tax(state["code"], 50000, "single")
        assert result["tax"] >= 0, f"Negative tax for {state['code']}"


def test_high_income_state_tax():
    """High income should produce higher tax."""
    for state in get_states_with_income_tax():
        low = calculate_state_tax(state, 50000, "single")["tax"]
        high = calculate_state_tax(state, 200000, "single")["tax"]
        assert high >= low, f"Tax not increasing for {state}"


def test_mfj_vs_single():
    """MFJ should generally have lower or equal per-person tax."""
    for state in ["CA", "NY", "TX", "FL"]:
        single = calculate_state_tax(state, 100000, "single")["tax"]
        mfj = calculate_state_tax(state, 200000, "married_filing_jointly")["tax"]
        # MFJ tax on 200K should be <= 2x single tax on 100K (brackets are wider)
        assert mfj <= single * 2.1, f"MFJ tax too high for {state}"
