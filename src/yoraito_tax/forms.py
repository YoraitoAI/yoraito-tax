"""The official IRS Form 1040, line by line in whole dollars, and filled into the IRS's own fillable PDF.

`form_1040()` turns a calculated return (`calculate_full_return`) and its income items into the 1040 lines. Each line
carries where it came from: the documents and items behind it, or the form, schedule or worksheet that gives it. The
rounding follows the 1040 instructions ("Rounding off to whole dollars"): amounts are rounded to whole dollars, 50 cents
and over up; a line that adds several amounts adds them with cents and rounds the total; and the lines the form adds or
subtracts itself (1z, 9, 11a, 14, 15, 18, 21, 22, 24, 25d, 32, 33, 34, 37) are worked from the rounded lines, so the
form adds up as printed.

`fill_1040()` writes the lines and the taxpayer's details into the IRS fillable PDF for the tax year, bundled in
data/irs/. Its field names come from the IRS file itself: the 2025 map was made by matching each field's position to
the line printed beside it; the 2026 map the same way (it adds lines 12f, 24a-24c and 32a-32c and swaps 13a and 13b).
Schedules are carried to a new year by form_carry (data/irs/field_map_<year>.json). A year without a bundled form, or
a return needing a schedule not yet mapped for its year, gets an error from `fill_1040()`;
`report.generate_1040_pdf` then falls back to the summary layout.
"""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

IRS_DIR = Path(__file__).parent / "data" / "irs"
_ROOT = "topmostSubform[0]."
FORM_FILES = {2025: "f1040_2025.pdf"}

# Line -> field, 2025 Form 1040 (Cat. No. 11320B). "topmostSubform[0]." is left off every name.
_P1, _P2, _P3 = "Page1[0].", "Page2[0].", "Page3[0]."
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
    "4c_rollover": _P1 + "c1_35[0]", "5c_rollover": _P1 + "c1_38[0]",       # lines 4c and 5c: box 1 "Rollover"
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

# 2026 Form 1040: lines 12f, 24a-24c and 32a-32c are new and 13a/13b swapped places (13a is Schedule 1-A, 13b QBI).
# Matched by line number with form_carry and checked on a rendered fill (field names written into every box).
LINE_FIELDS[2026] = {
    "1a": _P1 + "f1_47[0]", "1b": _P1 + "f1_48[0]", "1c": _P1 + "f1_49[0]", "1d": _P1 + "f1_50[0]",
    "1e": _P1 + "f1_51[0]", "1f": _P1 + "f1_52[0]", "1g": _P1 + "f1_53[0]", "1h": _P1 + "f1_55[0]",
    "1z": _P1 + "f1_57[0]", "2a": _P1 + "f1_58[0]", "2b": _P1 + "f1_59[0]", "3a": _P1 + "f1_60[0]",
    "3b": _P1 + "f1_61[0]", "4a": _P1 + "f1_62[0]", "4b": _P1 + "f1_63[0]", "5a": _P1 + "f1_65[0]",
    "5b": _P1 + "f1_66[0]", "6a": _P1 + "f1_68[0]", "6b": _P1 + "f1_69[0]", "7a": _P1 + "f1_70[0]",
    "8": _P1 + "f1_72[0]", "9": _P1 + "f1_73[0]", "10": _P1 + "f1_74[0]", "11a": _P1 + "f1_75[0]",
    "11b": _P2 + "f2_01[0]", "12e": _P2 + "f2_02[0]", "12f": _P2 + "f2_03[0]", "13a": _P2 + "f2_04[0]",
    "13b": _P2 + "f2_05[0]", "14": _P2 + "f2_06[0]", "15": _P2 + "f2_07[0]", "16": _P2 + "f2_09[0]",
    "17": _P2 + "f2_10[0]", "18": _P2 + "f2_11[0]", "19": _P2 + "f2_12[0]", "20": _P2 + "f2_13[0]",
    "21": _P2 + "f2_14[0]", "22": _P2 + "f2_15[0]", "23": _P2 + "f2_16[0]", "24a": _P2 + "f2_17[0]",
    "24b": _P2 + "f2_18[0]", "24c": _P2 + "f2_19[0]", "25a": _P2 + "Line25_ReadOrder[0].f2_20[0]",
    "25b": _P2 + "f2_21[0]", "25c": _P2 + "f2_22[0]", "25d": _P2 + "f2_23[0]", "26": _P2 + "f2_24[0]",
    "27a": _P2 + "f2_26[0]", "28": _P2 + "f2_27[0]", "29": _P2 + "f2_28[0]", "30": _P2 + "f2_29[0]",
    "31": _P2 + "Line31-32_ReadOrder[0].f2_30[0]", "32a": _P2 + "Line31-32_ReadOrder[0].f2_31[0]",
    "32b": _P2 + "f2_32[0]", "32c": _P2 + "f2_33[0]", "33": _P2 + "f2_34[0]", "34": _P2 + "f2_35[0]",
    "35a": _P2 + "f2_36[0]", "36": _P2 + "f2_39[0]", "37": _P2 + "f2_40[0]", "38": _P2 + "f2_41[0]",
}
HEADER_FIELDS[2026] = {
    "first_name": _P1 + "f1_14[0]", "last_name": _P1 + "f1_15[0]", "ssn": _P1 + "f1_16[0]",
    "spouse_first_name": _P1 + "f1_17[0]", "spouse_last_name": _P1 + "f1_18[0]", "spouse_ssn": _P1 + "f1_19[0]",
    "address": _P1 + "Address_ReadOrder[0].f1_20[0]", "apt": _P1 + "Address_ReadOrder[0].f1_21[0]",
    "city": _P1 + "Address_ReadOrder[0].f1_22[0]", "state": _P1 + "Address_ReadOrder[0].f1_23[0]",
    "zip": _P1 + "Address_ReadOrder[0].f1_24[0]", "foreign_country": _P1 + "Address_ReadOrder[0].f1_25[0]",
    "foreign_province": _P1 + "Address_ReadOrder[0].f1_26[0]",
    "foreign_postal_code": _P1 + "Address_ReadOrder[0].f1_27[0]", "hoh_qss_child_name": _P1 + "f1_29[0]",
    "spouse_occupation": _P2 + "f2_47[0]", "phone": _P2 + "f2_49[0]", "email": _P2 + "f2_50[0]",
    "mfs_spouse_name": _P1 + "f1_28[0]", "occupation": _P2 + "f2_45[0]",
}
CHECKBOXES[2026] = {
    "filing_status_1_3": _P1 + "c1_8[0]", "you_dependent": _P2 + "c2_1[0]", "spouse_dependent": _P2 + "c2_2[0]",
    "born_before": _P2 + "c2_5[0]", "blind": _P2 + "c2_6[0]", "spouse_born_before": _P2 + "c2_7[0]",
    "spouse_blind": _P2 + "c2_8[0]", "more_than_four_dependents": _P1 + "Dependents_ReadOrder[0].c1_13[0]",
    "filing_status_4_5": _P1 + "HOH-QSS_ReadOrder[0].c1_8[0]", "digital_assets": _P1 + "c1_10[0]",
    "4c_rollover": _P1 + "c1_37[0]", "5c_rollover": _P1 + "c1_40[0]",
}
FORM_FILES[2026] = "f1040_2026.pdf"
DEPENDENT_FIELDS[2026] = [
    {"first_name": _DEP + f"Row1[0].f1_{31 + i}[0]", "last_name": _DEP + f"Row2[0].f1_{35 + i}[0]",
     "ssn": _DEP + f"Row3[0].f1_{39 + i}[0]", "relationship": _DEP + f"Row4[0].f1_{43 + i}[0]",
     "lived_with_you": _DEP + f"Row5[0].Dependent{i + 1}[0].c1_{14 + 2 * i}[0]",
     "in_us": _DEP + f"Row5[0].Dependent{i + 1}[0].c1_{15 + 2 * i}[0]",
     "student": _DEP + f"Row6[0].Dependent{i + 1}[0].c1_{22 + 2 * i}[0]",
     "disabled": _DEP + f"Row6[0].Dependent{i + 1}[0].c1_{23 + 2 * i}[0]",
     "credit": _DEP + f"Row7[0].Dependent{i + 1}[0].c1_{30 + i}[0]"}
    for i in range(4)
]

# Schedules 1, 2 and 3 (2025): the IRS file, the root of its field names, line -> field, and the header fields.
# Attachment sequence: Schedules 1 (01), 1-A (1A), 2, 3 (02, 03), A (07), B (08), C (09), SE (17)
SCHEDULE_ORDER = ["schedule_1", "schedule_1a", "schedule_2", "schedule_3", "schedule_a", "schedule_b", "schedule_c",
                  "schedule_d", "form_8949", "schedule_e", "schedule_se", "form_6251", "schedule_8812", "form_8863",
                  "form_8880", "form_8995", "form_8959", "form_8960", "form_8962"]       # D (12), 8949 (12A), E (13)
# ... SE (17), 6251 (32), 8812 (47), 8863 (50), 8880 (54), 8995 (55), 8959 (71), 8960 (72), 8962 (73)
SCHEDULE_FILES = {"schedule_1": {2025: "f1040s1_2025.pdf"}, "schedule_2": {2025: "f1040s2_2025.pdf"},
                  "schedule_3": {2025: "f1040s3_2025.pdf"}, "schedule_b": {2025: "f1040sb_2025.pdf"},
                  "schedule_c": {2025: "f1040sc_2025.pdf"}, "schedule_se": {2025: "f1040sse_2025.pdf"},
                  "schedule_a": {2025: "f1040sa_2025.pdf"}, "schedule_1a": {2025: "f1040s1a_2025.pdf"},
                  "schedule_8812": {2025: "f1040s8_2025.pdf"}, "form_8880": {2025: "f8880_2025.pdf"},
                  "form_8995": {2025: "f8995_2025.pdf"}, "form_8959": {2025: "f8959_2025.pdf"},
                  "form_8960": {2025: "f8960_2025.pdf"}, "form_6251": {2025: "f6251_2025.pdf"},
                  "form_8962": {2025: "f8962_2025.pdf"}, "form_8863": {2025: "f8863_2025.pdf"},
                  "schedule_d": {2025: "f1040sd_2025.pdf"}, "form_8949": {2025: "f8949_2025.pdf"},
                  "schedule_e": {2025: "f1040se_2025.pdf"}}
SCHEDULE_ROOTS = {"schedule_1": "topmostSubform[0].", "schedule_2": "form1[0].", "schedule_3": "topmostSubform[0].",
                  "schedule_b": "topmostSubform[0].", "schedule_c": "topmostSubform[0].", "schedule_se": "topmostSubform[0].",
                  "schedule_a": "form1[0].", "schedule_1a": "form1[0].", "schedule_8812": "topmostSubform[0].",
                  "form_8880": "topmostSubform[0].", "form_8995": "topmostSubform[0].", "form_8959": "topmostSubform[0].",
                  "form_8960": "topmostSubform[0].", "form_6251": "topmostSubform[0].", "form_8962": "topmostSubform[0].",
                  "form_8863": "topmostSubform[0].", "schedule_d": "topmostSubform[0].", "form_8949": "topmostSubform[0].",
                  "schedule_e": "topmostSubform[0]."}
