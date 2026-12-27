"""Document extraction that does not depend on a model, and the model's place beside it.

Every value taken from a document carries where it came from: the box label it was found under and the number as it
is printed (the quote), the page, and the method.

1. Box labels. IRS information returns print a standard label in each box ("1 Wages, tips, other compensation"). The
   label is found among the page's words and the amount printed in that box is taken: below the label, or to its right
   on the same line. Values typed into a fillable PDF are read with pypdf and placed among the words at their field's
   position, so a fillable form and a printed one go through the same step (method "form_field" or "text").
2. A model, only for what the boxes did not give, and only as a proposal. The whole text is sent in chunks (nothing is
   cut off). The model must quote the words each value comes from; a proposal is kept only if the quote is in the
   document and contains the number. Proposals are kept apart from the values (`_proposed`) and reach a return only
   when a person confirms them (see ingest.items_from_document).
3. Before any text goes to a model that is not local, social security numbers, EINs and the names given are replaced
   by placeholders (redact()).
"""

from __future__ import annotations

import json
import re
from typing import Any, Callable

# Box labels by document type: field -> the box number and label printed in the box (IRS 2025 forms). The number is
# part of the match, so a form title such as "Interest Income" is not taken for box 1.
BOX_LABELS: dict[str, dict[str, str]] = {
    "w2": {
        "wages": "1 Wages, tips, other compensation",
        "federal_withheld": "2 Federal income tax withheld",
        "ss_wages": "3 Social security wages",
        "ss_withheld": "4 Social security tax withheld",
        "medicare_wages": "5 Medicare wages and tips",
        "medicare_withheld": "6 Medicare tax withheld",
        "ss_tips": "7 Social security tips",
        "allocated_tips": "8 Allocated tips",
        "dependent_care_benefits": "10 Dependent care benefits",
        "state_wages": "16 State wages, tips, etc.",
        "state_withheld": "17 State income tax",
        "employer_ein": "b Employer identification number",
    },
    "1099_int": {
        "interest": "1 Interest income",
        "early_withdrawal_penalty": "2 Early withdrawal penalty",
        "us_bond_interest": "3 Interest on U.S. Savings Bonds and Treasury obligations",
        "federal_withheld": "4 Federal income tax withheld",
        "tax_exempt_interest": "8 Tax-exempt interest",
        "private_activity_bond_interest": "9 Specified private activity bond interest",
        "payer_tin": "PAYER'S TIN",
    },
    "1099_div": {
        "total_dividends": "1a Total ordinary dividends",
        "qualified_dividends": "1b Qualified dividends",
        "capital_gain_distributions": "2a Total capital gain distr.",
        "federal_withheld": "4 Federal income tax withheld",
        "section_199a_dividends": "5 Section 199A dividends",
        "exempt_interest_dividends": "12 Exempt-interest dividends",
        "payer_tin": "PAYER'S TIN",
    },
    "1099_nec": {
        "nonemployee_compensation": "1 Nonemployee compensation",
        "federal_withheld": "4 Federal income tax withheld",
        "payer_tin": "PAYER'S TIN",
    },
    "1099_misc": {
        "rents": "1 Rents",
        "royalties": "2 Royalties",
        "other_income": "3 Other income",
        "federal_withheld": "4 Federal income tax withheld",
        "payer_tin": "PAYER'S TIN",
    },
    "1099_g": {
        "unemployment": "1 Unemployment compensation",
        "state_refund": "2 State or local income tax",
        "federal_withheld": "4 Federal income tax withheld",
        "payer_tin": "PAYER'S TIN",
    },
    "1099_r": {
        "gross_distribution": "1 Gross distribution",
        "taxable_amount": "2a Taxable amount",
        "federal_withheld": "4 Federal income tax",      # the 1099-R prints "withheld" on the next line
        "payer_tin": "PAYER'S TIN",
    },
    "1099_b": {
        "proceeds": "1d Proceeds",
        "cost_basis": "1e Cost or other basis",
        "federal_withheld": "4 Federal income tax withheld",
        "payer_tin": "PAYER'S TIN",
    },
    "1098": {
        "mortgage_interest": "1 Mortgage interest received from payer(s)/borrower(s)",
        "outstanding_principal": "2 Outstanding mortgage",
        "points": "6 Points paid on purchase of principal residence",
    },
    "1098_e": {"student_loan_interest": "1 Student loan interest received by lender"},
    "1098_t": {"tuition_payments": "1 Payments received for", "scholarships": "5 Scholarships or grants"},
    "ssa_1099": {
        "benefits_paid": "3 Benefits Paid in",
        "benefits_repaid": "4 Benefits Repaid to SSA in",
        "net_benefits": "5 Net Benefits for",
        "federal_withheld": "6 Voluntary Federal Income Tax Withheld",
    },
    "k1": {                                                    # Schedule K-1 (Form 1065)
        "ordinary_business_income": "1 Ordinary business income (loss)",
        "net_rental_income": "2 Net rental real estate income (loss)",
        "interest": "5 Interest income",
        "total_dividends": "6a Ordinary dividends",
        "qualified_dividends": "6b Qualified dividends",
        "short_term_gain": "8 Net short-term capital gain (loss)",
        "long_term_gain": "9a Net long-term capital gain (loss)",
    },
}
ID_FIELDS = {"employer_ein", "payer_tin"}            # identifiers, not amounts

