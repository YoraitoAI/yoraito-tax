"""The official Form 1040: whole-dollar lines with their sources, and the IRS fillable PDF."""

from pathlib import Path

import pdfplumber
import pytest
from pypdf import PdfReader

from yoraito_tax.calculator import calculate_full_return
from yoraito_tax.forms import (CHECKBOXES, DEPENDENT_FIELDS, FORM_FILES, HEADER_FIELDS, IRS_DIR, LINE_FIELDS,
                               SCHEDULE_FIELDS, SCHEDULE_FILES, SCHEDULE_ROOTS, dollars, fill_1040, form_1040,
                               schedule_b, schedule_c)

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


@pytest.mark.parametrize("year", sorted(FORM_FILES))
def test_every_mapped_field_is_in_the_irs_form(year):
    names = set()
    for page in PdfReader(IRS_DIR / FORM_FILES[year]).pages:
        for annot in page.get("/Annots") or []:
            node, parts = annot.get_object(), []
            while node is not None:
                if "/T" in node:
                    parts.append(str(node["/T"]))
                node = node["/Parent"].get_object() if "/Parent" in node else None
            names.add(".".join(reversed(parts)).removeprefix("topmostSubform[0]."))
    mapped = (list(LINE_FIELDS[year].values()) + list(HEADER_FIELDS[year].values()) + list(CHECKBOXES[year].values())
              + [f for dep in DEPENDENT_FIELDS[year] for f in dep.values()])
    assert set(mapped) <= names


FORM_MAPS = [(f"f1040_{year}", FORM_FILES[year], "topmostSubform[0].", LINE_FIELDS[year]) for year in sorted(FORM_FILES)] + [
    (f"{kind}_{year}", SCHEDULE_FILES[kind][year], SCHEDULE_ROOTS[kind],
     {line: f for line, f in SCHEDULE_FIELDS[kind][year]["lines"].items() if "." not in line})   # not table rows
    for kind in SCHEDULE_FILES for year in sorted(SCHEDULE_FILES[kind])]


@pytest.mark.parametrize("name,pdf_name,root,line_fields", FORM_MAPS, ids=[m[0] for m in FORM_MAPS])
def test_each_line_field_sits_beside_its_printed_line_number(name, pdf_name, root, line_fields):
    # The IRS fields carry no labels, so check the map against the form: the last word printed to the left of each
    # field, on the same row, is its line number.
    rects = {}
    for pno, page in enumerate(PdfReader(IRS_DIR / pdf_name).pages):
        for annot in page.get("/Annots") or []:
            node, parts = annot.get_object(), []
            rect = [float(v) for v in node["/Rect"]]
            while node is not None:
                if "/T" in node:
                    parts.append(str(node["/T"]))
                node = node["/Parent"].get_object() if "/Parent" in node else None
            rects[".".join(reversed(parts)).removeprefix(root)] = (pno, rect)
    with pdfplumber.open(IRS_DIR / pdf_name) as pdf:
        words = [p.extract_words() for p in pdf.pages]
        heights = [float(p.height) for p in pdf.pages]
    for line, field in line_fields.items():
        pno, (x0, y0, x1, y1) = rects[field]
        cy = heights[pno] - (y0 + y1) / 2
        left = sorted((w for w in words[pno] if w["top"] - 2 <= cy <= w["bottom"] + 2 and w["x1"] <= x0 + 2),
                      key=lambda w: w["x0"])
        left = [w for w in left if w["text"] != "("]            # a loss line prints "3 (" before its box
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
    assert done["to_complete"] == ["Form 8863 Part III: enter each student's name, SSN and school (lines 20 to 22) "
                                   "and answer lines 23 to 26; the credit assumes the student qualifies.",
                                   "Digital assets question (page 1): answer Yes or No.",
                                   "SSN for dependent Ava.", "Spouse's social security number (page 1).",
                                   "Sign and date the return (page 2)."]


def test_a_year_without_a_bundled_form_is_refused(tmp_path):
    result = calculate_full_return("single", [{"type": "wages", "amount": 50000}], [], [], tax_year=2027)
    with pytest.raises(ValueError, match="2027"):
        fill_1040(form_1040(result, []), {}, str(tmp_path / "x.pdf"))


def _schedules_return():
    items = [{"type": "wages", "amount": 150000, "description": "Wages from Birchway Ltd", "source_doc_id": "d1"},
             {"type": "withholding", "amount": 30000, "source_doc_id": "d1"},
             {"type": "self_employment", "amount": 12000, "description": "Nonemployee compensation from Larch Studio"},
             {"type": "unemployment", "amount": 2500, "description": "Unemployment compensation"},
             {"type": "jury_duty", "amount": 300, "description": "Jury duty pay"}]
    result = calculate_full_return("single", items, [], [], tax_year=2025, iso_exercise_spread=150000,
                                   hsa_contributions=3000, alimony_paid=6000,
                                   marketplace_coverage={"enrollment_premium": 6000, "slcsp": 6500, "advance_payments": 2000})
    return result, form_1040(result, items, {"d1": "w2"})


def test_schedules_1_and_2_lines():
    _, form = _schedules_return()
    s1 = {l: e["amount"] for l, e in form["schedules"]["schedule_1"]["lines"].items()}
    s2 = {l: e["amount"] for l, e in form["schedules"]["schedule_2"]["lines"].items()}
    # 1099-NEC is business income (line 3); SE tax 12,000 x 92.35% x 15.3% = 1,695.55, half 847.78 on line 15
    assert s1 == {"3": 12000, "7": 2500, "8z": 300, "9": 300, "10": 14800, "13": 3000, "15": 848, "19a": 6000, "26": 9848}
    # 1,028% of the poverty line: the whole $2,000 of advance payments is repaid; AMT from Form 6251. Line 4 is
    # Schedule SE line 12 worked on the form: 1,374 + 321 = 1,695 (the calculator's unrounded 1,695.55 rounds to 1,696)
    assert (s2["1a"], s2["1z"], s2["3"] - s2["2"], s2["4"], s2["21"]) == (2000, 2000, 2000, 1695, 1695)
    assert form["schedules"]["schedule_1"]["descriptions"] == {"8z": "Jury duty pay"}
    assert "schedule_3" not in form["schedules"]


