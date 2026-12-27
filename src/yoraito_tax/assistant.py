"""Yoraito AI for a tax return, the same way as yoraito-captable's assistant.

The calculations are the tools: code gathers the facts of the return (its 1040 lines with where each came from, the
documents and their review status, and the checks below) and the model only puts them into words. Every number in an
answer is checked against those facts; numbers that are not there are listed as unchecked. The model never supplies an
amount. Names and SSNs are replaced before any text goes to a model that is not local, and when the model is not
available or fails, the answer says so.
"""

from __future__ import annotations

import json
import re
from typing import Callable

from .extract import redact

SYSTEM = ("You are Yoraito AI, helping a preparer with a US individual tax return. Answer only from the facts given. "
          "Use the numbers exactly as they appear in the facts; never estimate, round differently or add a number "
          "that is not there. If the facts do not answer the question, say what is missing. Name the 1040 line or form "
          "a number comes from, in words a preparer uses; never quote the facts' field names. Be brief.")


def return_facts(store, return_id: str) -> dict:
    """The facts of a stored return: totals, the 1040 lines with their sources, the schedules attached, the
    documents with their review status, and the checks."""
    from .returns import stored_form_1040
    result, form = stored_form_1040(store, return_id)
    items = store.get_income_items(return_id)
    docs = store.conn.execute(
        "SELECT d.id, d.type, COALESCE(d.review_status, 'to_review'), "
        "json_extract_string(d.extracted_data, '$._source_name'), json_extract_string(d.extracted_data, '$._form_year'), "
        "json_extract_string(d.extracted_data, '$.distribution_code'), "
        "json_extract_string(d.extracted_data, '$.gross_distribution'), "
        "json_extract_string(d.extracted_data, '$.taxable_amount') "
        "FROM documents d JOIN tax_returns r "
        "ON r.taxpayer_id = d.taxpayer_id AND r.tax_year_id = d.tax_year_id WHERE r.id = ?", [return_id]).fetchall()
    facts = {
        "tax_year": result.get("tax_year"), "filing_status": result.get("filing_status"),
        "totals": {k: round(result.get(k) or 0, 2) for k in ("total_income", "agi", "taxable_income", "federal_tax",
                                                               "total_tax", "total_payments", "refund_or_owed")},
        "deduction": result.get("deduction_choice"),
        "standard_or_itemized": {"standard deduction (line 12e)": compared["standard"],
                                 "itemized deductions, Schedule A": compared["itemized"]}
        if (compared := result.get("deduction_compared")) else None,
        "form_1040": {line: {"amount": e["amount"], "from": e["from"]} for line, e in form["lines"].items()},
        "schedules": sorted(form["schedules"]),
        "documents": [{"doc_id": d[0], "type": d[1], "review": d[2], **({"file": d[3]} if d[3] else {}),
                       **({"form_year": int(d[4])} if d[4] and str(d[4]).isdigit() else {}),
                       **({"distribution_code": d[5]} if d[5] else {}),
                       **({"taxable_blank": True} if d[1] == "1099_r" and d[6] is not None and d[7] is None else {})}
                      for d in docs],
        "to_complete": form["to_complete"],
    }
    state = result.get("state_info") or {}
    if state.get("name"):
        facts["state"] = {"code": state.get("state"), "name": state["name"], "tax": round(state.get("tax") or 0, 2),
                          "status": state.get("status"), "starts_from": state.get("base_label", ""),
                          "notes": state.get("notes", ""), "source": state.get("source", "")}
    facts["checks"] = checks(result, form, facts["documents"], items)
    from .prior_year import checklist
    expected = checklist(store, return_id)
    if expected["items"]:
        facts["expected_documents"] = expected
        waiting = [i["what"] for i in expected["items"] if i["status"] == "expected"]
        if waiting:
            facts["checks"].insert(0, f"{len(waiting)} document(s) expected from the {expected['from_year']} return "
                                      f"have not arrived: {'; '.join(waiting)}.")
    return facts


def _eitc_investment_limit(year) -> int:
    """The EITC investment income limit for the return's year, from the year's own figures (11,950 for 2025)."""
    try:
        from .tax_data import year_data
        return int(year_data(int(year))["eitc"]["investment_income_limit"])
    except (KeyError, TypeError, ValueError):  # an unknown year keeps the long-standing 2025 figure
        return 11950