# Words, not amounts: the payer's name (the first line of the name-and-address box) and, on a 1099-B, the sale's
# description and dates. They name the payer on the return and fill Form 8949 and the software input sheet.
TEXT_LABELS: dict[str, dict[str, str]] = {
    "w2": {"employer": "c Employer's name, address, and ZIP code"},
    "1099_int": {"payer": "PAYER'S name"}, "1099_div": {"payer": "PAYER'S name"},
    "1099_nec": {"payer": "PAYER'S name"}, "1099_misc": {"payer": "PAYER'S name"},
    "1099_g": {"payer": "PAYER'S name"}, "1099_r": {"payer": "PAYER'S name"},
    "1099_b": {"payer": "PAYER'S name", "description": "1a Description of property", "date_acquired": "1b Date acquired",
               "date_sold": "1c Date sold or disposed"},
    "1098": {"payer": "RECIPIENT'S/LENDER'S name"}, "1098_e": {"payer": "RECIPIENT'S/LENDER'S name"},
    "1098_t": {"payer": "FILER'S name"}, "k1": {"payer": "B Partnership's name"},
}
# Short codes printed in a box (field -> label): Form 1099-R box 7 says what kind of distribution it is (1 early,
# 7 normal, G rollover, Q qualified Roth ...); the IRS label runs "7 Distribution / code(s)" over two lines
CODE_LABELS: dict[str, dict[str, str]] = {"1099_r": {"distribution_code": "7 Distribution"}}
# Checkboxes (field -> the label printed beside the box): Form 1099-R's IRA/SEP/SIMPLE box sends the distribution to
# Form 1040 line 4 instead of line 5
TICK_LABELS: dict[str, dict[str, str]] = {"1099_r": {"ira_sep_simple": "IRA/"}}
_CODE = re.compile(r"^[0-9A-HJ-NP-Z]{1,2}$")                 # "7", "G", "1B" (IRS codes: no I or O)
_TICKS = {"X", "x", "✓", "✔", "☒", "■"}
# The official 1099 label runs over two lines ("PAYER'S name, street address, city or town, state or province, /
# country, ZIP or foreign postal code, and telephone no."): the second line is the label, not the payer's name
_LABEL_CONTINUED = re.compile(r"\b(ZIP|postal code|telephone no|street address|city or town|state or province)\b", re.I)
_DATE = re.compile(r"^(\d{1,2}/\d{1,2}/\d{2,4}|\d{4}-\d{2}-\d{2}|various|inherited)$", re.I)

_AMOUNT = re.compile(r"^\(?\$?-?(\d{1,3}(,\d{3})+|\d+)(\.\d{2})?\)?$")
_EIN = re.compile(r"^\d{2}-\d{7}$")
_SSN = re.compile(r"\b\d{3}-\d{2}-\d{4}\b|\b(?<!\d)\d{9}(?!\d)\b")
_EIN_ANY = re.compile(r"\b\d{2}-\d{7}\b")


