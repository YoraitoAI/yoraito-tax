"""The official Form 1040: whole-dollar lines with their sources, and the IRS fillable PDF."""

from pathlib import Path

import pdfplumber
import pytest
from pypdf import PdfReader

from yoraito_tax.calculator import calculate_full_return
from yoraito_tax.forms import (CHECKBOXES, DEPENDENT_FIELDS, FORM_FILES, HEADER_FIELDS, IRS_DIR, LINE_FIELDS,
                               dollars, fill_1040, form_1040)

ITEMS = [
    {"type": "wages", "amount": 120000, "description": "Wages from Birchway Ltd", "source_doc_id": "d1"},
    {"type": "withholding", "amount": 9000, "description": "Federal income tax withheld by Birchway Ltd", "source_doc_id": "d1"},
    {"type": "interest", "amount": 412.6, "description": "Interest from Harbor Bank", "source_doc_id": "d2"},
]


def _joint_return():
    result = calculate_full_return("married_filing_jointly", ITEMS, [], [], tax_year=2025, num_qualifying_children=1,
                                   aotc_expenses=[4000])
    return result, form_1040(result, ITEMS, {"d1": "w2", "d2": "1099_int"})


def _line(form, line):
    return form["lines"].get(line, {}).get("amount", 0)


@pytest.mark.parametrize("amount,expected", [(412.49, 412), (412.5, 413), (0.5, 1), (-2.5, -3), (None, 0)])
def test_whole_dollars_round_50_cents_up(amount, expected):
    assert dollars(amount) == expected


def test_lines_of_a_joint_return():
    _, form = _joint_return()
    expected = {"1a": 120000, "1z": 120000, "2b": 413, "9": 120413, "11a": 120413, "12e": 31500, "15": 88913,
                "16": 10194,      # Tax Table on 88,925: 2,385 + 12% x 65,075
                "19": 2200, "20": 1500, "22": 6494, "24": 6494, "25a": 9000, "29": 1000, "33": 10000, "34": 3506}
    assert {line: _line(form, line) for line in expected} == expected
    # where each line came from
    assert form["lines"]["1a"]["from"] == ["Wages from Birchway Ltd (d1)"]
    assert form["lines"]["16"]["from"] == ["Tax Table"]
    assert form["lines"]["29"]["from"] == ["Form 8863, line 8"]


def test_the_form_adds_up_from_its_own_rounded_lines():
    _, form = _joint_return()
    L = lambda line: _line(form, line)
    assert L("9") == sum(L(x) for x in ("1z", "2b", "3b", "4b", "5b", "6b", "7a", "8"))
    assert L("11a") == L("9") - L("10") and L("15") == max(0, L("11b") - L("14"))
    assert L("22") == max(0, L("18") - L("21")) and L("24") == L("22") + L("23")
    assert L("33") == L("25d") + L("26") + L("32") and L("34") - L("37") == L("33") - L("24")


def test_a_total_is_rounded_once_after_adding_the_cents():
    items = [{"type": "wages", "amount": 100.40}, {"type": "wages", "amount": 100.40}]
    form = form_1040(calculate_full_return("single", items, [], [], tax_year=2025), items)
    assert _line(form, "1a") == 201          # 200.80, not 100 + 100


def test_withholding_goes_on_the_line_of_the_form_that_reported_it():
    items = [{"type": "wages", "amount": 50000, "source_doc_id": "w"},
             {"type": "withholding", "amount": 4000, "source_doc_id": "w"},
             {"type": "withholding", "amount": 300, "source_doc_id": "b"},
             {"type": "withholding", "amount": 25, "source_doc_id": "g"},
             {"type": "estimated_payment", "amount": 1000}]
    form = form_1040(calculate_full_return("single", items, [], [], tax_year=2025), items,
                     {"w": "w2", "b": "1099_int", "g": "w2g"})
    assert [_line(form, l) for l in ("25a", "25b", "25c", "25d", "26")] == [4000, 300, 25, 4325, 1000]


@pytest.mark.parametrize("status,items,kwargs", [
    ("single", [{"type": "wages", "amount": 150000}], {"iso_exercise_spread": 200000}),
    ("single", [{"type": "wages", "amount": 45000}],
     {"marketplace_coverage": {"enrollment_premium": 6000, "slcsp": 6500, "advance_payments": 5500}}),
    ("head_of_household", [{"type": "wages", "amount": 40000}], {"num_qualifying_children": 2}),
    ("single", [{"type": "wages", "amount": 30000}, {"type": "dividends", "amount": 5000},
                {"type": "qualified_dividends", "amount": 4000}], {"se_gross_receipts": 20000, "long_term_gains": 7000}),
])
def test_the_form_matches_the_calculation_to_the_dollar(status, items, kwargs):
    result = calculate_full_return(status, items, [], [], tax_year=2025, **kwargs)
    form = form_1040(result, items)
    for line, key in (("9", "total_income"), ("11a", "agi"), ("15", "taxable_income"), ("24", "total_tax"),
                      ("33", "total_payments")):
        assert abs(_line(form, line) - result[key]) <= 2, (line, _line(form, line), result[key])