def test_the_1040_takes_its_lines_from_the_schedules():
    for _, form in (_schedules_return(), _joint_return()):
        lines, sch = form["lines"], form["schedules"]
        get = lambda kind, line: sch.get(kind, {"lines": {}})["lines"].get(line, {}).get("amount", 0)
        for line, kind, total in (("8", "schedule_1", "10"), ("10", "schedule_1", "26"), ("17", "schedule_2", "3"),
                                  ("23", "schedule_2", "21"), ("20", "schedule_3", "8"), ("31", "schedule_3", "15")):
            assert lines.get(line, {}).get("amount", 0) == get(kind, total), (line, kind, total)


def test_alimony_paid_is_an_adjustment():
    # calculate_full_return took alimony_paid but never passed it to Schedule 1
    plain = calculate_full_return("single", [{"type": "wages", "amount": 80000}], [], [], tax_year=2025)
    paid = calculate_full_return("single", [{"type": "wages", "amount": 80000}], [], [], tax_year=2025, alimony_paid=6000)
    assert plain["agi"] - paid["agi"] == 6000 and paid["schedule_1"]["alimony_paid"] == 6000


def test_schedule_3_shows_the_credits_in_the_order_they_are_limited():
    items = [{"type": "wages", "amount": 20000}]
    result = calculate_full_return("single", items, [], [], tax_year=2025, aotc_expenses=[4000],
                                   retirement_contributions=2000)
    form = form_1040(result, items)
    s3 = form["schedules"]["schedule_3"]["lines"]
    # the tax (about $428) is smaller than the education credit's $1,500 nonrefundable part: Saver's gets nothing
    assert s3["3"]["amount"] == form["lines"]["16"]["amount"] and "4" not in s3
    assert s3["8"]["amount"] == form["lines"]["20"]["amount"]


def test_the_return_file_has_the_schedules_behind_the_1040(tmp_path):
    _, form = _schedules_return()
    done = fill_1040(form, {"first_name": "Rowan", "last_name": "Example", "ssn": "400001111", "digital_assets": False},
                     str(tmp_path / "return.pdf"))
    assert done["forms"] == ["1040", "schedule_1", "schedule_2", "schedule_c", "schedule_se", "form_6251", "form_8995",
                             "form_8962"]
    reader = PdfReader(done["path"])
    assert len(reader.pages) == 15
    values = {k: v.get("/V") for k, v in reader.get_fields().items()}
    assert values["Schedule1_topmostSubform[0].Page1[0].f1_07[0]"] == "12,000"        # Schedule 1 line 3
    assert values["Schedule1_topmostSubform[0].Page1[0].f1_01[0]"] == "Rowan Example"
    assert values["Schedule2_form1[0].Page1[0].f1_02[0]"] == "400-00-1111"
    assert values["topmostSubform[0].Page1[0].f1_72[0]"] == "14,800"                    # 1040 line 8
    assert values["topmostSubform[0].Page1[0].f1_16[0]"] == "400001111"                 # the 1040's own SSN box


def test_a_return_without_schedules_is_the_1040_alone(tmp_path):
    items = [{"type": "wages", "amount": 50000}]
    form = form_1040(calculate_full_return("single", items, [], [], tax_year=2025), items)
    assert form["schedules"] == {}
    assert fill_1040(form, {"digital_assets": False}, str(tmp_path / "r.pdf"))["forms"] == ["1040"]


def test_schedule_c_and_se_worked_on_the_forms():
    _, form = _schedules_return()
    c = {l: e["amount"] for l, e in form["schedules"]["schedule_c"]["lines"].items()}
    se = {l: e["amount"] for l, e in form["schedules"]["schedule_se"]["lines"].items()}
    assert (c["1"], c["7"], c["31"]) == (12000, 12000, 12000)          # the 1099-NEC is the business's gross receipts
    # 12,000 x 92.35% = 11,082; wage base 176,100 - W-2 Social Security wages 150,000 = 26,100 room
    assert se == {"2": 12000, "3": 12000, "4a": 11082, "4c": 11082, "6": 11082, "8a": 150000, "8d": 150000,
                  "9": 26100, "10": 1374, "11": 321, "12": 1695, "13": 848}
    s1 = form["schedules"]["schedule_1"]["lines"]
    assert s1["3"]["amount"] == c["31"] and s1["15"]["amount"] == se["13"]


def test_schedule_c_from_business_income_with_expenses():
    items = [{"type": "wages", "amount": 30000}]
    result = calculate_full_return("single", items, [], [], tax_year=2025, se_gross_receipts=50000, se_expenses=8000.4)
    c = form_1040(result, items)["schedules"]["schedule_c"]["lines"]
    got = tuple(c[line]["amount"] for line in ("1", "27b", "48", "28", "31"))
    assert got == (50000, 8000, 8000, 8000, 42000)


def test_no_schedule_se_under_400_dollars_of_net_earnings():
    items = [{"type": "self_employment", "amount": 400}]                 # 400 x 92.35% = 369
    form = form_1040(calculate_full_return("single", items, [], [], tax_year=2025), items)
    assert "schedule_se" not in form["schedules"] and "schedule_c" in form["schedules"]


def test_schedule_b_lists_each_payer_over_1500():
    items = [{"type": "interest", "amount": 1200.4, "description": "Interest from Harbor Bank"},
             {"type": "interest", "amount": 600.4, "description": "Interest from Cedar Credit Union"},
             {"type": "dividends", "amount": 900, "description": "Dividends from Larch Index Fund"},
             {"type": "wages", "amount": 40000}]
    form = form_1040(calculate_full_return("single", items, [], [], tax_year=2025), items)
    b = form["schedules"]["schedule_b"]
    lines = {l: e["amount"] for l, e in b["lines"].items()}
    # each payer rounded on its row; the form adds the rows: 1,200 + 600 = 1,800 (not 1,800.80 -> 1,801)
    got = tuple(lines[line] for line in ("1.1", "1.2", "2", "4", "5.1", "6"))
    assert got == (1200, 600, 1800, 1800, 900, 900)
    assert b["texts"] == {"1.1.payer": "Harbor Bank", "1.2.payer": "Cedar Credit Union", "5.1.payer": "Larch Index Fund"}
    assert form["lines"]["2b"]["amount"] == 1800 and form["lines"]["2b"]["from"] == ["Schedule B, line 4"]
    small = [{"type": "interest", "amount": 1500}, {"type": "wages", "amount": 40000}]
    assert "schedule_b" not in form_1040(calculate_full_return("single", small, [], [], tax_year=2025), small)["schedules"]