_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
UNREADABLE_MIN = 10       # control characters in a document's text that mean part of it cannot be read


def readable(page):
    """A pdfplumber page with overprinted characters removed. Some payroll and IRS PDFs print every character twice: to
    look bold, or because a flattened form field sits on the text it was filled from, in another font. Read as is,
    "22,970" comes out as "2222,,997700" and no box is found. A twin is the same character on the same line, less than
    40% of its own width from the other, whatever its font or size; two real characters side by side ("ll", "00") are a
    whole width apart, so they stay."""
    seen: dict[str, list[dict]] = {}
    twins = set()
    for c in sorted(page.chars, key=lambda c: (c["top"], c["x0"])):
        text = c.get("text", "")
        if not text.strip():
            continue
        width = max(c["x1"] - c["x0"], 0.1)
        near = seen[text] = [o for o in seen.get(text, []) if c["top"] - o["top"] <= max(1.0, 0.15 * o["size"])]
        if any(abs(o["top"] - c["top"]) <= max(1.0, 0.15 * c["size"])
               and abs(o["x0"] - c["x0"]) < 0.4 * max(width, o["x1"] - o["x0"]) for o in near):
            twins.add(_char_key(c))
        else:
            near.append(c)
    if not twins:
        return page
    return page.filter(lambda obj: obj.get("object_type") != "char" or _char_key(obj) not in twins)


def _char_key(c: dict) -> tuple:
    return c.get("text"), round(c["x0"], 3), round(c["top"], 3), c.get("fontname"), round(c.get("size", 0), 3)


def control_characters(text: str) -> int:
    """How many control characters a document's text holds. A PDF whose fonts carry no map back to letters gives them
    (and shifted letters, "6RXWKZHVW" for "Southwest") instead of its words; a readable PDF gives none."""
    return len(_CONTROL.findall(text or ""))


def page_unreadable(page) -> bool:
    """A page whose text cannot be read: its text layer is mostly control characters (fonts with no map back to
    letters), or it has no text at all (a scan)."""
    text = readable(page).extract_text() or ""
    return control_characters(text) >= UNREADABLE_MIN or not text.strip()


def _page_words(path: str, page, index: int) -> list[dict]:
    """The page's words: from its text layer, or, when that cannot be read, from OCR (ocr.page_words; [] parts of the
    page stay unread when Tesseract is not installed)."""
    if page_unreadable(page):
        from .ocr import page_words
        words = page_words(path, index)
        if words:
            return words
    return readable(page).extract_words(keep_blank_chars=False, use_text_flow=False)


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9.]+", " ", text.lower().replace("’", "'")).strip()


def _tokens(text: str) -> list[str]:
    return [t for t in _norm(text).replace(".", " ").split() if t]


def _is_amount(word: str) -> bool:
    w = word.strip()
    if not _AMOUNT.match(w):
        return False
    digits = re.sub(r"\D", "", w)
    if "." not in w and "," not in w and re.fullmatch(r"(19|20)\d{2}", digits):
        return False                                          # a year ("Net Benefits for 2025"), not an amount
    # A box number (1, 2, 12) is not an amount: require cents, a thousands comma, or three digits or more
    return "." in w or "," in w or len(digits) >= 3


def _amount(word: str) -> float:
    w = word.strip().replace("$", "").replace(",", "")
    negative = w.startswith("(") or w.startswith("-")
    value = float(w.strip("()-"))
    return -value if negative else value


def _lines(words: list[dict]) -> list[list[dict]]:
    """Words grouped into lines (similar top), each line left to right."""
    lines: list[list[dict]] = []
    for w in sorted(words, key=lambda w: (round(w["top"]), w["x0"])):
        if lines and abs(lines[-1][0]["top"] - w["top"]) <= 3:
            lines[-1].append(w)
        else:
            lines.append([w])
    return [sorted(line, key=lambda w: w["x0"]) for line in lines]


