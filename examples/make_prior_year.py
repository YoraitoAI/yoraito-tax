"""Last year's (2024) returns for the three sample clients, the way a firm receives them: the official IRS 2024 forms,
filled in, flattened to printed text (as tax software prints a return), one PDF per client. Fictional people.

Run from the repository root with the blank 2024 forms in a folder:
    https://www.irs.gov/pub/irs-prior/<form>--2024.pdf -> <form>_2024.pdf
    for f1040, f1040sb, f1040s1, f1040sc, f1040sd, f1040se, f8863

    uv run python examples/make_prior_year.py FORMS_DIR examples/prior-year
"""
import io
import sys
from pathlib import Path

import pdfplumber
from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject
from reportlab.pdfgen import canvas

FORMS, OUT = Path(sys.argv[1]), Path(sys.argv[2])
OUT.mkdir(parents=True, exist_ok=True)

# Filing status box positions on the 2024 Form 1040 page 1 (left edge, top), from the form's own checkboxes
STATUS_BOX = {"single": (103, 200), "married_filing_jointly": (103, 212), "married_filing_separately": (103, 224),
              "head_of_household": (369, 200), "qualifying_surviving_spouse": (369, 224)}


def _widgets(path, index):
    """Each text field on the page with the word just left of it and the words just above it."""
    reader = PdfReader(path)
    page = reader.pages[index]
    h = float(page.mediabox.height)
    with pdfplumber.open(path) as pdf:
        words = pdf.pages[index].extract_words()
    out = []
    for a in page.get("/Annots") or []:
        a = a.get_object()
        parent = a["/Parent"].get_object() if "/Parent" in a else {}
        if a.get("/Subtype") != "/Widget" or (a.get("/FT") or parent.get("/FT")) != "/Tx":
            continue
        x0, y0, x1, y1 = (float(v) for v in a["/Rect"])
        top = h - y1
        left = [w["text"] for w in sorted(words, key=lambda w: w["x0"])
                if abs(w["top"] - top) < 7 and x0 - 60 < w["x1"] <= x0 + 2]
        above = " ".join(w["text"] for w in sorted(words, key=lambda w: w["x0"])
                         if top - 12 < w["bottom"] <= top + 2 and x0 - 4 <= w["x0"] < x1)
        full, node = str(a.get("/T") or parent.get("/T")), a
        while "/Parent" in node:
            node = node["/Parent"].get_object()
            if node.get("/T") and node is not a:
                full = f"{node['/T']}.{full}" if not full.startswith(str(node["/T"])) else full
        out.append({"name": full, "short": str(a.get("/T") or parent.get("/T")), "left": left[-1] if left else "",
                    "above": above.replace("’", "'"), "top": top, "x0": x0})
    return sorted(out, key=lambda f: (round(f["top"]), f["x0"]))


def fill(form, index, values, status=None):
    """One page of a form, filled and flattened. Keys: a line number ("1a"), "@" + the label above a field (a "#2"
    suffix for its second use), or "=" + the field's own name."""
    path = FORMS / form
    fields = _widgets(path, index)
    chosen = {}
    for key, value in values.items():
        if key.startswith("="):
            hit = [f for f in fields if f["short"] == key[1:]]
        elif key.startswith("@"):
            label, _, nth = key[1:].partition("#")
            hit = [f for f in fields if f["above"].startswith(label)][int(nth or 1) - 1:]
        else:
            hit = [f for f in fields if f["left"] == key]
            hit = sorted(hit, key=lambda f: -f["x0"])                  # the amount column, not a middle one
        if not hit:
            raise SystemExit(f"{form} page {index + 1}: no field for {key!r}")
        chosen[hit[0]["name"]] = value
    writer = PdfWriter(clone_from=PdfReader(path))
    page = writer.pages[index]
    writer.update_page_form_field_values(page, chosen, auto_regenerate=False, flatten=True)
    if status:
        x, top = STATUS_BOX[status]
        mark = io.BytesIO()
        c = canvas.Canvas(mark, pagesize=(float(page.mediabox.width), float(page.mediabox.height)))
        c.setFont("Helvetica-Bold", 9)
        c.drawString(x + 1, float(page.mediabox.height) - top - 7.5, "X")
        c.save()
        page.merge_page(PdfReader(mark).pages[0])
    if "/Annots" in page:
        del page[NameObject("/Annots")]                                # printed, as from tax software
    # Written out and read back: a page moved to another writer would pick up the blank form's drawings again
    buffer = io.BytesIO()
    writer.write(buffer)
    return PdfReader(buffer).pages[index]


def write(name, pages):
    writer = PdfWriter()
    for page in pages:
        writer.add_page(page)
    if "/AcroForm" in writer._root_object:
        del writer._root_object[NameObject("/AcroForm")]
    writer.compress_identical_objects(remove_duplicates=True, remove_unreferenced=True)
    with open(OUT / name, "wb") as fh:
        writer.write(fh)
    print("wrote", OUT / name)