def test_more_payers_than_rows_share_the_last_row():
    items = [{"type": "interest", "amount": 200, "description": f"Interest from Bank {n}"} for n in range(16)]
    b = schedule_b(items)
    assert b["texts"]["1.14.payer"] == "Other payers (see attached statement)"
    assert b["lines"]["1.14"]["amount"] == 600 and b["lines"]["2"]["amount"] == 3200
    assert b["to_complete"] == ["Schedule B line 1: attach a statement listing every interest payer."]


def test_schedule_headers_and_questions_are_filled(tmp_path):
    items = [{"type": "interest", "amount": 2000, "description": "Interest from Harbor Bank"},
             {"type": "self_employment", "amount": 9000, "description": "Nonemployee compensation from Larch Studio"}]
    form = form_1040(calculate_full_return("single", items, [], [], tax_year=2025), items)
    header = {"first_name": "Rowan", "last_name": "Example", "ssn": "400001111", "digital_assets": False,
              "foreign_accounts": False, "foreign_trust": False,
              "business": {"description": "Graphic design", "code": "541430", "name": "Rowan Studio",
                           "accounting_method": "cash", "material_participation": True,
                           "payments_requiring_1099": False}}
    done = fill_1040(form, header, str(tmp_path / "r.pdf"))
    assert done["forms"] == ["1040", "schedule_1", "schedule_2", "schedule_b", "schedule_c", "schedule_se",
                             "form_8995"]
    assert done["to_complete"] == ["Sign and date the return (page 2)."]
    values = {k: v.get("/V") for k, v in PdfReader(done["path"]).get_fields().items()}
    assert values["ScheduleB_topmostSubform[0].Page1[0].Line1_ReadOrder[0].f1_03[0]"] == "Harbor Bank"
    assert values["ScheduleB_topmostSubform[0].Page1[0].TagcorrectingSubform[0].c1_1[1]"] == "/2"     # 7a No
    assert values["ScheduleC_topmostSubform[0].Page1[0].BComb[0].f1_4[0]"] == "541430"
    assert values["ScheduleC_topmostSubform[0].Page1[0].c1_2[0]"] == "/Yes"                          # G
    assert values["ScheduleC_topmostSubform[0].Page1[0].f1_46[0]"] == "9,000"                        # line 31
    assert values["ScheduleSE_topmostSubform[0].Page1[0].f1_21[0]"] == "1,272"                       # line 12
    unanswered = fill_1040(form, {"digital_assets": False, "ssn": "400001111"}, str(tmp_path / "u.pdf"))["to_complete"]
    assert any(n.startswith("Schedule B Part III") for n in unanswered)
    assert any(n.startswith("Schedule C: A business or profession") for n in unanswered)



def _amounts(form, kind):
    return {line: e["amount"] for line, e in form["schedules"][kind]["lines"].items()}


def test_schedule_a_for_an_itemizer():
    items = [{"type": "wages", "amount": 120000}]
    result = calculate_full_return("single", items, [], [], tax_year=2025, use_itemized=True, use_standard=False,
                                   medical_expenses=10000, salt=15000, mortgage_interest=12000, charitable_cash=3000,
                                   charitable_noncash=800)
    form = form_1040(result, items)
    a = _amounts(form, "schedule_a")
    # medical 10,000 - 7.5% x 120,000 = 1,000; SALT 15,000 under the $40,000 cap; 1,000 + 15,000 + 12,000 + 3,800
    assert a == {"1": 10000, "2": 120000, "3": 9000, "4": 1000, "5a": 15000, "5d": 15000, "5e": 15000, "7": 15000,
                 "8a": 12000, "8e": 12000, "10": 12000, "11": 3000, "12": 800, "14": 3800, "17": 31800}
    assert form["lines"]["12e"] == {"amount": 31800, "from": ["Schedule A, line 17"]}
    notes = form["schedules"]["schedule_a"]["to_complete"]
    assert any("line 5" in n for n in notes) and any("Form 8283" in n for n in notes)


def test_schedule_a_salt_cap_reduced_over_500000():
    items = [{"type": "wages", "amount": 550000}]
    result = calculate_full_return("single", items, [], [], tax_year=2025, use_itemized=True, use_standard=False,
                                   salt=60000)
    a = _amounts(form_1040(result, items), "schedule_a")
    assert (a["5d"], a["5e"]) == (60000, 25000)            # 40,000 - 30% x 50,000


def test_schedule_1a_tips_reduced_by_whole_thousands():
    items = [{"type": "wages", "amount": 160000}]
    form = form_1040(calculate_full_return("single", items, [], [], tax_year=2025, qualified_tips=30000), items)
    s = _amounts(form, "schedule_1a")
    assert {k: s[k] for k in ("4a", "6", "7", "8", "9", "10", "11", "12", "13", "38")} == \
        {"4a": 30000, "6": 30000, "7": 25000, "8": 160000, "9": 150000, "10": 10000, "11": 10, "12": 1000,
         "13": 24000, "38": 24000}
    assert form["lines"]["13b"]["amount"] == 24000


def test_schedule_1a_under_the_threshold_skips_the_reduction_lines():
    items = [{"type": "wages", "amount": 100000}]
    s = _amounts(form_1040(calculate_full_return("single", items, [], [], tax_year=2025, qualified_tips=5000), items),
                 "schedule_1a")
    assert s["13"] == 5000 and "11" not in s and "12" not in s


