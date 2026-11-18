"""AI integration for yoraito-tax."""

from __future__ import annotations

import json
import os
from typing import Any

from yoraito_tax.llm import get_llm_call


def suggest_deductions(income_items: list, deductions: list) -> list[dict]:
    """AI suggests potential deductions based on income and existing deductions."""
    llm = get_llm_call()
    if llm is None:
        return []
    prompt = f"""Given these income items: {json.dumps(income_items, default=str)[:1000]}
And these existing deductions: {json.dumps(deductions, default=str)[:1000]}

Suggest potential deductions the taxpayer might qualify for. Return a JSON array of objects:
[{{"type": "deduction_type", "description": "why", "estimated_amount": number, "schedule": "A or 1"}}]"""
    try:
        result = llm("You are a tax expert. Return only valid JSON array.", prompt)
        import re
        m = re.search(r'\[.*\]', result, re.DOTALL)
        if m:
            return json.loads(m.group())
    except Exception:
        pass
    return []


def check_compliance(data: dict) -> list[str]:
    """AI flags audit risks and compliance issues."""
    llm = get_llm_call()
    if llm is None:
        return []
    prompt = f"""Review this tax return data for compliance issues:
{json.dumps(data, default=str)[:2000]}

Check for:
1. Deductions unusually large relative to income
2. Missing required documents
3. Potential audit triggers
4. 409A compliance (if applicable)
5. Filing status optimization

Return a JSON array of issue descriptions. If none, return []."""
    try:
        result = llm("You are a tax compliance expert. Return only valid JSON array.", prompt)
        import re
        m = re.search(r'\[.*\]', result, re.DOTALL)
        if m:
            return json.loads(m.group())
    except Exception:
        pass
    return []


def explain_concept(concept: str) -> str:
    """AI explains a tax concept in plain English."""
    llm = get_llm_call()
    if llm is None:
        return f"AI not available. Please consult a tax professional about: {concept}"
    prompt = f"""Explain this tax concept in plain English for a taxpayer: {concept}
Be concise (2-3 sentences). Use simple language."""
    try:
        return llm("You are a tax educator. Be concise and clear.", prompt)
    except Exception as e:
        return f"Could not generate explanation: {e}"


def check_missing_documents(income_items: list, documents: list) -> list[str]:
    """AI checks for missing tax documents."""
    llm = get_llm_call()
    if llm is None:
        return []
    prompt = f"""Given these income items: {json.dumps(income_items, default=str)[:1000]}
And these uploaded documents: {json.dumps(documents, default=str)[:1000]}

Identify any missing documents. For example, if rental income is reported but no 1099-MISC was uploaded.
Return a JSON array of missing document descriptions. If none, return []."""
    try:
        result = llm("You are a tax document expert. Return only valid JSON array.", prompt)
        import re
        m = re.search(r'\[.*\]', result, re.DOTALL)
        if m:
            return json.loads(m.group())
    except Exception:
        pass
    return []


def suggest_filing_status(taxpayer_data: dict) -> str:
    """AI suggests optimal filing status."""
    llm = get_llm_call()
    if llm is None:
        return "AI not available. Please consult a tax professional."
    prompt = f"""Given this taxpayer situation: {json.dumps(taxpayer_data, default=str)[:1000]}

Suggest the optimal filing status and explain why. Consider: single, married filing jointly, married filing separately, head of household, qualifying surviving spouse."""
    try:
        return llm("You are a tax advisor. Be concise.", prompt)
    except Exception as e:
        return f"Could not generate suggestion: {e}"
