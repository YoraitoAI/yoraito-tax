"""AI notes for yoraito-tax, the Yoraito AI way (see assistant.py).

Code works out what can be worked out (which deductions to ask about, which documents are missing, what to check); a
model, when one is set up, only adds wording. A model never supplies an amount: suggestions carry no estimate, and an
explanation's figures are checked against the tax year's tables, with any figure not found listed. Nothing is cut off
mid-way, and a model failure is reported instead of returning an empty list.
"""

from __future__ import annotations

import json
import re

from yoraito_tax.llm import get_llm_call

_MONEY = re.compile(r"\$\s?\d")

# Deductions and credits worth asking about, by what the return already holds.
_RULES = [
    ("wages", "ira", "Traditional IRA contributions made by the filing deadline may be deductible.", "1 (line 20)"),
    ("wages", "hsa", "Contributions to a health savings account outside payroll (Form 8889).", "1 (line 13)"),
    ("wages", "educator", "A K-12 teacher's classroom expenses.", "1 (line 11)"),
    ("self_employment", "se_retirement", "SEP, SIMPLE or solo 401(k) contributions for the business.", "1 (line 16)"),
    ("self_employment", "se_health", "Health insurance premiums paid as a self-employed person.", "1 (line 17)"),
    ("self_employment", "home_office", "Business use of the home (Form 8829 or the simplified method).", "C (line 30)"),
    ("self_employment", "business_expenses", "Business expenses: supplies, software, mileage, phone.", "C (Part II)"),
    ("pension", "seniors", "If 65 or older: the $6,000 enhanced deduction for seniors (2025 to 2028).", "1-A (line 37)"),
    ("social_security", "seniors", "If 65 or older: the $6,000 enhanced deduction for seniors (2025 to 2028).",
     "1-A (line 37)"),
    ("wages", "tips_overtime", "Qualified tips or overtime pay (2025 to 2028), shown on Form W-2.", "1-A (lines 13, 21)"),
]


def _model_suggestions(llm, have: list[str]) -> list[dict]:
    prompt = ("The return has these kinds of income and deductions: " + ", ".join(sorted(set(have))) + ".\n"
              "List other US individual deductions or credits worth asking the taxpayer about. Return a JSON array of "
              '{"type": "...", "description": "why to ask", "schedule": "..."}. No amounts.')
    reply = llm("You are a tax preparer's assistant. Return only a JSON array.", prompt)
    start, end = reply.find("["), reply.rfind("]") + 1
    found = json.loads(reply[start:end]) if start >= 0 < end else []
    return [{"type": s.get("type", ""), "description": s.get("description", ""), "estimated_amount": None,
             "schedule": s.get("schedule", ""), "source": "model"}
            for s in found if isinstance(s, dict) and not _MONEY.search(str(s.get("description", "")))]


def suggest_deductions(income_items: list, deductions: list) -> list[dict]:
    """Deductions and credits to ask about, from what the return holds. No amounts: estimated_amount is always None.
    A model, if set up, may add others (without amounts); its failure is reported as an entry of type "error"."""
    have = [i.get("type", "") for i in income_items] + [d.get("type", "") for d in deductions]
    taken = set(have)
    out, seen = [], set()
    for income, kind, why, schedule in _RULES:
        if income in taken and kind not in taken and kind not in seen:
            seen.add(kind)
            out.append({"type": kind, "description": why, "estimated_amount": None, "schedule": schedule,
                        "source": "rule"})
    if "mortgage_interest" in taken and "mortgage_points" not in taken:
        out.append({"type": "mortgage_points", "description": "Points paid on the purchase (Form 1098 box 6) and real "
                    "estate taxes (Schedule A line 5b).", "estimated_amount": None, "schedule": "A", "source": "rule"})
    llm = get_llm_call()
    if llm is not None and income_items:
        try:
            out += [s for s in _model_suggestions(llm, have) if s["type"] not in seen]
        except Exception as error:
            out.append({"type": "error", "description": f"Model suggestions unavailable: {error}",
                        "estimated_amount": None, "schedule": "", "source": "model"})
    return out