def test_schedule_1a_car_loan_rounds_up_and_seniors_each_lose_6_percent():
    items = [{"type": "wages", "amount": 205500}]
    result = calculate_full_return("married_filing_jointly", items, [], [], tax_year=2025, car_loan_interest=12000)
    s = _amounts(form_1040(result, items), "schedule_1a")
    assert {k: s[k] for k in ("23", "24", "27", "28", "29", "30")} == \
        {"23": 12000, "24": 10000, "27": 5500, "28": 6, "29": 1200, "30": 8800}
    assert result["schedule_1a"]["car_loan_interest"] == 8800
    items = [{"type": "wages", "amount": 160000}]
    result = calculate_full_return("married_filing_jointly", items, [], [], tax_year=2025, age_65_plus=True,
                                   spouse_65_plus=True)
    s = _amounts(form_1040(result, items), "schedule_1a")
    assert {k: s[k] for k in ("33", "34", "35", "36a", "36b", "37", "38")} == \
        {"33": 10000, "34": 600, "35": 5400, "36a": 5400, "36b": 5400, "37": 10800, "38": 10800}
    assert result["schedule_1a"]["seniors"] == 10800


def test_schedules_a_and_1a_in_the_return_file(tmp_path):
    items = [{"type": "wages", "amount": 98000}]
    result = calculate_full_return("single", items, [], [], tax_year=2025, use_itemized=True, use_standard=False,
                                   salt=9000, mortgage_interest=14000, car_loan_interest=3000)
    form = form_1040(result, items)
    header = {"first_name": "Rowan", "last_name": "Example", "ssn": "400001111", "digital_assets": False,
              "vehicle_vin": "1HGCM82633A004352"}
    done = fill_1040(form, header, str(tmp_path / "r.pdf"))
    assert done["forms"] == ["1040", "schedule_1a", "schedule_a"]
    assert not any("VIN" in n for n in done["to_complete"])
    values = {k: v.get("/V") for k, v in PdfReader(done["path"]).get_fields().items()}
    assert values["ScheduleA_form1[0].Page1[0].f1_30[0]"] == "23,000"                                 # line 17
    assert values["Schedule1A_form1[0].Page2[0].Table_Line22[0].Line22a[0].VIN-1_Comb[0].f2_01[0]"] == "1HGCM82633A004352"
    assert values["Schedule1A_form1[0].Page2[0].f2_23[0]"] == "3,000"                                 # line 38
    assert values["topmostSubform[0].Page2[0].f2_04[0]"] == "3,000"                                   # 1040 line 13b



def test_schedule_8812_child_credit_and_actc():
    items = [{"type": "wages", "amount": 40000}]
    result = calculate_full_return("head_of_household", items, [], [], tax_year=2025, num_qualifying_children=2)
    form = form_1040(result, items)
    s = _amounts(form, "schedule_8812")
    # 40,000 - 23,625 = 16,375 taxable; Tax Table 1,638 limits the credit (Credit Limit Worksheet A)
    assert {k: s[k] for k in ("1", "4", "5", "8", "9", "12", "13", "14")} == \
        {"1": 40000, "4": 2, "5": 4400, "8": 4400, "9": 200000, "12": 4400, "13": 1638, "14": 1638}
    # Part II-A: 4,400 - 1,638 = 2,762, under 2 x 1,700 and under 15% x (40,000 - 2,500) = 5,625
    assert {k: s[k] for k in ("16a", "16b", "17", "18a", "19", "20", "27")} == \
        {"16a": 2762, "16b": 3400, "17": 2762, "18a": 40000, "19": 37500, "20": 5625, "27": 2762}
    assert (form["lines"]["19"]["amount"], form["lines"]["28"]["amount"]) == (1638, 2762)
    # No is the first box (/1), Yes the second (/2): line 12 Yes, line 19 Yes, line 16b under $5,100 so No
    assert form["schedules"]["schedule_8812"]["boxes"] == {"12": "/2", "19": "/2", "next": "/1"}


def test_schedule_8812_phase_out_rounds_up_to_the_next_thousand():
    items = [{"type": "wages", "amount": 213400}]
    form = form_1040(calculate_full_return("single", items, [], [], tax_year=2025, num_qualifying_children=1), items)
    s = _amounts(form, "schedule_8812")
    assert (s["10"], s["11"], s["12"], s["14"]) == (14000, 700, 1500, 1500)      # 13,400 over -> 14,000; 5% = 700


def test_form_8880_rate_and_limit():
    items = [{"type": "wages", "amount": 24000}]
    form = form_1040(calculate_full_return("single", items, [], [], tax_year=2025, retirement_contributions=3000), items)
    s = _amounts(form, "form_8880")
    # $2,000 at 20% (AGI 24,000: over 23,750, up to 25,500); the tax (Tax Table on 8,275 = 828) does not limit it
    assert s == {"2.a": 3000, "3.a": 3000, "5.a": 3000, "6.a": 2000, "7": 2000, "8": 24000, "10": 400, "11": 828,
                 "12": 400}
    assert form["schedules"]["form_8880"]["texts"] == {"9.rate": "2"}
    assert form["schedules"]["schedule_3"]["lines"]["4"]["amount"] == 400 and form["lines"]["20"]["amount"] == 400


def test_form_8995_for_a_sole_proprietor_under_the_threshold():
    _, form = _schedules_return()
    s = _amounts(form, "form_8995")
    # QBI: Schedule C 12,000 less half the SE tax 848; 20% = 2,230 (11,152 x 0.2 = 2,230.40)
    assert (s["1i.c"], s["2"], s["4"], s["5"], s["10"]) == (11152, 11152, 11152, 2230, 2230)
    assert s["11"] == form["lines"]["11b"]["amount"] - form["lines"]["12e"]["amount"]
    assert s["15"] == min(s["10"], s["14"]) == form["lines"]["13a"]["amount"]


def test_over_the_qbi_threshold_needs_form_8995_a():
    items = [{"type": "wages", "amount": 300000}, {"type": "self_employment", "amount": 20000}]
    form = form_1040(calculate_full_return("single", items, [], [], tax_year=2025), items)
    assert "form_8995" not in form["schedules"]
    assert any(n.startswith("Form 8995-A") for n in form["to_complete"])


