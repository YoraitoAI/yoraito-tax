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

# Schedules 1, 2 and 3 (2025): the IRS file, the root of its field names, line -> field, and the header fields.
SCHEDULE_ORDER = ["schedule_1", "schedule_2", "schedule_3"]          # attachment sequence 01, 02, 03
SCHEDULE_FILES = {"schedule_1": {2025: "f1040s1_2025.pdf"}, "schedule_2": {2025: "f1040s2_2025.pdf"},
                  "schedule_3": {2025: "f1040s3_2025.pdf"}}
SCHEDULE_ROOTS = {"schedule_1": "topmostSubform[0].", "schedule_2": "form1[0].", "schedule_3": "topmostSubform[0]."}
SCHEDULE_PREFIX = {"schedule_1": "Schedule1_", "schedule_2": "Schedule2_", "schedule_3": "Schedule3_"}
SCHEDULE_FIELDS = {
    "schedule_1": {2025: {
        "name": _P1 + "f1_01[0]", "ssn": _P1 + "f1_02[0]",
        "lines": {"1": _P1 + "f1_04[0]", "2a": _P1 + "f1_05[0]", "3": _P1 + "f1_07[0]", "4": _P1 + "f1_08[0]",
                  "5": _P1 + "f1_09[0]", "6": _P1 + "f1_10[0]", "7": _P1 + "f1_12[0]", "8z": _P1 + "f1_36[0]",
                  "9": _P1 + "f1_37[0]", "10": _P1 + "f1_38[0]", "11": _P2 + "f2_01[0]", "12": _P2 + "f2_02[0]",
                  "13": _P2 + "f2_03[0]", "14": _P2 + "f2_04[0]", "15": _P2 + "f2_05[0]", "16": _P2 + "f2_06[0]",
                  "17": _P2 + "f2_07[0]", "18": _P2 + "f2_08[0]", "19a": _P2 + "f2_09[0]", "20": _P2 + "f2_12[0]",
                  "21": _P2 + "f2_13[0]", "23": _P2 + "f2_15[0]", "24z": _P2 + "f2_28[0]", "25": _P2 + "f2_29[0]",
                  "26": _P2 + "f2_30[0]"},
        "descriptions": {"8z": _P1 + "Line8z_ReadOrder[0].f1_35[0]", "24z": _P2 + "Line24z_ReadOrder[0].f2_27[0]"},
    }},
    "schedule_2": {2025: {
        "name": _P1 + "f1_01[0]", "ssn": _P1 + "f1_02[0]",
        "lines": {"1a": _P1 + "Line1a_ReadOrder[0].f1_03[0]", "1z": _P1 + "f1_11[0]", "2": _P1 + "f1_12[0]",
                  "3": _P1 + "f1_13[0]", "4": _P1 + "f1_15[0]", "7": _P1 + "f1_18[0]", "8": _P1 + "f1_19[0]",
                  "9": _P1 + "f1_20[0]", "11": _P1 + "f1_22[0]", "12": _P1 + "f1_23[0]", "18": _P2 + "f2_21[0]",
                  "21": _P2 + "f2_24[0]"},
        "descriptions": {},
    }},
    "schedule_3": {2025: {
        "name": _P1 + "f1_01[0]", "ssn": _P1 + "f1_02[0]",
        "lines": {"1": _P1 + "f1_03[0]", "2": _P1 + "f1_04[0]", "3": _P1 + "f1_05[0]", "4": _P1 + "f1_06[0]",
                  "5a": _P1 + "f1_07[0]", "5b": _P1 + "f1_08[0]", "6z": _P1 + "f1_23[0]", "7": _P1 + "f1_24[0]",
                  "8": _P1 + "f1_25[0]", "9": _P1 + "f1_26[0]", "10": _P1 + "f1_27[0]", "11": _P1 + "f1_28[0]",
                  "12": _P1 + "f1_29[0]", "13z": _P1 + "f1_35[0]", "14": _P1 + "f1_36[0]", "15": _P1 + "f1_37[0]"},
        # the IRS file names this page 1 field f2_22
        "descriptions": {"6z": _P1 + "Line6z_ReadOrder[0].f2_22[0]"},
    }},
}

