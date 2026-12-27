"""From an ingested document to the items of a return: income, and payments such as federal tax withheld.

One mapping for every way a document comes in (CLI, MCP, batch), so the same document gives the same return.
Withholding is a payment (Form 1040 line 25), never income; the calculator keeps the two apart by item type.
"""

from __future__ import annotations

import uuid
from decimal import Decimal, InvalidOperation
from typing import Any

from .models import IncomeItem

# Item types that are payments toward the tax, not income (1040 lines 25 and 26).
PAYMENT_TYPES = ("withholding", "estimated_payment")

# Extracted field names for federal income tax withheld: W-2 box 2, 1099 box 4.
WITHHOLDING_FIELDS = ("federal_withheld", "federal_income_tax_withheld", "federal_tax_withheld")


def amount(value: Any) -> float | None:
    """A money amount from an extracted value ("75,000.00", "$1,200", 75000), or None when it is not a number."""
    if value is None or isinstance(value, bool):
        return None
    text = str(value).strip().replace(",", "").replace("$", "")
    if not text:
        return None
    try:
        return float(Decimal(text))
    except InvalidOperation:
        return None


def is_payment(item: dict) -> bool:
    return item.get("type") in PAYMENT_TYPES


def items_from_document(data: dict, return_id: str, doc_id: str, accept_proposals: bool | list = False) -> list[IncomeItem]:
    """The return items a document's extracted fields give, each linked to the document.

    Values in data["_proposed"] (a model's quoted proposals, table cells) are used only when a person confirmed them:
    accept_proposals=True for all of them, or a list of the confirmed field names.
    """
    items: list[IncomeItem] = []
    proposed = data.get("_proposed") or {}
    if accept_proposals and proposed:
        accepted = proposed if accept_proposals is True else {f: p for f, p in proposed.items() if f in accept_proposals}
        data = {**{f: p["value"] for f, p in accepted.items()}, **data}

    def add(kind: str, value: Any, description: str):
        money = amount(value)
        if money:
            items.append(IncomeItem(id=uuid.uuid4().hex[:8], return_id=return_id, type=kind, source_doc_id=doc_id,
                                    amount=money, description=description))

    payer = data.get("employer") or data.get("payer") or "payer"
    add("wages", data.get("wages"), f"Wages from {payer}")
    # W-2 boxes 3 and 5: not income, but the Social Security wage base and the Medicare wages for Forms SE and 8959
    add("social_security_wages", data.get("ss_wages"), f"Social Security wages from {payer} (W-2 box 3)")
    add("medicare_wages", data.get("medicare_wages"), f"Medicare wages from {payer} (W-2 box 5)")
    add("interest", data.get("interest"), f"Interest from {payer}")
    # 1099-DIV box 1a; some extractions call it "dividends". One of them, never both.
    add("dividends", data.get("total_dividends", data.get("dividends")), f"Dividends from {payer}")
    add("qualified_dividends", data.get("qualified_dividends"), f"Qualified dividends from {payer} (part of dividends)")
    add("capital_gain_distributions", data.get("capital_gain_distributions"), f"Capital gain distributions from {payer}")
    add("self_employment", data.get("nonemployee_compensation"), f"Nonemployee compensation from {payer}")
    # 1099-MISC, 1099-G, 1099-R, SSA-1099, K-1 (1065)
    add("rental", data.get("rents"), f"Rents from {payer} (1099-MISC box 1)")
    add("royalties", data.get("royalties"), f"Royalties from {payer} (1099-MISC box 2)")
    add("other", data.get("other_income"), f"Other income from {payer} (1099-MISC box 3)")
    add("unemployment", data.get("unemployment"), f"Unemployment compensation from {payer} (1099-G box 1)")
    # 1099-R: an IRA/SEP/SIMPLE distribution is 1040 line 4, any other line 5. The taxable part (box 2a) is income; the
    # gross (box 1) is not, but goes on line 4a or 5a when it differs from the taxable part
    ira = bool(data.get("ira_sep_simple"))
    code = f", code {data['distribution_code']}" if data.get("distribution_code") else ""
    add("retirement" if ira else "pension", data.get("taxable_amount"),
        f"Taxable distribution from {payer} (1099-R box 2a{code})")
    if "1" in str(data.get("distribution_code") or ""):           # code 1: early, no known exception (10% additional tax)
        add("early_distribution", data.get("taxable_amount"), f"Early distribution from {payer} (1099-R box 7 code 1)")
    add("ira_gross" if ira else "pension_gross", data.get("gross_distribution"),
        f"Gross distribution from {payer} (1099-R box 1{code})")
    add("social_security", data.get("net_benefits"), "Social security benefits (SSA-1099 box 5)")
    add("tax_exempt_interest", data.get("tax_exempt_interest"), f"Tax-exempt interest from {payer} (1099-INT box 8)")
    add("k1_ordinary_income", data.get("ordinary_business_income"), f"Ordinary business income from {payer} (K-1 box 1)")
    add("k1_rental", data.get("net_rental_income"), f"Net rental real estate income from {payer} (K-1 box 2)")
    add("short_term_gain", data.get("short_term_gain"), f"Net short-term gain from {payer} (K-1 box 8)")
    add("long_term_gain", data.get("long_term_gain"), f"Net long-term gain from {payer} (K-1 box 9a)")
    # 1099-B: proceeds less basis, once the term is known
    if data.get("_term") and amount(data.get("proceeds")) is not None and amount(data.get("cost_basis")) is not None:
        add(f"{data['_term']}_term_gain", amount(data["proceeds"]) - amount(data["cost_basis"]),
            f"{data['_term'].capitalize()}-term sales through {payer} (1099-B boxes 1d less 1e)")
    for field in WITHHOLDING_FIELDS:
        if amount(data.get(field)):
            add("withholding", data[field], f"Federal income tax withheld by {payer}")
            break
    return items


def deductions_from_document(data: dict, return_id: str, doc_id: str) -> list:
    """The deductions and credit inputs a document gives: Form 1098 (mortgage interest, points), 1098-E (student loan
    interest), 1098-T (tuition paid, scholarships) and W-2 box 17 (state income tax, for Schedule A line 5a), each
    linked to the document."""
    from .models import Deduction
    out = []
    for field, kind, schedule in (("mortgage_interest", "mortgage_interest", "A"), ("points", "mortgage_points", "A"),
                                  ("state_withheld", "state_local_income_tax", "A"),          # W-2 box 17
                                  ("student_loan_interest", "student_loan_interest", "1"),
                                  ("tuition_payments", "qualified_tuition", "8863"),
                                  ("scholarships", "scholarships", "8863")):
        money = amount(data.get(field))
        if money:
            out.append(Deduction(id=uuid.uuid4().hex[:8], return_id=return_id, type=kind, amount=money,
                                 schedule=schedule, source_doc_id=doc_id))
    return out