def test_credit_forms_in_the_return_file(tmp_path):
    items = [{"type": "wages", "amount": 40000}, {"type": "self_employment", "amount": 6000}]
    result = calculate_full_return("head_of_household", items, [], [], tax_year=2025, num_qualifying_children=2,
                                   retirement_contributions=1000)
    form = form_1040(result, items)
    done = fill_1040(form, {"first_name": "Rowan", "last_name": "Example", "ssn": "400001111", "digital_assets": False,
                            "business": {"name": "Rowan Edits"}}, str(tmp_path / "r.pdf"))
    assert done["forms"][-3:] == ["schedule_8812", "form_8880", "form_8995"]
    values = {k: v.get("/V") for k, v in PdfReader(done["path"]).get_fields().items()}
    assert values["Schedule8812_topmostSubform[0].Page1[0].c1_1[1]"] == "/2"                       # line 12 Yes
    assert values["Schedule8812_topmostSubform[0].Page1[0].c1_1[0]"] == "/Off"
    assert values["Schedule8812_topmostSubform[0].Page2[0].f2_3[0]"] == "2"                        # 16b children
    assert values["Form8880_topmostSubform[0].Page1[0].f1_17[0]"] == "1"     # x 0.1: HoH AGI about 45,576
    assert values["Form8995_topmostSubform[0].Page1[0].Table[0].Row1i[0].f1_03[0]"] == "Rowan Edits"
    assert values["Form8995_topmostSubform[0].Page1[0].Table[0].Row1i[0].f1_04[0]"] == "400-00-1111"



def test_forms_8959_and_8960_for_high_income():
    items = [{"type": "wages", "amount": 260000}, {"type": "interest", "amount": 20000}]
    form = form_1040(calculate_full_return("single", items, [], [], tax_year=2025), items)
    m = _amounts(form, "form_8959")
    assert {k: m[k] for k in ("1", "4", "5", "6", "7", "18")} == \
        {"1": 260000, "4": 260000, "5": 200000, "6": 60000, "7": 540, "18": 540}          # 0.9% x 60,000
    n = _amounts(form, "form_8960")
    assert {k: n[k] for k in ("1", "8", "12", "13", "14", "15", "16", "17")} == \
        {"1": 20000, "8": 20000, "12": 20000, "13": 280000, "14": 200000, "15": 80000, "16": 20000, "17": 760}
    s2 = _amounts(form, "schedule_2")
    assert (s2["11"], s2["12"], s2["21"]) == (540, 760, 1300)
    assert any("Part V" in note for note in form["schedules"]["form_8959"]["to_complete"])


def test_form_8959_part_ii_for_self_employment_over_the_wage_gap():
    items = [{"type": "wages", "amount": 180000}, {"type": "self_employment", "amount": 50000}]
    form = form_1040(calculate_full_return("single", items, [], [], tax_year=2025), items)
    m = _amounts(form, "form_8959")
    # SE earnings 50,000 x 92.35% = 46,175; the wages leave 20,000 of the $200,000 threshold; 0.9% x 26,175 = 236
    assert {k: m[k] for k in ("8", "9", "10", "11", "12", "13", "18")} == \
        {"8": 46175, "9": 200000, "10": 180000, "11": 20000, "12": 26175, "13": 236, "18": 236}


def test_form_6251_for_an_iso_exercise():
    items = [{"type": "wages", "amount": 150000}]
    form = form_1040(calculate_full_return("single", items, [], [], tax_year=2025, iso_exercise_spread=200000), items)
    a = _amounts(form, "form_6251")
    assert {k: a[k] for k in ("1a", "1b", "2a", "2i", "4", "5", "6", "7", "9", "10", "11")} == \
        {"1a": 15750, "1b": 134250, "2a": 15750, "2i": 200000, "4": 350000, "5": 88100, "6": 261900, "7": 68550,
         "9": 68550, "10": 25067, "11": 43483}
    assert form["schedules"]["schedule_2"]["lines"]["2"]["amount"] == 43483 == form["lines"]["17"]["amount"]


def test_form_6251_part_iii_matches_the_calculation():
    items = [{"type": "wages", "amount": 40000}]
    result = calculate_full_return("single", items, [], [], tax_year=2025, long_term_gains=30000,
                                   iso_exercise_spread=200000)
    a = _amounts(form_1040(result, items), "form_6251")
    # ordinary 40,000 - 15,750 = 24,250 leaves 24,100 of the 0% band; the rest of the gain at 15%
    assert (a["13"], a["20"], a["21"], a["23"], a["30"]) == (30000, 24250, 24100, 24100, 5900)
    assert a["7"] == a["40"] == min(a["38"], a["39"])
    assert abs(a["11"] - result["amt"]["amt"]) <= 2


def test_amt_adds_back_the_seniors_deduction():
    items = [{"type": "wages", "amount": 70000}]
    result = calculate_full_return("single", items, [], [], tax_year=2025, age_65_plus=True, iso_exercise_spread=150000)
    form = form_1040(result, items)
    a = _amounts(form, "form_6251")
    seniors = form["schedules"]["schedule_1a"]["lines"]["37"]["amount"]
    assert seniors == 6000
    assert a["1a"] == form["lines"]["14"]["amount"] - seniors and a["1b"] == form["lines"]["11b"]["amount"] - a["1a"]
    assert abs(a["4"] - result["amt"]["amti"]) <= 1          # the calculator adds the $6,000 back too