def checks(result: dict, form: dict, documents: list[dict], items: list[dict]) -> list[str]:
    """Checks worked out by code, without a model: what a preparer should look at before filing."""
    notes = []
    to_review = [d["doc_id"] for d in documents if d["review"] != "reviewed"]
    if to_review:
        notes.append(f"{len(to_review)} document(s) still to review: {', '.join(to_review)}.")
    year = result.get("tax_year")
    # A form for another year (last year's W-2 uploaded to this year's return): its amounts are not this year's.
    for d in documents:
        if year and d.get("form_year") and d["form_year"] != year:
            notes.append(f"{d.get('file') or d['doc_id']} is a {d['form_year']} form, but this is a {year} return: "
                         f"use the {year} form, or remove it.")
    for d in documents:
        name = d.get("file") or d["doc_id"]
        # Form 1099-R box 7 code 1: an early distribution with no exception the payer knows of
        if "1" in str(d.get("distribution_code", "")):
            notes.append(f"{name}: Form 1099-R box 7 code 1, an early distribution. The 10% additional tax is on "
                         "Schedule 2 (no Form 5329 needed). If an exception applies, answer the question on it: the tax is "
                         "then removed and Form 5329 is needed to claim the exception (not prepared here).")
        if d.get("taxable_blank"):
            notes.append(f"{name}: Form 1099-R box 2a is blank, so the payer did not figure the taxable amount. All of "
                         "box 1 is taxable unless the plan holds after-tax money (then use the Simplified Method).")
    typed = [i for i in items if i.get("type") not in ("withholding", "estimated_payment") and not i.get("source_doc_id")]
    if typed:
        notes.append(f"{len(typed)} income item(s) have no source document: "
                     f"{', '.join(sorted({i.get('type', '') for i in typed}))}.")
    wages = sum(i.get("amount", 0) for i in items if i.get("type") == "wages")
    withheld = sum(i.get("amount", 0) for i in items if i.get("type") == "withholding")
    if wages > 20000 and withheld == 0:
        notes.append("Wages but no federal income tax withheld: check Form W-2 box 2.")
    if (result.get("refund_or_owed") or 0) < -1000:
        notes.append("Tax is owed: check estimated payments (1040 line 26) and a possible underpayment penalty "
                     "(Form 2210).")
    credits = result.get("credits") or {}
    limit = _eitc_investment_limit(year)
    if credits.get("earned_income_credit") and (credits.get("investment_income") or 0) > limit:
        notes.append(f"EITC with investment income over the {year or 2025} limit of ${limit:,}: check eligibility.")
    if result.get("itemized_deduction") and (result.get("itemized_deduction") or 0) > 0.5 * (result.get("agi") or 1):
        notes.append("Itemized deductions are more than half of AGI: keep the records for Schedule A.")
    state = result.get("state_info") or {}
    if state.get("status") == "estimate" and state.get("type") != "none":
        notes.append(f"{state.get('name')} tax is an estimate (its {year or 2025} figures are not yet checked against the "
                     "state's instructions): review it before filing the state return.")
    return notes + [n for n in form.get("to_complete", []) if n not in notes]


_NUMBER = re.compile(r"(?<![\w.])-?\$?\d[\d,]*(?:\.\d+)?%?")


def _numbers(text: str) -> set[str]:
    out = set()
    for m in _NUMBER.findall(text):
        n = m.replace("$", "").replace(",", "").rstrip("%").rstrip(".")
        try:
            value = float(n)
        except ValueError:
            continue
        out.add(f"{value:.2f}")
        out.add(f"{abs(value):.2f}")          # an amount owed is kept as a negative refund: -869.80 is "$869.80"
    return out


def unchecked_numbers(answer: str, facts: dict) -> list[str]:
    """Numbers in the answer that are not in the facts (line numbers, years and small counts are allowed)."""
    allowed = _numbers(json.dumps(facts))
    found = []
    for m in _NUMBER.findall(answer):
        n = m.replace("$", "").replace(",", "").rstrip("%").rstrip(".")
        try:
            value = float(n)
        except ValueError:
            continue
        if f"{value:.2f}" in allowed or (value.is_integer() and 0 <= value <= 40) or 1990 <= value <= 2100:
            continue
        found.append(m)
    return found


def ask(store, return_id: str, question: str, llm: Callable[[str, str], str] | None = None,
        local: bool | None = None) -> dict:
    """Answer a question about a return from its facts. Returns {answer, facts, unchecked_numbers, error}."""
    from .llm import get_llm_call, llm_is_local
    facts = return_facts(store, return_id)
    if llm is None:
        llm = get_llm_call()
    if llm is None:
        return {"answer": None, "facts": facts, "unchecked_numbers": [],
                "error": "No model is set up. Open AI settings to choose one; the facts and checks above are worked out without one."}
    local = llm_is_local() if local is None else local
    names = []
    row = store.conn.execute("SELECT t.first_name, t.last_name FROM taxpayers t JOIN tax_returns r ON r.taxpayer_id = t.id "
                             "WHERE r.id = ?", [return_id]).fetchone()
    if row:
        names = [f"{row[0]} {row[1]}".strip(), row[0], row[1]]
    text = json.dumps(facts, indent=1, default=str)
    prompt = f"Facts of the return:\n{text if local else redact(text, names)}\n\nQuestion: {question}"
    try:
        answer = llm(SYSTEM, prompt).strip()
    except Exception as error:                                  # reported, never swallowed
        return {"answer": None, "facts": facts, "unchecked_numbers": [], "error": f"The model failed: {error}"}
    return {"answer": answer, "facts": facts, "unchecked_numbers": unchecked_numbers(answer, facts), "error": None}