def person(first, last, ssn, spouse=None):
    ssn = ssn.replace("-", "")                     # the 2024 form's SSN fields take nine digits
    out = {"@Your first name and middle initial": first, "@Last name": last, "@Your social security number": ssn,
           "@Home address (number and street)": "", "@City, town, or post office": "", "@State": "", "@ZIP code": ""}
    if spouse:
        out.update({"@If joint return, spouse's first name": spouse[0], "@Last name#2": spouse[1],
                    "@Spouse's social security number": spouse[2].replace("-", "")})
    return out


def address(street, city, state, zip_code):
    return {"@Home address (number and street)": street, "@City, town, or post office": city, "@State": state,
            "@ZIP code": zip_code}


# Jordan and Casey Rivera: married filing jointly, Illinois. Two interest payers last year: one account has since closed.
rivera = {**person("Jordan", "Rivera", "000-12-3401", ("Casey", "Rivera", "000-12-3402")),
          **address("48 Oak Ridge Dr", "Springfield", "IL", "62704"),
          "1a": "131,100", "1z": "131,100", "2b": "730", "3a": "860", "3b": "1,180", "7": "280", "9": "133,290",
          "11": "133,290", "12": "29,200", "14": "29,200", "15": "104,090"}
rivera_p2 = {"16": "12,926", "18": "12,926", "22": "12,926",
             "24": "12,926", "25a": "11,900", "25d": "11,900", "33": "11,900", "37": "1,026"}
schedule_b = {"@Name(s) shown on return": "Jordan and Casey Rivera", "=f1_03[0]": "First Midwest Credit Union",
              "=f1_04[0]": "610", "=f1_05[0]": "Prairie Savings Bank", "=f1_06[0]": "120", "2": "730", "4": "730",
              "=f1_34[0]": "Lakeshore Index Fund", "=f1_35[0]": "1,180"}
write("rivera-2024-return.pdf", [
    fill("f1040_2024.pdf", 0, rivera, "married_filing_jointly"), fill("f1040_2024.pdf", 1, rivera_p2),
    fill("f1040sb_2024.pdf", 0, schedule_b)])

# Margaret Chen: single, Florida. A pension, Social Security, a stock sale, a rental and a partnership; she paid
# estimated tax.
chen = {**person("Margaret", "Chen", "000-12-3404"), **address("12 Gulf Breeze Ln", "Sarasota", "FL", "34236"),
        "5a": "34,000", "5b": "34,000", "6a": "27,600", "6b": "23,460", "7": "4,200", "8": "15,400", "9": "77,060",
        "11": "77,060", "12": "14,600", "14": "14,600", "15": "62,460"}
chen_p2 = {"16": "8,500", "18": "8,500", "22": "8,500", "24": "8,500",
           "25b": "3,400", "25d": "3,400", "26": "3,000", "33": "6,400", "37": "2,100"}
write("chen-2024-return.pdf", [
    fill("f1040_2024.pdf", 0, chen, "single"), fill("f1040_2024.pdf", 1, chen_p2),
    fill("f1040s1_2024.pdf", 0, {"@Name(s) shown on Form 1040": "Margaret Chen", "5": "15,400", "10": "15,400"}),
    fill("f1040sd_2024.pdf", 0, {"@Name(s) shown on return": "Margaret Chen", "15": "4,200"}),
    fill("f1040sd_2024.pdf", 1, {"16": "4,200"}),
    fill("f1040se_2024.pdf", 0, {"@Name(s) shown on return": "Margaret Chen",
                                 "=f1_3[0]": "88 Bayshore Rd, Sarasota, FL 34236", "=f1_6[0]": "1"}),
    fill("f1040se_2024.pdf", 1, {"=f2_3[0]": "Maple Street Partners LP", "=f2_5[0]": "00-5566778"})])

# Sam Okafor: single, California. A design business, student loan interest, and the American opportunity credit.
okafor = {**person("Sam", "Okafor", "000-12-3403"), **address("77 Lakeshore Ave", "Oakland", "CA", "94610"),
          "2b": "180", "8": "42,850", "9": "43,030", "10": "4,727", "11": "38,303", "12": "14,600", "13": "4,740",
          "14": "19,340", "15": "18,963"}
okafor_p2 = {"16": "2,036", "18": "2,036",
             "22": "2,036", "23": "6,054", "24": "8,090", "29": "1,000", "32": "1,000", "33": "1,000", "37": "7,090"}
write("okafor-2024-return.pdf", [
    fill("f1040_2024.pdf", 0, okafor, "single"), fill("f1040_2024.pdf", 1, okafor_p2),
    fill("f1040s1_2024.pdf", 0, {"@Name(s) shown on Form 1040": "Sam Okafor", "3": "42,850", "10": "42,850"}),
    fill("f1040s1_2024.pdf", 1, {"21": "1,700", "26": "4,727"}),
    fill("f1040sc_2024.pdf", 0, {"@Name of proprietor": "Sam Okafor", "@A Principal business": "Graphic design",
                                 "@C Business name": "Okafor Design Studio", "1": "46,000", "31": "42,850"}),
    fill("f8863_2024.pdf", 1, {"@Name(s) shown on return": "Sam Okafor"})])