def test_form_8962_annual_with_a_capped_repayment():
    items = [{"type": "wages", "amount": 45000}]
    result = calculate_full_return("single", items, [], [], tax_year=2025, marketplace_coverage={
        "enrollment_premium": 6000, "slcsp": 6500, "advance_payments": 5500})
    form = form_1040(result, items)
    p = _amounts(form, "form_8962")
    # 45,000 / 15,060 = 298%; applicable figure 0.0592; 8a 2,664, 8b 222; credit min(6,000, 6,500 - 2,664) = 3,836
    assert {k: p[k] for k in ("1", "2a", "3", "4", "8a", "8b", "11.a", "11.b", "11.c", "11.d", "11.e", "11.f",
                              "24", "25", "27", "28", "29")} == \
        {"1": 1, "2a": 45000, "3": 45000, "4": 15060, "8a": 2664, "8b": 222, "11.a": 6000, "11.b": 6500,
         "11.c": 2664, "11.d": 3836, "11.e": 3836, "11.f": 5500, "24": 3836, "25": 5500, "27": 1664, "28": 975,
         "29": 975}
    sch = form["schedules"]["form_8962"]
    assert sch["texts"] == {"5": "298", "7": "0.0592"} and sch["boxes"] == {"4": "/3", "9": "/2", "10": "/1"}
    assert form["schedules"]["schedule_2"]["lines"]["1a"]["amount"] == 975


def test_form_8962_monthly_with_a_net_credit():
    items = [{"type": "wages", "amount": 40000}]
    six = lambda v: [v] * 6 + [0] * 6
    result = calculate_full_return("married_filing_jointly", items, [], [], tax_year=2025, marketplace_coverage={
        "enrollment_premium": six(500), "slcsp": six(600), "advance_payments": six(450)})
    form = form_1040(result, items)
    p = _amounts(form, "form_8962")
    # 195% of 20,440: 0.0180; 8a 720, 8b 60; each month min(500, 600 - 60) = 500; six months 3,000 against 2,700 paid
    assert (p["8a"], p["8b"], p["12.e"], p["17.e"], p["24"], p["25"], p["26"]) == (720, 60, 500, 500, 3000, 2700, 300)
    assert "18.e" not in p and form["schedules"]["form_8962"]["boxes"]["10"] == "/2"
    assert form["schedules"]["schedule_3"]["lines"]["9"]["amount"] == 300 == form["lines"]["31"]["amount"]


def test_form_8863_aotc_and_llc():
    items = [{"type": "wages", "amount": 85000}]
    result = calculate_full_return("single", items, [], [], tax_year=2025, aotc_expenses=[4000, 1500], llc_expenses=0)
    form = form_1040(result, items)
    e = _amounts(form, "form_8863")
    # student 1: 2,000 + 25% of 2,000 = 2,500; student 2: 1,500; MAGI 85,000 -> (90,000 - 85,000) / 10,000 = 0.500
    assert {k: e[k] for k in ("27", "28", "29", "30", "1", "2", "3", "4", "5", "7", "8", "9")} == \
        {"27": 4000, "28": 2000, "29": 500, "30": 2500, "1": 4000, "2": 90000, "3": 85000, "4": 5000, "5": 10000,
         "7": 2000, "8": 800, "9": 1200}
    sch = form["schedules"]["form_8863"]
    assert (sch["texts"]["6.whole"], sch["texts"]["6.frac"]) == ("0", "500")
    assert form["lines"]["29"]["amount"] == 800 and e["19"] == form["schedules"]["schedule_3"]["lines"]["3"]["amount"]
    assert any("each student after the first" in n for n in sch["to_complete"])
    llc = form_1040(calculate_full_return("single", items, [], [], tax_year=2025, llc_expenses=12000), items)
    l = _amounts(llc, "form_8863")
    assert (l["10"], l["11"], l["12"], l["15"], l["18"], l["31"]) == (12000, 10000, 2000, 5000, 1000, 12000)


def test_forms_8962_and_8863_in_the_return_file(tmp_path):
    items = [{"type": "wages", "amount": 45000}]
    result = calculate_full_return("single", items, [], [], tax_year=2025, aotc_expenses=[3000], marketplace_coverage={
        "enrollment_premium": 6000, "slcsp": 6500, "advance_payments": 5500})
    done = fill_1040(form_1040(result, items), {"first_name": "Rowan", "last_name": "Example", "ssn": "400001111",
                                                 "digital_assets": False,
                                                 "students": [{"name": "Ava Example", "ssn": "400009999"}]},
                     str(tmp_path / "r.pdf"))
    assert done["forms"][-2:] == ["form_8863", "form_8962"]
    values = {k: v.get("/V") for k, v in PdfReader(done["path"]).get_fields().items()}
    assert values["Form8962_topmostSubform[0].Page1[0].f1_9[0]"] == "0.0592"
    assert values["Form8962_topmostSubform[0].Page1[0].c1_5[0]"] == "/1"                    # line 10 Yes (annual)
    assert values["Form8962_topmostSubform[0].Page1[0].f1_96[0]"] == "975"                  # line 29
    assert values["Form8863_topmostSubform[0].Page1[0].SocialSecurity[0].f1_3[0]"] == "00"
    assert values["Form8863_topmostSubform[0].Page2[0].f2-5[0]"] == "Ava Example"
    assert values["Form8863_topmostSubform[0].Page2[0].StudentSSN[0].f2_8[0]"] == "9999"


# -- 2026: the new Form 1040 layout and the carried schedules -------------------------------------------------------

def _return_2026():
    items = [{"type": "wages", "amount": 150000, "source_doc_id": "w2a"},
             {"type": "interest", "amount": 2400, "payer": "First Bank"},
             {"type": "withholding", "amount": 15000, "source_doc_id": "w2a"}]
    result = calculate_full_return("married_filing_jointly", items, [], [], num_qualifying_children=1,
                                   charitable_cash=3000, tax_year=2026)
    return result, form_1040(result, items, {"w2a": "w2"})


def test_the_2026_form_has_line_12f_and_total_tax_on_24c():
    result, form = _return_2026()
    lines = {k: v["amount"] for k, v in form["lines"].items()}
    # 152,400 AGI - 32,200 standard - 2,000 non-itemizer gifts = 118,200; tax 2,480 + 9,120 + 22% x 17,400 = 15,428
    assert lines["12e"] == 32200 and lines["12f"] == 2000 and lines["14"] == 34200 and lines["15"] == 118200
    assert lines["16"] == 15428 and lines["24a"] == lines["24c"] == 13228 and "24" not in lines and "24b" not in lines
    assert lines["33"] == 15000 and lines["34"] == 15000 - 13228
    assert form["unrounded"]["24c"] == result["total_tax"]
    assert any("citizenship" in note for note in form["to_complete"])


