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
    for field in WITHHOLDING_FIELDS:
        if amount(data.get(field)):
            add("withholding", data[field], f"Federal income tax withheld by {payer}")
            break
    return items