# Where an income item goes. Anything else is Schedule 1 "other income" (line 8z) and so line 8.
ITEM_LINES = {"wages": "1a", "interest": "2b", "dividends": "3b", "qualified_dividends": "3a",
              "retirement": "4b", "pension": "5b", "social_security": "6b", "capital_gains": "7a"}
NOT_ON_THE_FORM = ("social_security_wages", "medicare_wages", "capital_gain_distributions")   # flow through other forms
SCHEDULE_1_ITEM_LINES = {"self_employment": "3", "unemployment": "7"}   # 1099-NEC is Schedule C income


def dollars(amount) -> int:
    """Whole dollars, 50 cents and over rounded up (1040 instructions)."""
    return int(Decimal(str(amount or 0)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _item_source(item: dict) -> str:
    doc = item.get("source_doc_id")
    text = item.get("description") or item.get("type", "")
    return f"{text} ({doc})" if doc else text


class _Lines:
    """Lines of one form: whole dollars with sources. A line the form adds up itself is given already rounded."""

    def __init__(self, keep=()):
        self.lines: dict[str, dict] = {}
        self.keep = keep

    def put(self, line, amount, sources, rounded=False):
        value = int(amount) if rounded else dollars(amount)
        if value or line in self.keep:
            self.lines[line] = {"amount": value, "from": sources if isinstance(sources, list) else [sources]}
        return value

    def __call__(self, line):
        return self.lines.get(line, {}).get("amount", 0)


def _items_by_line(income_items: list[dict]) -> dict[str, list[dict]]:
    from .ingest import is_payment
    by_line: dict[str, list[dict]] = {}
    for item in income_items:
        kind = item.get("type", "")
        if is_payment(item) or kind in NOT_ON_THE_FORM:
            continue
        by_line.setdefault(ITEM_LINES.get(kind) or SCHEDULE_1_ITEM_LINES.get(kind, "8z"), []).append(item)
    return by_line


def schedule_1(result: dict, income_items: list[dict]) -> dict:
    """Schedule 1: additional income (Part I, total on line 10 -> 1040 line 8) and adjustments (Part II, total on line
    26 -> 1040 line 10)."""
    by_line = _items_by_line(income_items)
    s = _Lines()
    schedule_c = (result.get("self_employment") or {}).get("net_profit", 0)
    nec = by_line.get("3", [])
    s.put("3", schedule_c + sum(i.get("amount", 0) for i in nec),
          (["Schedule C, line 31"] if schedule_c else []) + [_item_source(i) for i in nec])
    s.put("5", result.get("rental_net", 0), "Schedule E, line 26")
    s.put("7", sum(i.get("amount", 0) for i in by_line.get("7", [])), [_item_source(i) for i in by_line.get("7", [])])
    other = by_line.get("8z", [])
    s.put("8z", sum(i.get("amount", 0) for i in other), [_item_source(i) for i in other])
    s.put("9", s("8z"), "Lines 8a through 8z", rounded=True)
    s.put("10", sum(s(l) for l in ("1", "2a", "3", "4", "5", "6", "7", "9")), "Lines 1 through 7 and 9", rounded=True)
    atl = result.get("schedule_1") or {}
    for line, key, source in (("11", "educator_expenses", "Educator expenses"),
                              ("13", "hsa", "Form 8889, line 13"),
                              ("14", "moving_expenses", "Form 3903, line 5"),
                              ("15", "se_tax_deduction", "Schedule SE, line 13"),
                              ("17", "se_health_insurance", "Self-employed health insurance (Form 7206)"),
                              ("19a", "alimony_paid", "Alimony paid (divorce or separation before 2019)"),
                              ("20", "ira", "IRA Deduction Worksheet"),
                              ("21", "student_loan_interest", "Student Loan Interest Deduction Worksheet")):
        s.put(line, atl.get(key, 0), source)
    s.put("26", sum(s(l) for l in ("11", "12", "13", "14", "15", "16", "17", "18", "19a", "20", "21", "23", "25")),
          "Lines 11 through 23 and 25", rounded=True)
    descriptions = {"8z": "; ".join(sorted({(i.get("description") or i.get("type", "")) for i in other}))[:120]} if other else {}
    notes = []
    if atl.get("ira_phaseout_not_applied"):
        notes.append("Schedule 1 line 20: the IRA deduction phase-out for someone covered by a workplace plan is not "
                     "applied; check the IRA Deduction Worksheet.")
    return {"form": "schedule_1", "lines": s.lines, "descriptions": descriptions, "to_complete": notes}


def schedule_2(result: dict) -> dict:
    """Schedule 2: additional taxes (Part I, line 3 -> 1040 line 17) and other taxes (Part II, line 21 -> line 23)."""
    s = _Lines()
    ptc = result.get("premium_tax_credit") or {}
    s.put("1a", ptc.get("repayment", 0), "Form 8962, line 29")
    s.put("1z", s("1a"), "Lines 1a through 1y", rounded=True)
    s.put("2", (result.get("amt") or {}).get("amt", 0), "Form 6251, line 11")
    s.put("3", s("1z") + s("2"), "Lines 1z and 2", rounded=True)
    s.put("4", result.get("self_employment_tax", 0), "Schedule SE, line 12")
    s.put("11", result.get("additional_medicare", 0), "Form 8959, line 18")
    s.put("12", result.get("niit", 0), "Form 8960, line 17")
    s.put("21", sum(s(l) for l in ("4", "7", "8", "9", "10", "11", "12", "13", "14", "15", "16", "18", "19")),
          "Lines 4, 7 through 16, 18 and 19", rounded=True)
    return {"form": "schedule_2", "lines": s.lines, "descriptions": {}, "to_complete": []}


def schedule_3(result: dict) -> dict:
    """Schedule 3: nonrefundable credits (Part I, line 8 -> 1040 line 20) and other payments and refundable credits
    (Part II, line 15 -> 1040 line 31). The calculator limits the nonrefundable credits together to the tax on line 18;
    the limited total is shown in the order the credit forms take it: education, then Saver's, then credits given."""
    s = _Lines()
    credits = result.get("credits") or {}
    room = credits.get("other_nonrefundable", 0)
    education = min(room, (credits.get("education") or {}).get("nonrefundable", 0))
    savers = min(room - education, credits.get("savers_credit", 0))
    given = room - education - savers
    s.put("3", education, "Form 8863, line 19")
    s.put("4", savers, "Form 8880, line 12")
    s.put("6z", given, "Other nonrefundable credits entered on the return")
    s.put("7", s("6z"), "Lines 6a through 6z", rounded=True)
    s.put("8", sum(s(l) for l in ("1", "2", "3", "4", "5a", "5b", "7")), "Lines 1 through 4, 5a, 5b and 7", rounded=True)
    s.put("9", (result.get("premium_tax_credit") or {}).get("net_premium_tax_credit", 0), "Form 8962, line 26")
    s.put("15", sum(s(l) for l in ("9", "10", "11", "12", "14")), "Lines 9 through 12 and 14", rounded=True)
    descriptions = {"6z": "Other credits"} if s("6z") else {}
    return {"form": "schedule_3", "lines": s.lines, "descriptions": descriptions, "to_complete": []}


def form_1040(result: dict, income_items: list[dict], document_types: dict | None = None) -> dict:
    """The Form 1040 lines of a calculated return, in whole dollars, each with its sources, and the schedules it needs.

    document_types maps a source_doc_id to its document type ("w2", "1099_int", ...), so that withholding goes to the
    right line (25a W-2, 25b 1099, 25c other). Withholding with no known document goes on 25a. Lines 8, 10, 17, 20, 23
    and 31 are the totals of Schedules 1, 2 and 3, so the 1040 and its schedules always agree.
    """
    document_types = document_types or {}
    f = _Lines(keep=("9", "11a", "11b", "15", "24", "33"))
    to_complete: list[str] = []
    s1, s2, s3 = schedule_1(result, income_items), schedule_2(result), schedule_3(result)
    total = lambda schedule, line: schedule["lines"].get(line, {}).get("amount", 0)

    by_line = _items_by_line(income_items)
    for line in ("1a", "2b", "3a", "3b", "4b", "5b", "6b"):
        if by_line.get(line):
            f.put(line, sum(i.get("amount", 0) for i in by_line[line]), [_item_source(i) for i in by_line[line]])
    if by_line.get("6b"):
        f.put("6a", sum(i.get("amount", 0) for i in by_line["6b"]), "Forms SSA-1099, box 5")
        to_complete.append("Line 6b: the taxable part of social security benefits (Social Security Benefits Worksheet) "
                           "is not computed; the full benefit is shown as taxable.")
    f.put("1z", f("1a"), "Line 1a (lines 1b to 1h are not used)", rounded=True)

    capital = result.get("capital_gains") or {}
    seven = capital.get("schedule_d_line", 0) + sum(i.get("amount", 0) for i in by_line.get("7a", []))
    f.put("7a", seven, ["Schedule D, line 16 (or line 21 for a loss)"] + [_item_source(i) for i in by_line.get("7a", [])])
    f.put("8", total(s1, "10"), "Schedule 1, line 10", rounded=True)
    f.put("9", sum(f(l) for l in ("1z", "2b", "3b", "4b", "5b", "6b", "7a", "8")),
          "Lines 1z, 2b, 3b, 4b, 5b, 6b, 7a and 8", rounded=True)
    f.put("10", total(s1, "26"), "Schedule 1, line 26", rounded=True)
    f.put("11a", f("9") - f("10"), "Line 9 minus line 10", rounded=True)
    f.put("11b", f("11a"), "Line 11a", rounded=True)

    itemized = result.get("itemized_deduction") or 0
    f.put("12e", itemized or result.get("standard_deduction", 0),
          "Schedule A, line 17" if itemized else "Standard deduction (1040 instructions, line 12)")
    f.put("13a", (result.get("qbi") or {}).get("deduction", 0), "Form 8995, line 15")
    f.put("13b", (result.get("schedule_1a") or {}).get("total", 0), "Schedule 1-A, line 38")
    f.put("14", f("12e") + f("13a") + f("13b"), "Lines 12e, 13a and 13b", rounded=True)
    f.put("15", max(0, f("11b") - f("14")), "Line 11b minus line 14", rounded=True)

    worksheet = result.get("capital_gain_tax_worksheet")
    f.put("16", result.get("federal_tax", 0),
          "Qualified Dividends and Capital Gain Tax Worksheet" if worksheet and worksheet.get("tax") is not None
          and (capital.get("net_capital_gain") or result.get("qualified_dividends"))
          else "Tax Table" if result.get("taxable_income", 0) < 100000 else "Tax Computation Worksheet")
    f.put("17", total(s2, "3"), "Schedule 2, line 3", rounded=True)
    f.put("18", f("16") + f("17"), "Lines 16 and 17", rounded=True)

    credits = result.get("credits") or {}
    f.put("19", credits.get("nonrefundable_child_credits", 0), "Schedule 8812, line 14")
    f.put("20", total(s3, "8"), "Schedule 3, line 8", rounded=True)
    f.put("21", f("19") + f("20"), "Lines 19 and 20", rounded=True)
    f.put("22", max(0, f("18") - f("21")), "Line 18 minus line 21", rounded=True)
    f.put("23", total(s2, "21"), "Schedule 2, line 21", rounded=True)
    f.put("24", f("22") + f("23"), "Lines 22 and 23", rounded=True)

    # Payments: withholding by the form that reported it, then estimated payments
    withheld = {"25a": [], "25b": [], "25c": []}
    for item in income_items:
        if item.get("type") != "withholding":
            continue
        kind = str(document_types.get(item.get("source_doc_id"), "w2")).lower()
        withheld["25a" if kind in ("w2", "w-2") else "25b" if kind.startswith("1099") else "25c"].append(item)
    for line, items in withheld.items():
        if items:
            f.put(line, sum(i.get("amount", 0) for i in items), [_item_source(i) for i in items])
    f.put("25d", f("25a") + f("25b") + f("25c"), "Lines 25a to 25c", rounded=True)
    estimated = [i for i in income_items if i.get("type") == "estimated_payment"]
    if estimated:
        f.put("26", sum(i.get("amount", 0) for i in estimated), [_item_source(i) for i in estimated])
    f.put("27a", credits.get("earned_income_credit", 0), "Schedule EIC / EIC Worksheet")
    f.put("28", credits.get("additional_child_tax_credit", 0), "Schedule 8812, line 27")
    f.put("29", (credits.get("education") or {}).get("aotc_refundable", 0), "Form 8863, line 8")
    f.put("31", total(s3, "15"), "Schedule 3, line 15", rounded=True)
    f.put("32", sum(f(l) for l in ("27a", "28", "29", "30", "31")), "Lines 27a, 28, 29, 30 and 31", rounded=True)
    f.put("33", f("25d") + f("26") + f("32"), "Lines 25d, 26 and 32", rounded=True)
    if f("33") > f("24"):
        f.put("34", f("33") - f("24"), "Line 33 minus line 24", rounded=True)
        f.put("35a", f("34"), "Line 34 (all refunded; nothing applied to next year's estimated tax)", rounded=True)
    elif f("24") > f("33"):
        f.put("37", f("24") - f("33"), "Line 24 minus line 33", rounded=True)

    schedules = {s["form"]: s for s in (s1, s2, s3) if any(e["amount"] for e in s["lines"].values())}
    for schedule in schedules.values():
        to_complete.extend(schedule["to_complete"])
    # The calculator's figures with cents, for the reviewer: the form's own arithmetic may differ by a dollar or two.
    unrounded = {"9": result.get("total_income"), "11a": result.get("agi"), "15": result.get("taxable_income"),
                 "24": result.get("total_tax"), "33": result.get("total_payments")}
    return {"form": "1040", "tax_year": result.get("tax_year"), "filing_status": result.get("filing_status"),
            "lines": f.lines, "schedules": schedules, "unrounded": unrounded, "to_complete": to_complete}


def available_years() -> list[int]:
    return sorted(y for y, name in FORM_FILES.items() if (IRS_DIR / name).exists())


def fill_1040(form: dict, header: dict | None, output_path: str) -> dict:
    """Fill the IRS fillable Form 1040 for the form's tax year, with the schedules it needs behind it in attachment
    order, and write the return to output_path as one PDF.

    header holds the taxpayer's details: first_name, last_name, ssn, spouse_first_name, spouse_last_name, spouse_ssn,
    address, apt, city, state, zip, foreign_country, foreign_province, foreign_postal_code, occupation,
    spouse_occupation, phone, email, digital_assets (True, False or None), born_before_1961, blind,
    spouse_born_before_1961, spouse_blind, you_dependent, spouse_dependent, and dependents: a list of dicts with
    first_name, last_name, ssn, relationship, lived_with_you, in_us, student, disabled, credit ("ctc" or "odc").

    Returns the path, the forms in the file, and what still has to be done by hand before filing.
    """
    import io

    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import BooleanObject, NameObject, TextStringObject

    year = form.get("tax_year")
    if year not in available_years():
        raise ValueError(f"The IRS Form 1040 for {year} is not bundled (bundled: {available_years()}).")
    schedules = form.get("schedules") or {}
    missing_pdfs = [k for k in schedules if not (IRS_DIR / SCHEDULE_FILES[k].get(year, "")).is_file()]
    if missing_pdfs:
        raise ValueError(f"The IRS {', '.join(missing_pdfs)} for {year} is not bundled.")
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
            texts[field] = _ssn(value) if key.endswith("ssn") else str(value)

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
            texts[fields["ssn"]] = _ssn(dep["ssn"])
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

    writer = _filled(IRS_DIR / FORM_FILES[year], _ROOT, texts, states)
    # Name(s) shown on the return and the first SSN head each schedule
    names = " ".join(str(header.get(k) or "") for k in ("first_name", "last_name")).strip()
    if form.get("filing_status") == "married_filing_jointly" and header.get("spouse_first_name"):
        spouse = " ".join(str(header.get(k) or "") for k in ("spouse_first_name", "spouse_last_name")).strip()
        names = f"{names} & {spouse}" if header.get("spouse_last_name") != header.get("last_name") else \
            f"{header.get('first_name', '')} & {header.get('spouse_first_name', '')} {header.get('last_name', '')}".strip()
    for kind in sorted(schedules, key=lambda k: SCHEDULE_ORDER.index(k)):
        schedule, fields = schedules[kind], SCHEDULE_FIELDS[kind][year]
        stexts = {fields["lines"][line]: f"{entry['amount']:,}" for line, entry in schedule["lines"].items()
                  if entry["amount"] and line in fields["lines"]}
        stexts.update({fields["descriptions"][line]: text for line, text in schedule.get("descriptions", {}).items()})
        if names:
            stexts[fields["name"]] = names
        if len(_ssn(header.get("ssn") or "")) == 9:
            digits = _ssn(header["ssn"])
            stexts[fields["ssn"]] = f"{digits[:3]}-{digits[3:5]}-{digits[5:]}"      # an 11-character field, not a comb
        part = _filled(IRS_DIR / SCHEDULE_FILES[kind][year], SCHEDULE_ROOTS[kind], stexts, {})
        # Every IRS form names its fields the same way (Page1[0].f1_01[0] ...): rename this form's top field so its
        # values stay its own once the forms share one file.
        for top in part._root_object["/AcroForm"]["/Fields"]:
            top = top.get_object()
            top[NameObject("/T")] = TextStringObject(f"{SCHEDULE_PREFIX[kind]}{top['/T']}")
        buffer = io.BytesIO()
        part.write(buffer)
        writer.append(PdfReader(buffer))
    acro = writer._root_object["/AcroForm"]
    if "/XFA" in acro:
        del acro["/XFA"]
    acro[NameObject("/NeedAppearances")] = BooleanObject(True)
    with open(output_path, "wb") as out:
        writer.write(out)
    return {"path": output_path, "forms": ["1040"] + sorted(schedules, key=lambda k: SCHEDULE_ORDER.index(k)),
            "to_complete": to_complete}


def _ssn(value) -> str:
    return "".join(ch for ch in str(value) if ch.isdigit())


def _filled(path, root: str, texts: dict, states: dict):
    """A writer holding the IRS PDF at path with the text fields and check boxes set (names relative to root)."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import BooleanObject, NameObject

    writer = PdfWriter(clone_from=PdfReader(str(path)))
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
            name = _qualified(widget, root)
            if name in texts:
                page_texts[root + name] = texts[name]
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
        raise ValueError(f"Fields not found in {Path(path).name}: {sorted(missing)}")
    return writer


def _qualified(widget, root: str = "") -> str:
    names, node = [], widget
    while node is not None:
        if "/T" in node:
            names.append(str(node["/T"]))
        node = node["/Parent"].get_object() if "/Parent" in node else None
    return ".".join(reversed(names)).removeprefix(root)


def _group_state(name: str, states: dict) -> tuple[str | None, str | None]:
    """The question and state wanted for a check box widget. The boxes of one question share a name up to the last
    [n] (c1_8[0], c1_8[1]); states is keyed by the first box's name."""
    base = name.rsplit("[", 1)[0]
    for key, state in states.items():
        if key.rsplit("[", 1)[0] == base:
            return key, state
    return None, None
