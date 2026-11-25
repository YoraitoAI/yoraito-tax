"""Sample documents for yoraito-tax: the official IRS 2025 forms (Copy B, the recipient's copy) filled with fictional
people. Each value goes into the form field under its box label; the result is checked with the app's extractor.

Run from the repository root, with the blank 2025 forms downloaded into a folder:
    https://www.irs.gov/pub/irs-prior/fw2--2025.pdf       -> fw2.pdf
    https://www.irs.gov/pub/irs-pdf/f1099int.pdf          -> f1099int.pdf   (Rev. January 2024, used for 2025)
    https://www.irs.gov/pub/irs-pdf/f1099div.pdf          -> f1099div.pdf   (Rev. January 2024, used for 2025)
    https://www.irs.gov/pub/irs-prior/f1099nec--2025.pdf  -> f1099nec.pdf
    https://www.irs.gov/pub/irs-prior/f1098--2025.pdf     -> f1098.pdf

    uv run python examples/make_samples.py FORMS_DIR examples/documents
"""
import json
import sys
from pathlib import Path

import pdfplumber
from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject

sys.path.insert(0, "src")
from yoraito_tax.extract import _find_label, _lines, extract_boxes  # noqa: E402

FORMS, OUT = Path(sys.argv[1]), Path(sys.argv[2])
OUT.mkdir(parents=True, exist_ok=True)

FORM = {"w2": ("fw2.pdf", 3), "1099_int": ("f1099int.pdf", 3), "1099_div": ("f1099div.pdf", 3),
        "1099_nec": ("f1099nec.pdf", 3), "1098": ("f1098.pdf", 2)}

# (file name, doc type, {box label: value}) - every person, company and number here is fictional; SSNs start with 000
# and EINs with 00, which are never issued
SAMPLES = [
    ("rivera-w2-jordan.pdf", "w2", {
        "b Employer identification number": "00-1234567",
        "a Employee's social security number": "000-12-3401",
        "c Employer's name, address, and ZIP code": "Prairie Health Systems\n1200 Capitol Ave\nSpringfield, IL 62701",
        "e Employee's first name and initial": "Jordan",
        "Last name": "Rivera",
        "^f Employee's address and ZIP code": "48 Oak Ridge Dr\nSpringfield, IL 62704",
        "1 Wages, tips, other compensation": "82,400.00", "2 Federal income tax withheld": "7,900.00",
        "3 Social security wages": "82,400.00", "4 Social security tax withheld": "5,108.80",
        "5 Medicare wages and tips": "82,400.00", "6 Medicare tax withheld": "1,194.80",
        "15 State": "IL", "16 State wages, tips, etc.": "82,400.00", "17 State income tax": "4,078.80"}),
    ("rivera-w2-casey.pdf", "w2", {
        "b Employer identification number": "00-2345678",
        "a Employee's social security number": "000-12-3402",
        "c Employer's name, address, and ZIP code": "Lincoln Unified School District\n300 S 6th St\nSpringfield, IL 62701",
        "e Employee's first name and initial": "Casey",
        "Last name": "Rivera",
        "^f Employee's address and ZIP code": "48 Oak Ridge Dr\nSpringfield, IL 62704",
        "1 Wages, tips, other compensation": "54,300.00", "2 Federal income tax withheld": "4,600.00",
        "3 Social security wages": "54,300.00", "4 Social security tax withheld": "3,366.60",
        "5 Medicare wages and tips": "54,300.00", "6 Medicare tax withheld": "787.35",
        "15 State": "IL", "16 State wages, tips, etc.": "54,300.00", "17 State income tax": "2,687.85"}),
    ("rivera-1099-int.pdf", "1099_int", {
        "PAYER'S name, street address": "First Midwest Credit Union\n900 Monroe St\nSpringfield, IL 62701",
        "PAYER'S TIN": "00-3456789", "RECIPIENT'S TIN": "000-12-3401",
        "RECIPIENT'S name": "Jordan and Casey Rivera",
        "Street address (including apt. no.)": "48 Oak Ridge Dr",
        "City or town, state or province, country, and ZIP": "Springfield, IL 62704",
        "1 Interest income": "640.00", "For calendar year": "2025"}),
    ("rivera-1099-div.pdf", "1099_div", {
        "PAYER'S name, street address": "Lakeshore Index Fund\nPO Box 4410\nChicago, IL 60680",
        "PAYER'S TIN": "00-4567890", "RECIPIENT'S TIN": "000-12-3401",
        "RECIPIENT'S name": "Jordan and Casey Rivera",
        "Street address (including apt. no.)": "48 Oak Ridge Dr",
        "City or town, state or province, country, and ZIP": "Springfield, IL 62704",
        "1a Total ordinary dividends": "1,250.00", "1b Qualified dividends": "900.00",
        "2a Total capital gain distr.": "300.00", "For calendar year": "2025"}),
    ("rivera-1098.pdf", "1098", {
        "RECIPIENT'S/LENDER'S name, street address": "Heartland Mortgage Co.\n55 W Wacker Dr\nChicago, IL 60601",
        "RECIPIENT'S/LENDER'S TIN": "00-5678901", "PAYER'S/BORROWER'S TIN": "000-12-3401",
        "PAYER'S/BORROWER'S name": "Jordan and Casey Rivera",
        "Street address (including apt. no.)": "48 Oak Ridge Dr",
        "City or town, state or province, country, and ZIP": "Springfield, IL 62704", "For calendar year": "2025",
        "8 Address or description of property securing mortgage": "48 Oak Ridge Dr, Springfield, IL 62704",
        "1 Mortgage interest received from payer(s)/borrower(s)": "11,800.00",
        "2 Outstanding mortgage": "248,000.00"}),
    ("okafor-1099-nec.pdf", "1099_nec", {
        "PAYER'S name, street address": "Bayview Studio LLC\n410 Broadway\nOakland, CA 94607",
        "PAYER'S TIN": "00-6789012", "RECIPIENT'S TIN": "000-12-3403",
        "RECIPIENT'S name": "Sam Okafor",
        "Street address (including apt. no.)": "77 Lakeshore Ave",
        "City or town, state or province, country, and ZIP": "Oakland, CA 94610",
        "1 Nonemployee compensation": "48,000.00"}),
    ("okafor-1099-int.pdf", "1099_int", {
        "PAYER'S name, street address": "Golden State Bank\n1 Market St\nSan Francisco, CA 94105",
        "PAYER'S TIN": "00-7890123", "RECIPIENT'S TIN": "000-12-3403",
        "RECIPIENT'S name": "Sam Okafor",
        "Street address (including apt. no.)": "77 Lakeshore Ave",
        "City or town, state or province, country, and ZIP": "Oakland, CA 94610",
        "1 Interest income": "210.00", "For calendar year": "2025"}),
]