def _find_label(lines: list[list[dict]], label: str) -> dict | None:
    """The first place the label's words appear in a row on one line: its box (x0, x1, top, bottom) and text. On a page
    read by OCR, the box's letter or number ("c", "12a") may be lost (a small letter beside a rule is often misread):
    there the rest of the label is enough."""
    want = _tokens(label)
    found = _find_tokens(lines, want)
    if found is None and len(want) > 2 and re.fullmatch(r"[a-z]|\d{1,2}[a-z]?", want[0]):
        found = _find_tokens([line for line in lines if any(w.get("ocr") for w in line)], want[1:])
    return found


def _find_tokens(lines: list[list[dict]], want: list[str]) -> dict | None:
    for line in lines:
        toks = [(_tokens(w["text"]), w) for w in line]
        flat = [(t, w) for ts, w in toks for t in ts]
        for i in range(len(flat) - len(want) + 1):
            if [t for t, _ in flat[i:i + len(want)]] == want:
                ws = [w for _, w in flat[i:i + len(want)]]
                return {"x0": ws[0]["x0"], "x1": ws[-1]["x1"], "top": min(w["top"] for w in ws),
                        "bottom": max(w["bottom"] for w in ws), "text": " ".join(dict.fromkeys(w["text"] for w in ws))}
    return None


def _value_near(words: list[dict], label: dict, want_id: bool, others: list[dict]) -> dict | None:
    """The amount (or identifier) in the label's box: to its right on the same line, else just below the label and
    starting near its left edge. A value on another label's line, to that label's right, is that label's."""
    def zero(w):
        # "$ 0" as the 1099-R prints a box that is zero (box 2a of a rollover or a qualified Roth distribution): an
        # amount, though a lone "0" is not otherwise taken for one
        return w["text"] in ("0", "0.00") and any(o["text"] == "$" and abs(o["top"] - w["top"]) <= 3
                                                   and 0 <= w["x0"] - o["x1"] <= 15 for o in words)
    ok = (lambda w: bool(_EIN.match(w["text"]))) if want_id else (lambda w: _is_amount(w["text"]) or zero(w))

    def claimed(w):
        return any(abs(w["top"] - o["top"]) <= 4 and o["x1"] < w["x0"] <= o["x1"] + 160 for o in others)

    right = [w for w in words if ok(w) and abs(w["top"] - label["top"]) <= 4 and label["x1"] < w["x0"] <= label["x1"] + 160]
    right = [w for w in right if not any(label["x1"] < o["x0"] < w["x0"] and abs(o["top"] - label["top"]) <= 4
                                         for o in others)]                # no other label in between
    # Nor printed words in between: on "2a Total capital gain distr. 2b Unrecap. Sec. 1250 gain" (1099-DIV) the
    # 1250 is part of box 2b's label, not box 2a's amount
    right = [w for w in right if not any(label["x1"] < o["x0"] < w["x0"] and abs(o["top"] - label["top"]) <= 4
                                         and not o.get("field") and re.search(r"[A-Za-z]", o["text"])
                                         for o in words)]
    if right:
        return min(right, key=lambda w: w["x0"])
    def next_column(w):
        # Under the label of the box beside this one ("19,500" under box 1, "1,640" under box 2 on a W-2): that box's
        return any(abs(o["top"] - label["top"]) <= 4 and label["x0"] < o["x0"] <= w["x0"] for o in others)

    below = [w for w in words if ok(w) and label["bottom"] - 1 <= w["top"] <= label["bottom"] + 30
             and label["x0"] - 20 <= w["x0"] <= label["x0"] + 220 and not claimed(w) and not next_column(w)]
    return min(below, key=lambda w: (w["top"] - label["bottom"], abs(w["x0"] - label["x0"]))) if below else None