def check_compliance(data: dict) -> list[str]:
    """Things to check before filing, worked out from the return's items, deductions and credits. (The 409A question
    in the old prompt belongs to equity plans, not a Form 1040.) For the full set, including document review and the
    1040's to-complete list, use assistant.return_facts()."""
    items = data.get("income_items") or []
    deductions = data.get("deductions") or []
    issues = []
    unlinked = sorted({i.get("type", "") for i in items
                       if i.get("type") not in ("withholding", "estimated_payment") and not i.get("source_doc_id")})
    if unlinked:
        issues.append(f"Income with no source document: {', '.join(unlinked)}.")
    wages = sum(i.get("amount", 0) for i in items if i.get("type") == "wages")
    if wages > 20000 and not any(i.get("type") == "withholding" for i in items):
        issues.append("Wages but no federal income tax withheld: check Form W-2 box 2.")
    income = sum(i.get("amount", 0) for i in items if i.get("type") not in ("withholding", "estimated_payment"))
    claimed = sum(d.get("amount", 0) for d in deductions if d.get("type") not in ("standard",))
    if income and claimed > 0.5 * income:
        issues.append("Deductions are more than half of income: keep the records.")
    if any(i.get("type") == "self_employment" for i in items) and not any(d.get("type") for d in deductions):
        issues.append("Self-employment income with no business expenses entered: check Schedule C.")
    return issues


def explain_concept(concept: str, tax_year: int = 2025) -> str:
    """A tax concept in plain words. The model is given the tax year's figures; any figure in its answer that is not
    among them is listed after the answer."""
    llm = get_llm_call()
    if llm is None:
        return f"AI not available. Please consult a tax professional about: {concept}"
    from .tax_data import year_data
    facts = json.dumps(year_data(tax_year), default=str)
    prompt = (f"The {tax_year} figures (use only these if you quote a figure):\n{facts}\n\n"
              f"Explain this tax concept in plain English for a taxpayer: {concept}\nBe concise (2-3 sentences).")
    try:
        answer = llm("You are a tax educator. Be concise and clear. Quote only the figures given.", prompt).strip()
    except Exception as e:
        return f"Could not generate explanation: {e}"
    from .assistant import unchecked_numbers
    unchecked = unchecked_numbers(answer, {"figures": year_data(tax_year)})
    if unchecked:
        answer += f"\n\n(Not in the {tax_year} tables, check before relying on them: {', '.join(unchecked)}.)"
    return answer


# The document each kind of income comes on
_DOCUMENTS = {"wages": "Form W-2", "interest": "Form 1099-INT", "dividends": "Form 1099-DIV",
              "self_employment": "Form 1099-NEC", "unemployment": "Form 1099-G", "pension": "Form 1099-R",
              "social_security": "Form SSA-1099", "rental": "Form 1099-MISC", "royalties": "Form 1099-MISC",
              "k1_ordinary_income": "Schedule K-1", "short_term_gain": "Form 1099-B", "long_term_gain": "Form 1099-B"}


def check_missing_documents(income_items: list, documents: list) -> list[str]:
    """Income entered without the document it is reported on."""
    have = {d.get("id") for d in documents} | {d.get("doc_id") for d in documents}
    missing = []
    for item in income_items:
        form = _DOCUMENTS.get(item.get("type", ""))
        if form and (not item.get("source_doc_id") or item.get("source_doc_id") not in have):
            line = f"{form} for {item.get('description') or item.get('type')}"
            if line not in missing:
                missing.append(line)
    return missing


def suggest_filing_status(taxpayer_data: dict) -> str:
    """Filing status advice in words (no figures: the tax under each status comes from the calculator)."""
    llm = get_llm_call()
    if llm is None:
        return "AI not available. Please consult a tax professional."
    prompt = (f"Taxpayer situation: {json.dumps(taxpayer_data, default=str)}\n\nWhich filing status fits, and why? "
              "Consider single, married filing jointly, married filing separately, head of household and qualifying "
              "surviving spouse. Do not give dollar amounts.")
    try:
        answer = llm("You are a tax advisor. Be concise. No dollar amounts.", prompt).strip()
    except Exception as e:
        return f"Could not generate suggestion: {e}"
    if _MONEY.search(answer):
        answer += "\n\n(Dollar amounts above are the model's, not the calculation's: compare the statuses with the calculator.)"
    return answer
