"""The official IRS Form 1040, line by line in whole dollars, and filled into the IRS's own fillable PDF.

`form_1040()` turns a calculated return (`calculate_full_return`) and its income items into the 1040 lines. Each line
carries where it came from: the documents and items behind it, or the form, schedule or worksheet that gives it. The
rounding follows the 1040 instructions ("Rounding off to whole dollars"): amounts are rounded to whole dollars, 50 cents
and over up; a line that adds several amounts adds them with cents and rounds the total; and the lines the form adds or
subtracts itself (1z, 9, 11a, 14, 15, 18, 21, 22, 24, 25d, 32, 33, 34, 37) are worked from the rounded lines, so the
form adds up as printed.

`fill_1040()` writes the lines and the taxpayer's details into the IRS fillable PDF for the tax year, bundled in
data/irs/. Its field names come from the IRS file itself: the 2025 map was made by matching each field's position to
the line printed beside it. A year without a bundled form (the IRS publishes the final 2026 form in December 2026) gets
an error from `fill_1040()`; `report.generate_1040_pdf` then falls back to the summary layout.
"""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

IRS_DIR = Path(__file__).parent / "data" / "irs"
_ROOT = "topmostSubform[0]."
FORM_FILES = {2025: "f1040_2025.pdf"}

# Line -> field, 2025 Form 1040 (Cat. No. 11320B). "topmostSubform[0]." is left off every name.
_P1, _P2 = "Page1[0].", "Page2[0]."
LINE_FIELDS = {2025: {
    "1a": _P1 + "f1_47[0]", "1b": _P1 + "f1_48[0]", "1c": _P1 + "f1_49[0]", "1d": _P1 + "f1_50[0]",
    "1e": _P1 + "f1_51[0]", "1f": _P1 + "f1_52[0]", "1g": _P1 + "f1_53[0]", "1h": _P1 + "f1_55[0]",
    "1z": _P1 + "f1_57[0]", "2a": _P1 + "f1_58[0]", "2b": _P1 + "f1_59[0]", "3a": _P1 + "f1_60[0]",
    "3b": _P1 + "f1_61[0]", "4a": _P1 + "f1_62[0]", "4b": _P1 + "f1_63[0]", "5a": _P1 + "f1_65[0]",
    "5b": _P1 + "f1_66[0]", "6a": _P1 + "f1_68[0]", "6b": _P1 + "f1_69[0]", "7a": _P1 + "f1_70[0]",
    "8": _P1 + "f1_72[0]", "9": _P1 + "f1_73[0]", "10": _P1 + "f1_74[0]", "11a": _P1 + "f1_75[0]",
    "11b": _P2 + "f2_01[0]", "12e": _P2 + "f2_02[0]", "13a": _P2 + "f2_03[0]", "13b": _P2 + "f2_04[0]",
    "14": _P2 + "f2_05[0]", "15": _P2 + "f2_06[0]", "16": _P2 + "f2_08[0]", "17": _P2 + "f2_09[0]",
    "18": _P2 + "f2_10[0]", "19": _P2 + "f2_11[0]", "20": _P2 + "f2_12[0]", "21": _P2 + "f2_13[0]",
    "22": _P2 + "f2_14[0]", "23": _P2 + "f2_15[0]", "24": _P2 + "f2_16[0]", "25a": _P2 + "f2_17[0]",
    "25b": _P2 + "f2_18[0]", "25c": _P2 + "f2_19[0]", "25d": _P2 + "f2_20[0]", "26": _P2 + "f2_21[0]",
    "27a": _P2 + "f2_23[0]", "28": _P2 + "f2_24[0]", "29": _P2 + "f2_25[0]", "30": _P2 + "f2_26[0]",
    "31": _P2 + "f2_27[0]", "32": _P2 + "f2_28[0]", "33": _P2 + "f2_29[0]", "34": _P2 + "f2_30[0]",
    "35a": _P2 + "f2_31[0]", "36": _P2 + "f2_34[0]", "37": _P2 + "f2_35[0]", "38": _P2 + "f2_36[0]",
}}
HEADER_FIELDS = {2025: {
    "first_name": _P1 + "f1_14[0]", "last_name": _P1 + "f1_15[0]", "ssn": _P1 + "f1_16[0]",
    "spouse_first_name": _P1 + "f1_17[0]", "spouse_last_name": _P1 + "f1_18[0]", "spouse_ssn": _P1 + "f1_19[0]",
    "address": _P1 + "Address_ReadOrder[0].f1_20[0]", "apt": _P1 + "Address_ReadOrder[0].f1_21[0]",
    "city": _P1 + "Address_ReadOrder[0].f1_22[0]", "state": _P1 + "Address_ReadOrder[0].f1_23[0]",
    "zip": _P1 + "Address_ReadOrder[0].f1_24[0]", "foreign_country": _P1 + "Address_ReadOrder[0].f1_25[0]",
    "foreign_province": _P1 + "Address_ReadOrder[0].f1_26[0]", "foreign_postal_code": _P1 + "Address_ReadOrder[0].f1_27[0]",
    "mfs_spouse_name": _P1 + "Checkbox_ReadOrder[0].f1_28[0]", "hoh_qss_child_name": _P1 + "f1_29[0]",
    "occupation": _P2 + "f2_40[0]", "spouse_occupation": _P2 + "f2_42[0]", "phone": _P2 + "f2_44[0]",
    "email": _P2 + "f2_45[0]",
}}
# Check boxes: field -> the "on" state. Filing status is one group with five states.
FILING_STATUS_STATES = {"single": "/1", "married_filing_jointly": "/2", "married_filing_separately": "/3",
                        "head_of_household": "/4", "qualifying_surviving_spouse": "/5"}