SCHEDULE_PREFIX = {"schedule_1": "Schedule1_", "schedule_2": "Schedule2_", "schedule_3": "Schedule3_",
                   "schedule_b": "ScheduleB_", "schedule_c": "ScheduleC_", "schedule_se": "ScheduleSE_",
                   "schedule_a": "ScheduleA_", "schedule_1a": "Schedule1A_", "schedule_8812": "Schedule8812_",
                   "form_8880": "Form8880_", "form_8995": "Form8995_", "form_8959": "Form8959_",
                   "form_8960": "Form8960_", "form_6251": "Form6251_", "form_8962": "Form8962_", "form_8863": "Form8863_",
                   "schedule_d": "ScheduleD_", "form_8949": "Form8949_", "schedule_e": "ScheduleE_"}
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
        "boxes": {"8": _P1 + "Line8_ReadOrder[0].c1_6[0]"},           # line 8: "If not required [Form 5329], check here"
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
    "schedule_b": {2025: {
        "name": _P1 + "f1_01[0]", "ssn": _P1 + "f1_02[0]",
        # Part I rows "1.n" (payer "1.n.payer"), Part II rows "5.n"; the first row of each part sits in its own group
        "lines": {**{'1.1': 'Page1[0].f1_04[0]', '1.2': 'Page1[0].f1_06[0]', '1.3': 'Page1[0].f1_08[0]', '1.4': 'Page1[0].f1_10[0]', '1.5': 'Page1[0].f1_12[0]', '1.6': 'Page1[0].f1_14[0]', '1.7': 'Page1[0].f1_16[0]', '1.8': 'Page1[0].f1_18[0]', '1.9': 'Page1[0].f1_20[0]', '1.10': 'Page1[0].f1_22[0]', '1.11': 'Page1[0].f1_24[0]', '1.12': 'Page1[0].f1_26[0]', '1.13': 'Page1[0].f1_28[0]', '1.14': 'Page1[0].f1_30[0]'}, "2": _P1 + "f1_31[0]", "3": _P1 + "f1_32[0]", "4": _P1 + "f1_33[0]",
                  **{'5.1': 'Page1[0].f1_35[0]', '5.2': 'Page1[0].f1_37[0]', '5.3': 'Page1[0].f1_39[0]', '5.4': 'Page1[0].f1_41[0]', '5.5': 'Page1[0].f1_43[0]', '5.6': 'Page1[0].f1_45[0]', '5.7': 'Page1[0].f1_47[0]', '5.8': 'Page1[0].f1_49[0]', '5.9': 'Page1[0].f1_51[0]', '5.10': 'Page1[0].f1_53[0]', '5.11': 'Page1[0].f1_55[0]', '5.12': 'Page1[0].f1_57[0]', '5.13': 'Page1[0].f1_59[0]', '5.14': 'Page1[0].f1_61[0]', '5.15': 'Page1[0].f1_63[0]'}, "6": _P1 + "f1_64[0]"},
        "texts": {**{f"1.{n}.payer": _P1 + f"f1_{3 + 2 * (n - 1):02d}[0]" for n in range(2, 15)},
                  "1.1.payer": _P1 + "Line1_ReadOrder[0].f1_03[0]",
                  **{f"5.{n}.payer": _P1 + f"f1_{34 + 2 * (n - 1)}[0]" for n in range(2, 16)},
                  "5.1.payer": _P1 + "ReadOrderControl[0].f1_34[0]"},
        "boxes": {"7a": _P1 + "TagcorrectingSubform[0].c1_1[0]", "7b": _P1 + "c1_2[0]", "8": _P1 + "c1_3[0]"},
        "descriptions": {},
    }},
    "schedule_c": {2025: {
        "name": _P1 + "f1_1[0]", "ssn": _P1 + "f1_2[0]",
        "header": {"description": _P1 + "f1_3[0]", "code": _P1 + "BComb[0].f1_4[0]", "name": _P1 + "f1_5[0]",
                   "ein": _P1 + "DComb[0].f1_6[0]", "address": _P1 + "f1_7[0]", "city_state_zip": _P1 + "f1_8[0]"},
        "lines": {"1": _P1 + "f1_10[0]", "2": _P1 + "f1_11[0]", "3": _P1 + "f1_12[0]", "4": _P1 + "f1_13[0]",
                  "5": _P1 + "f1_14[0]", "6": _P1 + "f1_15[0]", "7": _P1 + "f1_16[0]",
                  **{line: _P1 + f"Lines8-17[0].f1_{n}[0]" for line, n in (
                      ("8", 17), ("9", 18), ("10", 19), ("11", 20), ("12", 21), ("13", 22), ("14", 23), ("15", 24),
                      ("16a", 25), ("16b", 26), ("17", 27))},
                  **{line: _P1 + f"Lines18-27[0].f1_{n}[0]" for line, n in (
                      ("18", 28), ("19", 29), ("20a", 30), ("20b", 31), ("21", 32), ("22", 33), ("23", 34),
                      ("24a", 35), ("24b", 36), ("25", 37), ("26", 38), ("27a", 40), ("27b", 39))},
                  "28": _P1 + "f1_41[0]", "29": _P1 + "f1_42[0]", "30": _P1 + "f1_45[0]", "31": _P1 + "f1_46[0]",
                  "42": _P2 + "f2_8[0]", "48": _P2 + "f2_33[0]", "v.1": _P2 + "PartVTable[0].Item1[0].f2_16[0]"},
        "texts": {"v.1.description": _P2 + "PartVTable[0].Item1[0].f2_15[0]"},
        "boxes": {"F": _P1 + "c1_1[0]", "G": _P1 + "c1_2[0]", "H": _P1 + "c1_3[0]", "I": _P1 + "c1_4[0]",
                  "J": _P1 + "c1_5[0]"},
        "descriptions": {},
    }},
    "schedule_a": {2025: {
        "name": _P1 + "f1_1[0]", "ssn": _P1 + "f1_2[0]",
        "lines": {"1": _P1 + "f1_3[0]", "2": _P1 + "Line2_ReadOrder[0].f1_4[0]", "3": _P1 + "f1_5[0]", "4": _P1 + "f1_6[0]", "5a": _P1 + "f1_7[0]", "5b": _P1 + "f1_8[0]", "5c": _P1 + "f1_9[0]", "5d": _P1 + "f1_10[0]", "5e": _P1 + "f1_11[0]", "6": _P1 + "f1_13[0]", "7": _P1 + "f1_14[0]", "8a": _P1 + "f1_15[0]", "8b": _P1 + "f1_17[0]", "8c": _P1 + "f1_18[0]", "8e": _P1 + "f1_20[0]", "9": _P1 + "f1_21[0]", "10": _P1 + "f1_22[0]", "11": _P1 + "f1_23[0]", "12": _P1 + "f1_24[0]", "13": _P1 + "f1_25[0]", "14": _P1 + "f1_26[0]", "15": _P1 + "f1_27[0]", "16": _P1 + "f1_29[0]", "17": _P1 + "f1_30[0]"},
        "descriptions": {"6": _P1 + "f1_12[0]", "8b": _P1 + "Line8b_ReadOrder[0].f1_16[0]", "16": _P1 + "f1_28[0]"},
    }},
    "schedule_1a": {2025: {
        "name": _P1 + "f1_01[0]", "ssn": _P1 + "f1_02[0]",
        "lines": {"1": _P1 + "f1_03[0]", "2a": _P1 + "f1_04[0]", "2b": _P1 + "f1_05[0]", "2c": _P1 + "f1_06[0]", "2d": _P1 + "f1_07[0]", "2e": _P1 + "f1_08[0]", "3": _P1 + "f1_09[0]", "4a": _P1 + "f1_10[0]", "4b": _P1 + "f1_11[0]", "4c": _P1 + "f1_12[0]", "5": _P1 + "f1_13[0]", "6": _P1 + "f1_14[0]", "7": _P1 + "f1_15[0]", "8": _P1 + "f1_16[0]", "9": _P1 + "f1_17[0]", "10": _P1 + "f1_18[0]", "11": _P1 + "f1_19[0]", "12": _P1 + "f1_20[0]", "13": _P1 + "f1_21[0]", "14a": _P1 + "f1_22[0]", "14b": _P1 + "f1_23[0]", "14c": _P1 + "f1_24[0]", "15": _P1 + "f1_25[0]", "16": _P1 + "f1_26[0]", "17": _P1 + "f1_27[0]", "18": _P1 + "f1_28[0]", "19": _P1 + "f1_29[0]", "20": _P1 + "f1_30[0]", "21": _P1 + "f1_31[0]", "23": _P2 + "f2_07[0]", "24": _P2 + "f2_08[0]", "25": _P2 + "f2_09[0]", "26": _P2 + "f2_10[0]", "27": _P2 + "f2_11[0]", "28": _P2 + "f2_12[0]", "29": _P2 + "f2_13[0]", "30": _P2 + "f2_14[0]", "31": _P2 + "f2_15[0]", "32": _P2 + "f2_16[0]", "33": _P2 + "f2_17[0]", "34": _P2 + "f2_18[0]", "35": _P2 + "f2_19[0]", "36a": _P2 + "f2_20[0]", "36b": _P2 + "f2_21[0]", "37": _P2 + "f2_22[0]", "38": _P2 + "f2_23[0]",
                  "22a.ii": _P2 + "Table_Line22[0].Line22a[0].f2_02[0]", "22a.iii": _P2 + "Table_Line22[0].Line22a[0].f2_03[0]",
                  "22b.ii": _P2 + "Table_Line22[0].Line22b[0].f2_05[0]", "22b.iii": _P2 + "Table_Line22[0].Line22b[0].f2_06[0]"},
        "texts": {"22a.vin": _P2 + "Table_Line22[0].Line22a[0].VIN-1_Comb[0].f2_01[0]"},
        "descriptions": {},
    }},
    "schedule_8812": {2025: {
        "name": _P1 + "f1_1[0]", "ssn": _P1 + "f1_2[0]",
        "lines": {"1": _P1 + "f1_3[0]", "2a": _P1 + "f1_4[0]", "2b": _P1 + "f1_5[0]", "2c": _P1 + "f1_6[0]", "2d": _P1 + "f1_7[0]", "3": _P1 + "f1_8[0]", "4": _P1 + "f1_9[0]", "5": _P1 + "f1_10[0]", "7": _P1 + "f1_12[0]", "8": _P1 + "f1_13[0]", "9": _P1 + "f1_14[0]", "10": _P1 + "f1_15[0]", "11": _P1 + "f1_16[0]", "12": _P1 + "f1_17[0]", "13": _P1 + "f1_18[0]", "14": _P1 + "f1_19[0]", "6": _P1 + "Line6ReadOrder[0].f1_11[0]", "16a": _P2 + "f2_2[0]", "16b": _P2 + "f2_4[0]", "17": _P2 + "f2_5[0]", "18a": _P2 + "f2_6[0]", "18b": _P2 + "f2_7[0]", "19": _P2 + "f2_8[0]", "20": _P2 + "f2_9[0]", "21": _P2 + "f2_10[0]", "22": _P2 + "f2_11[0]", "23": _P2 + "f2_12[0]", "24": _P2 + "f2_13[0]", "25": _P2 + "f2_14[0]", "26": _P2 + "f2_15[0]", "27": _P2 + "f2_16[0]"},
        "texts": {"16b.count": _P2 + "f2_3[0]"},
        "boxes": {"12": _P1 + "c1_1[0]", "19": _P2 + "c2_1[0]", "next": _P2 + "c2_2[0]"},   # /1 No, /2 Yes
        "descriptions": {},
    }},
    "form_8880": {2025: {
        "name": _P1 + "f1_1[0]", "ssn": _P1 + "f1_2[0]",
        "lines": {"1.a": _P1 + "Table_Ln1-6[0].BodyRow1[0].f1_3[0]", "1.b": _P1 + "Table_Ln1-6[0].BodyRow1[0].f1_4[0]", "2.a": _P1 + "Table_Ln1-6[0].BodyRow2[0].f1_5[0]", "2.b": _P1 + "Table_Ln1-6[0].BodyRow2[0].f1_6[0]", "3.a": _P1 + "Table_Ln1-6[0].BodyRow3[0].f1_7[0]", "3.b": _P1 + "Table_Ln1-6[0].BodyRow3[0].f1_8[0]", "4.a": _P1 + "Table_Ln1-6[0].BodyRow4[0].f1_9[0]", "4.b": _P1 + "Table_Ln1-6[0].BodyRow4[0].f1_10[0]", "5.a": _P1 + "Table_Ln1-6[0].BodyRow5[0].f1_11[0]", "5.b": _P1 + "Table_Ln1-6[0].BodyRow5[0].f1_12[0]", "6.a": _P1 + "Table_Ln1-6[0].BodyRow6[0].f1_13[0]", "6.b": _P1 + "Table_Ln1-6[0].BodyRow6[0].f1_14[0]", "7": _P1 + "f1_15[0]", "8": _P1 + "f1_16[0]", "10": _P1 + "f1_18[0]", "11": _P1 + "f1_19[0]", "12": _P1 + "f1_20[0]"},
        "texts": {"9.rate": _P1 + "f1_17[0]"},                               # the digits after "x 0."
        "descriptions": {},
    }},
    "form_8995": {2025: {
        "name": _P1 + "f1_01[0]", "ssn": _P1 + "f1_02[0]",
        "lines": {"1i.c": _P1 + "Table[0].Row1i[0].f1_05[0]", "2": _P1 + "Line2_ReadOrder[0].f1_18[0]", "6": _P1 + "Line6_ReadOrder[0].f1_22[0]", "3": _P1 + "f1_19[0]", "4": _P1 + "f1_20[0]", "5": _P1 + "f1_21[0]", "7": _P1 + "f1_23[0]", "8": _P1 + "f1_24[0]", "9": _P1 + "f1_25[0]", "10": _P1 + "f1_26[0]", "11": _P1 + "f1_27[0]", "12": _P1 + "f1_28[0]", "13": _P1 + "f1_29[0]", "14": _P1 + "f1_30[0]", "15": _P1 + "f1_31[0]"},
        "texts": {"1i.name": _P1 + "Table[0].Row1i[0].f1_03[0]", "1i.tin": _P1 + "Table[0].Row1i[0].f1_04[0]"},
        "descriptions": {},
    }},
    "form_8962": {2025: {
        "name": _P1 + "f1_1[0]", "ssn": _P1 + "f1_2[0]",
        "lines": {"1": _P1 + "f1_3[0]", "2a": _P1 + "f1_4[0]", "2b": _P1 + "f1_5[0]", "3": _P1 + "f1_6[0]", "4": _P1 + "f1_7[0]", "8a": _P1 + "f1_10[0]", "8b": _P1 + "f1_11[0]", "24": _P1 + "f1_91[0]", "25": _P1 + "f1_92[0]", "26": _P1 + "f1_93[0]", "27": _P1 + "f1_94[0]", "28": _P1 + "f1_95[0]", "29": _P1 + "f1_96[0]", "11.a": _P1 + "Part2Table1[0].BodyRow1[0].f1_13[0]", "11.b": _P1 + "Part2Table1[0].BodyRow1[0].f1_14[0]", "11.c": _P1 + "Part2Table1[0].BodyRow1[0].f1_15[0]", "11.d": _P1 + "Part2Table1[0].BodyRow1[0].f1_16[0]", "11.e": _P1 + "Part2Table1[0].BodyRow1[0].f1_17[0]", "11.f": _P1 + "Part2Table1[0].BodyRow1[0].f1_18[0]", "12.a": _P1 + "Part2Table2[0].BodyRow1[0].f1_19[0]", "12.b": _P1 + "Part2Table2[0].BodyRow1[0].f1_20[0]", "12.c": _P1 + "Part2Table2[0].BodyRow1[0].f1_21[0]", "12.d": _P1 + "Part2Table2[0].BodyRow1[0].f1_22[0]", "12.e": _P1 + "Part2Table2[0].BodyRow1[0].f1_23[0]", "12.f": _P1 + "Part2Table2[0].BodyRow1[0].f1_24[0]", "13.a": _P1 + "Part2Table2[0].BodyRow2[0].f1_25[0]", "13.b": _P1 + "Part2Table2[0].BodyRow2[0].f1_26[0]", "13.c": _P1 + "Part2Table2[0].BodyRow2[0].f1_27[0]", "13.d": _P1 + "Part2Table2[0].BodyRow2[0].f1_28[0]", "13.e": _P1 + "Part2Table2[0].BodyRow2[0].f1_29[0]", "13.f": _P1 + "Part2Table2[0].BodyRow2[0].f1_30[0]", "14.a": _P1 + "Part2Table2[0].BodyRow3[0].f1_31[0]", "14.b": _P1 + "Part2Table2[0].BodyRow3[0].f1_32[0]", "14.c": _P1 + "Part2Table2[0].BodyRow3[0].f1_33[0]", "14.d": _P1 + "Part2Table2[0].BodyRow3[0].f1_34[0]", "14.e": _P1 + "Part2Table2[0].BodyRow3[0].f1_35[0]", "14.f": _P1 + "Part2Table2[0].BodyRow3[0].f1_36[0]", "15.a": _P1 + "Part2Table2[0].BodyRow4[0].f1_37[0]", "15.b": _P1 + "Part2Table2[0].BodyRow4[0].f1_38[0]", "15.c": _P1 + "Part2Table2[0].BodyRow4[0].f1_39[0]", "15.d": _P1 + "Part2Table2[0].BodyRow4[0].f1_40[0]", "15.e": _P1 + "Part2Table2[0].BodyRow4[0].f1_41[0]", "15.f": _P1 + "Part2Table2[0].BodyRow4[0].f1_42[0]", "16.a": _P1 + "Part2Table2[0].BodyRow5[0].f1_43[0]", "16.b": _P1 + "Part2Table2[0].BodyRow5[0].f1_44[0]", "16.c": _P1 + "Part2Table2[0].BodyRow5[0].f1_45[0]", "16.d": _P1 + "Part2Table2[0].BodyRow5[0].f1_46[0]", "16.e": _P1 + "Part2Table2[0].BodyRow5[0].f1_47[0]", "16.f": _P1 + "Part2Table2[0].BodyRow5[0].f1_48[0]", "17.a": _P1 + "Part2Table2[0].BodyRow6[0].f1_49[0]", "17.b": _P1 + "Part2Table2[0].BodyRow6[0].f1_50[0]", "17.c": _P1 + "Part2Table2[0].BodyRow6[0].f1_51[0]", "17.d": _P1 + "Part2Table2[0].BodyRow6[0].f1_52[0]", "17.e": _P1 + "Part2Table2[0].BodyRow6[0].f1_53[0]", "17.f": _P1 + "Part2Table2[0].BodyRow6[0].f1_54[0]", "18.a": _P1 + "Part2Table2[0].BodyRow7[0].f1_55[0]", "18.b": _P1 + "Part2Table2[0].BodyRow7[0].f1_56[0]", "18.c": _P1 + "Part2Table2[0].BodyRow7[0].f1_57[0]", "18.d": _P1 + "Part2Table2[0].BodyRow7[0].f1_58[0]", "18.e": _P1 + "Part2Table2[0].BodyRow7[0].f1_59[0]", "18.f": _P1 + "Part2Table2[0].BodyRow7[0].f1_60[0]", "19.a": _P1 + "Part2Table2[0].BodyRow8[0].f1_61[0]", "19.b": _P1 + "Part2Table2[0].BodyRow8[0].f1_62[0]", "19.c": _P1 + "Part2Table2[0].BodyRow8[0].f1_63[0]", "19.d": _P1 + "Part2Table2[0].BodyRow8[0].f1_64[0]", "19.e": _P1 + "Part2Table2[0].BodyRow8[0].f1_65[0]", "19.f": _P1 + "Part2Table2[0].BodyRow8[0].f1_66[0]", "20.a": _P1 + "Part2Table2[0].BodyRow9[0].f1_67[0]", "20.b": _P1 + "Part2Table2[0].BodyRow9[0].f1_68[0]", "20.c": _P1 + "Part2Table2[0].BodyRow9[0].f1_69[0]", "20.d": _P1 + "Part2Table2[0].BodyRow9[0].f1_70[0]", "20.e": _P1 + "Part2Table2[0].BodyRow9[0].f1_71[0]", "20.f": _P1 + "Part2Table2[0].BodyRow9[0].f1_72[0]", "21.a": _P1 + "Part2Table2[0].BodyRow10[0].f1_73[0]", "21.b": _P1 + "Part2Table2[0].BodyRow10[0].f1_74[0]", "21.c": _P1 + "Part2Table2[0].BodyRow10[0].f1_75[0]", "21.d": _P1 + "Part2Table2[0].BodyRow10[0].f1_76[0]", "21.e": _P1 + "Part2Table2[0].BodyRow10[0].f1_77[0]", "21.f": _P1 + "Part2Table2[0].BodyRow10[0].f1_78[0]", "22.a": _P1 + "Part2Table2[0].BodyRow11[0].f1_79[0]", "22.b": _P1 + "Part2Table2[0].BodyRow11[0].f1_80[0]", "22.c": _P1 + "Part2Table2[0].BodyRow11[0].f1_81[0]", "22.d": _P1 + "Part2Table2[0].BodyRow11[0].f1_82[0]", "22.e": _P1 + "Part2Table2[0].BodyRow11[0].f1_83[0]", "22.f": _P1 + "Part2Table2[0].BodyRow11[0].f1_84[0]", "23.a": _P1 + "Part2Table2[0].BodyRow12[0].f1_85[0]", "23.b": _P1 + "Part2Table2[0].BodyRow12[0].f1_86[0]", "23.c": _P1 + "Part2Table2[0].BodyRow12[0].f1_87[0]", "23.d": _P1 + "Part2Table2[0].BodyRow12[0].f1_88[0]", "23.e": _P1 + "Part2Table2[0].BodyRow12[0].f1_89[0]", "23.f": _P1 + "Part2Table2[0].BodyRow12[0].f1_90[0]"},
        "texts": {"5": _P1 + "f1_8[0]", "7": _P1 + "f1_9[0]"},
        # line 4: /1 Alaska, /2 Hawaii, /3 the other 48 states and DC; lines 9 and 10: /1 Yes, /2 No
        "boxes": {"4": _P1 + "c1_2[0]", "9": _P1 + "c1_4[0]", "10": _P1 + "c1_5[0]"},
        "descriptions": {},
    }},
    "form_8863": {2025: {
        "name": _P1 + "f1_1[0]", "ssn": None,                      # the SSN is three boxes on each page (header)
        "lines": {"1": _P1 + "f1_5[0]", "2": _P1 + "f1_6[0]", "3": _P1 + "f1_7[0]", "4": _P1 + "f1_8[0]", "5": _P1 + "f1_9[0]", "7": _P1 + "f1_12[0]", "8": _P1 + "f1_13[0]", "9": _P1 + "f1_14[0]", "10": _P1 + "f1_15[0]", "11": _P1 + "f1_16[0]", "12": _P1 + "f1_17[0]", "13": _P1 + "f1_18[0]", "14": _P1 + "f1_19[0]", "15": _P1 + "f1_20[0]", "16": _P1 + "f1_21[0]", "18": _P1 + "f1_24[0]", "19": _P1 + "f1_25[0]", "27": _P2 + "f2_31[0]", "28": _P2 + "f2_32[0]", "29": _P2 + "f2_33[0]", "30": _P2 + "f2_34[0]", "31": _P2 + "f2_35[0]"},
        "texts": {"6.whole": _P1 + "f1_10[0]", "6.frac": _P1 + "f1_11[0]", "17.whole": _P1 + "f1_22[0]",
                  "17.frac": _P1 + "f1_23[0]", "ssn.1": _P1 + "SocialSecurity[0].f1_2[0]",
                  "ssn.2": _P1 + "SocialSecurity[0].f1_3[0]", "ssn.3": _P1 + "SocialSecurity[0].f1_4[0]",
                  "p2.name": _P2 + "f2_1[0]", "p2.ssn.1": _P2 + "SSN[0].f2_2[0]", "p2.ssn.2": _P2 + "SSN[0].f2_3[0]",
                  "p2.ssn.3": _P2 + "SSN[0].f2_4[0]", "student.name": _P2 + "f2-5[0]",
                  "student.ssn.1": _P2 + "StudentSSN[0].f2_6[0]", "student.ssn.2": _P2 + "StudentSSN[0].f2_7[0]",
                  "student.ssn.3": _P2 + "StudentSSN[0].f2_8[0]"},
        "descriptions": {},
    }},
    "schedule_d": {2025: {
        "name": _P1 + "f1_1[0]", "ssn": _P1 + "f1_2[0]",
        "lines": {"1b.d": _P1 + "Table_PartI[0].Row1b[0].f1_7[0]", "1b.e": _P1 + "Table_PartI[0].Row1b[0].f1_8[0]",
                  "1b.h": _P1 + "Table_PartI[0].Row1b[0].f1_10[0]", "5": _P1 + "f1_20[0]", "7": _P1 + "f1_22[0]",
                  "8b.d": _P1 + "Table_PartII[0].Row8b[0].f1_27[0]", "8b.e": _P1 + "Table_PartII[0].Row8b[0].f1_28[0]",
                  "8b.h": _P1 + "Table_PartII[0].Row8b[0].f1_30[0]", "12": _P1 + "f1_40[0]", "13": _P1 + "f1_41[0]",
                  "15": _P1 + "f1_43[0]", "16": _P2 + "f2_1[0]", "18": _P2 + "f2_2[0]", "19": _P2 + "f2_3[0]",
                  "21": _P2 + "f2_4[0]"},
        # /1 Yes, /2 No on each question
        "boxes": {"qof": _P1 + "c1_1[0]", "17": _P2 + "c2_1[0]", "20": _P2 + "c2_2[0]", "22": _P2 + "c2_3[0]"},
        "descriptions": {},
    }},
    "form_8949": {2025: {
        "name": _P1 + "f1_01[0]", "ssn": _P1 + "f1_02[0]",
        "lines": {"1.1.d": _P1 + "Table_Line1_Part1[0].Row1[0].f1_06[0]", "1.1.e": _P1 + "Table_Line1_Part1[0].Row1[0].f1_07[0]", "1.1.f": _P1 + "Table_Line1_Part1[0].Row1[0].f1_08[0]", "1.1.g": _P1 + "Table_Line1_Part1[0].Row1[0].f1_09[0]", "1.1.h": _P1 + "Table_Line1_Part1[0].Row1[0].f1_10[0]", "1.2.d": _P1 + "f1_91[0]", "1.2.e": _P1 + "f1_92[0]", "1.2.f": _P1 + "Table_Line1_Part1[0].Row2[0].f1_16[0]", "1.2.g": _P1 + "f1_94[0]", "1.2.h": _P1 + "f1_95[0]", "1.3.d": _P1 + "Table_Line1_Part1[0].Row3[0].f1_22[0]", "1.3.e": _P1 + "Table_Line1_Part1[0].Row3[0].f1_23[0]", "1.3.f": _P1 + "Table_Line1_Part1[0].Row3[0].f1_24[0]", "1.3.g": _P1 + "Table_Line1_Part1[0].Row3[0].f1_25[0]", "1.3.h": _P1 + "Table_Line1_Part1[0].Row3[0].f1_26[0]", "1.4.d": _P1 + "Table_Line1_Part1[0].Row4[0].f1_30[0]", "1.4.e": _P1 + "Table_Line1_Part1[0].Row4[0].f1_31[0]", "1.4.f": _P1 + "Table_Line1_Part1[0].Row4[0].f1_32[0]", "1.4.g": _P1 + "Table_Line1_Part1[0].Row4[0].f1_33[0]", "1.4.h": _P1 + "Table_Line1_Part1[0].Row4[0].f1_34[0]", "1.5.d": _P1 + "Table_Line1_Part1[0].Row5[0].f1_38[0]", "1.5.e": _P1 + "Table_Line1_Part1[0].Row5[0].f1_39[0]", "1.5.f": _P1 + "Table_Line1_Part1[0].Row5[0].f1_40[0]", "1.5.g": _P1 + "Table_Line1_Part1[0].Row5[0].f1_41[0]", "1.5.h": _P1 + "Table_Line1_Part1[0].Row5[0].f1_42[0]", "1.6.d": _P1 + "Table_Line1_Part1[0].Row6[0].f1_46[0]", "1.6.e": _P1 + "Table_Line1_Part1[0].Row6[0].f1_47[0]", "1.6.f": _P1 + "Table_Line1_Part1[0].Row6[0].f1_48[0]", "1.6.g": _P1 + "Table_Line1_Part1[0].Row6[0].f1_49[0]", "1.6.h": _P1 + "Table_Line1_Part1[0].Row6[0].f1_50[0]", "1.7.d": _P1 + "Table_Line1_Part1[0].Row7[0].f1_54[0]", "1.7.e": _P1 + "Table_Line1_Part1[0].Row7[0].f1_55[0]", "1.7.f": _P1 + "Table_Line1_Part1[0].Row7[0].f1_56[0]", "1.7.g": _P1 + "Table_Line1_Part1[0].Row7[0].f1_57[0]", "1.7.h": _P1 + "Table_Line1_Part1[0].Row7[0].f1_58[0]", "1.8.d": _P1 + "Table_Line1_Part1[0].Row8[0].f1_62[0]", "1.8.e": _P1 + "Table_Line1_Part1[0].Row8[0].f1_63[0]", "1.8.f": _P1 + "Table_Line1_Part1[0].Row8[0].f1_64[0]", "1.8.g": _P1 + "Table_Line1_Part1[0].Row8[0].f1_65[0]", "1.8.h": _P1 + "Table_Line1_Part1[0].Row8[0].f1_66[0]", "1.9.d": _P1 + "Table_Line1_Part1[0].Row9[0].f1_70[0]", "1.9.e": _P1 + "Table_Line1_Part1[0].Row9[0].f1_71[0]", "1.9.f": _P1 + "Table_Line1_Part1[0].Row9[0].f1_72[0]", "1.9.g": _P1 + "Table_Line1_Part1[0].Row9[0].f1_73[0]", "1.9.h": _P1 + "Table_Line1_Part1[0].Row9[0].f1_74[0]", "1.10.d": _P1 + "Table_Line1_Part1[0].Row10[0].f1_78[0]", "1.10.e": _P1 + "Table_Line1_Part1[0].Row10[0].f1_79[0]", "1.10.f": _P1 + "Table_Line1_Part1[0].Row10[0].f1_80[0]", "1.10.g": _P1 + "Table_Line1_Part1[0].Row10[0].f1_81[0]", "1.10.h": _P1 + "Table_Line1_Part1[0].Row10[0].f1_82[0]", "1.11.d": _P1 + "Table_Line1_Part1[0].Row11[0].f1_86[0]", "1.11.e": _P1 + "Table_Line1_Part1[0].Row11[0].f1_87[0]", "1.11.f": _P1 + "Table_Line1_Part1[0].Row11[0].f1_88[0]", "1.11.g": _P1 + "Table_Line1_Part1[0].Row11[0].f1_89[0]", "1.11.h": _P1 + "Table_Line1_Part1[0].Row11[0].f1_90[0]", "2.1.d": _P2 + "Table_Line1_Part2[0].Row1[0].f2_06[0]", "2.1.e": _P2 + "Table_Line1_Part2[0].Row1[0].f2_07[0]", "2.1.f": _P2 + "Table_Line1_Part2[0].Row1[0].f2_08[0]", "2.1.g": _P2 + "Table_Line1_Part2[0].Row1[0].f2_09[0]", "2.1.h": _P2 + "Table_Line1_Part2[0].Row1[0].f2_10[0]", "2.2.d": _P2 + "f2_91[0]", "2.2.e": _P2 + "f2_92[0]", "2.2.f": _P2 + "Table_Line1_Part2[0].Row2[0].f2_16[0]", "2.2.g": _P2 + "f2_94[0]", "2.2.h": _P2 + "f2_95[0]", "2.3.d": _P2 + "Table_Line1_Part2[0].Row3[0].f2_22[0]", "2.3.e": _P2 + "Table_Line1_Part2[0].Row3[0].f2_23[0]", "2.3.f": _P2 + "Table_Line1_Part2[0].Row3[0].f2_24[0]", "2.3.g": _P2 + "Table_Line1_Part2[0].Row3[0].f2_25[0]", "2.3.h": _P2 + "Table_Line1_Part2[0].Row3[0].f2_26[0]", "2.4.d": _P2 + "Table_Line1_Part2[0].Row4[0].f2_30[0]", "2.4.e": _P2 + "Table_Line1_Part2[0].Row4[0].f2_31[0]", "2.4.f": _P2 + "Table_Line1_Part2[0].Row4[0].f2_32[0]", "2.4.g": _P2 + "Table_Line1_Part2[0].Row4[0].f2_33[0]", "2.4.h": _P2 + "Table_Line1_Part2[0].Row4[0].f2_34[0]", "2.5.d": _P2 + "Table_Line1_Part2[0].Row5[0].f2_38[0]", "2.5.e": _P2 + "Table_Line1_Part2[0].Row5[0].f2_39[0]", "2.5.f": _P2 + "Table_Line1_Part2[0].Row5[0].f2_40[0]", "2.5.g": _P2 + "Table_Line1_Part2[0].Row5[0].f2_41[0]", "2.5.h": _P2 + "Table_Line1_Part2[0].Row5[0].f2_42[0]", "2.6.d": _P2 + "Table_Line1_Part2[0].Row6[0].f2_46[0]", "2.6.e": _P2 + "Table_Line1_Part2[0].Row6[0].f2_47[0]", "2.6.f": _P2 + "Table_Line1_Part2[0].Row6[0].f2_48[0]", "2.6.g": _P2 + "Table_Line1_Part2[0].Row6[0].f2_49[0]", "2.6.h": _P2 + "Table_Line1_Part2[0].Row6[0].f2_50[0]", "2.7.d": _P2 + "Table_Line1_Part2[0].Row7[0].f2_54[0]", "2.7.e": _P2 + "Table_Line1_Part2[0].Row7[0].f2_55[0]", "2.7.f": _P2 + "Table_Line1_Part2[0].Row7[0].f2_56[0]", "2.7.g": _P2 + "Table_Line1_Part2[0].Row7[0].f2_57[0]", "2.7.h": _P2 + "Table_Line1_Part2[0].Row7[0].f2_58[0]", "2.8.d": _P2 + "Table_Line1_Part2[0].Row8[0].f2_62[0]", "2.8.e": _P2 + "Table_Line1_Part2[0].Row8[0].f2_63[0]", "2.8.f": _P2 + "Table_Line1_Part2[0].Row8[0].f2_64[0]", "2.8.g": _P2 + "Table_Line1_Part2[0].Row8[0].f2_65[0]", "2.8.h": _P2 + "Table_Line1_Part2[0].Row8[0].f2_66[0]", "2.9.d": _P2 + "Table_Line1_Part2[0].Row9[0].f2_70[0]", "2.9.e": _P2 + "Table_Line1_Part2[0].Row9[0].f2_71[0]", "2.9.f": _P2 + "Table_Line1_Part2[0].Row9[0].f2_72[0]", "2.9.g": _P2 + "Table_Line1_Part2[0].Row9[0].f2_73[0]", "2.9.h": _P2 + "Table_Line1_Part2[0].Row9[0].f2_74[0]", "2.10.d": _P2 + "Table_Line1_Part2[0].Row10[0].f2_78[0]", "2.10.e": _P2 + "Table_Line1_Part2[0].Row10[0].f2_79[0]", "2.10.f": _P2 + "Table_Line1_Part2[0].Row10[0].f2_80[0]", "2.10.g": _P2 + "Table_Line1_Part2[0].Row10[0].f2_81[0]", "2.10.h": _P2 + "Table_Line1_Part2[0].Row10[0].f2_82[0]", "2.11.d": _P2 + "Table_Line1_Part2[0].Row11[0].f2_86[0]", "2.11.e": _P2 + "Table_Line1_Part2[0].Row11[0].f2_87[0]", "2.11.f": _P2 + "Table_Line1_Part2[0].Row11[0].f2_88[0]", "2.11.g": _P2 + "Table_Line1_Part2[0].Row11[0].f2_89[0]", "2.11.h": _P2 + "Table_Line1_Part2[0].Row11[0].f2_90[0]"},
        "texts": {"1.1.a": _P1 + "Table_Line1_Part1[0].Row1[0].f1_03[0]", "1.1.b": _P1 + "Table_Line1_Part1[0].Row1[0].f1_04[0]", "1.1.c": _P1 + "Table_Line1_Part1[0].Row1[0].f1_05[0]", "1.2.a": _P1 + "Table_Line1_Part1[0].Row2[0].f1_11[0]", "1.2.b": _P1 + "Table_Line1_Part1[0].Row2[0].f1_12[0]", "1.2.c": _P1 + "Table_Line1_Part1[0].Row2[0].f1_13[0]", "1.3.a": _P1 + "Table_Line1_Part1[0].Row3[0].f1_19[0]", "1.3.b": _P1 + "Table_Line1_Part1[0].Row3[0].f1_20[0]", "1.3.c": _P1 + "Table_Line1_Part1[0].Row3[0].f1_21[0]", "1.4.a": _P1 + "Table_Line1_Part1[0].Row4[0].f1_27[0]", "1.4.b": _P1 + "Table_Line1_Part1[0].Row4[0].f1_28[0]", "1.4.c": _P1 + "Table_Line1_Part1[0].Row4[0].f1_29[0]", "1.5.a": _P1 + "Table_Line1_Part1[0].Row5[0].f1_35[0]", "1.5.b": _P1 + "Table_Line1_Part1[0].Row5[0].f1_36[0]", "1.5.c": _P1 + "Table_Line1_Part1[0].Row5[0].f1_37[0]", "1.6.a": _P1 + "Table_Line1_Part1[0].Row6[0].f1_43[0]", "1.6.b": _P1 + "Table_Line1_Part1[0].Row6[0].f1_44[0]", "1.6.c": _P1 + "Table_Line1_Part1[0].Row6[0].f1_45[0]", "1.7.a": _P1 + "Table_Line1_Part1[0].Row7[0].f1_51[0]", "1.7.b": _P1 + "Table_Line1_Part1[0].Row7[0].f1_52[0]", "1.7.c": _P1 + "Table_Line1_Part1[0].Row7[0].f1_53[0]", "1.8.a": _P1 + "Table_Line1_Part1[0].Row8[0].f1_59[0]", "1.8.b": _P1 + "Table_Line1_Part1[0].Row8[0].f1_60[0]", "1.8.c": _P1 + "Table_Line1_Part1[0].Row8[0].f1_61[0]", "1.9.a": _P1 + "Table_Line1_Part1[0].Row9[0].f1_67[0]", "1.9.b": _P1 + "Table_Line1_Part1[0].Row9[0].f1_68[0]", "1.9.c": _P1 + "Table_Line1_Part1[0].Row9[0].f1_69[0]", "1.10.a": _P1 + "Table_Line1_Part1[0].Row10[0].f1_75[0]", "1.10.b": _P1 + "Table_Line1_Part1[0].Row10[0].f1_76[0]", "1.10.c": _P1 + "Table_Line1_Part1[0].Row10[0].f1_77[0]", "1.11.a": _P1 + "Table_Line1_Part1[0].Row11[0].f1_83[0]", "1.11.b": _P1 + "Table_Line1_Part1[0].Row11[0].f1_84[0]", "1.11.c": _P1 + "Table_Line1_Part1[0].Row11[0].f1_85[0]", "2.1.a": _P2 + "Table_Line1_Part2[0].Row1[0].f2_03[0]", "2.1.b": _P2 + "Table_Line1_Part2[0].Row1[0].f2_04[0]", "2.1.c": _P2 + "Table_Line1_Part2[0].Row1[0].f2_05[0]", "2.2.a": _P2 + "Table_Line1_Part2[0].Row2[0].f2_11[0]", "2.2.b": _P2 + "Table_Line1_Part2[0].Row2[0].f2_12[0]", "2.2.c": _P2 + "Table_Line1_Part2[0].Row2[0].f2_13[0]", "2.3.a": _P2 + "Table_Line1_Part2[0].Row3[0].f2_19[0]", "2.3.b": _P2 + "Table_Line1_Part2[0].Row3[0].f2_20[0]", "2.3.c": _P2 + "Table_Line1_Part2[0].Row3[0].f2_21[0]", "2.4.a": _P2 + "Table_Line1_Part2[0].Row4[0].f2_27[0]", "2.4.b": _P2 + "Table_Line1_Part2[0].Row4[0].f2_28[0]", "2.4.c": _P2 + "Table_Line1_Part2[0].Row4[0].f2_29[0]", "2.5.a": _P2 + "Table_Line1_Part2[0].Row5[0].f2_35[0]", "2.5.b": _P2 + "Table_Line1_Part2[0].Row5[0].f2_36[0]", "2.5.c": _P2 + "Table_Line1_Part2[0].Row5[0].f2_37[0]", "2.6.a": _P2 + "Table_Line1_Part2[0].Row6[0].f2_43[0]", "2.6.b": _P2 + "Table_Line1_Part2[0].Row6[0].f2_44[0]", "2.6.c": _P2 + "Table_Line1_Part2[0].Row6[0].f2_45[0]", "2.7.a": _P2 + "Table_Line1_Part2[0].Row7[0].f2_51[0]", "2.7.b": _P2 + "Table_Line1_Part2[0].Row7[0].f2_52[0]", "2.7.c": _P2 + "Table_Line1_Part2[0].Row7[0].f2_53[0]", "2.8.a": _P2 + "Table_Line1_Part2[0].Row8[0].f2_59[0]", "2.8.b": _P2 + "Table_Line1_Part2[0].Row8[0].f2_60[0]", "2.8.c": _P2 + "Table_Line1_Part2[0].Row8[0].f2_61[0]", "2.9.a": _P2 + "Table_Line1_Part2[0].Row9[0].f2_67[0]", "2.9.b": _P2 + "Table_Line1_Part2[0].Row9[0].f2_68[0]", "2.9.c": _P2 + "Table_Line1_Part2[0].Row9[0].f2_69[0]", "2.10.a": _P2 + "Table_Line1_Part2[0].Row10[0].f2_75[0]", "2.10.b": _P2 + "Table_Line1_Part2[0].Row10[0].f2_76[0]", "2.10.c": _P2 + "Table_Line1_Part2[0].Row10[0].f2_77[0]", "2.11.a": _P2 + "Table_Line1_Part2[0].Row11[0].f2_83[0]", "2.11.b": _P2 + "Table_Line1_Part2[0].Row11[0].f2_84[0]", "2.11.c": _P2 + "Table_Line1_Part2[0].Row11[0].f2_85[0]"},
        "boxes": {"box1": _P1 + "c1_1[0]", "box2": _P2 + "c2_1[0]"},     # /1 = box A (Part I), box D (Part II)
        "descriptions": {},
    }},
    "schedule_e": {2025: {
        "name": _P1 + "f1_1[0]", "ssn": _P1 + "f1_2[0]",
        "lines": {"3.A": _P1 + "Table_Income[0].Line3[0].f1_16[0]", "4.A": _P1 + "Table_Income[0].Line4[0].f1_19[0]",
                  "19.A": _P1 + "Table_Expenses[0].Line19[0].f1_65[0]", "20.A": _P1 + "Table_Expenses[0].Line20[0].f1_68[0]",
                  "21.A": _P1 + "Table_Expenses[0].Line21[0].f1_71[0]", "22.A": _P1 + "Table_Expenses[0].Line22[0].f1_74[0]",
                  "23a": _P1 + "f1_77[0]", "23b": _P1 + "f1_78[0]", "23e": _P1 + "f1_81[0]", "24": _P1 + "f1_82[0]",
                  "25": _P1 + "f1_83[0]", "26": _P1 + "f1_84[0]", "28.A.g": _P2 + "Table_Line28g-k[0].RowA[0].f2_15[0]", "28.A.h": _P2 + "Table_Line28g-k[0].RowA[0].f2_16[0]", "28.A.i": _P2 + "Table_Line28g-k[0].RowA[0].f2_17[0]", "28.A.j": _P2 + "Table_Line28g-k[0].RowA[0].f2_18[0]", "28.A.k": _P2 + "Table_Line28g-k[0].RowA[0].f2_19[0]", "28.B.g": _P2 + "Table_Line28g-k[0].RowB[0].f2_20[0]", "28.B.h": _P2 + "Table_Line28g-k[0].RowB[0].f2_21[0]", "28.B.i": _P2 + "Table_Line28g-k[0].RowB[0].f2_22[0]", "28.B.j": _P2 + "Table_Line28g-k[0].RowB[0].f2_23[0]", "28.B.k": _P2 + "Table_Line28g-k[0].RowB[0].f2_24[0]", "28.C.g": _P2 + "Table_Line28g-k[0].RowC[0].f2_25[0]", "28.C.h": _P2 + "Table_Line28g-k[0].RowC[0].f2_26[0]", "28.C.i": _P2 + "Table_Line28g-k[0].RowC[0].f2_27[0]", "28.C.j": _P2 + "Table_Line28g-k[0].RowC[0].f2_28[0]", "28.C.k": _P2 + "Table_Line28g-k[0].RowC[0].f2_29[0]", "28.D.g": _P2 + "Table_Line28g-k[0].RowD[0].f2_30[0]", "28.D.h": _P2 + "Table_Line28g-k[0].RowD[0].f2_31[0]", "28.D.i": _P2 + "Table_Line28g-k[0].RowD[0].f2_32[0]", "28.D.j": _P2 + "Table_Line28g-k[0].RowD[0].f2_33[0]", "28.D.k": _P2 + "Table_Line28g-k[0].RowD[0].f2_34[0]",
                  "29a.h": _P2 + "f2_36[0]", "29a.k": _P2 + "f2_39[0]", "29b.g": _P2 + "f2_40[0]",
                  "29b.i": _P2 + "f2_42[0]", "29b.j": _P2 + "f2_43[0]", "30": _P2 + "f2_45[0]", "31": _P2 + "f2_46[0]",
                  "32": _P2 + "f2_47[0]", "41": _P2 + "f2_78[0]"},
        "texts": {"19.desc": _P1 + "Table_Expenses[0].Line19[0].f1_64[0]", "28.A.name": _P2 + "Table_Line28a-f[0].RowA[0].f2_3[0]", "28.B.name": _P2 + "Table_Line28a-f[0].RowB[0].f2_6[0]", "28.C.name": _P2 + "Table_Line28a-f[0].RowC[0].f2_9[0]", "28.D.name": _P2 + "Table_Line28a-f[0].RowD[0].f2_12[0]"},
        "descriptions": {},
    }},
    "form_8959": {2025: {"name": _P1 + "f1_1[0]", "ssn": _P1 + "f1_2[0]", "lines": {"1": _P1 + "f1_3[0]", "2": _P1 + "f1_4[0]", "3": _P1 + "f1_5[0]", "4": _P1 + "f1_6[0]", "5": _P1 + "f1_7[0]", "6": _P1 + "f1_8[0]", "7": _P1 + "f1_9[0]", "8": _P1 + "f1_10[0]", "9": _P1 + "f1_11[0]", "10": _P1 + "f1_12[0]", "11": _P1 + "f1_13[0]", "12": _P1 + "f1_14[0]", "13": _P1 + "f1_15[0]", "14": _P1 + "f1_16[0]", "15": _P1 + "f1_17[0]", "16": _P1 + "f1_18[0]", "17": _P1 + "f1_19[0]", "18": _P1 + "f1_20[0]", "19": _P1 + "f1_21[0]", "20": _P1 + "f1_22[0]", "21": _P1 + "f1_23[0]", "22": _P1 + "f1_24[0]", "23": _P1 + "f1_25[0]", "24": _P1 + "f1_26[0]"},
                         "descriptions": {}}},
    "form_8960": {2025: {"name": _P1 + "f1_1[0]", "ssn": _P1 + "f1_2[0]", "lines": {"1": _P1 + "f1_3[0]", "2": _P1 + "f1_4[0]", "3": _P1 + "f1_5[0]", "4a": _P1 + "f1_6[0]", "4b": _P1 + "f1_7[0]", "4c": _P1 + "f1_8[0]", "5a": _P1 + "f1_9[0]", "5b": _P1 + "f1_10[0]", "5c": _P1 + "f1_11[0]", "5d": _P1 + "f1_12[0]", "6": _P1 + "f1_13[0]", "7": _P1 + "f1_14[0]", "8": _P1 + "f1_15[0]", "9a": _P1 + "f1_16[0]", "9b": _P1 + "f1_17[0]", "9c": _P1 + "f1_18[0]", "9d": _P1 + "f1_19[0]", "10": _P1 + "f1_20[0]", "11": _P1 + "f1_21[0]", "12": _P1 + "f1_22[0]", "13": _P1 + "f1_23[0]", "14": _P1 + "f1_24[0]", "15": _P1 + "f1_25[0]", "16": _P1 + "f1_26[0]", "17": _P1 + "f1_27[0]"},
                         "descriptions": {}}},
    "form_6251": {2025: {"name": _P1 + "f1_1[0]", "ssn": _P1 + "f1_2[0]", "lines": {"1a": _P1 + "f1_3[0]", "1b": _P1 + "f1_4[0]", "2a": _P1 + "f1_5[0]", "2b": _P1 + "f1_6[0]", "2c": _P1 + "f1_7[0]", "2d": _P1 + "f1_8[0]", "2e": _P1 + "f1_9[0]", "2f": _P1 + "f1_10[0]", "2g": _P1 + "f1_11[0]", "2h": _P1 + "f1_12[0]", "2i": _P1 + "f1_13[0]", "2j": _P1 + "f1_14[0]", "2k": _P1 + "f1_15[0]", "2l": _P1 + "f1_16[0]", "2m": _P1 + "f1_17[0]", "2n": _P1 + "f1_18[0]", "2o": _P1 + "f1_19[0]", "2p": _P1 + "f1_20[0]", "2q": _P1 + "f1_21[0]", "2r": _P1 + "f1_22[0]", "2s": _P1 + "f1_23[0]", "2t": _P1 + "f1_24[0]", "3": _P1 + "f1_25[0]", "4": _P1 + "f1_26[0]", "5": _P1 + "f1_27[0]", "6": _P1 + "f1_28[0]", "7": _P1 + "f1_29[0]", "8": _P1 + "f1_30[0]", "9": _P1 + "f1_31[0]", "10": _P1 + "f1_32[0]", "11": _P1 + "f1_33[0]", "12": _P2 + "f2_1[0]", "13": _P2 + "f2_2[0]", "14": _P2 + "f2_3[0]", "15": _P2 + "f2_4[0]", "16": _P2 + "f2_5[0]", "17": _P2 + "f2_6[0]", "18": _P2 + "f2_7[0]", "19": _P2 + "f2_8[0]", "20": _P2 + "f2_9[0]", "21": _P2 + "f2_10[0]", "22": _P2 + "f2_11[0]", "23": _P2 + "f2_12[0]", "24": _P2 + "f2_13[0]", "25": _P2 + "f2_14[0]", "26": _P2 + "f2_15[0]", "27": _P2 + "f2_16[0]", "28": _P2 + "f2_17[0]", "29": _P2 + "f2_18[0]", "30": _P2 + "f2_19[0]", "31": _P2 + "f2_20[0]", "32": _P2 + "f2_21[0]", "33": _P2 + "f2_22[0]", "34": _P2 + "f2_23[0]", "35": _P2 + "f2_24[0]", "36": _P2 + "f2_25[0]", "37": _P2 + "f2_26[0]", "38": _P2 + "f2_27[0]", "39": _P2 + "f2_28[0]", "40": _P2 + "f2_29[0]"},
                         "descriptions": {}}},
    "schedule_se": {2025: {
        "name": _P1 + "f1_1[0]", "ssn": _P1 + "f1_2[0]",
        "lines": {"1a": _P1 + "f1_3[0]", "2": _P1 + "f1_5[0]", "3": _P1 + "f1_6[0]", "4a": _P1 + "f1_7[0]",
                  "4b": _P1 + "f1_8[0]", "4c": _P1 + "f1_9[0]", "5a": _P1 + "Line5a_ReadOrder[0].f1_10[0]",
                  "5b": _P1 + "f1_11[0]", "6": _P1 + "f1_12[0]", "8a": _P1 + "Line8a_ReadOrder[0].f1_14[0]",
                  "8b": _P1 + "f1_15[0]", "8c": _P1 + "f1_16[0]", "8d": _P1 + "f1_17[0]", "9": _P1 + "f1_18[0]",
                  "10": _P1 + "f1_19[0]", "11": _P1 + "f1_20[0]", "12": _P1 + "f1_21[0]", "13": _P1 + "f1_22[0]"},
        "descriptions": {},
    }},
}