def test_every_mapped_field_is_in_the_irs_form():
    names = set()
    for page in PdfReader(IRS_DIR / FORM_FILES[2025]).pages:
        for annot in page.get("/Annots") or []:
            node, parts = annot.get_object(), []
            while node is not None:
                if "/T" in node:
                    parts.append(str(node["/T"]))
                node = node["/Parent"].get_object() if "/Parent" in node else None
            names.add(".".join(reversed(parts)).removeprefix("topmostSubform[0]."))
    mapped = (list(LINE_FIELDS[2025].values()) + list(HEADER_FIELDS[2025].values()) + list(CHECKBOXES[2025].values())
              + [f for dep in DEPENDENT_FIELDS[2025] for f in dep.values()])
    assert set(mapped) <= names


def test_each_line_field_sits_beside_its_printed_line_number():
    # The IRS fields carry no labels, so check the map against the form: the last word printed to the left of each
    # field, on the same row, is its line number.
    reader = PdfReader(IRS_DIR / FORM_FILES[2025])
    rects = {}
    for pno, page in enumerate(reader.pages):
        for annot in page.get("/Annots") or []:
            a = annot.get_object()
            if "/T" in a and "/Parent" in a:
                parent = a["/Parent"].get_object()
                rects[f"{parent['/T']}.{a['/T']}"] = (pno, [float(v) for v in a["/Rect"]])
    with pdfplumber.open(IRS_DIR / FORM_FILES[2025]) as pdf:
        words = [p.extract_words() for p in pdf.pages]
        heights = [float(p.height) for p in pdf.pages]
    for line, field in LINE_FIELDS[2025].items():
        pno, (x0, y0, x1, y1) = rects[field]          # every line field is "PageN[0].fN_xx[0]"
        cy = heights[pno] - (y0 + y1) / 2
        left = sorted((w for w in words[pno] if w["top"] - 2 <= cy <= w["bottom"] + 2 and w["x1"] <= x0 + 2),
                      key=lambda w: w["x0"])
        assert left and left[-1]["text"] == line, (line, field, left[-1]["text"] if left else None)


def test_fill_the_irs_form(tmp_path):
    _, form = _joint_return()
    header = {"first_name": "Dana R", "last_name": "Example", "ssn": "400-00-1234", "spouse_first_name": "Sam",
              "spouse_last_name": "Example", "address": "12 Sample Lane", "city": "Springfield", "state": "IL",
              "zip": "62701", "dependents": [{"first_name": "Ava", "last_name": "Example", "relationship": "Daughter",
                                              "lived_with_you": True, "in_us": True, "credit": "ctc"}]}
    done = fill_1040(form, header, str(tmp_path / "f1040.pdf"))
    reader = PdfReader(done["path"])
    values = {k.removeprefix("topmostSubform[0]."): v.get("/V") for k, v in reader.get_fields().items()}
    assert values[LINE_FIELDS[2025]["1a"]] == "120,000"
    assert values[LINE_FIELDS[2025]["34"]] == "3,506"
    assert values[HEADER_FIELDS[2025]["ssn"]] == "400001234"
    assert values[DEPENDENT_FIELDS[2025][0]["first_name"]] == "Ava"
    assert values["Page1[0].Checkbox_ReadOrder[0].c1_8[1]"] == "/2"          # married filing jointly
    assert values[DEPENDENT_FIELDS[2025][0]["credit"]] == "/1"               # child tax credit
    assert "/XFA" not in reader.trailer["/Root"]["/AcroForm"]
    assert done["to_complete"] == ["Digital assets question (page 1): answer Yes or No.",
                                   "SSN for dependent Ava.", "Spouse's social security number (page 1).",
                                   "Sign and date the return (page 2)."]


def test_a_year_without_a_bundled_form_is_refused(tmp_path):
    result = calculate_full_return("single", [{"type": "wages", "amount": 50000}], [], [], tax_year=2026)
    with pytest.raises(ValueError, match="2026"):
        fill_1040(form_1040(result, []), {}, str(tmp_path / "x.pdf"))