CHECKBOXES = {2025: {
    "filing_status_1_3": _P1 + "Checkbox_ReadOrder[0].c1_8[0]",   # states /1 /2 /3 (with c1_8[1], c1_8[2])
    "filing_status_4_5": _P1 + "c1_8[0]",                         # states /4 /5 (with c1_8[1])
    "digital_assets": _P1 + "c1_10[0]",                           # /1 Yes, /2 No (with c1_10[1])
    "you_dependent": _P2 + "c2_1[0]", "spouse_dependent": _P2 + "c2_2[0]",
    "born_before": _P2 + "c2_5[0]", "blind": _P2 + "c2_6[0]",
    "spouse_born_before": _P2 + "c2_7[0]", "spouse_blind": _P2 + "c2_8[0]",
    "more_than_four_dependents": _P1 + "Dependents_ReadOrder[0].c1_11[0]",
}}
# Dependents: one column each, four columns. [first name, last name, SSN, relationship] text fields, then the boxes.
_DEP = _P1 + "Table_Dependents[0]."
DEPENDENT_FIELDS = {2025: [
    {"first_name": _DEP + f"Row1[0].f1_{31 + i}[0]", "last_name": _DEP + f"Row2[0].f1_{35 + i}[0]",
     "ssn": _DEP + f"Row3[0].f1_{39 + i}[0]", "relationship": _DEP + f"Row4[0].f1_{43 + i}[0]",
     "lived_with_you": _DEP + f"Row5[0].Dependent{i + 1}[0].c1_{12 + 2 * i}[0]",
     "in_us": _DEP + f"Row5[0].Dependent{i + 1}[0].c1_{13 + 2 * i}[0]",
     "student": _DEP + f"Row6[0].Dependent{i + 1}[0].c1_{20 + 2 * i}[0]",
     "disabled": _DEP + f"Row6[0].Dependent{i + 1}[0].c1_{21 + 2 * i}[0]",
     "credit": _DEP + f"Row7[0].Dependent{i + 1}[0].c1_{28 + i}[0]"}       # /1 child tax credit, /2 other dependents
    for i in range(4)
]}

# Where an income item goes. Anything else is Schedule 1 "other income" (line 8z) and so line 8.
ITEM_LINES = {"wages": "1a", "interest": "2b", "dividends": "3b", "qualified_dividends": "3a",
              "retirement": "4b", "pension": "5b", "social_security": "6b", "capital_gains": "7a"}
NOT_ON_THE_FORM = ("social_security_wages", "medicare_wages", "capital_gain_distributions")   # flow through other forms