# Where an income item goes. Anything else is Schedule 1 "other income" (line 8z) and so line 8.
# 2026 forms whose lines were renumbered, mapped by hand from the printed line numbers (the "each line field sits
# beside its printed line number" test checks every one). Form 8959 keeps its 2025 field names, but its lines now mean
# different things: Part II is RRTA, line 12 goes to Schedule 2 line 17b and line 18 (self-employment) to line 11.
SCHEDULE_FIELDS["form_8959"][2026] = {**SCHEDULE_FIELDS["form_8959"][2025],
                                      "lines": {str(n): _P1 + f"f1_{n + 2}[0]" for n in range(1, 25)}}
SCHEDULE_FILES["form_8959"][2026] = "f8959_2026.pdf"
# Schedule 2 (2026): Part II is now Section A (income taxes, line 15), Section B (employment taxes, line 20) and C.
SCHEDULE_FIELDS["schedule_2"][2026] = {
    "name": _P1 + "f1_01[0]", "ssn": _P1 + "f1_02[0]",
    "lines": {"1a": _P1 + "Line1_ReadOrder[0].f1_03[0]", "1z": _P1 + "f1_11[0]", "2": _P1 + "f1_12[0]",
              "3": _P1 + "f1_13[0]", "4": _P1 + "f1_15[0]", "5": _P1 + "f1_16[0]", "6": _P1 + "f1_17[0]", "11": _P1 + "f1_22[0]",
              "15": _P2 + "f2_07[0]", "17b": _P2 + "f2_12[0]", "17d": _P2 + "f2_14[0]", "20": _P2 + "f2_19[0]",
              "21": _P2 + "f2_20[0]"},
    "boxes": {"5": _P1 + "c1_6[0]"},                                   # line 5 (was line 8): Form 5329 not required
    "descriptions": {},
}
SCHEDULE_FILES["schedule_2"][2026] = "f1040s2_2026.pdf"
# Schedule C (2026): line 16b is now vehicle loan interest and other interest moved to 16c; the business address is
# split into street, apt, city, state and ZIP; the yes/no boxes use /1 (Yes) and /2 (No).
_C = "Lines8-16c_ReadOrder[0]."
SCHEDULE_FIELDS["schedule_c"][2026] = {
    "name": _P1 + "f1_1[0]", "ssn": _P1 + "f1_2[0]",
    "header": {"description": _P1 + "f1_3[0]", "code": _P1 + "f1_4[0]", "name": _P1 + "f1_5[0]",
               "ein": _P1 + "BoxD[0].f1_6[0]", "address": _P1 + "f1_7[0]", "apt": _P1 + "f1_8[0]",
               "city": _P1 + "f1_9[0]", "state": _P1 + "f1_10[0]", "zip": _P1 + "f1_11[0]"},
    "lines": {"1": _P1 + "f1_13[0]", "2": _P1 + "f1_14[0]", "3": _P1 + "f1_15[0]", "4": _P1 + "f1_16[0]",
              "5": _P1 + "f1_17[0]", "6": _P1 + "f1_18[0]", "7": _P1 + "f1_19[0]",
              **{line: _P1 + _C + f"f1_{n}[0]" for line, n in (
                  ("8", 20), ("9", 21), ("10", 22), ("11", 23), ("12", 24), ("13", 25), ("14", 26), ("15", 27),
                  ("16a", 28), ("16b", 29), ("16c", 31), ("17", 32))},
              **{line: _P1 + f"f1_{n}[0]" for line, n in (
                  ("18", 33), ("19", 34), ("20a", 35), ("20b", 36), ("21", 37), ("22", 38), ("23", 39),
                  ("24a", 40), ("24b", 41), ("25", 42), ("26", 43), ("27a", 44), ("27b", 45), ("28", 46),
                  ("29", 47), ("30", 50), ("31", 51))},
              "42": _P2 + "f2_8[0]", "48": _P2 + "f2_33[0]", "v.1": _P2 + "f2_16[0]"},
    "texts": {"v.1.description": _P2 + "f2_15[0]"},
    "boxes": {"F": _P1 + "c1_1[0]", "G": _P1 + "c1_2[0]", "H": _P1 + "c1_3[0]", "I": _P1 + "c1_4[0]",
              "J": _P1 + "c1_5[0]"},
    "yes_no": ("/1", "/2"),
    "descriptions": {},
}
SCHEDULE_FILES["schedule_c"][2026] = "f1040sc_2026.pdf"
# Schedule 1-A (2026): tips (line 4, by employer, column (v)), overtime (line 16, column (iii)) and vehicles (line 28)
# are tables now, so every later line moved: tips 9-15, overtime 20-27, car loan interest 29-36, seniors 37-43, total 44.
SCHEDULE_FIELDS["schedule_1a"][2026] = {
    "name": _P1 + "f1_01[0]", "ssn": _P1 + "f1_02[0]",
    "lines": {"1": _P1 + "f1_03[0]", "2e": _P1 + "f1_08[0]", "3": _P1 + "f1_09[0]",
              "4a.iii": _P1 + "Table_Line4[0].Row4a[0].f1_12[0]", "4a.v": _P1 + "Table_Line4[0].Row4a[0].f1_14[0]",
              "5": _P1 + "f1_35[0]", "7": _P1 + "f1_101[0]",
              **{str(n): _P1 + f"f1_{94 + n}[0]" for n in range(8, 16)},
              "16a.iii": _P2 + "Table_Line16[0].Row16a[0].f2_03[0]", "17": _P2 + "f2_16[0]",
              **{str(n): _P2 + f"f2_{n + 18}[0]" for n in range(19, 28)},
              "28a.iii": _P3 + "Table_Line28a[0].Line28a[0].f3_03[0]",
              **{str(n): _P3 + f"f3_{n - 22:02d}[0]" for n in range(29, 42)},
              "42a": _P3 + "f3_20[0]", "42b": _P3 + "f3_21[0]", "43": _P3 + "f3_22[0]", "44": _P3 + "f3_23[0]"},
    "texts": {"28a.vin": _P3 + "Table_Line28a[0].Line28a[0].VIN-1_Comb[0].f3_01[0]"},
    "descriptions": {},
}
SCHEDULE_FILES["schedule_1a"][2026] = "f1040s1a_2026.pdf"
# Schedule E (2026): line 13 is now 13a (vehicle loan) and 13b (other interest); the fields were renamed and Part II
# moved down page 2 (lines 24-26 moved to page 2 and line 41 to page 3). The lines the app fills mean the same.
SCHEDULE_FIELDS["schedule_e"][2026] = {
    "name": _P1 + "f1_1[0]", "ssn": _P1 + "f1_2[0]",
    "lines": {"3.A": _P1 + "Table_Income[0].Line3[0].f1_28[0]", "4.A": _P1 + "Table_Income[0].Line4[0].f1_31[0]",
              "19.A": _P1 + "Table_Expenses[0].Line19[0].f1_83[0]", "20.A": _P1 + "Table_Expenses[0].Line20[0].f1_86[0]",
              "21.A": _P1 + "Table_Expenses[0].Line21[0].f1_89[0]", "22.A": _P1 + "Table_Expenses[0].Line22[0].f1_92[0]",
              "23a": _P1 + "f1_95[0]", "23b": _P1 + "f1_96[0]", "23e": _P1 + "f1_99[0]", "24": _P2 + "f2_3[0]",
              "25": _P2 + "f2_4[0]", "26": _P2 + "f2_5[0]",
              **{f"28.{row}.{col}": _P2 + f"Table_Line28g-k[0].Row{row}[0].f2_{18 + 5 * r + c}[0]"
                 for r, row in enumerate("ABCD") for c, col in enumerate("ghijk")},
              "29a.h": _P2 + "f2_39[0]", "29a.k": _P2 + "f2_42[0]", "29b.g": _P2 + "f2_43[0]",
              "29b.i": _P2 + "f2_45[0]", "29b.j": _P2 + "f2_46[0]", "30": _P2 + "f2_48[0]", "31": _P2 + "f2_49[0]",
              "32": _P2 + "f2_50[0]", "41": _P3 + "f3_4[0]"},
    "texts": {"19.desc": _P1 + "Table_Expenses[0].Line19[0].f1_82[0]",
              **{f"28.{row}.name": _P2 + f"Table_Line28a-f[0].Row{row}[0].f2_{6 + 3 * r}[0]" for r, row in enumerate("ABCD")}},
    "descriptions": {},
}
SCHEDULE_FILES["schedule_e"][2026] = "f1040se_2026.pdf"
_HAND_MAPPED = {kind: set(years) for kind, years in SCHEDULE_FIELDS.items()}     # before the carried maps are added