def _field_words(path: str) -> dict[int, list[dict]]:
    """Values typed into a fillable PDF, as words at their fields' positions (page index -> words)."""
    try:
        from pypdf import PdfReader
    except ImportError:                                      # pragma: no cover - pypdf is a dependency
        return {}
    out: dict[int, list[dict]] = {}
    try:
        reader = PdfReader(path)
    except Exception:
        return {}
    for index, page in enumerate(reader.pages):
        height = float(page.mediabox.height)
        for annot in page.get("/Annots") or []:
            a = annot.get_object()
            if a.get("/Subtype") != "/Widget":
                continue
            value = a.get("/V")
            if value is None and "/Parent" in a:
                value = a["/Parent"].get_object().get("/V")
            if value is None or not str(value).strip() or str(value).startswith("/"):
                continue
            x0, y0, x1, y1 = (float(v) for v in a["/Rect"])
            out.setdefault(index, []).append({"text": str(value).strip(), "x0": min(x0, x1), "x1": max(x0, x1),
                                              "top": height - max(y0, y1), "bottom": height - min(y0, y1),
                                              "field": True})
    return out


def _text_under(words: list[dict], label: dict, others: list[dict], date: bool) -> dict | None:
    """The first line written in a label's box: a form field's value (the field may sit below a label that runs over
    two or three printed lines), else the printed words just under the label."""
    def taken(w):
        return any(abs(w["top"] - o["top"]) <= 3 and abs(w["x0"] - o["x0"]) < 4 for o in others)
    fields = [w for w in words if w.get("field") and label["top"] - 2 <= w["top"] <= label["bottom"] + 40
              and label["x0"] - 10 <= w["x0"] <= label["x0"] + 60 and not taken(w)]
    if fields:
        first = min(fields, key=lambda w: (w["top"], w["x0"]))
        text = str(first["text"]).splitlines()[0].strip()
    else:
        start, printed = label["bottom"], []
        while True:
            printed = [w for w in words if not w.get("field") and start - 1 < w["top"] <= start + 18
                       and label["x0"] - 10 <= w["x0"] <= label["x0"] + 60 and not taken(w)]
            if not printed:
                return None
            top = min(w["top"] for w in printed)                 # the first line; its leftmost word starts it
            first = min((w for w in printed if w["top"] - top <= 3), key=lambda w: w["x0"])
            rest = " ".join(w["text"] for w in sorted((w for w in words if abs(w["top"] - first["top"]) <= 3
                                                       and w["x0"] >= first["x0"]), key=lambda w: w["x0"]))
            if not _LABEL_CONTINUED.search(rest):
                break
            start = max(w["bottom"] for w in printed if w["top"] - top <= 3)    # the label's next line: skip it
        line = sorted([w for w in words if not w.get("field") and abs(w["top"] - first["top"]) <= 3
                       and w["x0"] >= first["x0"]], key=lambda w: w["x0"])
        kept = line[:1]
        for w in line[1:]:                                      # a wide gap ends the name: past it is another box
            if w["x0"] - kept[-1]["x1"] > 3 * max(first["bottom"] - first["top"], 1):
                break
            kept.append(w)
        text = " ".join(w["text"] for w in kept).strip()
    if not date:
        text = re.split(r",\s+\d", text)[0].strip()              # "Agency, 33 S State St": the name only
    if not text or (date and not _DATE.match(text)) or (not date and _AMOUNT.match(text)):
        return None
    return {**first, "text": text}


def _method(hit: dict) -> str:
    return "form_field" if hit.get("field") else "ocr" if hit.get("ocr") else "text"


def _code_under(words: list[dict], label: dict) -> dict | None:
    """A short code written in a label's box (Form 1099-R box 7): a form field's value, else the printed code below."""
    near = [w for w in words if label["top"] - 2 <= w["top"] <= label["bottom"] + 30
            and label["x0"] - 10 <= w["x0"] <= label["x0"] + 45 and _CODE.match(str(w["text"]).strip().upper())
            and not (abs(w["top"] - label["top"]) <= 3 and w["x0"] <= label["x0"] + 3)]   # the box number itself
    fields = [w for w in near if w.get("field")]
    found = fields or [w for w in near if w["top"] > label["bottom"] - 1]
    return min(found, key=lambda w: (w["top"], w["x0"])) if found else None