def dollars(amount) -> int:
    """Whole dollars, 50 cents and over rounded up (1040 instructions)."""
    return int(Decimal(str(amount or 0)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _item_source(item: dict) -> str:
    doc = item.get("source_doc_id")
    text = item.get("description") or item.get("type", "")
    return f"{text} ({doc})" if doc else text


def form_1040(result: dict, income_items: list[dict], document_types: dict | None = None) -> dict:
    """The Form 1040 lines of a calculated return, in whole dollars, each with its sources.

    document_types maps a source_doc_id to its document type ("w2", "1099_int", ...), so that withholding goes to the
    right line (25a W-2, 25b 1099, 25c other). Withholding with no known document goes on 25a.
    """
    document_types = document_types or {}
    lines: dict[str, dict] = {}
    to_complete: list[str] = []

    def put(line, amount, sources, rounded=False):
        value = int(amount) if rounded else dollars(amount)
        if value or line in ("9", "11a", "11b", "15", "24", "33"):
            lines[line] = {"amount": value, "from": sources if isinstance(sources, list) else [sources]}
        return value

    def amount(line):
        return lines.get(line, {}).get("amount", 0)

    # Income items by line, cents kept until each line's total is rounded
    by_line: dict[str, list[dict]] = {}
    from .ingest import is_payment
    for item in income_items:
        kind = item.get("type", "")
        if is_payment(item) or kind in NOT_ON_THE_FORM:
            continue
        by_line.setdefault(ITEM_LINES.get(kind, "8"), []).append(item)
    for line in ("1a", "2b", "3a", "3b", "4b", "5b", "6b"):
        if by_line.get(line):
            put(line, sum(i.get("amount", 0) for i in by_line[line]), [_item_source(i) for i in by_line[line]])
    if by_line.get("6b"):
        put("6a", sum(i.get("amount", 0) for i in by_line["6b"]), "Forms SSA-1099, box 5")
        to_complete.append("Line 6b: the taxable part of social security benefits (Social Security Benefits Worksheet) "
                           "is not computed; the full benefit is shown as taxable.")
    put("1z", amount("1a"), "Line 1a (lines 1b to 1h are not used)", rounded=True)

    capital = result.get("capital_gains") or {}
    seven = capital.get("schedule_d_line", 0) + sum(i.get("amount", 0) for i in by_line.get("7a", []))
    put("7a", seven, ["Schedule D, line 16 (or line 21 for a loss)"] + [_item_source(i) for i in by_line.get("7a", [])])

    # Line 8, Schedule 1 line 10: business income (Schedule C and 1099-NEC), rental, unemployment and other income
    schedule_c = (result.get("self_employment") or {}).get("net_profit", 0)
    rental = result.get("rental_net", 0)
    other = sum(i.get("amount", 0) for i in by_line.get("8", []))
    put("8", schedule_c + rental + other, ["Schedule 1, line 10"] + (["Schedule C, line 31"] if schedule_c else [])
        + (["Schedule E, line 26"] if rental else []) + [_item_source(i) for i in by_line.get("8", [])])

    put("9", sum(amount(l) for l in ("1z", "2b", "3b", "4b", "5b", "6b", "7a", "8")),
        "Lines 1z, 2b, 3b, 4b, 5b, 6b, 7a and 8", rounded=True)
    put("10", result.get("above_the_line", 0), "Schedule 1, line 26")
    put("11a", amount("9") - amount("10"), "Line 9 minus line 10", rounded=True)
    put("11b", amount("11a"), "Line 11a", rounded=True)

    itemized = result.get("itemized_deduction") or 0
    put("12e", itemized or result.get("standard_deduction", 0),
        "Schedule A, line 17" if itemized else "Standard deduction (1040 instructions, line 12)")
    put("13a", (result.get("qbi") or {}).get("deduction", 0), "Form 8995, line 15")
    put("13b", (result.get("schedule_1a") or {}).get("total", 0), "Schedule 1-A, line 38")
    put("14", amount("12e") + amount("13a") + amount("13b"), "Lines 12e, 13a and 13b", rounded=True)
    put("15", max(0, amount("11b") - amount("14")), "Line 11b minus line 14", rounded=True)

    worksheet = result.get("capital_gain_tax_worksheet")
    put("16", result.get("federal_tax", 0),
        "Qualified Dividends and Capital Gain Tax Worksheet" if worksheet and worksheet.get("tax") is not None
        and (capital.get("net_capital_gain") or result.get("qualified_dividends"))
        else "Tax Table" if result.get("taxable_income", 0) < 100000 else "Tax Computation Worksheet")
    ptc = result.get("premium_tax_credit") or {}
    amt = (result.get("amt") or {}).get("amt", 0)
    # Schedule 2 line 3: line 1z (excess advance premium tax credit, line 1a) plus line 2 (AMT), each rounded
    put("17", dollars(ptc.get("repayment", 0)) + dollars(amt),
        ["Schedule 2, line 3"] + (["Form 8962, line 29"] if ptc.get("repayment") else [])
        + (["Form 6251, line 11"] if amt else []), rounded=True)
    put("18", amount("16") + amount("17"), "Lines 16 and 17", rounded=True)

    credits = result.get("credits") or {}
    put("19", credits.get("nonrefundable_child_credits", 0), "Schedule 8812, line 14")
    put("20", credits.get("other_nonrefundable", 0), "Schedule 3, line 8")
    put("21", amount("19") + amount("20"), "Lines 19 and 20", rounded=True)
    put("22", max(0, amount("18") - amount("21")), "Line 18 minus line 21", rounded=True)
    other_taxes = [(result.get("self_employment_tax", 0), "Schedule SE, line 12"),
                   (result.get("additional_medicare", 0), "Form 8959, line 18"),
                   (result.get("niit", 0), "Form 8960, line 17")]
    put("23", sum(dollars(v) for v, _ in other_taxes),
        ["Schedule 2, line 21"] + [s for v, s in other_taxes if v], rounded=True)
    put("24", amount("22") + amount("23"), "Lines 22 and 23", rounded=True)

    # Payments: withholding by the form that reported it, then estimated payments
    withheld = {"25a": [], "25b": [], "25c": []}
    for item in income_items:
        if item.get("type") != "withholding":
            continue
        kind = str(document_types.get(item.get("source_doc_id"), "w2")).lower()
        withheld["25a" if kind in ("w2", "w-2") else "25b" if kind.startswith("1099") else "25c"].append(item)
    for line, items in withheld.items():
        if items:
            put(line, sum(i.get("amount", 0) for i in items), [_item_source(i) for i in items])
    put("25d", amount("25a") + amount("25b") + amount("25c"), "Lines 25a to 25c", rounded=True)
    estimated = [i for i in income_items if i.get("type") == "estimated_payment"]
    if estimated:
        put("26", sum(i.get("amount", 0) for i in estimated), [_item_source(i) for i in estimated])
    put("27a", credits.get("earned_income_credit", 0), "Schedule EIC / EIC Worksheet")
    put("28", credits.get("additional_child_tax_credit", 0), "Schedule 8812, line 27")
    put("29", (credits.get("education") or {}).get("aotc_refundable", 0), "Form 8863, line 8")
    put("31", ptc.get("net_premium_tax_credit", 0), ["Schedule 3, line 15", "Form 8962, line 26"])
    put("32", sum(amount(l) for l in ("27a", "28", "29", "30", "31")), "Lines 27a, 28, 29, 30 and 31", rounded=True)
    put("33", amount("25d") + amount("26") + amount("32"), "Lines 25d, 26 and 32", rounded=True)
    if amount("33") > amount("24"):
        put("34", amount("33") - amount("24"), "Line 33 minus line 24", rounded=True)
        put("35a", amount("34"), "Line 34 (all refunded; nothing applied to next year's estimated tax)", rounded=True)
    elif amount("24") > amount("33"):
        put("37", amount("24") - amount("33"), "Line 24 minus line 33", rounded=True)

    # The calculator's figures with cents, for the reviewer: the form's own arithmetic may differ by a dollar or two.
    unrounded = {"9": result.get("total_income"), "11a": result.get("agi"), "15": result.get("taxable_income"),
                 "24": result.get("total_tax"), "33": result.get("total_payments")}
    return {"form": "1040", "tax_year": result.get("tax_year"), "filing_status": result.get("filing_status"),
            "lines": lines, "unrounded": unrounded, "to_complete": to_complete}


def available_years() -> list[int]:
    return sorted(y for y, name in FORM_FILES.items() if (IRS_DIR / name).exists())


def fill_1040(form: dict, header: dict | None, output_path: str) -> dict:
    """Fill the IRS fillable Form 1040 for the form's tax year and write it to output_path.

    header holds the taxpayer's details: first_name, last_name, ssn, spouse_first_name, spouse_last_name, spouse_ssn,
    address, apt, city, state, zip, foreign_country, foreign_province, foreign_postal_code, occupation,
    spouse_occupation, phone, email, digital_assets (True, False or None), born_before_1961, blind,
    spouse_born_before_1961, spouse_blind, you_dependent, spouse_dependent, and dependents: a list of dicts with
    first_name, last_name, ssn, relationship, lived_with_you, in_us, student, disabled, credit ("ctc" or "odc").

    Returns what still has to be done by hand before filing (unanswered questions, missing SSNs, the signature).
    """
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import NameObject, BooleanObject

    year = form.get("tax_year")
    if year not in available_years():
        raise ValueError(f"The IRS Form 1040 for {year} is not bundled (bundled: {available_years()}).")
    header = dict(header or {})
    to_complete = list(form.get("to_complete", []))

    texts: dict[str, str] = {}
    for line, entry in form["lines"].items():
        field = LINE_FIELDS[year].get(line)
        if field and entry["amount"]:
            texts[field] = f"{entry['amount']:,}"
    for key, field in HEADER_FIELDS[year].items():
        value = header.get(key)
        if value:
            texts[field] = "".join(ch for ch in str(value) if ch.isdigit()) if key.endswith("ssn") else str(value)

    states: dict[str, str] = {}
    status_state = FILING_STATUS_STATES.get(form.get("filing_status", ""))
    if status_state:
        group = "filing_status_1_3" if status_state in ("/1", "/2", "/3") else "filing_status_4_5"
        states[CHECKBOXES[year][group]] = status_state
    if header.get("digital_assets") is None:
        to_complete.append("Digital assets question (page 1): answer Yes or No.")
    else:
        states[CHECKBOXES[year]["digital_assets"]] = "/1" if header["digital_assets"] else "/2"
    for key, box in (("born_before_1961", "born_before"), ("blind", "blind"), ("you_dependent", "you_dependent"),
                     ("spouse_born_before_1961", "spouse_born_before"), ("spouse_blind", "spouse_blind"),
                     ("spouse_dependent", "spouse_dependent")):
        if header.get(key):
            states[CHECKBOXES[year][box]] = "/1"

    dependents = header.get("dependents") or []
    for dep, fields in zip(dependents, DEPENDENT_FIELDS[year]):
        for key in ("first_name", "last_name", "relationship"):
            if dep.get(key):
                texts[fields[key]] = str(dep[key])
        if dep.get("ssn"):
            texts[fields["ssn"]] = "".join(ch for ch in str(dep["ssn"]) if ch.isdigit())
        else:
            to_complete.append(f"SSN for dependent {dep.get('first_name', '')}".strip() + ".")
        for key in ("lived_with_you", "in_us", "student", "disabled"):
            if dep.get(key):
                states[fields[key]] = "/1"
        if dep.get("credit") in ("ctc", "odc"):
            states[fields["credit"]] = "/1" if dep["credit"] == "ctc" else "/2"
    if len(dependents) > 4:
        states[CHECKBOXES[year]["more_than_four_dependents"]] = "/1"
        to_complete.append("More than four dependents: attach a statement listing the others.")
    if not header.get("ssn"):
        to_complete.append("Your social security number (page 1).")
    if form.get("filing_status") == "married_filing_jointly" and not header.get("spouse_ssn"):
        to_complete.append("Spouse's social security number (page 1).")
    to_complete.append("Sign and date the return (page 2).")

    reader = PdfReader(str(IRS_DIR / FORM_FILES[year]))
    writer = PdfWriter(clone_from=reader)
    acro = writer._root_object["/AcroForm"]
    if "/XFA" in acro:
        del acro["/XFA"]                     # the XFA copy would hide the filled AcroForm values in some viewers
    acro[NameObject("/NeedAppearances")] = BooleanObject(True)

    filled = set()
    for page in writer.pages:
        page_texts = {}
        for annot in page.get("/Annots") or []:
            widget = annot.get_object()
            if widget.get("/Subtype") != "/Widget":
                continue
            name = _qualified(widget)
            if name in texts:
                page_texts[_ROOT + name] = texts[name]
                filled.add(name)
            key, wanted = _group_state(name, states)
            if wanted is not None:
                # Each box is its own field with one "on" state; the boxes of one question share a name up to [n].
                on = [str(k) for k in (widget.get("/AP") or {}).get("/N", {}).keys() if k != "/Off"]
                value = NameObject(wanted if wanted in on else "/Off")
                widget[NameObject("/AS")] = value
                widget[NameObject("/V")] = value
                if wanted in on:
                    filled.add(key)
        if page_texts:
            writer.update_page_form_field_values(page, page_texts, auto_regenerate=False)
    missing = (set(texts) | set(states)) - filled
    if missing:
        raise ValueError(f"Fields not found in the IRS form: {sorted(missing)}")
    with open(output_path, "wb") as out:
        writer.write(out)
    return {"path": output_path, "to_complete": to_complete}


def _qualified(widget) -> str:
    names, node = [], widget
    while node is not None:
        if "/T" in node:
            names.append(str(node["/T"]))
        node = node["/Parent"].get_object() if "/Parent" in node else None
    return ".".join(reversed(names)).removeprefix(_ROOT)


def _group_state(name: str, states: dict) -> tuple[str | None, str | None]:
    """The question and state wanted for a check box widget. The boxes of one question share a name up to the last
    [n] (c1_8[0], c1_8[1]); states is keyed by the first box's name."""
    base = name.rsplit("[", 1)[0]
    for key, state in states.items():
        if key.rsplit("[", 1)[0] == base:
            return key, state
    return None, None