def test_on_the_2026_form_13a_is_schedule_1a_and_13b_is_qbi():
    items = [{"type": "wages", "amount": 60000}]
    result = calculate_full_return("single", items, [], [], qualified_tips=5000, se_gross_receipts=20000,
                                   se_expenses=5000, tax_year=2026)
    lines = form_1040(result, items)["lines"]
    assert lines["13a"]["amount"] == 5000 and lines["13a"]["from"] == ["Schedule 1-A, line 44"]
    assert lines["13b"]["from"][0].startswith("Form 8995")
    old = form_1040(calculate_full_return("single", items, [], [], qualified_tips=5000, se_gross_receipts=20000,
                                          se_expenses=5000, tax_year=2025), items)["lines"]
    assert old["13b"]["from"] == ["Schedule 1-A, line 38"] and old["13a"]["from"][0].startswith("Form 8995")


def test_a_2026_refundable_credit_asks_for_schedule_3a():
    items = [{"type": "wages", "amount": 18000}]
    form = form_1040(calculate_full_return("single", items, [], [], num_qualifying_children=1, tax_year=2026), items)
    assert form["lines"]["27a"]["amount"] > 0 and form["lines"]["32c"]["amount"] == form["lines"]["32a"]["amount"]
    assert any(note.startswith("Schedule 3-A") for note in form["to_complete"])


def test_fill_the_2026_irs_form(tmp_path):
    _, form = _return_2026()
    done = fill_1040(form, {"first_name": "Dana R", "last_name": "Example", "ssn": "400-00-1234",
                            "spouse_first_name": "Sam", "spouse_last_name": "Example", "digital_assets": False,
                            "occupation": "Teacher",
                            "dependents": [{"first_name": "Ava", "last_name": "Example", "relationship": "Daughter",
                                            "lived_with_you": True, "in_us": True, "credit": "ctc"}]},
                     str(tmp_path / "f1040.pdf"))
    assert done["forms"] == ["1040", "schedule_b", "schedule_8812"]
    values = {k.removeprefix("topmostSubform[0]."): v.get("/V") for k, v in PdfReader(done["path"]).get_fields().items()}
    assert values[LINE_FIELDS[2026]["12f"]] == "2,000" and values[LINE_FIELDS[2026]["24c"]] == "13,228"
    assert values[HEADER_FIELDS[2026]["occupation"]] == "Teacher"
    assert values[CHECKBOXES[2026]["digital_assets"].removesuffix("[0]") + "[1]"] == "/2"         # the "No" box
    assert values[DEPENDENT_FIELDS[2026][0]["first_name"]] == "Ava"


def test_schedules_carried_to_2026_leave_out_the_lines_the_irs_removed():
    assert SCHEDULE_FILES["schedule_8812"][2026] == "f1040s8_2026.pdf"
    assert "5b" not in SCHEDULE_FIELDS["schedule_3"][2026]["lines"]           # reserved: the § 25C credit ended
    assert "5b" in SCHEDULE_FIELDS["schedule_3"][2025]["lines"]
    assert 2026 not in SCHEDULE_FILES["schedule_a"]                           # the IRS has not published it yet


def _se_return_2026(**extra):
    items = [{"type": "wages", "amount": 240000, "source_doc_id": "w2a"}, {"type": "medicare_wages", "amount": 240000},
             {"type": "withholding", "amount": 50000, "source_doc_id": "w2a"}]
    result = calculate_full_return("single", items, [], [], se_gross_receipts=90000, se_expenses=30000, tax_year=2026,
                                   **extra)
    return result, form_1040(result, items, {"w2a": "w2"})


def test_2026_form_8959_splits_wages_and_self_employment_on_schedule_2():
    _, form = _se_return_2026()
    f8959, s2 = form["schedules"]["form_8959"]["lines"], form["schedules"]["schedule_2"]["lines"]
    # wages: (240,000 - 200,000) x 0.9% = 360 (line 12 -> Schedule 2 line 17b); self-employment: the wages use the
    # whole threshold, so 55,410 x 0.9% = 499 (line 18 -> Schedule 2 line 11)
    assert f8959["12"]["amount"] == 360 and "16" not in f8959                     # line 16: 200,000 - 240,000 -> 0
    assert f8959["17"]["amount"] == 55410 and f8959["18"]["amount"] == 499
    assert s2["17b"]["amount"] == 360 and s2["11"]["amount"] == 499 and s2["15"]["amount"] == 1607 + 499
    assert s2["21"]["amount"] == 1607 + 499 + 360 == form["lines"]["23"]["amount"]


def test_2026_schedule_c_puts_other_interest_on_16c_and_fills_the_split_address(tmp_path):
    items = [{"type": "wages", "amount": 30000}]
    result = calculate_full_return("single", items, [], [], se_gross_receipts=50000, se_expenses=0, tax_year=2026)
    result["schedule_c"]["expenses"] = {"interest_other": 700, "interest_mortgage": 300}
    sc = schedule_c(result, items)
    assert sc["lines"]["16c"]["amount"] == 700 and "16b" not in sc["lines"] and sc["lines"]["28"]["amount"] == 1000
    _, form = _se_return_2026()
    done = fill_1040(form, {"first_name": "Rowan", "last_name": "Example", "digital_assets": False,
                            "business": {"description": "Consulting", "address": "9 Market St",
                                         "city_state_zip": "Springfield, IL 62701", "material_participation": True,
                                         "payments_requiring_1099": False}}, str(tmp_path / "r.pdf"))
    values = {k: v.get("/V") for k, v in PdfReader(done["path"]).get_fields().items()}
    c = "ScheduleC_topmostSubform[0]."
    assert values[c + "Page1[0].f1_9[0]"] == "Springfield" and values[c + "Page1[0].f1_10[0]"] == "IL"
    assert values[c + "Page1[0].f1_11[0]"] == "62701"
    assert values[c + "Page1[0].c1_2[0]"] == "/1" and values[c + "Page1[0].c1_4[1]"] == "/2"   # G Yes, I No