def _load_carried_maps() -> None:
    """Schedules carried to a later year by form_carry (data/irs/field_map_<year>.json): the 2025 map with each field
    renamed to the new year's, without the lines the IRS removed. Only forms whose every field matched are in the file."""
    import json
    for path in sorted(IRS_DIR.glob("field_map_*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        year, base = int(data["year"]), int(data["base_year"])
        for kind, carried in data.get("forms", {}).items():
            if kind not in SCHEDULE_FIELDS or year in SCHEDULE_FIELDS[kind] or not (IRS_DIR / carried["file"]).is_file():
                continue
            renames, dropped = carried["renames"], set(carried.get("dropped", ()))

            def rename(obj, renames=renames):
                if isinstance(obj, str):
                    return renames.get(obj, obj)
                if isinstance(obj, dict):       # a line that no longer exists is left out
                    return {k: rename(v, renames) for k, v in obj.items() if not (isinstance(v, str) and v in dropped)}
                if isinstance(obj, list):
                    return [rename(v, renames) for v in obj]
                return obj

            SCHEDULE_FIELDS[kind][year] = rename(SCHEDULE_FIELDS[kind][base])
            SCHEDULE_FILES[kind][year] = carried["file"]


_load_carried_maps()
if 2026 in SCHEDULE_FIELDS["form_8962"]:
    # line 6 is new in 2026: "Did you enter 401% on line 5?" /1 No, /2 Yes
    SCHEDULE_FIELDS["form_8962"][2026]["boxes"]["6"] = _P1 + "c1_3[0]"

ITEM_LINES = {"wages": "1a", "interest": "2b", "dividends": "3b", "qualified_dividends": "3a",
              "retirement": "4b", "pension": "5b", "social_security": "6b", "capital_gains": "7a",
              "tax_exempt_interest": "2a"}
NOT_ON_THE_FORM = ("social_security_wages", "medicare_wages", "capital_gain_distributions",   # flow through other forms
                   "short_term_gain", "long_term_gain", "ira_gross", "pension_gross",       # 4a and 5a: form_1040
                   "early_distribution")                                                      # Schedule 2 line 8
SCHEDULE_1_ITEM_LINES = {"self_employment": "3", "unemployment": "7",   # 1099-NEC is Schedule C income
                         "rental": "5", "royalties": "5", "k1_ordinary_income": "5", "k1_rental": "5"}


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


def schedule_1(result: dict, income_items: list[dict], sch_c: dict | None = None, sch_se: dict | None = None,
               sch_e: dict | None = None) -> dict:
    """Schedule 1: additional income (Part I, total on line 10 -> 1040 line 8) and adjustments (Part II, total on line
    26 -> 1040 line 10). Line 3 is Schedule C line 31 and line 15 Schedule SE line 13 when those are given."""
    by_line = _items_by_line(income_items)
    s = _Lines()
    if sch_c is not None:
        s.put("3", sch_c["lines"].get("31", {}).get("amount", 0), "Schedule C, line 31", rounded=True)
    else:
        schedule_c = (result.get("self_employment") or {}).get("net_profit", 0)
        nec = by_line.get("3", [])
        s.put("3", schedule_c + sum(i.get("amount", 0) for i in nec),
              (["Schedule C, line 31"] if schedule_c else []) + [_item_source(i) for i in nec])
    line5 = by_line.get("5", [])
    if sch_e is not None:
        s.put("5", sch_e["lines"].get("41", {}).get("amount", 0), "Schedule E, line 41", rounded=True)
    else:
        s.put("5", result.get("rental_net", 0) + sum(i.get("amount", 0) for i in line5),
              ["Schedule E, line 26"] + [_item_source(i) for i in line5])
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
        if line == "15" and sch_se is not None:
            s.put(line, sch_se["lines"].get("13", {}).get("amount", 0), "Schedule SE, line 13", rounded=True)
        else:
            s.put(line, atl.get(key, 0), source)
    s.put("26", sum(s(l) for l in ("11", "12", "13", "14", "15", "16", "17", "18", "19a", "20", "21", "23", "25")),
          "Lines 11 through 23 and 25", rounded=True)
    descriptions = {"8z": "; ".join(sorted({(i.get("description") or i.get("type", "")) for i in other}))[:120]} if other else {}
    notes = []
    if atl.get("ira_phaseout_not_applied"):
        notes.append("Schedule 1 line 20: the IRA deduction phase-out for someone covered by a workplace plan is not "
                     "applied; check the IRA Deduction Worksheet.")
    return {"form": "schedule_1", "lines": s.lines, "descriptions": descriptions, "to_complete": notes}


def schedule_2(result: dict, sch_se: dict | None = None, forms: dict | None = None) -> dict:
    """Schedule 2: additional taxes (Part I, line 3 -> 1040 line 17) and other taxes (Part II, line 21 -> line 23).
    Line 4 is Schedule SE line 12 when that is given; lines 2, 11 and 12 are Form 6251 line 11, Form 8959 line 18 and
    Form 8960 line 17 when those forms are given (forms: {"form_6251": ..., "form_8959": ..., "form_8960": ...})."""
    forms = forms or {}

    def from_form(kind, line, fallback, source):
        if kind in forms:
            s.put(target, forms[kind]["lines"].get(line, {}).get("amount", 0), source, rounded=True)
        else:
            s.put(target, fallback, source)
    forms = forms or {}
    s = _Lines()
    ptc = result.get("premium_tax_credit") or {}
    new_layout = (result.get("tax_year") or 2025) >= 2026      # 2026: Part II in Sections A, B and C
    ptc_line = "27" if new_layout else "29"
    if "form_8962" in forms:
        s.put("1a", forms["form_8962"]["lines"].get(ptc_line, {}).get("amount", 0), f"Form 8962, line {ptc_line}",
              rounded=True)
    else:
        s.put("1a", ptc.get("repayment", 0), f"Form 8962, line {ptc_line}")
    s.put("1z", s("1a"), "Lines 1a through 1y", rounded=True)
    target = "2"
    from_form("form_6251", "11", (result.get("amt") or {}).get("amt", 0) if "form_6251" not in forms else 0,
              "Form 6251, line 11")
    s.put("3", s("1z") + s("2"), "Lines 1z and 2", rounded=True)
    if sch_se is not None:
        s.put("4", sch_se["lines"].get("12", {}).get("amount", 0), "Schedule SE, line 12", rounded=True)
    else:
        s.put("4", result.get("self_employment_tax", 0), "Schedule SE, line 12")
    early = result.get("early_distribution_tax", 0)
    early_line = "5" if new_layout else "8"
    boxes, notes = {}, []
    if early:
        s.put(early_line, early, "10% of the taxable part of 1099-R distributions with code 1; Form 5329 not required")
        boxes[early_line] = "/1"
    if new_layout:
        target = "6"
        from_form("form_8960", "17", result.get("niit", 0), "Form 8960, line 17")
        # Form 8959 line 18 (self-employment) goes to line 11 and line 12 (wages and RRTA) to line 17b
        if "form_8959" in forms:
            s.put("11", forms["form_8959"]["lines"].get("18", {}).get("amount", 0), "Form 8959, line 18", rounded=True)
            s.put("17b", forms["form_8959"]["lines"].get("12", {}).get("amount", 0), "Form 8959, line 12", rounded=True)
        else:
            s.put("17b", result.get("additional_medicare", 0), "Form 8959, lines 12 and 18")
        s.put("15", sum(s(l) for l in ("4", "5", "6", "7", "8", "9", "10", "11", "14")),
              "Lines 4 through 11 and line 14", rounded=True)
        s.put("17d", s("17a") + s("17b") + s("17c"), "Lines 17a through 17c", rounded=True)
        s.put("20", s("16c") + s("17d") + s("18") + s("19c"), "Lines 16c, 17d, 18 and 19c", rounded=True)
        s.put("21", s("15") + s("20"), "Lines 15 and 20", rounded=True)
        return {"form": "schedule_2", "lines": s.lines, "descriptions": {}, "boxes": boxes, "to_complete": notes}
    target = "11"
    from_form("form_8959", "18", result.get("additional_medicare", 0), "Form 8959, line 18")
    target = "12"
    from_form("form_8960", "17", result.get("niit", 0), "Form 8960, line 17")
    s.put("21", sum(s(l) for l in ("4", "7", "8", "9", "10", "11", "12", "13", "14", "15", "16", "18", "19")),
          "Lines 4, 7 through 16, 18 and 19", rounded=True)
    return {"form": "schedule_2", "lines": s.lines, "descriptions": {}, "boxes": boxes, "to_complete": notes}


def schedule_3(result: dict, savers_line: int | None = None, ptc_line: int | None = None) -> dict:
    """Schedule 3: nonrefundable credits (Part I, line 8 -> 1040 line 20) and other payments and refundable credits
    (Part II, line 15 -> 1040 line 31). The calculator limits the nonrefundable credits together to the tax on line 18;
    the limited total is shown in the order the credit forms take it: education, then Saver's, then credits given."""
    s = _Lines()
    credits = result.get("credits") or {}
    room = credits.get("other_nonrefundable", 0)
    education = min(room, (credits.get("education") or {}).get("nonrefundable", 0))
    savers = min(room - education, credits.get("savers_credit", 0)) if savers_line is None else savers_line
    given = room - education - savers
    s.put("3", education, "Form 8863, line 19")
    s.put("4", savers, "Form 8880, line 12")
    s.put("6z", given, "Other nonrefundable credits entered on the return")
    s.put("7", s("6z"), "Lines 6a through 6z", rounded=True)
    s.put("8", sum(s(l) for l in ("1", "2", "3", "4", "5a", "5b", "7")), "Lines 1 through 4, 5a, 5b and 7", rounded=True)
    if ptc_line is not None:
        s.put("9", ptc_line, "Form 8962, line 26", rounded=True)
    else:
        s.put("9", (result.get("premium_tax_credit") or {}).get("net_premium_tax_credit", 0), "Form 8962, line 26")
    s.put("15", sum(s(l) for l in ("9", "10", "11", "12", "14")), "Lines 9 through 12 and 14", rounded=True)
    descriptions = {"6z": "Other credits"} if s("6z") else {}
    return {"form": "schedule_3", "lines": s.lines, "descriptions": descriptions, "to_complete": []}


SCHEDULE_B_LIMIT = 1500          # Schedule B is required when taxable interest or ordinary dividends are over $1,500
SCHEDULE_C_LINES = {"advertising": "8", "car_truck": "9", "commissions": "10", "contract_labor": "11",
                    "depreciation": "13", "insurance": "15", "interest_mortgage": "16a", "interest_other": "16b",
                    "legal_professional": "17", "office_expense": "18", "rent_lease": "20b", "repairs": "21",
                    "supplies": "22", "taxes_licenses": "23", "travel": "24a", "meals_50pct": "24b", "utilities": "25",
                    "wages": "26", "other_expenses": "27b"}


def _payer(item: dict, prefix: str) -> str:
    text = item.get("payer") or item.get("description") or "Payer"
    return text[len(prefix):] if text.startswith(prefix) else text


def schedule_b(income_items: list[dict]) -> dict:
    """Schedule B: each payer of interest (Part I) and ordinary dividends (Part II), and the foreign account and
    foreign trust questions (Part III, answered from the header when filling). Line 4 goes to 1040 line 2b and line 6
    to line 3b. Each payer's amount is rounded on its row and the form adds the rows. There are 14 interest rows and
    15 dividend rows; more payers than that go on the last row together ("see attached statement")."""
    s = _Lines()
    texts: dict[str, str] = {}
    notes = []
    for part, kind, prefix, total_line in (("1", "interest", "Interest from ", "2"), ("5", "dividends", "Dividends from ", "6")):
        rows = [i for i in income_items if i.get("type") == kind]
        slots = 14 if kind == "interest" else 15
        if len(rows) > slots:
            rows = rows[:slots - 1] + [{"description": "Other payers (see attached statement)",
                                        "amount": sum(i.get("amount", 0) for i in rows[slots - 1:])}]
            notes.append(f"Schedule B line {part}: attach a statement listing every {kind} payer.")
        for n, item in enumerate(rows, 1):
            s.put(f"{part}.{n}", item.get("amount", 0), _item_source(item))
            texts[f"{part}.{n}.payer"] = _payer(item, prefix)
        s.put(total_line, sum(s(f"{part}.{n}") for n in range(1, len(rows) + 1)), f"The amounts on line {part}",
              rounded=True)
    s.put("4", s("2") - s("3"), "Line 2 minus line 3", rounded=True)
    return {"form": "schedule_b", "lines": s.lines, "descriptions": {}, "texts": texts, "to_complete": notes}


def schedule_c(result: dict, income_items: list[dict]) -> dict | None:
    """Schedule C, one business: gross receipts (the business income entered on the return plus Forms 1099-NEC),
    expenses by line, net profit on line 31 (-> Schedule 1 line 3 and Schedule SE line 2). None without business
    income."""
    nec = [i for i in income_items if i.get("type") == "self_employment"]
    c = result.get("schedule_c") or {}
    if not nec and not c:
        return None
    s = _Lines(keep=("31",))
    s.put("1", c.get("gross_receipts", 0) + sum(i.get("amount", 0) for i in nec),
          (["Business income entered on the return"] if c.get("gross_receipts") else []) + [_item_source(i) for i in nec])
    s.put("3", s("1") - s("2"), "Line 1 minus line 2", rounded=True)
    s.put("4", c.get("cost_of_goods_sold", 0), "Part III, line 42")
    s.put("5", s("3") - s("4"), "Line 3 minus line 4", rounded=True)
    s.put("7", s("5") + s("6"), "Lines 5 and 6", rounded=True)
    expenses = c.get("expenses") or {}
    new_layout = (result.get("tax_year") or 2025) >= 2026        # 2026: other interest moved from 16b to 16c
    for key, line in SCHEDULE_C_LINES.items():
        if new_layout and key == "interest_other":
            line = "16c"
        s.put(line, expenses.get(key, 0), "Business expenses entered on the return")
    texts, notes = {}, []
    if s("27b"):
        s.put("48", s("27b"), "Part V", rounded=True)
        s.put("v.1", s("27b"), "Other expenses entered on the return", rounded=True)
        texts["v.1.description"] = "Other business expenses"
        notes.append("Schedule C Part V: list the other expenses by type.")
    s.put("28", sum(s(l) for l in ("8", "9", "10", "11", "12", "13", "14", "15", "16a", "16b", "16c", "17", "18", "19",
                                   "20a", "20b", "21", "22", "23", "24a", "24b", "25", "26", "27a", "27b")),
          "Lines 8 through 27b", rounded=True)
    s.put("29", s("7") - s("28"), "Line 7 minus line 28", rounded=True)
    s.put("30", expenses.get("home_office", 0), "Business use of home (Form 8829 or the simplified method)")
    s.put("31", s("29") - s("30"), "Line 29 minus line 30", rounded=True)
    if s("31") < 0:
        notes.append("Schedule C line 32: say whether all the investment is at risk.")
    return {"form": "schedule_c", "lines": s.lines, "descriptions": {}, "texts": texts, "to_complete": notes}


def schedule_se(result: dict, net_profit: int | None, tax_year: int) -> dict | None:
    """Schedule SE, worked on the form from Schedule C line 31: 92.35% of the profit (none under $400), Social
    Security tax on what the wage base leaves after W-2 Social Security wages, Medicare tax on all of it. Line 12 goes
    to Schedule 2 line 4 and line 13, half of it, to Schedule 1 line 15."""
    from .tax_data import year_data
    if not net_profit or net_profit <= 0:
        return None
    data = year_data(tax_year)
    s = _Lines()
    s.put("2", net_profit, "Schedule C, line 31", rounded=True)
    s.put("3", s("2"), "Lines 1a, 1b and 2", rounded=True)
    s.put("4a", Decimal(s("3")) * Decimal(data["se_net_earnings_factor"]), "Line 3 x 92.35%")
    if s("4a") < data["se_minimum_net_earnings"]:
        return None
    s.put("4c", s("4a"), "Lines 4a and 4b", rounded=True)
    s.put("6", s("4c"), "Lines 4c and 5b", rounded=True)
    s.put("8a", result.get("social_security_wages", 0), "Forms W-2, boxes 3 and 7")
    s.put("8d", s("8a"), "Lines 8a, 8b and 8c", rounded=True)
    s.put("9", max(0, int(data["social_security_wage_base"]) - s("8d")), "Line 7 minus line 8d", rounded=True)
    s.put("10", Decimal(min(s("6"), s("9"))) * Decimal(data["se_social_security_rate"]), "The smaller of line 6 or 9 x 12.4%")
    s.put("11", Decimal(s("6")) * Decimal(data["se_medicare_rate"]), "Line 6 x 2.9%")
    s.put("12", s("10") + s("11"), "Lines 10 and 11", rounded=True)
    s.put("13", Decimal(s("12")) / 2, "Line 12 x 50%")
    return {"form": "schedule_se", "lines": s.lines, "descriptions": {}, "texts": {}, "to_complete": []}


def _schedule_header(kind: str, header: dict, fields: dict) -> tuple[dict, dict, list]:
    """Texts, check boxes and to-do notes a schedule takes from the taxpayer's details rather than the numbers."""
    texts, boxes, notes = {}, {}, []
    if kind == "schedule_b":
        answers = {"7a": header.get("foreign_accounts"), "7b": header.get("fincen_114_required"),
                   "8": header.get("foreign_trust")}
        if answers["7a"] is False:
            answers["7b"] = None                  # 7b is answered only after a Yes on 7a
        for line, answer in answers.items():
            if answer is not None:
                boxes[fields["boxes"][line]] = "/1" if answer else "/2"
        if header.get("foreign_accounts") is None or header.get("foreign_trust") is None:
            notes.append("Schedule B Part III: answer the foreign account (7a) and foreign trust (8) questions.")
    if kind == "form_8863":
        def split(value):
            d = _ssn(value or "")
            return (d[:3], d[3:5], d[5:]) if len(d) == 9 else None
        names = " ".join(str(header.get(k) or "") for k in ("first_name", "last_name")).strip()
        if names:
            texts[fields["texts"]["p2.name"]] = names
        for prefix in ("ssn", "p2.ssn"):
            if split(header.get("ssn")):
                for i, part in enumerate(split(header["ssn"]), 1):
                    texts[fields["texts"][f"{prefix}.{i}"]] = part
        student = (header.get("students") or [{}])[0]
        if student.get("name"):
            texts[fields["texts"]["student.name"]] = str(student["name"])
        if split(student.get("ssn")):
            for i, part in enumerate(split(student["ssn"]), 1):
                texts[fields["texts"][f"student.ssn.{i}"]] = part
    if kind == "schedule_d":
        if header.get("qof_disposal") is None:
            notes.append("Schedule D: answer the qualified opportunity fund question at the top.")
        else:
            boxes[fields["boxes"]["qof"]] = "/1" if header["qof_disposal"] else "/2"
    if kind == "form_8995":
        business = header.get("business") or {}
        if business.get("name") or business.get("description"):
            texts[fields["texts"]["1i.name"]] = str(business.get("name") or business.get("description"))
        digits = _ssn(business.get("ein") or header.get("ssn") or "")
        if len(digits) == 9:
            texts[fields["texts"]["1i.tin"]] = (f"{digits[:2]}-{digits[2:]}" if business.get("ein")
                                                else f"{digits[:3]}-{digits[3:5]}-{digits[5:]}")
    if kind == "schedule_1a" and header.get("vehicle_vin"):
        texts[fields["texts"].get("28a.vin") or fields["texts"]["22a.vin"]] = str(header["vehicle_vin"])
        notes = [n for n in notes if "VIN" not in n]
    if kind == "schedule_c":
        business = header.get("business") or {}
        place = fields["header"]
        given = dict(business)
        if "city" in place and not given.get("city") and given.get("city_state_zip"):
            # 2026 splits the line: "Springfield, IL 62701" -> city, state, ZIP; anything else goes in the city box
            import re
            m = re.match(r"^\s*(.+?),?\s+([A-Za-z]{2})\s+(\d{5}(?:-\d{4})?)\s*$", str(given["city_state_zip"]))
            given.update({"city": m.group(1).rstrip(","), "state": m.group(2).upper(), "zip": m.group(3)} if m
                         else {"city": given["city_state_zip"]})
        for key in ("description", "code", "name", "ein", "address", "apt", "city", "state", "zip", "city_state_zip"):
            if given.get(key) and key in place:
                value = str(given[key])
                texts[place[key]] = _ssn(value) if key in ("code", "ein") else value
        method = {"cash": "/1", "accrual": "/2", "other": "/3"}.get(str(business.get("accounting_method", "")).lower())
        if method:
            boxes[fields["boxes"]["F"]] = method
        yes, no = fields.get("yes_no", ("/Yes", "/No"))
        for key, box in (("material_participation", "G"), ("payments_requiring_1099", "I"), ("filed_1099s", "J")):
            if business.get(key) is not None:
                boxes[fields["boxes"][box]] = yes if business[key] else no
        if business.get("started_this_year"):
            boxes[fields["boxes"]["H"]] = "/1"
        missing = [label for key, label in (("description", "A business or profession"), ("code", "B code"),
                                            ("accounting_method", "F accounting method"),
                                            ("material_participation", "G material participation"),
                                            ("payments_requiring_1099", "I Forms 1099 question"))
                   if business.get(key) in (None, "")]
        if missing:
            notes.append("Schedule C: " + ", ".join(missing) + ".")
    return texts, boxes, notes


def schedule_a(result: dict, agi_line: int) -> dict | None:
    """Schedule A, worked on the form from 1040 line 11b. Line 17 goes to 1040 line 12e. The state and local taxes are
    entered as one amount, so they go on line 5a with a note to split them; line 5e is the year's cap after the MAGI
    reduction (§ 164(b)(7)). Charitable gifts are shown after the 60% and 30% of AGI limits."""
    from .tax_data import by_status, year_data
    it = result.get("itemized_breakdown")
    if not it:
        return None
    status = result.get("filing_status", "single")
    s = _Lines(keep=("17",))
    notes = []
    s.put("1", it.get("medical_expenses", 0), "Medical and dental expenses entered on the return")
    if s("1"):
        s.put("2", agi_line, "Form 1040, line 11b", rounded=True)
        s.put("3", Decimal(s("2")) * Decimal("0.075"), "Line 2 x 7.5%")
        s.put("4", max(0, s("1") - s("3")), "Line 1 minus line 3", rounded=True)
    s.put("5a", it.get("salt_uncapped", 0), "State and local taxes entered on the return")
    if s("5a"):
        notes.append("Schedule A line 5: the state and local taxes were entered as one amount and are all on line 5a; "
                     "move real estate taxes to 5b and personal property taxes to 5c.")
    s.put("5d", s("5a") + s("5b") + s("5c"), "Lines 5a through 5c", rounded=True)
    cap = dollars(it.get("salt_cap", 0))
    rules = year_data(result.get("tax_year"))["salt"]
    s.put("5e", min(s("5d"), cap), f"The smaller of line 5d or the cap: ${by_status(rules['cap'], status):,}, less 30% "
          f"of MAGI over ${by_status(rules['magi_threshold'], status):,}, not below "
          f"${by_status(rules['floor'], status):,} (instructions, line 5e)", rounded=True)
    s.put("7", s("5e") + s("6"), "Lines 5e and 6", rounded=True)
    s.put("8a", it.get("mortgage", 0), "Form 1098, box 1")
    if it.get("mortgage_interest_paid") and it.get("mortgage", 0) < it["mortgage_interest_paid"]:
        notes.append("Schedule A line 8a: the interest is limited to the share on the first "
                     f"${it.get('mortgage_debt_limit', 0):,.0f} of acquisition debt; keep the Pub. 936 worksheet.")
    s.put("8e", s("8a") + s("8b") + s("8c"), "Lines 8a through 8c", rounded=True)
    s.put("10", s("8e") + s("9"), "Lines 8e and 9", rounded=True)
    s.put("11", it.get("charitable_cash", 0), "Gifts by cash or check (up to 60% of AGI)")
    s.put("12", it.get("charitable_noncash", 0), "Gifts other than by cash or check (up to 30% of AGI)")
    if s("12") > 500:
        notes.append("Schedule A line 12: attach Form 8283 for noncash gifts over $500.")
    s.put("14", s("11") + s("12") + s("13"), "Lines 11 through 13", rounded=True)
    s.put("15", it.get("casualty", 0), "Form 4684, line 18")
    s.put("16", it.get("other", 0), "Other itemized deductions entered on the return")
    s.put("17", sum(s(l) for l in ("4", "7", "10", "14", "15", "16")), "Lines 4, 7, 10, 14, 15 and 16", rounded=True)
    descriptions = {"16": "Other itemized deductions"} if s("16") else {}
    return {"form": "schedule_a", "lines": s.lines, "descriptions": descriptions, "texts": {}, "to_complete": notes}


def schedule_1a_form(result: dict, agi_line: int) -> dict | None:
    """Schedule 1-A (2025 to 2028), worked on the form from 1040 line 11b: qualified tips (Part II), overtime (Part
    III), car loan interest (Part IV) and the enhanced deduction for seniors (Part V). Tips and overtime lose $100 for
    each whole $1,000 of MAGI over the threshold; car loan interest loses $200 for each $1,000 or part of $1,000; each
    senior's $6,000 loses 6% of MAGI over the threshold. Line 38 goes to 1040 line 13b."""
    import math
    from .tax_data import by_status, year_data
    year = result.get("tax_year")
    data = year_data(year).get("schedule_1a")
    given = result.get("schedule_1a_inputs") or {}
    if not data or year > 2028 or not any(given.get(k) for k in ("qualified_tips", "qualified_overtime",
                                                                  "car_loan_interest", "you_65", "spouse_65")):
        return None
    status = result.get("filing_status", "single")
    joint, separate = status == "married_filing_jointly", status == "married_filing_separately"
    if year >= 2026:
        return _schedule_1a_2026(result, agi_line, data, given, status, separate)
    s = _Lines()
    notes = []
    s.put("1", agi_line, "Form 1040, line 11b", rounded=True)
    s.put("3", s("1") + s("2e"), "Lines 1 and 2e", rounded=True)

    def phase_down(first: int, amount: int, rule: dict, per: int, round_up: bool) -> None:
        """Lines first .. first+5: amount, MAGI, threshold, excess, count of $1,000s, reduction, deduction."""
        n = [str(first + i) for i in range(6)]
        s.put(n[0], s("3"), "Line 3", rounded=True)
        s.put(n[1], by_status(rule["phaseout_start"], status), "The threshold printed on the form", rounded=True)
        s.put(n[2], max(0, s(n[0]) - s(n[1])), f"Line {n[0]} minus line {n[1]}", rounded=True)
        if s(n[2]):
            thousands = math.ceil(s(n[2]) / 1000) if round_up else s(n[2]) // 1000
            s.put(n[3], thousands, f"Line {n[2]} / $1,000, rounded {'up' if round_up else 'down'}", rounded=True)
            s.put(n[4], s(n[3]) * per, f"Line {n[3]} x ${per}", rounded=True)
        s.put(n[5], max(0, amount - s(n[4])), "The deduction", rounded=True)

    if given.get("qualified_tips") and not separate:
        s.put("4a", given["qualified_tips"], "Qualified tips entered on the return (Form W-2, box 7)")
        s.put("4c", s("4a") + s("4b"), "Lines 4a and 4b", rounded=True)
        s.put("6", s("4c") + s("5"), "Lines 4c and 5", rounded=True)
        rule = data["qualified_tips"]
        s.put("7", min(s("6"), rule["max"]), f"The smaller of line 6 or ${rule['max']:,}", rounded=True)
        phase_down(8, s("7"), rule, rule["reduce_per_1000"], False)
    if given.get("qualified_overtime") and not separate:
        s.put("14a", given["qualified_overtime"], "Qualified overtime entered on the return (Form W-2, box 1)")
        s.put("14c", s("14a") + s("14b"), "Lines 14a and 14b", rounded=True)
        rule = data["qualified_overtime"]
        cap = by_status(rule["max"], status)
        s.put("15", min(s("14c"), cap), f"The smaller of line 14c or ${cap:,}", rounded=True)
        phase_down(16, s("15"), rule, rule["reduce_per_1000"], False)
    if given.get("car_loan_interest"):
        s.put("22a.iii", given["car_loan_interest"], "Car loan interest entered on the return")
        s.put("23", s("22a.iii") + s("22b.iii"), "Lines 22a and 22b, column (iii)", rounded=True)
        rule = data["car_loan_interest"]
        s.put("24", min(s("23"), rule["max"]), f"The smaller of line 23 or ${rule['max']:,}", rounded=True)
        phase_down(25, s("24"), rule, rule["reduce_per_1000"], True)
        notes.append("Schedule 1-A line 22: enter the vehicle identification number (VIN).")
    seniors = [line for line, key in (("36a", "you_65"), ("36b", "spouse_65")) if given.get(key)]
    if seniors and not separate:
        rule = data["senior"]
        s.put("31", s("3"), "Line 3", rounded=True)
        s.put("32", by_status(rule["phaseout_start"], status), "The threshold printed on the form", rounded=True)
        s.put("33", max(0, s("31") - s("32")), "Line 31 minus line 32", rounded=True)
        if s("33"):
            s.put("34", Decimal(s("33")) * Decimal(rule["phaseout_rate"]), "Line 33 x 6%")
        s.put("35", max(0, rule["per_person"] - s("34")), f"${rule['per_person']:,} minus line 34", rounded=True)
        for line in seniors:
            s.put(line, s("35"), "Line 35", rounded=True)
        s.put("37", s("36a") + s("36b"), "Lines 36a and 36b", rounded=True)
    s.put("38", s("13") + s("21") + s("30") + s("37"), "Lines 13, 21, 30 and 37", rounded=True)
    return {"form": "schedule_1a", "lines": s.lines, "descriptions": {}, "texts": {}, "to_complete": notes}


def _schedule_1a_2026(result: dict, agi_line: int, data: dict, given: dict, status: str, separate: bool) -> dict:
    """Schedule 1-A on the 2026 form: the same rules, with tips, overtime and vehicles entered in tables (one row each
    here) and the lines after them renumbered. Line 44 goes to 1040 line 13a."""
    import math
    from .tax_data import by_status
    s = _Lines()
    notes = []
    s.put("1", agi_line, "Form 1040, line 11b", rounded=True)
    s.put("3", s("1") + s("2e"), "Lines 1 and 2e", rounded=True)

    def phase_down(first: int, amount: int, rule: dict, per: int, round_up: bool) -> None:
        n = [str(first + i) for i in range(6)]
        s.put(n[0], s("3"), "Line 3", rounded=True)
        s.put(n[1], by_status(rule["phaseout_start"], status), "The threshold printed on the form", rounded=True)
        s.put(n[2], max(0, s(n[0]) - s(n[1])), f"Line {n[0]} minus line {n[1]}", rounded=True)
        if s(n[2]):
            thousands = math.ceil(s(n[2]) / 1000) if round_up else s(n[2]) // 1000
            s.put(n[3], thousands, f"Line {n[2]} / $1,000, rounded {'up' if round_up else 'down'}", rounded=True)
            s.put(n[4], s(n[3]) * per, f"Line {n[3]} x ${per}", rounded=True)
        s.put(n[5], max(0, amount - s(n[4])), "The deduction", rounded=True)

    if given.get("qualified_tips") and not separate:
        s.put("4a.iii", given["qualified_tips"], "Qualified tips entered on the return (Form W-2, box 12, code TP)")
        s.put("4a.v", s("4a.iii"), "The larger of column (iii) or (iv)", rounded=True)
        s.put("5", s("4a.v"), "Lines 4a through 4e, column (v)", rounded=True)
        s.put("8", s("5") + s("7"), "Lines 5 and 7", rounded=True)
        rule = data["qualified_tips"]
        s.put("9", min(s("8"), rule["max"]), f"The smaller of line 8 or ${rule['max']:,}", rounded=True)
        phase_down(10, s("9"), rule, rule["reduce_per_1000"], False)
        notes.append("Schedule 1-A line 4a: enter the employer's name and EIN (Form W-2, box b); the occupation must "
                     "be on the IRS list of tipped occupations.")
    if given.get("qualified_overtime") and not separate:
        s.put("16a.iii", given["qualified_overtime"], "Qualified overtime entered on the return (Form W-2, box 12, code TT)")
        s.put("17", s("16a.iii"), "Lines 16a through 16e, column (iii)", rounded=True)
        s.put("20", s("17") + s("19"), "Lines 17 and 19", rounded=True)
        rule = data["qualified_overtime"]
        cap = by_status(rule["max"], status)
        s.put("21", min(s("20"), cap), f"The smaller of line 20 or ${cap:,}", rounded=True)
        phase_down(22, s("21"), rule, rule["reduce_per_1000"], False)
        notes.append("Schedule 1-A line 16a: enter the employer's name and EIN (Form W-2, box b).")
    if given.get("car_loan_interest"):
        s.put("28a.iii", given["car_loan_interest"], "Car loan interest entered on the return")
        s.put("29", s("28a.iii") + s("28b.iii"), "Lines 28a and 28b, column (iii)", rounded=True)
        rule = data["car_loan_interest"]
        s.put("30", min(s("29"), rule["max"]), f"The smaller of line 29 or ${rule['max']:,}", rounded=True)
        phase_down(31, s("30"), rule, rule["reduce_per_1000"], True)
        notes.append("Schedule 1-A line 28: enter the vehicle identification number (VIN).")
        notes.append("Schedule 1-A line 28a: answer whether the vehicle's original use started with you and whether "
                     "its final assembly was in the United States (both must be Yes).")
    seniors = [line for line, key in (("42a", "you_65"), ("42b", "spouse_65")) if given.get(key)]
    if seniors and not separate:
        rule = data["senior"]
        s.put("37", s("3"), "Line 3", rounded=True)
        s.put("38", by_status(rule["phaseout_start"], status), "The threshold printed on the form", rounded=True)
        s.put("39", max(0, s("37") - s("38")), "Line 37 minus line 38", rounded=True)
        if s("39"):
            s.put("40", Decimal(s("39")) * Decimal(rule["phaseout_rate"]), "Line 39 x 6%")
        s.put("41", max(0, rule["per_person"] - s("40")), f"${rule['per_person']:,} minus line 40", rounded=True)
        for line in seniors:
            s.put(line, s("41"), "Line 41", rounded=True)
        s.put("43", s("42a") + s("42b"), "Lines 42a and 42b", rounded=True)
    s.put("44", s("15") + s("27") + s("36") + s("43"), "Lines 15, 27, 36 and 43", rounded=True)
    return {"form": "schedule_1a", "lines": s.lines, "descriptions": {}, "texts": {}, "to_complete": notes}


def schedule_8812(result: dict, agi_line: int, credit_limit: int) -> dict | None:
    """Schedule 8812, worked on the form: the child tax credit and credit for other dependents after the phase-out
    (lines 1 to 12), limited by Credit Limit Worksheet A (credit_limit: 1040 line 18 less Schedule 3 line 8) on line 14
    (-> 1040 line 19), and the additional child tax credit by the earned income method (Part II-A, line 27 -> 1040
    line 28). Part II-B, for three or more children, is not computed."""
    import math
    from .tax_data import by_status, year_data
    counts = result.get("dependent_counts") or {}
    children, others = counts.get("qualifying_children", 0), counts.get("other_dependents", 0)
    if not children and not others:
        return None
    rules = year_data(result.get("tax_year"))["child_tax_credit"]
    status = result.get("filing_status", "single")
    s = _Lines(keep=("14",))
    texts, boxes, notes = {}, {}, []
    s.put("1", agi_line, "Form 1040, line 11a", rounded=True)
    s.put("3", s("1") + s("2d"), "Lines 1 and 2d", rounded=True)
    s.put("4", children, "Qualifying children under 17 with the required SSN", rounded=True)
    s.put("5", s("4") * rules["per_child"], f"Line 4 x ${rules['per_child']:,}", rounded=True)
    s.put("6", others, "Other dependents", rounded=True)
    s.put("7", s("6") * rules["other_dependent"], f"Line 6 x ${rules['other_dependent']:,}", rounded=True)
    s.put("8", s("5") + s("7"), "Lines 5 and 7", rounded=True)
    s.put("9", by_status(rules["phaseout_start"], status), "$400,000 married filing jointly, else $200,000", rounded=True)
    over = s("3") - s("9")
    s.put("10", math.ceil(over / 1000) * 1000 if over > 0 else 0, "Line 3 minus line 9, up to the next $1,000",
          rounded=True)
    s.put("11", Decimal(s("10")) * Decimal("0.05"), "Line 10 x 5%")
    # Each question lists No first (/1), then Yes (/2)
    boxes["12"] = "/2" if s("8") > s("11") else "/1"
    s.put("12", max(0, s("8") - s("11")), "Line 8 minus line 11", rounded=True)
    s.put("13", max(0, credit_limit), "Credit Limit Worksheet A: Form 1040 line 18 less Schedule 3 line 8", rounded=True)
    s.put("14", min(s("12"), s("13")), "The smaller of line 12 or line 13", rounded=True)
    if children and s("12") > s("14"):
        s.put("16a", s("12") - s("14"), "Line 12 minus line 14", rounded=True)
        s.put("16b", children * rules["refundable_max"], f"Qualifying children x ${rules['refundable_max']:,}",
              rounded=True)
        texts["16b.count"] = str(children)
        s.put("17", min(s("16a"), s("16b")), "The smaller of line 16a or line 16b", rounded=True)
        s.put("18a", (result.get("credits") or {}).get("earned_income", 0), "Earned income (instructions, line 18a)")
        floor = rules["earned_income_floor"]
        boxes["19"] = "/2" if s("18a") > floor else "/1"
        if s("18a") > floor:
            s.put("19", s("18a") - floor, f"Line 18a minus ${floor:,}", rounded=True)
        s.put("20", Decimal(s("19")) * Decimal(rules["refundable_rate"]), "Line 19 x 15%")
        boxes["next"] = "/2" if s("16b") >= 3 * rules["refundable_max"] else "/1"     # line 16b $5,100 or more?
        s.put("27", min(s("17"), s("20")), "The smaller of line 17 or line 20", rounded=True)
        if s("16b") >= 3 * rules["refundable_max"] and s("20") < s("17"):
            notes.append("Schedule 8812 Part II-B (three or more children) may give a larger credit; it is not computed.")
    return {"form": "schedule_8812", "lines": s.lines, "descriptions": {}, "texts": texts, "boxes": boxes,
            "to_complete": notes}


def form_8880(result: dict, agi_line: int, tax_line_18: int, education_credit: int) -> dict | None:
    """Form 8880, worked on the form: up to $2,000 of contributions each for you and your spouse (joint return), times
    the rate for the AGI on line 8, limited by the Credit Limit Worksheet (1040 line 18 less the education credit on
    Schedule 3 line 3). Line 12 goes to Schedule 3 line 4. The contributions are entered on line 2 (workplace plans);
    IRA contributions belong on line 1, and distributions received reduce them on line 4."""
    from .tax_data import by_status, year_data
    given = result.get("savers_inputs") or {}
    if not (given.get("you") or given.get("spouse")):
        return None
    status = result.get("filing_status", "single")
    rules = year_data(result.get("tax_year"))["savers_credit"]
    s = _Lines()
    texts = {}
    columns = [("a", given.get("you", 0))]
    if status == "married_filing_jointly":
        columns.append(("b", given.get("spouse", 0)))
    for col, amount in columns:
        s.put(f"2.{col}", amount, "Retirement contributions entered on the return")
        s.put(f"3.{col}", s(f"1.{col}") + s(f"2.{col}"), "Lines 1 and 2", rounded=True)
        s.put(f"5.{col}", max(0, s(f"3.{col}") - s(f"4.{col}")), "Line 3 minus line 4", rounded=True)
        s.put(f"6.{col}", min(s(f"5.{col}"), rules["max_contribution"]),
              f"The smaller of line 5 or ${rules['max_contribution']:,}", rounded=True)
    s.put("7", s("6.a") + s("6.b"), "The amounts on line 6", rounded=True)
    if not s("7"):
        return None
    s.put("8", agi_line, "Form 1040, line 11a", rounded=True)
    limits = by_status(rules["limits"], status)
    rate = next((Decimal(r) for limit, r in zip(limits, rules["rates"]) if s("8") <= limit), Decimal("0"))
    texts["9.rate"] = str(rate).split(".")[-1].rstrip("0") or "0"          # the form prints "x 0." before the box
    s.put("10", Decimal(s("7")) * rate, f"Line 7 x {rate}")
    s.put("11", max(0, tax_line_18 - education_credit), "Credit Limit Worksheet: Form 1040 line 18 less Schedule 3 line 3",
          rounded=True)
    s.put("12", min(s("10"), s("11")), "The smaller of line 10 or line 11", rounded=True)
    notes = ["Form 8880: the contributions are on line 2; move IRA contributions to line 1 and enter distributions "
             "received on line 4."]
    return {"form": "form_8880", "lines": s.lines, "descriptions": {}, "texts": texts, "to_complete": notes}


def form_8995(result: dict, sch_c: dict | None, sch_1: dict, taxable_before_qbi: int) -> dict | None:
    """Form 8995 for one business with taxable income before the deduction at or under the year's threshold: 20% of
    qualified business income (Schedule C profit less the deductible part of SE tax), limited to 20% of taxable income
    less net capital gain and qualified dividends. Line 15 goes to 1040 line 13a. Over the threshold the return needs
    Form 8995-A, which is not filled."""
    from .tax_data import by_status, year_data
    if sch_c is None or not sch_c["lines"].get("31", {}).get("amount", 0) > 0:
        return None
    threshold = by_status(year_data(result.get("tax_year"))["qbi"]["threshold"], result.get("filing_status", "single"))
    if taxable_before_qbi > threshold:
        return {"form": "form_8995", "lines": {}, "descriptions": {}, "texts": {}, "skip": True,
                "to_complete": ["Form 8995-A: taxable income before the QBI deduction is over the threshold, so the "
                                "deduction needs Form 8995-A (not filled)."]}
    s = _Lines(keep=("15",))
    profit = sch_c["lines"]["31"]["amount"]
    half_se = sch_1["lines"].get("15", {}).get("amount", 0)
    s.put("1i.c", max(0, profit - half_se), ["Schedule C, line 31", "less Schedule 1, line 15"], rounded=True)
    s.put("2", s("1i.c"), "Line 1, column (c)", rounded=True)
    s.put("4", max(0, s("2") + s("3")), "Lines 2 and 3", rounded=True)
    s.put("5", Decimal(s("4")) * Decimal("0.20"), "Line 4 x 20%")
    s.put("10", s("5") + s("9"), "Lines 5 and 9", rounded=True)
    s.put("11", taxable_before_qbi, "Form 1040 line 11b less lines 12e and 13b", rounded=True)
    gain = (result.get("capital_gains") or {}).get("net_capital_gain", 0) + (result.get("qualified_dividends") or 0)
    s.put("12", gain, "Net capital gain plus qualified dividends")
    s.put("13", max(0, s("11") - s("12")), "Line 11 minus line 12", rounded=True)
    s.put("14", Decimal(s("13")) * Decimal("0.20"), "Line 13 x 20%")
    s.put("15", min(s("10"), s("14")), "The smaller of line 10 or line 14", rounded=True)
    return {"form": "form_8995", "lines": s.lines, "descriptions": {}, "texts": {"1i.name": "Schedule C business"},
            "to_complete": []}


def form_8959(result: dict, sch_se: dict | None) -> dict | None:
    """Form 8959, worked on the form: 0.9% of Medicare wages (W-2 box 5) over the threshold (Part I) and of
    self-employment earnings (Schedule SE line 6) over what the wages leave of it (Part II). Line 18 goes to Schedule 2
    line 11. Part V (Additional Medicare Tax withheld) needs W-2 box 6, which the return does not hold."""
    from .tax_data import by_status, year_data
    data = year_data(result.get("tax_year"))
    status = result.get("filing_status", "single")
    rate = Decimal(data["additional_medicare_rate"])
    threshold = by_status(data["additional_medicare_threshold"], status)
    s = _Lines()
    s.put("1", result.get("medicare_wages", 0), "Forms W-2, box 5")
    s.put("4", s("1") + s("2") + s("3"), "Lines 1 through 3", rounded=True)
    s.put("5", threshold, "The threshold printed on the form for the filing status", rounded=True)
    s.put("6", max(0, s("4") - s("5")), "Line 4 minus line 5", rounded=True)
    s.put("7", Decimal(s("6")) * rate, "Line 6 x 0.9%")
    if (result.get("tax_year") or 2025) >= 2026:
        # 2026: Part II is RRTA (not held by the return), line 12 = lines 7 and 11 (Schedule 2 line 17b), Part IV
        # self-employment (lines 13 to 18, line 18 to Schedule 2 line 11)
        s.put("12", s("7") + s("11"), "Lines 7 and 11", rounded=True)
        if sch_se is not None:
            s.put("13", max(0, sch_se["lines"].get("6", {}).get("amount", 0)), "Schedule SE, line 6", rounded=True)
            s.put("14", threshold, "The threshold printed on the form for the filing status", rounded=True)
            s.put("15", s("4"), "Line 4", rounded=True)
            s.put("16", max(0, s("14") - s("15")), "Line 14 minus line 15", rounded=True)
            s.put("17", max(0, s("13") - s("16")), "Line 13 minus line 16", rounded=True)
            s.put("18", Decimal(s("17")) * rate, "Line 17 x 0.9%")
        if not (s("12") or s("18")):
            return None
        notes = ["Form 8959 Part V: enter the Medicare tax withheld (Forms W-2, box 6) on line 19 to claim any "
                 "Additional Medicare Tax your employer withheld on Form 1040 line 25c."] if s("1") else []
        return {"form": "form_8959", "lines": s.lines, "descriptions": {}, "texts": {}, "to_complete": notes}
    if sch_se is not None:
        s.put("8", sch_se["lines"].get("6", {}).get("amount", 0), "Schedule SE, line 6", rounded=True)
        s.put("9", threshold, "The threshold printed on the form for the filing status", rounded=True)
        s.put("10", s("4"), "Line 4", rounded=True)
        s.put("11", max(0, s("9") - s("10")), "Line 9 minus line 10", rounded=True)
        s.put("12", max(0, s("8") - s("11")), "Line 8 minus line 11", rounded=True)
        s.put("13", Decimal(s("12")) * rate, "Line 12 x 0.9%")
    s.put("18", s("7") + s("13") + s("17"), "Lines 7, 13 and 17", rounded=True)
    if not s("18"):
        return None
    notes = ["Form 8959 Part V: enter the Medicare tax withheld (Forms W-2, box 6) on line 19 to claim any Additional "
             "Medicare Tax your employer withheld on Form 1040 line 25c."] if s("1") else []
    return {"form": "form_8959", "lines": s.lines, "descriptions": {}, "texts": {}, "to_complete": notes}


def form_8960(result: dict, f, sch_1: dict) -> dict | None:
    """Form 8960, worked on the form from the 1040: interest, dividends, rental income and the Schedule D gain or
    allowed loss, less no deductions (none are entered), times 3.8% of the smaller of that or MAGI over the
    threshold. Line 17 goes to Schedule 2 line 12."""
    from .tax_data import by_status, year_data
    data = year_data(result.get("tax_year"))
    s = _Lines()
    s.put("1", f("2b"), "Form 1040, line 2b", rounded=True)
    s.put("2", f("3b"), "Form 1040, line 3b", rounded=True)
    s.put("4a", result.get("rental_nii", result.get("rental_net", 0)), "Rents and royalties (Schedule E)")
    s.put("4c", s("4a") + s("4b"), "Lines 4a and 4b", rounded=True)
    s.put("5a", f("7a"), "Form 1040, line 7a", rounded=True)
    s.put("5d", s("5a") + s("5b") + s("5c"), "Lines 5a through 5c", rounded=True)
    s.put("8", sum(s(l) for l in ("1", "2", "3", "4c", "5d", "6", "7")), "Lines 1, 2, 3, 4c, 5d, 6 and 7", rounded=True)
    s.put("11", s("9d") + s("10"), "Lines 9d and 10", rounded=True)
    s.put("12", max(0, s("8") - s("11")), "Line 8 minus line 11", rounded=True)
    s.put("13", f("11b"), "Form 1040, line 11b (modified AGI)", rounded=True)
    s.put("14", by_status(data["niit_threshold"], result.get("filing_status", "single")), "The filing status threshold",
          rounded=True)
    s.put("15", max(0, s("13") - s("14")), "Line 13 minus line 14", rounded=True)
    s.put("16", min(s("12"), s("15")), "The smaller of line 12 or line 15", rounded=True)
    s.put("17", Decimal(s("16")) * Decimal(data["niit_rate"]), "Line 16 x 3.8%")
    if not s("17"):
        return None
    return {"form": "form_8960", "lines": s.lines, "descriptions": {}, "texts": {}, "to_complete": []}


def form_6251(result: dict, f, sch_1a: dict | None, sch_a: dict | None, schedule_2_line_1z: int) -> dict | None:
    """Form 6251, worked on the form. Line 1a is 1040 line 14 less the Schedule 1-A seniors deduction (line 37), so
    that deduction is added back; the standard deduction, or the Schedule A taxes, on line 2a; private activity bond
    interest (2g) and the incentive stock option spread (2i). The exemption is reduced for AMTI over the phase-out
    start; Part III taxes qualified dividends and net capital gain at their own rates. Line 11 goes to Schedule 2
    line 2. Attached when there is AMT or an AMT item."""
    from .tax_data import by_status, year_data
    given = result.get("amt_inputs") or {}
    if not ((result.get("amt") or {}).get("amt") or given.get("iso_spread") or given.get("private_activity_bond_interest")):
        return None
    year = result.get("tax_year")
    rules = year_data(year)["amt"]
    status = result.get("filing_status", "single")
    key = "unmarried" if status in ("single", "head_of_household") else status
    s = _Lines(keep=("4", "11"))
    senior_line = "43" if (year or 2025) >= 2026 else "37"         # the 2026 Schedule 1-A renumbered its lines
    seniors = sch_1a["lines"].get(senior_line, {}).get("amount", 0) if sch_1a else 0
    s.put("1a", f("14") - seniors, f"Form 1040 line 14 less Schedule 1-A line {senior_line}", rounded=True)
    s.put("1b", f("11b") - s("1a"), "Form 1040 line 11b minus line 1a", rounded=True)
    s.put("2a", sch_a["lines"].get("7", {}).get("amount", 0) if sch_a else f("12e"),
          "Schedule A, line 7" if sch_a else "Form 1040, line 12e", rounded=True)
    s.put("2g", given.get("private_activity_bond_interest", 0), "Specified private activity bond interest")
    s.put("2i", given.get("iso_spread", 0), "Incentive stock options exercised and held (Form 3921)")
    s.put("4", s("1b") + s("2a") + s("2g") + s("2i") + s("3"), "Lines 1b through 3", rounded=True)
    start = by_status(rules["phaseout_start"], key)
    s.put("5", max(Decimal(0), Decimal(by_status(rules["exemption"], key))
                   - Decimal(rules["phaseout_rate"]) * max(0, s("4") - start)),
          f"Exemption less {Decimal(rules['phaseout_rate']) * 100:.0f}% of line 4 over ${start:,} (instructions, line 5)")
    s.put("6", max(0, s("4") - s("5")), "Line 4 minus line 5", rounded=True)
    breakpoint = by_status(rules["rate_28_above"], status)

    def at_26_28(amount: int) -> Decimal:
        return Decimal(amount) * Decimal("0.26") if amount <= breakpoint else \
            Decimal(amount) * Decimal("0.28") - Decimal("0.02") * breakpoint

    gains = dollars((result.get("capital_gains") or {}).get("net_capital_gain", 0) + (result.get("qualified_dividends") or 0))
    gains = min(gains, f("15"))                                          # Qualified Dividends and Capital Gain line 4
    if gains > 0 and s("6") > 0:
        zero_max, fifteen_max = by_status(year_data(year)["capital_gains"], status)
        s.put("12", s("6"), "Line 6", rounded=True)
        s.put("13", gains, "Qualified Dividends and Capital Gain Tax Worksheet, line 4", rounded=True)
        s.put("15", s("13") + s("14"), "Lines 13 and 14", rounded=True)
        s.put("16", min(s("12"), s("15")), "The smaller of line 12 or line 15", rounded=True)
        s.put("17", s("12") - s("16"), "Line 12 minus line 16", rounded=True)
        s.put("18", at_26_28(s("17")), "Line 17 at 26% / 28%")
        s.put("19", zero_max, "The 0% amount for the filing status", rounded=True)
        s.put("20", max(0, f("15") - gains), "Qualified Dividends and Capital Gain Tax Worksheet, line 5", rounded=True)
        s.put("21", max(0, s("19") - s("20")), "Line 19 minus line 20", rounded=True)
        s.put("22", min(s("12"), s("13")), "The smaller of line 12 or line 13", rounded=True)
        s.put("23", min(s("21"), s("22")), "The smaller of line 21 or line 22 (taxed at 0%)", rounded=True)
        s.put("24", s("22") - s("23"), "Line 22 minus line 23", rounded=True)
        s.put("25", fifteen_max, "The 15% amount for the filing status", rounded=True)
        s.put("26", s("21"), "Line 21", rounded=True)
        s.put("27", s("20"), "Qualified Dividends and Capital Gain Tax Worksheet, line 5", rounded=True)
        s.put("28", s("26") + s("27"), "Lines 26 and 27", rounded=True)
        s.put("29", max(0, s("25") - s("28")), "Line 25 minus line 28", rounded=True)
        s.put("30", min(s("24"), s("29")), "The smaller of line 24 or line 29", rounded=True)
        s.put("31", Decimal(s("30")) * Decimal("0.15"), "Line 30 x 15%")
        s.put("32", s("23") + s("30"), "Lines 23 and 30", rounded=True)
        s.put("33", s("22") - s("32"), "Line 22 minus line 32", rounded=True)
        s.put("34", Decimal(s("33")) * Decimal("0.20"), "Line 33 x 20%")
        s.put("35", s("17") + s("32") + s("33"), "Lines 17, 32 and 33", rounded=True)
        s.put("36", s("12") - s("35"), "Line 12 minus line 35", rounded=True)
        s.put("37", Decimal(s("36")) * Decimal("0.25"), "Line 36 x 25%")
        s.put("38", s("18") + s("31") + s("34") + s("37"), "Lines 18, 31, 34 and 37", rounded=True)
        s.put("39", at_26_28(s("12")), "Line 12 at 26% / 28%")
        s.put("40", min(s("38"), s("39")), "The smaller of line 38 or line 39", rounded=True)
        s.put("7", s("40"), "Part III, line 40", rounded=True)
    else:
        s.put("7", at_26_28(s("6")), "Line 6 at 26% up to the breakpoint, 28% above")
    s.put("9", s("7") - s("8"), "Line 7 minus line 8", rounded=True)
    s.put("10", max(0, f("16") + schedule_2_line_1z), "Form 1040 line 16 plus Schedule 2 line 1z", rounded=True)
    s.put("11", max(0, s("9") - s("10")), "Line 9 minus line 10", rounded=True)
    return {"form": "form_6251", "lines": s.lines, "descriptions": {}, "texts": {}, "to_complete": []}


def form_8962(result: dict, f) -> dict | None:
    """Form 8962, worked on the form: household income from 1040 line 11b, the poverty line and percentage, the
    applicable figure (Table 2), the contribution (8a, 8b), then the credit from the Form 1095-A amounts: yearly on
    line 11 or by month on lines 12 to 23. Line 26 goes to Schedule 3 line 9; line 29 to Schedule 2 line 1a. Shared
    policies and the year-of-marriage calculation (Parts IV and V) are not handled."""
    from .calculator import applicable_figure
    ptc = result.get("premium_tax_credit")
    given = result.get("ptc_inputs") or {}
    if not ptc or not given.get("coverage"):
        return None
    coverage = given["coverage"]
    s = _Lines(keep=("24", "25"))
    texts, boxes, notes = {}, {}, []
    s.put("1", ptc["family_size"], "Tax family size", rounded=True)
    s.put("2a", f("11b") + dollars(given.get("additions", 0)),
          "Form 1040 line 11b plus tax-exempt interest, untaxed social security and excluded foreign income", rounded=True)
    s.put("2b", given.get("dependents_magi", 0), "Dependents' modified AGI")
    s.put("3", s("2a") + s("2b"), "Lines 2a and 2b", rounded=True)
    s.put("4", ptc["poverty_line"], "Federal poverty line (instructions, Table 1)", rounded=True)
    region = (given.get("state") or "").strip().upper()
    boxes["4"] = {"AK": "/1", "ALASKA": "/1", "HI": "/2", "HAWAII": "/2"}.get(region, "/3")
    percent = int(Decimal(s("3")) * 100 / Decimal(s("4")))
    texts["5"] = str(min(percent, 401))
    if (result.get("tax_year") or 2025) >= 2026:
        boxes["6"] = "/2" if percent > 400 else "/1"      # 2026 line 6: "Did you enter 401%?" (/1 No, /2 Yes)
    figure = applicable_figure(percent, result.get("tax_year"))
    eligible = bool(ptc.get("eligible")) and figure is not None
    if figure is not None:
        texts["7"] = f"{figure:.4f}"
        s.put("8a", Decimal(s("3")) * figure, "Line 3 x line 7")
        s.put("8b", Decimal(s("8a")) / 12, "Line 8a / 12")
    boxes["9"] = "/2"                                     # not allocating policy amounts
    columns = ("enrollment_premium", "slcsp", "advance_payments")
    monthly = any(isinstance(coverage.get(c), (list, tuple)) for c in columns)
    boxes["10"] = "/2" if monthly else "/1"

    def row(prefix, premium, benchmark, advance, contribution):
        s.put(f"{prefix}.a", premium, "Form 1095-A, column A")
        s.put(f"{prefix}.b", benchmark, "Form 1095-A, column B")
        s.put(f"{prefix}.c", contribution, "Line 8a" if prefix == "11" else "Line 8b", rounded=True)
        s.put(f"{prefix}.d", max(0, s(f"{prefix}.b") - s(f"{prefix}.c")), "Column (b) minus column (c)", rounded=True)
        if eligible:
            s.put(f"{prefix}.e", min(s(f"{prefix}.a"), s(f"{prefix}.d")), "The smaller of (a) or (d)", rounded=True)
        s.put(f"{prefix}.f", advance, "Form 1095-A, column C")

    if monthly:
        def month_values(c):
            v = coverage.get(c, 0)
            return list(v) + [0] * (12 - len(v)) if isinstance(v, (list, tuple)) else [float(v or 0) / 12] * 12
        premiums, benchmarks, advances = (month_values(c) for c in columns)
        for m in range(12):
            if premiums[m] or advances[m]:
                row(str(12 + m), premiums[m], benchmarks[m], advances[m], s("8b"))
        months = [str(12 + m) for m in range(12)]
        s.put("24", sum(s(f"{m}.e") for m in months), "Lines 12 through 23, column (e)", rounded=True)
        s.put("25", sum(s(f"{m}.f") for m in months), "Lines 12 through 23, column (f)", rounded=True)
    else:
        row("11", coverage.get("enrollment_premium", 0), coverage.get("slcsp", 0), coverage.get("advance_payments", 0),
            s("8a"))
        s.put("24", s("11.e"), "Line 11, column (e)", rounded=True)
        s.put("25", s("11.f"), "Line 11, column (f)", rounded=True)
    if s("24") > s("25"):
        s.put("26", s("24") - s("25"), "Line 24 minus line 25", rounded=True)
    elif s("25") > s("24"):
        s.put("27", s("25") - s("24"), "Line 25 minus line 24", rounded=True)
        limit = ptc.get("repayment_limit")
        if (result.get("tax_year") or 2025) >= 2026:
            pass                                          # 2026: line 27 goes to Schedule 2 line 1a; 28-29 reserved
        elif limit is not None:
            s.put("28", limit, "Repayment limitation (instructions, Table 5)", rounded=True)
            s.put("29", min(s("27"), s("28")), "The smaller of line 27 or line 28", rounded=True)
        else:
            s.put("29", s("27"), "Line 27 (no repayment limitation)", rounded=True)
    return {"form": "form_8962", "lines": s.lines, "descriptions": {}, "texts": texts, "boxes": boxes,
            "to_complete": notes}


def form_8863(result: dict, f, schedule_3_line_3: int) -> dict | None:
    """Form 8863, worked on the form: the American opportunity credit (Part I) from each student's Part III line 30
    and the lifetime learning credit (Part II), each reduced by the MAGI ratio on lines 6 and 17 (rounded to three
    places). Line 8 is 1040 line 29; line 19 is Schedule 3 line 3 (the calculator's Credit Limit Worksheet). The first
    student's Part III is filled; the eligibility questions (lines 23 to 26) are left for the preparer."""
    from .tax_data import by_status, year_data
    given = result.get("education_inputs") or {}
    students = [e for e in (given.get("aotc_expenses") or []) if e]
    llc = given.get("llc_expenses") or 0
    status = result.get("filing_status", "single")
    if (not students and not llc) or status == "married_filing_separately":
        return None
    rules = year_data(result.get("tax_year"))["education"]
    low, high = by_status(rules["phaseout"], status)
    s = _Lines()
    texts, notes = {}, []

    def ratio(over_line, top_line, whole_key):
        """Lines 6 and 17: line over / line top, 1.000 when it is equal or more."""
        value = Decimal(1) if s(over_line) >= s(top_line) else \
            (Decimal(s(over_line)) / Decimal(s(top_line))).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
        whole, frac = f"{value:.3f}".split(".")
        texts[f"{whole_key}.whole"], texts[f"{whole_key}.frac"] = whole, frac
        return value

    if students:
        first = min(max(students[0], 0), rules["aotc_first"] + rules["aotc_second"])
        s.put("27", first, "Adjusted qualified education expenses (Form 1098-T), up to $4,000")
        s.put("28", max(0, s("27") - rules["aotc_first"]), "Line 27 minus $2,000", rounded=True)
        s.put("29", Decimal(s("28")) * Decimal(rules["aotc_second_rate"]), "Line 28 x 25%")
        s.put("30", s("27") if not s("28") else rules["aotc_first"] + s("29"), "Line 27, or $2,000 plus line 29",
              rounded=True)
        per_student = [s("30")]
        for e in students[1:]:
            e = dollars(min(max(e, 0), rules["aotc_first"] + rules["aotc_second"]))
            over = max(0, e - rules["aotc_first"])
            per_student.append(e if not over else rules["aotc_first"] + dollars(Decimal(over) * Decimal(rules["aotc_second_rate"])))
        s.put("1", sum(per_student), "Parts III, line 30, for every student", rounded=True)
        s.put("2", high, "$180,000 married filing jointly, else $90,000", rounded=True)
        s.put("3", f("11a"), "Form 1040, line 11a", rounded=True)
        s.put("4", max(0, s("2") - s("3")), "Line 2 minus line 3", rounded=True)
        if s("4"):
            s.put("5", high - low, "$20,000 married filing jointly, else $10,000", rounded=True)
            share = ratio("4", "5", "6")
            s.put("7", Decimal(s("1")) * share, "Line 1 x line 6")
            s.put("8", Decimal(s("7")) * Decimal(rules["aotc_refundable_rate"]), "Line 7 x 40%")
            s.put("9", s("7") - s("8"), "Line 7 minus line 8", rounded=True)
        if len(students) > 1:
            notes.append("Form 8863: attach a Part III (page 2) for each student after the first.")
    if llc:
        s.put("10", llc, "Parts III, line 31 (lifetime learning expenses)")
        if not students:
            s.put("31", llc, "Adjusted qualified education expenses (Form 1098-T)")
        s.put("11", min(s("10"), rules["llc_max_expenses"]), "The smaller of line 10 or $10,000", rounded=True)
        s.put("12", Decimal(s("11")) * Decimal(rules["llc_rate"]), "Line 11 x 20%")
        s.put("13", high, "$180,000 married filing jointly, else $90,000", rounded=True)
        s.put("14", f("11a"), "Form 1040, line 11a", rounded=True)
        s.put("15", max(0, s("13") - s("14")), "Line 13 minus line 14", rounded=True)
        if s("15"):
            s.put("16", high - low, "$20,000 married filing jointly, else $10,000", rounded=True)
            share = ratio("15", "16", "17")
            s.put("18", Decimal(s("12")) * share, "Line 12 x line 17")
    s.put("19", schedule_3_line_3, "Credit Limit Worksheet (instructions): the nonrefundable credit the tax allows",
          rounded=True)
    notes.append("Form 8863 Part III: enter each student's name, SSN and school (lines 20 to 22) and answer lines 23 "
                 "to 26; the credit assumes the student qualifies.")
    return {"form": "form_8863", "lines": s.lines, "descriptions": {}, "texts": texts, "to_complete": notes}


def form_8949(income_items: list[dict], document_data: dict | None, entered: dict) -> dict | None:
    """Form 8949: one row for each Form 1099-B (proceeds, cost and gain from the document) in Part I (short-term) or
    Part II (long-term), and one row for gains entered on the return without a document. Basis is taken as reported
    to the IRS (box A or D), with a note to change it. Totals on line 2 go to Schedule D lines 1b and 8b."""
    document_data = document_data or {}
    s = _Lines()
    texts, notes, rows = {}, [], {"1": 0, "2": 0}
    for part, kind, entered_net in (("1", "short_term_gain", entered.get("short", 0)),
                                    ("2", "long_term_gain", entered.get("long", 0))):
        lines = []
        for item in (i for i in income_items if i.get("type") == kind):
            data = document_data.get(item.get("source_doc_id")) or {}
            if "proceeds" not in data:
                if "K-1" not in (item.get("description") or ""):   # K-1 gains go on Schedule D lines 5 and 12
                    lines.append((item.get("description") or "Sales entered on the return", None, None,
                                  item.get("amount", 0), _item_source(item)))
                    notes.append(f"Form 8949: enter the proceeds and cost for {item.get('description') or kind}.")
                continue
            payer = data.get("payer") or data.get("employer") or "broker"
            lines.append((f"Sales reported on Form 1099-B ({payer})", data.get("proceeds"), data.get("cost_basis"),
                          item.get("amount", 0), _item_source(item)))
        if entered_net:
            lines.append(("Sales entered on the return", None, None, entered_net, "Gains entered on the return"))
            notes.append(f"Form 8949 Part {'I' if part == '1' else 'II'}: enter the proceeds and cost of the sales "
                         "entered on the return without a Form 1099-B.")
        for n, (description, proceeds, cost, gain, source) in enumerate(lines[:11], 1):
            texts[f"{part}.{n}.a"] = description
            texts[f"{part}.{n}.b"] = texts[f"{part}.{n}.c"] = "VARIOUS"
            if proceeds is not None:
                s.put(f"{part}.{n}.d", proceeds, source)
                s.put(f"{part}.{n}.e", cost or 0, source)
            s.put(f"{part}.{n}.h", gain, source)
        if len(lines) > 11:
            notes.append(f"Form 8949 Part {'I' if part == '1' else 'II'}: more than 11 rows; continue on another page.")
        rows[part] = len(lines)
        for col in ("d", "e", "h"):
            s.put(f"{part}.2.{col}", sum(s(f"{part}.{n}.{col}") for n in range(1, min(len(lines), 11) + 1)),
                  f"Part {'I' if part == '1' else 'II'}, column ({col})", rounded=True)
    if not rows["1"] and not rows["2"]:
        return None
    notes.append("Form 8949: the boxes assume the broker reported the basis to the IRS (A short-term, D long-term); "
                 "check Form 1099-B box 12.")
    boxes = {}
    if rows["1"]:
        boxes["box1"] = "/1"
    if rows["2"]:
        boxes["box2"] = "/1"
    return {"form": "form_8949", "lines": s.lines, "descriptions": {}, "texts": texts, "boxes": boxes,
            "to_complete": notes}


def schedule_d(result: dict, income_items: list[dict], f8949: dict | None) -> dict | None:
    """Schedule D, worked on the form: Form 8949 totals (lines 1b and 8b), K-1 gains (5, 12), capital gain
    distributions (13), lines 7, 15 and 16, the loss limit on line 21, and the questions on lines 17, 20 and 22.
    Line 16 (or 21 for a loss) goes to 1040 line 7a. Carryovers (6, 14) are not entered."""
    capital = result.get("capital_gains") or {}
    k1 = {k: [i for i in income_items if i.get("type") == k and "K-1" in (i.get("description") or "")]
          for k in ("short_term_gain", "long_term_gain")}
    distributions = [i for i in income_items if i.get("type") == "capital_gain_distributions"]
    if f8949 is None and not k1["short_term_gain"] and not k1["long_term_gain"] and not distributions:
        return None
    s = _Lines(keep=("16",))
    texts, boxes, notes = {}, {}, []
    eight = (f8949 or {}).get("lines", {})
    get = lambda key: eight.get(key, {}).get("amount", 0)
    for line, part in (("1b", "1"), ("8b", "2")):
        if get(f"{part}.2.h") or get(f"{part}.2.d"):
            s.put(f"{line}.d", get(f"{part}.2.d"), "Form 8949, line 2, column (d)", rounded=True)
            s.put(f"{line}.e", get(f"{part}.2.e"), "Form 8949, line 2, column (e)", rounded=True)
            s.put(f"{line}.h", get(f"{part}.2.h"), "Form 8949, line 2, column (h)", rounded=True)
    s.put("5", sum(i.get("amount", 0) for i in k1["short_term_gain"]), [_item_source(i) for i in k1["short_term_gain"]])
    s.put("7", s("1b.h") + s("5"), "Lines 1a through 6, column (h)", rounded=True)
    s.put("12", sum(i.get("amount", 0) for i in k1["long_term_gain"]), [_item_source(i) for i in k1["long_term_gain"]])
    s.put("13", sum(i.get("amount", 0) for i in distributions), [_item_source(i) for i in distributions])
    s.put("15", s("8b.h") + s("12") + s("13"), "Lines 8a through 14, column (h)", rounded=True)
    s.put("16", s("7") + s("15"), "Lines 7 and 15", rounded=True)
    if s("16") > 0:
        boxes["17"] = "/1" if s("15") > 0 else "/2"
        if s("15") > 0:
            boxes["20"] = "/1"                       # lines 18 and 19 zero: Qualified Dividends and Capital Gain worksheet
    elif s("16") < 0:
        limit = abs(capital.get("loss_limit") or (1500 if result.get("filing_status") == "married_filing_separately"
                                                   else 3000))
        s.put("21", min(-s("16"), limit), "The smaller of the loss on line 16 or the limit", rounded=True)
    if not (s("16") > 0 and s("15") > 0):
        boxes["22"] = "/1" if (result.get("qualified_dividends") or 0) > 0 else "/2"
    return {"form": "schedule_d", "lines": s.lines, "descriptions": {}, "texts": texts, "boxes": boxes,
            "to_complete": notes}


def schedule_e(result: dict, income_items: list[dict]) -> dict | None:
    """Schedule E: property A (rents from Forms 1099-MISC and those entered, royalties, expenses entered) in Part I,
    and one row for each Schedule K-1 in Part II (box 1 as nonpassive, box 2 rental real estate as passive). Line 41
    goes to Schedule 1 line 5. The passive activity loss limit (Form 8582) is not computed."""
    rents = [i for i in income_items if i.get("type") == "rental"]
    royalties = [i for i in income_items if i.get("type") == "royalties"]
    k1 = [i for i in income_items if i.get("type") in ("k1_ordinary_income", "k1_rental")]
    entered_rent = result.get("rental_income_entered") or 0
    entered_expenses = result.get("rental_expenses_entered") or 0
    if not (rents or royalties or k1 or entered_rent or entered_expenses):
        return None
    s = _Lines(keep=("41",))
    texts, notes = {}, []
    if rents or royalties or entered_rent or entered_expenses:
        s.put("3.A", sum(i.get("amount", 0) for i in rents) + entered_rent,
              [_item_source(i) for i in rents] + (["Rents entered on the return"] if entered_rent else []))
        s.put("4.A", sum(i.get("amount", 0) for i in royalties), [_item_source(i) for i in royalties])
        s.put("19.A", entered_expenses, "Rental expenses entered on the return")
        if s("19.A"):
            texts["19.desc"] = "Expenses entered on the return"
        s.put("20.A", s("19.A"), "Lines 5 through 19", rounded=True)
        s.put("21.A", s("3.A") + s("4.A") - s("20.A"), "Lines 3 and 4 minus line 20", rounded=True)
        if s("21.A") < 0:
            s.put("22.A", -s("21.A"), "Rental loss (the Form 8582 limit is not computed)", rounded=True)
            notes.append("Schedule E line 22: check the passive activity loss limit (Form 8582).")
        s.put("23a", s("3.A"), "Line 3, all properties", rounded=True)
        s.put("23b", s("4.A"), "Line 4, all properties", rounded=True)
        s.put("23e", s("20.A"), "Line 20, all properties", rounded=True)
        s.put("24", max(0, s("21.A")), "Positive amounts on line 21", rounded=True)
        s.put("25", s("22.A"), "Losses on line 22", rounded=True)
        s.put("26", s("24") - s("25"), "Line 24 minus line 25", rounded=True)
        notes.append("Schedule E line 1: enter the property's address, type and days rented.")
    for n, item in enumerate(k1[:4]):
        row = "ABCD"[n]
        texts[f"28.{row}.name"] = (item.get("description") or "Partnership").split("(K-1")[0].strip()
        passive = item.get("type") == "k1_rental"
        amount = item.get("amount", 0)
        column = ("h" if amount >= 0 else "g") if passive else ("k" if amount >= 0 else "i")
        s.put(f"28.{row}.{column}", abs(amount), _item_source(item))
    if k1:
        rows = "ABCD"[:min(len(k1), 4)]
        for col in ("h", "k"):
            s.put(f"29a.{col}", sum(s(f"28.{r}.{col}") for r in rows), f"Line 28, column ({col})", rounded=True)
        for col in ("g", "i", "j"):
            s.put(f"29b.{col}", sum(s(f"28.{r}.{col}") for r in rows), f"Line 28, column ({col})", rounded=True)
        s.put("30", s("29a.h") + s("29a.k"), "Line 29a, columns (h) and (k)", rounded=True)
        s.put("31", s("29b.g") + s("29b.i") + s("29b.j"), "Line 29b, columns (g), (i) and (j)", rounded=True)
        s.put("32", s("30") - s("31"), "Line 30 minus line 31", rounded=True)
        notes.append("Schedule E Part II: enter each partnership's EIN and the boxes in columns (b) to (f).")
        if len(k1) > 4:
            notes.append("Schedule E Part II: more than four Schedules K-1; continue on another page.")
    s.put("41", s("26") + s("32") + s("37") + s("39") + s("40"), "Lines 26, 32, 37, 39 and 40", rounded=True)
    return {"form": "schedule_e", "lines": s.lines, "descriptions": {}, "texts": texts, "to_complete": notes}


def form_1040(result: dict, income_items: list[dict], document_types: dict | None = None,
              document_data: dict | None = None) -> dict:
    """The Form 1040 lines of a calculated return, in whole dollars, each with its sources, and the schedules it needs.

    document_types maps a source_doc_id to its document type ("w2", "1099_int", ...), so that withholding goes to the
    right line (25a W-2, 25b 1099, 25c other). Withholding with no known document goes on 25a. Lines 8, 10, 17, 20, 23
    and 31 are the totals of Schedules 1, 2 and 3, so the 1040 and its schedules always agree.
    """
    document_types = document_types or {}
    # The 2026 form adds lines 12f (charitable deduction for non-itemizers), 24b-24c (Form 1062) and 32b-32c
    # (Schedule 3-A), and swaps 13a and 13b (13a is Schedule 1-A, 13b the QBI deduction).
    new_layout = (result.get("tax_year") or 2025) >= 2026
    total_tax_line, refundable_line = ("24c", "32c") if new_layout else ("24", "32")
    qbi_line, s1a_line = ("13b", "13a") if new_layout else ("13a", "13b")
    f = _Lines(keep=("9", "11a", "11b", "15", total_tax_line, "33"))
    to_complete: list[str] = []
    sc = schedule_c(result, income_items)
    sse = schedule_se(result, sc["lines"].get("31", {}).get("amount", 0) if sc else 0, result.get("tax_year"))
    s8949 = form_8949(income_items, document_data, result.get("capital_gain_inputs") or {})
    sd = schedule_d(result, income_items, s8949)
    se = schedule_e(result, income_items)
    s1, s2, s3 = schedule_1(result, income_items, sc, sse, se), schedule_2(result, sse), schedule_3(result)
    total = lambda schedule, line: schedule["lines"].get(line, {}).get("amount", 0)

    by_line = _items_by_line(income_items)
    interest = sum(i.get("amount", 0) for i in by_line.get("2b", []))
    dividends = sum(i.get("amount", 0) for i in by_line.get("3b", []))
    sb = schedule_b(income_items) if max(interest, dividends) > SCHEDULE_B_LIMIT else None
    for line in ("1a", "2a", "2b", "3a", "3b", "4b", "5b"):
        if by_line.get(line):
            f.put(line, sum(i.get("amount", 0) for i in by_line[line]), [_item_source(i) for i in by_line[line]])
    if by_line.get("6b"):
        f.put("6a", sum(i.get("amount", 0) for i in by_line["6b"]), [_item_source(i) for i in by_line["6b"]])
        f.put("6b", (result.get("social_security") or {}).get("taxable", 0),
              "Social Security Benefits Worksheet (1040 instructions, line 6b)")
    # Lines 4a and 5a: the 1099-R gross distributions, only when they differ from the taxable part on 4b or 5b (a fully
    # taxable distribution goes on 4b or 5b alone, 1040 instructions)
    # Lines 4c and 5c box 1 "Rollover": a direct rollover (box 7 code G or H) on that line. An indirect rollover (paid to
    # the person, who rolled it over within 60 days) shows no code and is left to them.
    rolled = set()
    for gross_line, kind, taxable_line in (("4a", "ira_gross", "4b"), ("5a", "pension_gross", "5b")):
        gross = [i for i in income_items if i.get("type") == kind]
        if gross and round(sum(i.get("amount", 0) for i in gross), 2) != round(f(taxable_line), 2):
            f.put(gross_line, sum(i.get("amount", 0) for i in gross), [_item_source(i) for i in gross])
        codes = "".join(str(((document_data or {}).get(i.get("source_doc_id")) or {}).get("distribution_code") or "")
                        for i in gross)
        if set(codes.upper()) & {"G", "H"}:
            rolled.add(f"{gross_line[0]}c_rollover")
    f.put("1z", f("1a"), "Line 1a (lines 1b to 1h are not used)", rounded=True)
    if sb is not None:
        f.put("2b", total(sb, "4"), "Schedule B, line 4", rounded=True)
        f.put("3b", total(sb, "6"), "Schedule B, line 6", rounded=True)

    capital = result.get("capital_gains") or {}
    seven = capital.get("schedule_d_line", 0) + sum(i.get("amount", 0) for i in by_line.get("7a", []))
    if sd is not None:
        d_line = total(sd, "16") if total(sd, "16") >= 0 else -total(sd, "21")
        seven = d_line + sum(i.get("amount", 0) for i in by_line.get("7a", []))
        f.put("7a", seven, ["Schedule D, line 16 (or line 21 for a loss)"] + [_item_source(i) for i in by_line.get("7a", [])],
              rounded=not by_line.get("7a"))
    else:
        f.put("7a", seven, ["Schedule D, line 16 (or line 21 for a loss)"] + [_item_source(i) for i in by_line.get("7a", [])])
    f.put("8", total(s1, "10"), "Schedule 1, line 10", rounded=True)
    f.put("9", sum(f(l) for l in ("1z", "2b", "3b", "4b", "5b", "6b", "7a", "8")),
          "Lines 1z, 2b, 3b, 4b, 5b, 6b, 7a and 8", rounded=True)
    f.put("10", total(s1, "26"), "Schedule 1, line 26", rounded=True)
    f.put("11a", f("9") - f("10"), "Line 9 minus line 10", rounded=True)
    f.put("11b", f("11a"), "Line 11a", rounded=True)

    sa, s1a = schedule_a(result, f("11b")), schedule_1a_form(result, f("11b"))
    if sa is not None and new_layout:
        # the Schedule A lines here follow the 2025 form; the 2026 form adds the 0.5% charitable floor and the § 68
        # limitation, so line 12e is the calculator's figure
        f.put("12e", result.get("itemized_deduction", 0), "Schedule A (itemized deductions after the 2026 limits)")
    elif sa is not None:
        f.put("12e", total(sa, "17"), "Schedule A, line 17", rounded=True)
    else:
        f.put("12e", result.get("standard_deduction", 0), "Standard deduction (1040 instructions, line 12)")
    if new_layout and result.get("nonitemizer_charitable"):
        f.put("12f", result["nonitemizer_charitable"], "Cash gifts to charity, up to $1,000 ($2,000 joint)")
        to_complete.append("Line 12f: only cash gifts to qualifying charities count (not donor-advised funds or "
                           "supporting organizations); check the receipts.")
    if s1a is not None:
        f.put(s1a_line, total(s1a, "44" if new_layout else "38"),
              "Schedule 1-A, line 44" if new_layout else "Schedule 1-A, line 38",
              rounded=True)
    f8995 = form_8995(result, sc, s1, max(0, f("11b") - f("12e") - f("12f") - f(s1a_line)))
    if f8995 is not None and not f8995.get("skip"):
        f.put(qbi_line, total(f8995, "15"), "Form 8995, line 15", rounded=True)
    else:
        f.put(qbi_line, (result.get("qbi") or {}).get("deduction", 0), "Form 8995-A" if f8995 else "Form 8995, line 15")
        if f8995 is not None:
            to_complete.extend(f8995["to_complete"])
            f8995 = None
    f.put("14", f("12e") + f("12f") + f("13a") + f("13b"),
          "Lines 12e, 12f, 13a and 13b" if new_layout else "Lines 12e, 13a and 13b", rounded=True)
    f.put("15", max(0, f("11b") - f("14")), "Line 11b minus line 14", rounded=True)

    worksheet = result.get("capital_gain_tax_worksheet")
    f.put("16", result.get("federal_tax", 0),
          "Qualified Dividends and Capital Gain Tax Worksheet" if worksheet and worksheet.get("tax") is not None
          and (capital.get("net_capital_gain") or result.get("qualified_dividends"))
          else "Tax Table" if result.get("taxable_income", 0) < 100000 else "Tax Computation Worksheet")
    # Form 8962 gives Schedule 2 line 1a and Schedule 3 line 9; Forms 6251, 8959 and 8960 Schedule 2 lines 2, 11, 12
    f8962 = form_8962(result, f)
    ptc_line = total(f8962, "26") if f8962 is not None else None
    tax_forms = {"form_8962": f8962} if f8962 is not None else {}
    s2 = schedule_2(result, sse, tax_forms)
    s3 = schedule_3(result, ptc_line=ptc_line)
    tax_forms.update({k: v for k, v in (("form_8959", form_8959(result, sse)), ("form_8960", form_8960(result, f, s1)),
                                        ("form_6251", form_6251(result, f, s1a, sa, total(s2, "1z")))) if v is not None})
    s2 = schedule_2(result, sse, tax_forms)
    f.put("17", total(s2, "3"), "Schedule 2, line 3", rounded=True)
    f.put("18", f("16") + f("17"), "Lines 16 and 17", rounded=True)

    credits = result.get("credits") or {}
    # Form 8880 is limited by line 18 less the education credit and gives Schedule 3 line 4; Schedule 8812 is limited
    # by line 18 less Schedule 3 line 8 (Credit Limit Worksheet A).
    f8880 = form_8880(result, f("11a"), f("18"), total(s3, "3"))
    if f8880 is not None:
        s3 = schedule_3(result, savers_line=total(f8880, "12"), ptc_line=ptc_line)
    f8812 = schedule_8812(result, f("11a"), f("18") - total(s3, "8"))
    if f8812 is not None:
        f.put("19", total(f8812, "14"), "Schedule 8812, line 14", rounded=True)
    else:
        f.put("19", credits.get("nonrefundable_child_credits", 0), "Schedule 8812, line 14")
    f.put("20", total(s3, "8"), "Schedule 3, line 8", rounded=True)
    f.put("21", f("19") + f("20"), "Lines 19 and 20", rounded=True)
    f.put("22", max(0, f("18") - f("21")), "Line 18 minus line 21", rounded=True)
    f.put("23", total(s2, "21"), "Schedule 2, line 21", rounded=True)
    if new_layout:
        f.put("24a", f("22") + f("23"), "Lines 22 and 23", rounded=True)
        f.put("24c", f("24a") + f("24b"), "Lines 24a and 24b (no Form 1062 farmland installment)", rounded=True)
    else:
        f.put("24", f("22") + f("23"), "Lines 22 and 23", rounded=True)

    # Payments: withholding by the form that reported it, then estimated payments
    withheld = {"25a": [], "25b": [], "25c": []}
    for item in income_items:
        if item.get("type") != "withholding":
            continue
        kind = str(document_types.get(item.get("source_doc_id"), "w2")).lower()
        withheld["25a" if kind in ("w2", "w-2") else "25b" if kind.startswith(("1099", "ssa")) else "25c"].append(item)
    for line, items in withheld.items():
        if items:
            f.put(line, sum(i.get("amount", 0) for i in items), [_item_source(i) for i in items])
    f.put("25d", f("25a") + f("25b") + f("25c"), "Lines 25a to 25c", rounded=True)
    estimated = [i for i in income_items if i.get("type") == "estimated_payment"]
    if estimated:
        f.put("26", sum(i.get("amount", 0) for i in estimated), [_item_source(i) for i in estimated])
    f.put("27a", credits.get("earned_income_credit", 0), "Schedule EIC / EIC Worksheet")
    if f8812 is not None:
        f.put("28", total(f8812, "27"), "Schedule 8812, line 27", rounded=True)
    else:
        f.put("28", credits.get("additional_child_tax_credit", 0), "Schedule 8812, line 27")
    f8863 = form_8863(result, f, total(s3, "3"))
    if f8863 is not None and f8863["lines"].get("8"):
        f.put("29", total(f8863, "8"), "Form 8863, line 8", rounded=True)
    else:
        f.put("29", (credits.get("education") or {}).get("aotc_refundable", 0), "Form 8863, line 8")
    f.put("31", total(s3, "15"), "Schedule 3, line 15", rounded=True)
    refundable = sum(f(l) for l in ("27a", "28", "29", "30", "31"))
    if new_layout:
        f.put("32a", refundable, "Lines 27a, 28, 29, 30 and 31", rounded=True)
        f.put("32c", f("32a") - f("32b"), "Line 32a minus line 32b (Schedule 3-A, line 8: 0 when eligible)",
              rounded=True)
        if any(f(l) for l in ("27a", "28", "29", "30")):
            to_complete.append("Schedule 3-A: the 2026 return claims a refundable credit (line 27a, 28, 29 or 30). "
                               "Complete Schedule 3-A; line 32b is 0 only if Part II shows you are eligible.")
        to_complete.append("Page 1: answer the 2026 question on U.S. citizenship, nationality or work authorization "
                           "(you, and your spouse on a joint return).")
    else:
        f.put("32", refundable, "Lines 27a, 28, 29, 30 and 31", rounded=True)
    f.put("33", f("25d") + f("26") + f(refundable_line), f"Lines 25d, 26 and {refundable_line}", rounded=True)
    if f("33") > f(total_tax_line):
        f.put("34", f("33") - f(total_tax_line), f"Line 33 minus line {total_tax_line}", rounded=True)
        f.put("35a", f("34"), "Line 34 (all refunded; nothing applied to next year's estimated tax)", rounded=True)
    elif f(total_tax_line) > f("33"):
        f.put("37", f(total_tax_line) - f("33"), f"Line {total_tax_line} minus line 33", rounded=True)

    schedules = {s["form"]: s for s in (s1, s1a, s2, s3, sa, sb, sc, sd, s8949, se, sse, f8812, f8863, f8880, f8995,
                                         *tax_forms.values())
                 if s is not None and (s["form"] == "schedule_c" or any(e["amount"] for e in s["lines"].values()))}
    for schedule in schedules.values():
        to_complete.extend(schedule["to_complete"])
    if result.get("early_distribution_exception"):        # no tax, so no Schedule 2: the note goes here
        to_complete.append("Form 5329: an exception to the 10% additional tax on an early distribution (1099-R code 1) "
                           "was claimed. Attach Form 5329 to claim it; it is not prepared here.")
    # The calculator's figures with cents, for the reviewer: the form's own arithmetic may differ by a dollar or two.
    unrounded = {"9": result.get("total_income"), "11a": result.get("agi"), "15": result.get("taxable_income"),
                 total_tax_line: result.get("total_tax"), "33": result.get("total_payments")}
    return {"form": "1040", "tax_year": result.get("tax_year"), "filing_status": result.get("filing_status"),
            "boxes": {**dict(result.get("line_12_boxes") or {}), **{b: True for b in rolled}}, "lines": f.lines, "schedules": schedules, "unrounded": unrounded, "to_complete": to_complete}


def available_years() -> list[int]:
    return sorted(y for y, name in FORM_FILES.items() if (IRS_DIR / name).exists())


def season_year() -> int:
    """The newest tax year the app can file in full: it has the year's figures and the IRS Form 1040 for it."""
    from .tax_data import TAX_YEAR_DATA
    years = [y for y in available_years() if y in TAX_YEAR_DATA]
    return max(years) if years else min(FORM_FILES)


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
        # ticked from the return itself (age 65 or older, blind, claimed as a dependent) or from the header
        if header.get(key) or (form.get("boxes") or {}).get(box):
            states[CHECKBOXES[year][box]] = "/1"
    for box in ("4c_rollover", "5c_rollover"):
        if (form.get("boxes") or {}).get(box):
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
        stexts.update({fields["texts"][key]: text for key, text in schedule.get("texts", {}).items()})
        extra_texts, sboxes, notes = _schedule_header(kind, header, fields)
        stexts.update(extra_texts)
        sboxes.update({fields["boxes"][key]: state for key, state in schedule.get("boxes", {}).items()})
        to_complete.extend(notes)
        if kind == "schedule_1a" and header.get("vehicle_vin"):
            to_complete[:] = [n for n in to_complete if not n.startswith(("Schedule 1-A line 22:", "Schedule 1-A line 28:"))]
        if names:
            stexts[fields["name"]] = names
        if fields.get("ssn") and len(_ssn(header.get("ssn") or "")) == 9:
            digits = _ssn(header["ssn"])
            stexts[fields["ssn"]] = f"{digits[:3]}-{digits[3:5]}-{digits[5:]}"      # an 11-character field, not a comb
        part = _filled(IRS_DIR / SCHEDULE_FILES[kind][year], SCHEDULE_ROOTS[kind], stexts, sboxes)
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
