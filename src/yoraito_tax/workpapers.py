"""Workpapers and leadsheet auto-build for yoraito-tax."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from yoraito_tax.storage import TaxStore


def build_checklist(return_id: str, income_items: list[dict], documents: list[dict]) -> list[dict]:
    """Build a document checklist based on income items and existing documents.

    Returns list of checklist items with status.
    """
    checklist = []

    # Required documents based on income types
    doc_requirements = {
        "wages": {"type": "w2", "label": "W-2 (Wages)"},
        "interest": {"type": "1099_int", "label": "1099-INT (Interest)"},
        "dividends": {"type": "1099_div", "label": "1099-DIV (Dividends)"},
        "self_employment": {"type": "1099_nec", "label": "1099-NEC (Self-Employment)"},
        "rental": {"type": "1099_misc", "label": "1099-MISC (Rental)"},
        "retirement": {"type": "1099_r", "label": "1099-R (Retirement)"},
        "unemployment": {"type": "1099_g", "label": "1099-G (Unemployment)"},
    }

    # Track which document types we have
    doc_types_present = set()
    for doc in documents:
        doc_types_present.add(doc.get("type", ""))

    # Build checklist from income items
    required_types = set()
    for item in income_items:
        income_type = item.get("type", "")
        if income_type in doc_requirements:
            req = doc_requirements[income_type]
            required_types.add(req["type"])
            checklist.append({
                "item": req["label"],
                "doc_type": req["type"],
                "status": "matched" if req["type"] in doc_types_present else "missing",
                "source_doc_id": next((d["id"] for d in documents if d.get("type") == req["type"]), None),
            })

    # Add document-only items (documents uploaded but not matched to income)
    for doc in documents:
        doc_type = doc.get("type", "")
        if doc_type not in [c["doc_type"] for c in checklist]:
            checklist.append({
                "item": f"Document: {doc_type}",
                "doc_type": doc_type,
                "status": "review",
                "source_doc_id": doc["id"],
            })

    return checklist


def match_documents_to_checklist(checklist: list[dict], documents: list[dict]) -> list[dict]:
    """Match uploaded documents to checklist items by type and content.

    Returns updated checklist with match status.
    """
    for item in checklist:
        if item["status"] == "missing":
            # Try to find a matching document
            for doc in documents:
                if doc.get("type") == item["doc_type"]:
                    item["status"] = "matched"
                    item["source_doc_id"] = doc["id"]
                    item["matched_by"] = "type_match"
                    break
    return checklist


def detect_wrong_year_documents(checklist: list[dict], documents: list[dict], tax_year: int) -> list[dict]:
    """Flag documents that are for the wrong tax year."""
    issues = []
    for doc in documents:
        extracted = doc.get("extracted_data", {})
        # Check if document mentions a different year
        doc_text = str(extracted)
        for year in range(tax_year - 2, tax_year + 2):
            if year != tax_year and str(year) in doc_text:
                issues.append({
                    "doc_id": doc["id"],
                    "doc_type": doc.get("type", ""),
                    "issue": f"Document may be for tax year {year}, not {tax_year}",
                    "severity": "warning",
                })
    return issues


def detect_duplicate_documents(documents: list[dict]) -> list[dict]:
    """Flag duplicate documents (same type, same key fields)."""
    issues = []
    seen = {}
    for doc in documents:
        key = (doc.get("type", ""), str(doc.get("extracted_data", {})))
        if key in seen:
            issues.append({
                "doc_id": doc["id"],
                "duplicate_of": seen[key],
                "issue": f"Possible duplicate of document {seen[key]}",
                "severity": "warning",
            })
        else:
            seen[key] = doc["id"]
    return issues


def auto_build_leadsheet(return_id: str, income_items: list[dict], deductions: list[dict],
                        credits: list[dict], calculations: list[dict], documents: list[dict]) -> list[dict]:
    """Auto-build a leadsheet from uploaded documents and calculations.

    Each line drills down to its source document.
    """
    leadsheet = []
    line_num = 1

    # Income lines
    for item in income_items:
        leadsheet.append({
            "line_number": str(line_num),
            "description": f"Income: {item.get('type', 'unknown')}",
            "amount": item.get("amount", 0),
            "source_doc_id": item.get("source_doc_id"),
            "reviewed": False,
        })
        line_num += 1

    # Deduction lines
    for ded in deductions:
        leadsheet.append({
            "line_number": str(line_num),
            "description": f"Deduction: {ded.get('type', 'unknown')}",
            "amount": ded.get("amount", 0),
            "source_doc_id": ded.get("source_doc_id"),
            "reviewed": False,
        })
        line_num += 1

    # Credit lines
    for cred in credits:
        leadsheet.append({
            "line_number": str(line_num),
            "description": f"Credit: {cred.get('type', 'unknown')}",
            "amount": cred.get("amount", 0),
            "source_doc_id": cred.get("source_doc_id"),
            "reviewed": False,
        })
        line_num += 1

    # Calculation lines
    for calc in calculations:
        leadsheet.append({
            "line_number": calc.get("line_number", str(line_num)),
            "description": f"Calc: {calc.get('description', '')}",
            "amount": calc.get("amount", 0),
            "source_doc_id": None,
            "reviewed": False,
        })
        line_num += 1

    return leadsheet


def save_leadsheet(store: TaxStore, return_id: str, leadsheet: list[dict]):
    """Save leadsheet to storage."""
    for line in leadsheet:
        store.conn.execute("""
            INSERT INTO leadsheet (id, return_id, line_number, description, amount, source_doc_id, reviewed)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, [str(__import__("uuid").uuid4())[:8], return_id, line["line_number"],
              line["description"], line["amount"], line.get("source_doc_id"), line.get("reviewed", False)])


def save_workpapers(store: TaxStore, return_id: str, checklist: list[dict]):
    """Save workpapers to storage."""
    for item in checklist:
        store.conn.execute("""
            INSERT INTO workpapers (id, return_id, doc_id, checklist_item, status, matched_by)
            VALUES (?, ?, ?, ?, ?, ?)
        """, [str(__import__("uuid").uuid4())[:8], return_id, item.get("source_doc_id"),
              item["item"], item["status"], item.get("matched_by", "")])


def get_workpapers(store: TaxStore, return_id: str) -> list[dict]:
    """Get workpapers for a return."""
    rows = store.conn.execute("SELECT * FROM workpapers WHERE return_id = ?", [return_id]).fetchall()
    cols = [d[0] for d in store.conn.description]
    return [dict(zip(cols, r)) for r in rows]


def get_leadsheet(store: TaxStore, return_id: str) -> list[dict]:
    """Get leadsheet for a return."""
    rows = store.conn.execute("SELECT * FROM leadsheet WHERE return_id = ?", [return_id]).fetchall()
    cols = [d[0] for d in store.conn.description]
    return [dict(zip(cols, r)) for r in rows]