def _tick_words(path: str) -> dict[int, list[dict]]:
    """Ticked checkboxes of a fillable PDF, as an "X" word at the box's position (page index -> words)."""
    try:
        from pypdf import PdfReader
        reader = PdfReader(path)
    except Exception:
        return {}
    out: dict[int, list[dict]] = {}
    for index, page in enumerate(reader.pages):
        height = float(page.mediabox.height)
        for annot in page.get("/Annots") or []:
            a = annot.get_object()
            if a.get("/Subtype") != "/Widget" or a.get("/AS") in (None, "/Off"):
                continue
            x0, y0, x1, y1 = (float(v) for v in a["/Rect"])
            out.setdefault(index, []).append({"text": "X", "x0": min(x0, x1), "x1": max(x0, x1),
                                              "top": height - max(y0, y1), "bottom": height - min(y0, y1),
                                              "field": True})
    return out


def extract_codes_and_ticks(path: str, doc_type: str, typed: dict | None = None) -> dict[str, dict]:
    """A form's short codes and ticked boxes (CODE_LABELS, TICK_LABELS), field -> {value, quote, page, method}. A box
    that is not ticked gives nothing."""
    import pdfplumber
    codes, ticks = CODE_LABELS.get(doc_type, {}), TICK_LABELS.get(doc_type, {})
    if not codes and not ticks:
        return {}
    typed = _field_words(path) if typed is None else typed
    ticked = _tick_words(path) if ticks else {}
    found: dict[str, dict] = {}
    with pdfplumber.open(path) as pdf:
        for index, page in enumerate(pdf.pages):
            words = _page_words(path, page, index)
            lines = _lines(words)
            for field, label in codes.items():
                where = field not in found and _find_label(lines, label)
                hit = where and _code_under(words + typed.get(index, []), where)
                if hit:
                    found[field] = {"value": str(hit["text"]).strip().upper(), "quote": f"{where['text']} {hit['text']}",
                                    "page": index + 1, "method": _method(hit)}
            for field, label in ticks.items():
                where = field not in found and _find_label(lines, label)
                if not where:
                    continue
                marks = [w for w in words + ticked.get(index, []) if w["text"] in _TICKS
                         and where["x0"] - 15 <= w["x0"] <= where["x1"] + 25 and where["top"] - 6 <= w["top"] <= where["top"] + 40]
                if marks:
                    found[field] = {"value": True, "quote": f"{where['text']} box ticked", "page": index + 1,
                                    "method": _method(marks[0])}
    return found


def extract_text_fields(path: str, doc_type: str, typed: dict | None = None) -> dict[str, dict]:
    """The payer's name and (1099-B) the sale's description and dates, field -> {value, quote, page, method}."""
    import pdfplumber
    labels = TEXT_LABELS.get(doc_type, {})
    if not labels:
        return {}
    typed = _field_words(path) if typed is None else typed
    found: dict[str, dict] = {}
    with pdfplumber.open(path) as pdf:
        for index, page in enumerate(pdf.pages):
            words = _page_words(path, page, index) + typed.get(index, [])
            lines = _lines([w for w in words if not w.get("field")])
            places = {f: _find_label(lines, label) for f, label in labels.items() if f not in found}
            places = {f: where for f, where in places.items() if where}
            for field, where in places.items():
                hit = _text_under(words, where, [o for f, o in places.items() if f != field],
                                  field.startswith("date_"))
                if hit and not control_characters(hit["text"]):        # garbled text is not a name
                    found[field] = {"value": hit["text"], "quote": f"{where['text']} {hit['text']}",
                                    "page": index + 1, "method": _method(hit)}
    return found


