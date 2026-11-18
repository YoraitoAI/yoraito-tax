"""AI Intake for yoraito-tax. Reads prior year return, builds document checklist."""

from __future__ import annotations

import json
from typing import Any

from yoraito_tax.llm import get_llm_call
from yoraito_tax.workpapers import build_checklist, detect_wrong_year_documents, detect_duplicate_documents


def read_prior_year_return(documents: list[dict]) -> dict:
    """Extract key info from prior year return documents."""
    info = {}
    for doc in documents:
        extracted = doc.get("extracted_data", {})
        if "wages" in extracted:
            info["had_wages"] = True
        if "interest" in extracted:
            info["had_interest"] = True
        if "dividends" in extracted:
            info["had_dividends"] = True
        if extracted.get("self_employment"):
            info["had_self_employment"] = True
        if extracted.get("rental"):
            info["had_rental"] = True
    return info


def build_intake_checklist(prior_year_info: dict, current_documents: list[dict]) -> list[dict]:
    """Build a document checklist based on prior year return and current documents."""
    llm = get_llm_call()

    # Base checklist from prior year
    checklist = build_checklist("intake", [], current_documents)

    # Add items based on prior year
    if prior_year_info.get("had_wages"):
        checklist.append({"item": "W-2 (Wages)", "doc_type": "w2", "status": "expected", "source_doc_id": None})
    if prior_year_info.get("had_interest"):
        checklist.append({"item": "1099-INT (Interest)", "doc_type": "1099_int", "status": "expected", "source_doc_id": None})
    if prior_year_info.get("had_dividends"):
        checklist.append({"item": "1099-DIV (Dividends)", "doc_type": "1099_div", "status": "expected", "source_doc_id": None})
    if prior_year_info.get("had_self_employment"):
        checklist.append({"item": "1099-NEC (Self-Employment)", "doc_type": "1099_nec", "status": "expected", "source_doc_id": None})
    if prior_year_info.get("had_rental"):
        checklist.append({"item": "1099-MISC (Rental)", "doc_type": "1099_misc", "status": "expected", "source_doc_id": None})

    # Match uploaded documents
    checklist = match_documents(checklist, current_documents)

    # AI-enhanced checklist
    if llm is not None:
        try:
            prompt = f"""Based on this prior year tax info: {json.dumps(prior_year_info)}
And these uploaded documents: {json.dumps([d.get('type') for d in current_documents])}

Suggest any additional documents the taxpayer might need. Return a JSON array of strings."""
            result = llm("You are a tax expert. Return only valid JSON array.", prompt)
            import re
            m = re.search(r'\[.*\]', result, re.DOTALL)
            if m:
                extra = json.loads(m.group())
                for item in extra:
                    checklist.append({"item": item, "doc_type": "other", "status": "suggested", "source_doc_id": None})
        except Exception:
            pass

    return checklist


def match_documents(checklist: list[dict], documents: list[dict]) -> list[dict]:
    """Match uploaded documents to checklist items."""
    for item in checklist:
        if item["status"] in ("expected", "missing"):
            for doc in documents:
                if doc.get("type") == item["doc_type"]:
                    item["status"] = "matched"
                    item["source_doc_id"] = doc["id"]
                    item["matched_by"] = "type_match"
                    break
    return checklist


def get_intake_questions(prior_year_info: dict, current_documents: list[dict]) -> list[str]:
    """Generate intake questions based on prior year and current documents."""
    llm = get_llm_call()
    questions = []

    # Standard questions
    if not prior_year_info.get("had_wages") and not any(d.get("type") == "w2" for d in current_documents):
        questions.append("Did you have any W-2 wages this year?")

    if not prior_year_info.get("had_interest") and not any(d.get("type") == "1099_int" for d in current_documents):
        questions.append("Did you earn any interest income?")

    if not prior_year_info.get("had_dividends") and not any(d.get("type") == "1099_div" for d in current_documents):
        questions.append("Did you receive any dividends?")

    # AI-enhanced questions
    if llm is not None:
        try:
            prompt = f"""Based on prior year: {json.dumps(prior_year_info)}
And current documents: {json.dumps([d.get('type') for d in current_documents])}

Suggest 2-3 additional questions for the taxpayer. Return a JSON array of strings."""
            result = llm("You are a tax intake specialist. Return only valid JSON array.", prompt)
            import re
            m = re.search(r'\[.*\]', result, re.DOTALL)
            if m:
                questions.extend(json.loads(m.group()))
        except Exception:
            pass

    return questions
