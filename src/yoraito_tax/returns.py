"""One path from documents to a calculated return, used by the CLI, the MCP server, the web app and batch ingest.

ingest_document() reads a document (parser.parse_pdf: box values with quotes, model values only as proposals), stores
it as "to review", and adds its income, payments and deductions to the return for that taxpayer and year, each linked
to the document. review_document() is the review step: a person accepts proposals and corrects values, the document's
entries are rebuilt from what they confirmed, and it is marked reviewed. return_inputs() turns the stored return into
the calculator's inputs (documents' deductions included, dependents counted), and calculate_stored_return() runs it,
taking Schedule A when it is larger than the standard deduction and listing the documents still to review.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from pathlib import Path
from typing import Any

from .calculator import calculate_full_return
from .ingest import deductions_from_document, items_from_document
from .models import Document, DocumentType

# The questions the IRS forms ask that no document answers: (key, the form that asks, the question)
RETURN_QUESTIONS = [
    ("digital_assets", "1040", "At any time during the year, did you receive, sell, exchange or otherwise dispose of a "
                               "digital asset?"),
    ("foreign_accounts", "schedule_b", "Did you have a financial interest in or signature authority over a financial "
                                       "account in a foreign country?"),
    ("foreign_trust", "schedule_b", "Did you receive a distribution from, or were you the grantor of or transferor to, "
                                    "a foreign trust?"),
    ("qof_disposal", "schedule_d", "Did you dispose of any investment in a qualified opportunity fund?"),
    ("early_distribution_exception", "early_distribution",
     "A Form 1099-R shows code 1 (early distribution). Does an exception to the 10% additional tax apply, for example "
     "disability, a series of equal payments, or medical costs over 7.5% of income? If yes, Form 5329 is needed and is "
     "not prepared here."),
]

def question_applies(form: str, schedules, early_distribution: bool = False) -> bool:
    """A question is asked when the 1040 asks it, its schedule is on the return, or (the early distribution exception)
    a Form 1099-R shows code 1, whether or not Schedule 2 is still needed once it is answered."""
    return form == "1040" or form in schedules or (form == "early_distribution" and early_distribution)


# Deduction types that come from documents (ingest.deductions_from_document) and go to calculator inputs, not to the
# old flat deductions list.
DOCUMENT_DEDUCTIONS = ("mortgage_interest", "mortgage_points", "student_loan_interest", "qualified_tuition",
                       "scholarships", "state_local_income_tax")


def _taxpayer_names(store, taxpayer_id: str) -> list[str]:
    row = store.conn.execute("SELECT first_name, last_name FROM taxpayers WHERE id = ?", [taxpayer_id]).fetchone()
    return [f"{row[0]} {row[1]}".strip(), row[1]] if row else []


def _year_id(store, year: int) -> str:
    row = store.conn.execute("SELECT id FROM tax_years WHERE year = ?", [year]).fetchone()
    if row:
        return row[0]
    year_id = uuid.uuid4().hex[:8]
    store.conn.execute("INSERT INTO tax_years (id, year, status, created_at) VALUES (?, ?, ?, ?)",
                       [year_id, year, "draft", datetime.now().isoformat()])
    return year_id


def _entries(store, data: dict, return_id: str | None, doc_id: str, accept_proposals) -> tuple[list, list]:
    if not return_id:
        return [], []
    items = items_from_document(data, return_id, doc_id, accept_proposals=accept_proposals)
    deductions = deductions_from_document(data, return_id, doc_id)
    for item in items:
        store.save_income_item(item)
    for deduction in deductions:
        store.save_deduction(deduction)
    return items, deductions


def _summary(doc_id: str, doc_type: str, return_id: str | None, data: dict, items: list, deductions: list,
             status: str) -> dict:
    return {"doc_id": doc_id, "type": doc_type, "return_id": return_id, "review_status": status,
            "values": data.get("_sources", {}), "proposed": data.get("_proposed", {}),
            "corrections": data.get("_corrections", {}), "warnings": data.get("_warnings", []),
            "items": [{"type": i.type, "amount": i.amount, "description": i.description} for i in items],
            "deductions": [{"type": d.type, "amount": d.amount} for d in deductions]}


def ingest_document(store, path: str, taxpayer_id: str, year: int, accept_proposals: bool | list = False,
                    parse=None, source_name: str | None = None) -> dict:
    """Read a document and add what it gives to the taxpayer's return for the year (if the return exists).
    parse is parser.parse_pdf unless another reader is given. source_name is the file's own name (an upload is saved
    under a generated one); it is kept with the document so every value can be traced to the file it came from."""
    if parse is None:
        from .parser import parse_pdf as parse
    doc_type, data = parse(path, names=_taxpayer_names(store, taxpayer_id))
    data = {**data, "_source_name": Path(str(source_name or path).replace("\\", "/")).name}
    year_id = _year_id(store, year)
    doc = Document(id=uuid.uuid4().hex[:8], taxpayer_id=taxpayer_id, tax_year_id=year_id,
                   type=DocumentType(data.get("_document_type", doc_type.value)), file_path=path,
                   extracted_data=data, uploaded_at=datetime.now().isoformat())
    store.save_document(doc)
    store.set_document_review(doc.id, "to_review")
    row = store.conn.execute("SELECT id FROM tax_returns WHERE taxpayer_id = ? AND tax_year_id = ?",
                             [taxpayer_id, year_id]).fetchone()
    items, deductions = _entries(store, data, row[0] if row else None, doc.id, accept_proposals)
    return _summary(doc.id, doc.type.value, row[0] if row else None, data, items, deductions, "to_review")


def review_document(store, doc_id: str, accept: list[str] | bool = False, corrections: dict | None = None,
                    unaccept: list[str] | None = None) -> dict:
    """The review step: accept proposals (field names, or True for all), correct values ({field: value}), take back an
    earlier acceptance (unaccept), and rebuild the document's entries in the return from what the person confirmed.
    The document is then marked reviewed."""
    doc = store.get_document(doc_id)
    if doc is None:
        raise ValueError(f"Document {doc_id} not found")
    data = dict(doc["extracted_data"] or {})
    corrections = {k: v for k, v in (corrections or {}).items() if not str(k).startswith("_")}
    if corrections:
        data["_corrections"] = {**data.get("_corrections", {}), **{k: {"value": v, "by": "person",
                                                                      "at": datetime.now().isoformat()}
                                                                  for k, v in corrections.items()}}
        data.update(corrections)
    if accept:
        accepted = data.get("_proposed", {}) if accept is True else \
            {f: p for f, p in data.get("_proposed", {}).items() if f in accept}
        data["_accepted"] = sorted(set(data.get("_accepted", [])) | set(accepted))
    if unaccept:   # taken back: no longer accepted, and a value typed over a proposal no longer stands either
        data["_accepted"] = sorted(set(data.get("_accepted", [])) - set(unaccept))
        typed = dict(data.get("_corrections", {}))
        for f in unaccept:
            if f in data.get("_proposed", {}) and f not in data.get("_sources", {}) and f in typed and f not in corrections:
                typed.pop(f)
                data.pop(f, None)
        data["_corrections"] = typed
    store.delete_document_entries(doc_id)
    row = store.conn.execute("SELECT id FROM tax_returns WHERE taxpayer_id = ? AND tax_year_id = ?",
                             [doc["taxpayer_id"], doc["tax_year_id"]]).fetchone()
    items, deductions = _entries(store, data, row[0] if row else None, doc_id, data.get("_accepted") or False)
    store.update_document_data(doc_id, data)
    store.set_document_review(doc_id, "reviewed")
    return _summary(doc_id, doc["type"], row[0] if row else None, data, items, deductions, "reviewed")


def _age_at_year_end(dob: str, year: int) -> int | None:
    try:
        born = date.fromisoformat(str(dob)[:10])
    except ValueError:
        return None
    return year - born.year


def return_inputs(store, return_id: str, state: str = "") -> dict:
    """The calculator's inputs for a stored return: its items, the documents' deductions as calculator inputs,
    dependents counted (qualifying children are under 17 at the end of the year and lived with the taxpayer more than
    half of it), and the other stored deductions and credits as before."""
    ret = store.conn.execute("SELECT taxpayer_id, filing_status FROM tax_returns WHERE id = ?", [return_id]).fetchone()
    if not ret:
        raise ValueError("Return not found")
    taxpayer_id, filing_status = ret
    if not state:   # the taxpayer's state unless another is asked for (stored returns had no state tax before)
        row = store.conn.execute("SELECT state FROM taxpayers WHERE id = ?", [taxpayer_id]).fetchone()
        state = (row[0] or "").strip().upper() if row else ""
    year = store.return_year(return_id) or 2025
    deductions = store.get_deductions(return_id)
    by_type: dict[str, float] = {}
    tuition: dict[Any, float] = {}
    for d in deductions:
        if d["type"] in ("qualified_tuition", "scholarships"):
            sign = 1 if d["type"] == "qualified_tuition" else -1
            tuition[d.get("source_doc_id")] = tuition.get(d.get("source_doc_id"), 0.0) + sign * d["amount"]
        elif d["type"] in DOCUMENT_DEDUCTIONS:
            by_type[d["type"]] = by_type.get(d["type"], 0.0) + d["amount"]
    children = others = 0
    for dep in store.get_dependents(taxpayer_id):
        age = _age_at_year_end(dep.get("date_of_birth") or "", year)
        if age is not None and age < 17 and (dep.get("months_lived") or 0) > 6:
            children += 1
        else:
            others += 1
    return {
        "filing_status": filing_status, "income_items": store.get_income_items(return_id),
        "deductions_list": [d for d in deductions if d["type"] not in DOCUMENT_DEDUCTIONS],
        "credits_list": store.get_credits(return_id), "state": state, "tax_year": year,
        "mortgage_interest": by_type.get("mortgage_interest", 0.0) + by_type.get("mortgage_points", 0.0),
        "salt": by_type.get("state_local_income_tax", 0.0),
        "student_loan_interest": by_type.get("student_loan_interest", 0.0),
        "aotc_expenses": [round(v, 2) for v in tuition.values() if v > 0],
        "num_qualifying_children": children, "num_dependents": others,
        "early_distribution_exception": store.get_answers(return_id).get("early_distribution_exception") is True,
        **_ages(store, taxpayer_id, year, filing_status),
    }


def _ages(store, taxpayer_id: str, year: int, filing_status: str) -> dict:
    """65 or older (born before January 2 of year - 64) from the dates of birth on file, for the standard deduction
    and Schedule 1-A; nothing when no date of birth is stored."""
    from .bulk_upload import age_65_or_older
    details = store.get_taxpayer_details(taxpayer_id)
    out = {}
    if details.get("date_of_birth") and age_65_or_older(details["date_of_birth"], year):
        out["age_65_plus"] = True
    if filing_status == "married_filing_jointly" and details.get("spouse_date_of_birth") and \
            age_65_or_older(details["spouse_date_of_birth"], year):
        out["spouse_65_plus"] = True
    return out


def stored_form_1040(store, return_id: str, result: dict | None = None, state: str = "") -> tuple[dict, dict]:
    """(the calculation, its Form 1040 lines) for a stored return, with each document's type and data, so that
    withholding goes on the right line (25a W-2, 25b 1099 and SSA-1099, 25c other) on every surface, as on the PDF."""
    from .forms import form_1040
    if result is None:
        result = calculate_stored_return(store, return_id, state)
    items = store.get_income_items(return_id)
    documents = store.get_return_documents(return_id)
    types = {d["id"]: d["type"] for d in documents}
    data = {d["id"]: d.get("extracted_data") or {} for d in documents}
    return result, form_1040(result, items, types, data)


def calculate_stored_return(store, return_id: str, state: str = "") -> dict:
    """The stored return calculated the same way on every surface. Schedule A is used when the itemized deductions are
    larger than the standard deduction; the result lists the documents not yet reviewed."""
    inputs = return_inputs(store, return_id, state)
    result = calculate_full_return(**inputs, use_standard=True)
    if inputs["mortgage_interest"] or inputs["salt"]:
        itemized = calculate_full_return(**inputs, use_standard=False, use_itemized=True)
        compared = {"standard": result["standard_deduction"], "itemized": itemized["itemized_deduction"],
                    "itemized_breakdown": itemized.get("itemized_breakdown")}
        if itemized["itemized_deduction"] > result["standard_deduction"]:
            result = itemized
        result["deduction_compared"] = compared        # both, so a reader (or Yoraito AI) can see why
    rows = store.conn.execute(
        "SELECT d.id, d.type FROM documents d JOIN tax_returns r ON r.taxpayer_id = d.taxpayer_id "
        "AND r.tax_year_id = d.tax_year_id WHERE r.id = ? AND COALESCE(d.review_status, 'to_review') <> 'reviewed'",
        [return_id]).fetchall()
    result["unreviewed_documents"] = [{"doc_id": r[0], "type": r[1]} for r in rows]
    result["deduction_choice"] = "itemized" if result.get("itemized_deduction") else "standard"
    return result
