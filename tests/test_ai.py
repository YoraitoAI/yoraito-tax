"""Tests for yoraito-tax AI module."""

import sys
from pathlib import Path

sys.path.insert(0, "src")

from yoraito_tax.ai import suggest_deductions, check_compliance, explain_concept, check_missing_documents, suggest_filing_status


def test_suggest_deductions_no_llm():
    # Without a model the suggestions come from rules, and never with an amount
    result = suggest_deductions([{"type": "wages", "amount": 75000}], [])
    assert {s["type"] for s in result} >= {"ira", "hsa"} and all(s["estimated_amount"] is None for s in result)
    assert all(s["source"] == "rule" for s in result)


def test_check_compliance_no_llm():
    result = check_compliance({"income_items": []})
    assert result == []


def test_explain_concept_no_llm():
    result = explain_concept("standard deduction")
    assert "AI not available" in result or "Could not" in result


def test_check_missing_documents_no_llm():
    result = check_missing_documents([], [])
    assert result == []


def test_suggest_filing_status_no_llm():
    result = suggest_filing_status({"married": True})
    assert "AI not available" in result or "Could not" in result