def extract_boxes(path: str, doc_type: str) -> dict[str, dict]:
    """The values found under each box label, field -> {value, quote, page, method}, with the payer's name (and a
    1099-B's description and dates) as words."""
    import pdfplumber
    labels = BOX_LABELS.get(doc_type, {})
    if not labels:
        return {}
    found: dict[str, dict] = {}
    typed = _field_words(path)
    with pdfplumber.open(path) as pdf:
        for index, page in enumerate(pdf.pages):
            words = _page_words(path, page, index) + typed.get(index, [])
            lines = _lines([w for w in words if not w.get("field")])
            places = {field: _find_label(lines, label) for field, label in labels.items() if field not in found}
            places = {field: where for field, where in places.items() if where}
            for field, where in places.items():
                others = [o for f, o in places.items() if f != field]
                hit = _value_near(words, where, field in ID_FIELDS, others)
                if not hit:
                    continue
                value = hit["text"] if field in ID_FIELDS else _amount(hit["text"])
                found[field] = {"value": value, "quote": f"{where['text']} {hit['text']}", "page": index + 1,
                                "method": _method(hit)}
    for field, value in extract_text_fields(path, doc_type, typed).items():
        found.setdefault(field, value)
    for field, value in extract_codes_and_ticks(path, doc_type, typed).items():
        found.setdefault(field, value)
    return found


def redact(text: str, names: list[str] | None = None) -> str:
    """Social security numbers, EINs and the given names replaced by placeholders."""
    text = _SSN.sub("[SSN]", text)
    text = _EIN_ANY.sub("[EIN]", text)
    for name in sorted({n.strip() for n in (names or []) if n and len(n.strip()) > 1}, key=len, reverse=True):
        text = re.sub(re.escape(name), "[NAME]", text, flags=re.IGNORECASE)
    return text


def chunks(text: str, size: int = 6000) -> list[str]:
    """The text in pieces of at most `size` characters, split at line ends. Nothing is dropped."""
    pieces, current = [], ""
    for line in text.splitlines(keepends=True):
        while len(line) > size:
            if current:
                pieces.append(current)
                current = ""
            pieces.append(line[:size])
            line = line[size:]
        if len(current) + len(line) > size:
            pieces.append(current)
            current = ""
        current += line
    if current.strip():
        pieces.append(current)
    return pieces


def _quote_holds(quote: str, value: Any, text: str) -> bool:
    """The quote is in the text (whitespace and case aside) and shows the number."""
    q = " ".join(str(quote).split()).lower()
    if not q or q not in " ".join(text.split()).lower():
        return False
    if isinstance(value, (int, float)):
        digits = re.sub(r"\D", "", f"{abs(value):.2f}").rstrip("0").rstrip(".") or "0"
        whole = re.sub(r"\D", "", str(int(abs(value))))
        q_digits = re.sub(r"\D", "", q)
        return whole in q_digits or digits in q_digits
    return str(value).lower() in q


def model_proposals(text: str, doc_type: str, llm: Callable[[str, str], str], local: bool,
                    names: list[str] | None = None, wanted: list[str] | None = None) -> dict:
    """Values a model proposes, each with the words it quoted, kept only when the quote is in the (redacted) text.

    Returns {"proposed": {field: {value, quote, chunk}}, "chunks": n, "redacted": bool, "rejected": [field, ...]}.
    """
    sent = text if local else redact(text, names)
    pieces = chunks(sent)
    fields = ", ".join(wanted or list(BOX_LABELS.get(doc_type, {})) or ["any tax amounts"])
    system = ("You read US tax documents. Return only JSON: an object whose keys are field names and whose values are "
              '{"value": <number or text>, "quote": "<the exact words from the document the value comes from, '
              'including the number>"}. Leave out anything you cannot quote. No explanation.')
    proposed: dict[str, dict] = {}
    rejected: list[str] = []
    for n, piece in enumerate(pieces, 1):
        prompt = f"Document type: {doc_type}. Fields wanted: {fields}.\nPart {n} of {len(pieces)}:\n{piece}"
        try:
            reply = llm(system, prompt)
            data = json.loads(reply[reply.find("{"):reply.rfind("}") + 1])
        except Exception:
            continue
        for field, entry in data.items():
            if field in proposed or not isinstance(entry, dict) or entry.get("value") is None:
                continue
            if _quote_holds(entry.get("quote", ""), entry["value"], piece):
                proposed[field] = {"value": entry["value"], "quote": " ".join(str(entry["quote"]).split()), "chunk": n}
            else:
                rejected.append(field)
    return {"proposed": proposed, "chunks": len(pieces), "redacted": not local, "rejected": rejected}