def test_the_page_2_boxes_come_from_the_return(tmp_path):
    items = [{"type": "wages", "amount": 40000}]
    form = form_1040(calculate_full_return("single", items, [], [], age_65_plus=True, blind=True, tax_year=2025), items)
    assert form["boxes"] == {"born_before": True, "blind": True, "you_dependent": False}
    done = fill_1040(form, {"first_name": "Lee", "last_name": "Example", "digital_assets": False},
                     str(tmp_path / "r.pdf"))
    values = {k.removeprefix("topmostSubform[0]."): v.get("/V") for k, v in PdfReader(done["path"]).get_fields().items()}
    assert values[CHECKBOXES[2025]["born_before"]] == "/1" and values[CHECKBOXES[2025]["blind"]] == "/1"


def test_2026_form_8962_repays_all_excess_on_line_27(tmp_path):
    items = [{"type": "wages", "amount": 45000}]
    result = calculate_full_return("single", items, [], [], tax_year=2026, marketplace_coverage={
        "enrollment_premium": 6000, "slcsp": 6500, "advance_payments": 5500})
    form = form_1040(result, items)
    f8962, s2 = form["schedules"]["form_8962"], form["schedules"]["schedule_2"]["lines"]
    assert f8962["lines"]["27"]["amount"] > 0 and "28" not in f8962["lines"] and "29" not in f8962["lines"]
    assert s2["1a"]["amount"] == f8962["lines"]["27"]["amount"] and s2["1a"]["from"] == ["Form 8962, line 27"]
    assert f8962["boxes"]["6"] == "/1"                                  # under 401% of the poverty line: "No"
    done = fill_1040(form, {"first_name": "Kim", "last_name": "Example", "digital_assets": False},
                     str(tmp_path / "r.pdf"))
    assert "form_8962" in done["forms"]


def test_2026_schedule_1a_uses_the_renumbered_lines(tmp_path):
    items = [{"type": "wages", "amount": 120000}]
    result = calculate_full_return("married_filing_jointly", items, [], [], qualified_tips=8000, qualified_overtime=6000,
                                   car_loan_interest=4000, age_65_plus=True, spouse_65_plus=True, tax_year=2026)
    form = form_1040(result, items)
    lines = {k: v["amount"] for k, v in form["schedules"]["schedule_1a"]["lines"].items()}
    assert (lines["4a.v"], lines["9"], lines["15"]) == (8000, 8000, 8000)               # tips
    assert (lines["16a.iii"], lines["21"], lines["27"]) == (6000, 6000, 6000)           # overtime
    assert (lines["28a.iii"], lines["30"], lines["36"]) == (4000, 4000, 4000)           # car loan interest
    assert (lines["42a"], lines["42b"], lines["43"]) == (6000, 6000, 12000)             # seniors
    assert lines["44"] == 30000 == form["lines"]["13a"]["amount"] == result["schedule_1a"]["total"]
    done = fill_1040(form, {"first_name": "Ada", "last_name": "Example", "digital_assets": False,
                            "vehicle_vin": "1HGCM82633A004352"}, str(tmp_path / "r.pdf"))
    values = {k: v.get("/V") for k, v in PdfReader(done["path"]).get_fields().items()}
    f = SCHEDULE_FIELDS["schedule_1a"][2026]
    assert values["Schedule1A_form1[0]." + f["lines"]["44"]] == "30,000"
    assert values["Schedule1A_form1[0]." + f["texts"]["28a.vin"]] == "1HGCM82633A004352"
    assert not any(n.startswith("Schedule 1-A line 28:") for n in done["to_complete"])    # the VIN was given


def test_fill_the_2026_schedule_e(tmp_path):
    items = [{"type": "wages", "amount": 70000}, {"type": "rental", "amount": 18000},
             {"type": "k1_ordinary_income", "amount": 5000, "description": "Oak Partners (K-1)"},
             {"type": "k1_rental", "amount": -2000, "description": "Elm LP (K-1)"}]
    form = form_1040(calculate_full_return("single", items, [], [], rental_expenses=6000, tax_year=2026), items)
    done = fill_1040(form, {"first_name": "Sam", "last_name": "Example", "digital_assets": False}, str(tmp_path / "r.pdf"))
    values = {k: v.get("/V") for k, v in PdfReader(done["path"]).get_fields().items()}
    e, f = "ScheduleE_topmostSubform[0].", SCHEDULE_FIELDS["schedule_e"][2026]
    # rents 18,000 - expenses 6,000 = 12,000; K-1s: 5,000 nonpassive income, 2,000 passive loss; line 41 = 15,000
    assert values[e + f["lines"]["3.A"]] == "18,000" and values[e + f["lines"]["26"]] == "12,000"
    assert values[e + f["lines"]["28.A.k"]] == "5,000" and values[e + f["lines"]["28.B.g"]] == "2,000"
    assert values[e + f["texts"]["28.A.name"]] == "Oak Partners" and values[e + f["lines"]["41"]] == "15,000"


def test_fetch_forms_keeps_only_this_years_edition_that_carries(tmp_path, monkeypatch):
    import shutil
    from yoraito_tax import form_carry, forms
    irs = tmp_path / "irs"
    shutil.copytree(IRS_DIR, irs)
    new_8960 = (irs / "f8960_2026.pdf").read_bytes()
    (irs / "f8960_2026.pdf").unlink()                                 # as if the 2026 Form 8960 were not bundled yet
    monkeypatch.setitem(forms.SCHEDULE_FILES, "form_8960", {2025: "f8960_2025.pdf"})
    served = {"f8960": new_8960, "f8949": (IRS_DIR / "f8949_2025.pdf").read_bytes()}   # irs.gov: 8949 still 2025
    result = form_carry.fetch_forms(2026, fetch=lambda url: served.get(url.rsplit("/", 1)[1][:-4], b"<html>"),
                                    irs_dir=irs)
    assert result["added"] == ["f8960_2026.pdf"] and (irs / "f8960_2026.pdf").is_file()
    assert not (irs / "f8949_2026.pdf").exists() and "form_8960" in result["forms"]
    assert result["skipped"]["form_8949"] == ["irs.gov still serves the 2025 edition (not yet 2026)"]