def widgets(page, height):
    out = []
    for annot in page.get("/Annots") or []:
        a = annot.get_object()
        if a.get("/Subtype") != "/Widget" or a.get("/FT", a.get("/Parent", {}).get("/FT") if "/Parent" in a else None) \
                not in ("/Tx", None):
            continue
        name = a.get("/T") or (a["/Parent"].get_object().get("/T") if "/Parent" in a else None)
        if not name:
            continue
        x0, y0, x1, y1 = (float(v) for v in a["/Rect"])
        out.append({"obj": a, "name": str(name), "x0": min(x0, x1), "x1": max(x0, x1),
                    "top": height - max(y0, y1), "bottom": height - min(y0, y1)})
    return out


def field_above(label, fields, taken):
    """For a label printed under its box (W-2 box f): the text field ending just above it."""
    cands = [f for f in fields if id(f["obj"]) not in taken and label["top"] - 60 <= f["bottom"] <= label["top"] + 2
             and f["x0"] - 12 <= label["x0"] <= f["x1"]]
    return max(cands, key=lambda f: f["bottom"]) if cands else None


def field_for(label, fields, taken):
    """The text field in the label's box: starting at or just below the label's top, overlapping it across."""
    cands = [f for f in fields if id(f["obj"]) not in taken and label["top"] - 3 <= f["top"] <= label["bottom"] + 30
             and f["x0"] - 12 <= label["x0"] <= f["x1"] and f["x1"] > label["x0"] + 10]
    if not cands:   # a small field under the middle of its label (1099-INT calendar year)
        cands = [f for f in fields if id(f["obj"]) not in taken and label["top"] - 3 <= f["top"] <= label["bottom"] + 15
                 and label["x0"] <= f["x0"] < label["x1"]]
    return min(cands, key=lambda f: (f["top"] - label["top"] < -1, abs(f["top"] - label["bottom"]),
                                      abs(f["x0"] - label["x0"]))) if cands else None


report = {}
for name, doc_type, values in SAMPLES:
    src, page_index = FORM[doc_type]
    with pdfplumber.open(FORMS / src) as pdf:
        words = pdf.pages[page_index].extract_words()
    lines = _lines(words)
    reader = PdfReader(FORMS / src)
    writer = PdfWriter(clone_from=reader)
    page = writer.pages[page_index]
    fields = widgets(page, float(page.mediabox.height))
    taken, filled, missing = set(), {}, []
    for label_text, value in values.items():
        above = label_text.startswith("^")
        label = _find_label(lines, label_text.lstrip("^"))
        field = (field_above if above else field_for)(label, fields, taken) if label else None
        if not field:
            missing.append(label_text)
            continue
        taken.add(id(field["obj"]))
        filled[field["name"]] = value
    full = {}
    for f in fields:
        if f["name"] in filled:
            parent = f["obj"].get("/Parent")
            full_name = f["name"]
            node = f["obj"]
            while "/Parent" in node:
                node = node["/Parent"].get_object()
                full_name = f"{node.get('/T')}.{full_name}" if node.get("/T") else full_name
            full[full_name] = filled[f["name"]]
    writer.update_page_form_field_values(page, full, auto_regenerate=False)
    writer.set_need_appearances_writer(True)
    for i in reversed(range(len(writer.pages))):
        if i != page_index:
            writer.remove_page(i)
    if "/XFA" in writer._root_object.get("/AcroForm", {}):
        del writer._root_object["/AcroForm"][NameObject("/XFA")]
    writer.compress_identical_objects(remove_identicals=True, remove_orphans=True)
    path = OUT / name
    with open(path, "wb") as fh:
        writer.write(fh)
    found = extract_boxes(str(path), doc_type)
    report[name] = {"missing_labels": missing,
                    "extracted": {k: v["value"] for k, v in found.items()}}
print(json.dumps(report, indent=1))
