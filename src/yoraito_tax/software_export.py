"""A return's data in the forms the firm's tax software takes in: Lacerte, ProConnect Tax, UltraTax CS, CCH Axcess
Tax and Drake Tax.

None of these documents a file import for W-2 or 1099 box values: each reads source documents from PDFs (Lacerte Tax
Import, ProConnect's Intuit Link and SmartReturn, SurePrep 1040SCAN for UltraTax and CCH Axcess, CCH Axcess Scan,
Drake's GruntWorx) or has them keyed in. Their documented file imports are Form 8949 / Schedule D transactions
(Lacerte's Schedule D Import wizard, ProConnect's spreadsheet import, UltraTax's statement import from Excel, CCH
Axcess worksheet grids; all map the file's columns on import). So for each return this writes:

* the input sheet (Excel): every reviewed document's box values, one sheet per form, each headed with the screen it
  is entered on in each product (only references found in the vendors' own help pages; the rest left blank), plus the
  client, the Form 1040 lines to tie out to after entry, and the documents still expected;
* the source documents (PDF): the client's documents in form order with a bookmark each (form, payer, file), for the
  products' PDF importers;
* the Form 8949 sales (Excel and CSV) when there are 1099-B sales, one row per sale with the headings the importers
  map from.

Drake's 8949 import is positional, in the column order of Drake's own template; that order is not published outside
the template, so no Drake 8949 file is written. SSNs are shown as their last four digits, as on the app's IRS forms.
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from pathlib import Path

# Where each form is entered, from the vendors' help (see SOURCES); "" where no vendor page was found
WHERE = {
    "w2": {"Lacerte": "Screen 10 (Wages, Salaries, Tips)", "ProConnect Tax": "", "Drake Tax": "Screen W2",
           "UltraTax CS": "Screen W2"},
    "1099_int": {"Lacerte": "Screen 11 (Interest Income)", "ProConnect Tax": "Income > Interest Income (1099-INT, 1099-OID)",
                 "Drake Tax": "Screen INT", "UltraTax CS": "Screen B&D"},
    "1099_div": {"Lacerte": "Screen 12 (Dividend Income)", "ProConnect Tax": "Income > Dividend Income (1099-DIV)",
                 "Drake Tax": "Screen DIV", "UltraTax CS": "Screen B&D"},
    "1099_b": {"Lacerte": "Screen 17 (Dispositions), or Schedule D Import with the Form 8949 file",
               "ProConnect Tax": "Income > Dispositions (Sch D, etc.), or Import Data with the Form 8949 file",
               "Drake Tax": "Screen 8949 (KB 11742; KB 20051 lists 99B)",
               "UltraTax CS": "Screen B&D, or a statement import from the Form 8949 file"},
    "1099_r": {"Lacerte": "Screen 13.1 (Pensions, IRAs)", "ProConnect Tax": "Income > Pensions, IRAs (1099-R)",
               "Drake Tax": "Screen 1099", "UltraTax CS": "Screen 1099R"},
    "ssa_1099": {"Lacerte": "Screen 14.1 (Social Security Benefits)",
                 "ProConnect Tax": "Income > SS Benefits, Alimony, Misc. Income", "Drake Tax": "Screen SSA",
                 "UltraTax CS": "Screen SSA-1099"},
    "1099_g": {"Lacerte": "Screen 14.2 (State Refunds & Unemployment Comp)",
               "ProConnect Tax": "Income > Tax Refunds, Unemployment Comp/1099-G", "Drake Tax": "Screen 99G",
               "UltraTax CS": ""},
    "1099_nec": {"Lacerte": "Business income is Screen 16 (Schedule C)", "ProConnect Tax": "", "Drake Tax": "Screen NEC",
                 "UltraTax CS": "Screen C"},
    "1099_misc": {"Lacerte": "Rents are Screen 18 (Rental & Royalty Income)", "ProConnect Tax": "", "Drake Tax": "Screen 99M",
                  "UltraTax CS": ""},
    "1098": {"Lacerte": "Screen 25 (Itemized Deductions)",
             "ProConnect Tax": "Deductions > Itemized Deductions (Sch A), Interest tab", "Drake Tax": "Screen 1098",
             "UltraTax CS": ""},
    "1098_e": {"Lacerte": "Screen 24 (Adjustments to Income)", "ProConnect Tax": "Deductions > Adjustment to Income",
               "Drake Tax": "Screen 4, line 21", "UltraTax CS": ""},
    "1098_t": {"Lacerte": "Screen 38 (Education Credits)",
               "ProConnect Tax": "Credits > Education Credits (1098-T) (8863/8917)", "Drake Tax": "Screen 8863",
               "UltraTax CS": ""},
    "k1": {"Lacerte": "Screen 20.1 (Partnership K-1)", "ProConnect Tax": "Income > Passthrough K-1's",
           "Drake Tax": "Screen K1P", "UltraTax CS": "Screen K1"},
}
PRODUCTS = ["Lacerte", "ProConnect Tax", "Drake Tax", "UltraTax CS"]
CCH_NOTE = ("CCH Axcess Tax: paste or import a sheet's rows into the matching worksheet grid (Import Worksheet Grid "
            "Data); export the grid's blank template first to see its columns. Wolters Kluwer does not publish the "
            "1040 grid layouts.")
SOURCES = [
    ("Lacerte screens for 1098/1099", "https://accountants.intuit.com/support/en-us/help-article/form-1099/"
                                      "entering-amounts-form-1098-1099-lacerte/L7TxtWDGb_US_en_US"),
    ("Lacerte Schedule D Import wizard", "https://accountants.intuit.com/support/en-us/help-article/federal-taxes/"
                                         "using-schedule-import-wizard-lacerte/L8tIoFdpk_US_en_US"),
    ("ProConnect 1098/1099 input", "https://accountants.intuit.com/support/en-us/help-article/form-1099/"
                                   "entering-amounts-form-1098-1099-proconnect-tax/L0TvUNkNw_US_en_US"),
    ("ProConnect spreadsheet import", "https://accountants.intuit.com/support/en-us/help-article/import-export-data-files/"
                                      "import-tax-data-spreadsheet-proconnect/L1e3s4KNr_US_en_US"),
    ("Drake 1040 screen list", "https://kb.drakesoftware.com/kb/Drake-Tax/20051.htm"),
    ("Drake 1098/1099 guide", "https://kb.drakesoftware.com/kb/Drake-Tax/11742.htm"),
    ("UltraTax CS statement import from Excel", "https://www.thomsonreuters.com/en-us/help/ultratax-cs/integration/"
                                                "import-statement-data-from-excel/prep_xl_data_imprt_to_ut_stmts"),
    ("CCH Axcess worksheet grids", "https://www.wolterskluwer.com/en/expert-insights/connecting-tax-data-through-integration"),
]

# Each form's sheet: (title, [(field, heading)]) in box order
SHEETS = {
    "w2": ("W-2", [("employer", "Employer (box c)"), ("employer_ein", "Employer EIN (box b)"),
                   ("wages", "Box 1 Wages, tips, other compensation"), ("federal_withheld", "Box 2 Federal income tax withheld"),
                   ("ss_wages", "Box 3 Social security wages"), ("ss_withheld", "Box 4 Social security tax withheld"),
                   ("medicare_wages", "Box 5 Medicare wages and tips"), ("medicare_withheld", "Box 6 Medicare tax withheld"),
                   ("ss_tips", "Box 7 Social security tips"), ("allocated_tips", "Box 8 Allocated tips"),
                   ("dependent_care_benefits", "Box 10 Dependent care benefits"),
                   ("state_wages", "Box 16 State wages, tips, etc."), ("state_withheld", "Box 17 State income tax")]),
    "1099_int": ("1099-INT", [("payer", "Payer"), ("payer_tin", "Payer TIN"), ("interest", "Box 1 Interest income"),
                              ("early_withdrawal_penalty", "Box 2 Early withdrawal penalty"),
                              ("us_bond_interest", "Box 3 Interest on U.S. Savings Bonds and Treasury obligations"),
                              ("federal_withheld", "Box 4 Federal income tax withheld"),
                              ("tax_exempt_interest", "Box 8 Tax-exempt interest"),
                              ("private_activity_bond_interest", "Box 9 Specified private activity bond interest")]),
    "1099_div": ("1099-DIV", [("payer", "Payer"), ("payer_tin", "Payer TIN"),
                              ("total_dividends", "Box 1a Total ordinary dividends"), ("qualified_dividends", "Box 1b Qualified dividends"),
                              ("capital_gain_distributions", "Box 2a Total capital gain distr."),
                              ("federal_withheld", "Box 4 Federal income tax withheld"),
                              ("section_199a_dividends", "Box 5 Section 199A dividends"),
                              ("exempt_interest_dividends", "Box 12 Exempt-interest dividends")]),
    "1099_b": ("1099-B", [("payer", "Payer"), ("payer_tin", "Payer TIN"), ("description", "Box 1a Description of property"),
                          ("date_acquired", "Box 1b Date acquired"), ("date_sold", "Box 1c Date sold or disposed"),
                          ("proceeds", "Box 1d Proceeds"), ("cost_basis", "Box 1e Cost or other basis"),
                          ("_term", "Box 2 Short-term or long-term"), ("federal_withheld", "Box 4 Federal income tax withheld")]),
    "1099_r": ("1099-R", [("payer", "Payer"), ("payer_tin", "Payer TIN"), ("gross_distribution", "Box 1 Gross distribution"),
                          ("taxable_amount", "Box 2a Taxable amount"), ("federal_withheld", "Box 4 Federal income tax withheld"),
                          ("distribution_code", "Box 7 Distribution code(s)"), ("ira_sep_simple", "Box 7 IRA/SEP/SIMPLE")]),
    "ssa_1099": ("SSA-1099", [("benefits_paid", "Box 3 Benefits paid"), ("benefits_repaid", "Box 4 Benefits repaid"),
                              ("net_benefits", "Box 5 Net benefits"),
                              ("federal_withheld", "Box 6 Voluntary federal income tax withheld")]),
    "1099_g": ("1099-G", [("payer", "Payer"), ("payer_tin", "Payer TIN"), ("unemployment", "Box 1 Unemployment compensation"),
                          ("state_refund", "Box 2 State or local income tax refunds"),
                          ("federal_withheld", "Box 4 Federal income tax withheld")]),
    "1099_nec": ("1099-NEC", [("payer", "Payer"), ("payer_tin", "Payer TIN"),
                              ("nonemployee_compensation", "Box 1 Nonemployee compensation"),
                              ("federal_withheld", "Box 4 Federal income tax withheld")]),
    "1099_misc": ("1099-MISC", [("payer", "Payer"), ("payer_tin", "Payer TIN"), ("rents", "Box 1 Rents"),
                                ("royalties", "Box 2 Royalties"), ("other_income", "Box 3 Other income"),
                                ("federal_withheld", "Box 4 Federal income tax withheld")]),
    "1098": ("1098", [("payer", "Lender"), ("mortgage_interest", "Box 1 Mortgage interest"),
                      ("outstanding_principal", "Box 2 Outstanding mortgage principal"),
                      ("points", "Box 6 Points paid on purchase of principal residence")]),
    "1098_e": ("1098-E", [("payer", "Lender"), ("student_loan_interest", "Box 1 Student loan interest")]),
    "1098_t": ("1098-T", [("payer", "School"), ("tuition_payments", "Box 1 Payments received for qualified tuition"),
                          ("scholarships", "Box 5 Scholarships or grants")]),
    "k1": ("K-1 (1065)", [("payer", "Partnership"), ("ordinary_business_income", "Box 1 Ordinary business income (loss)"),
                          ("net_rental_income", "Box 2 Net rental real estate income (loss)"), ("interest", "Box 5 Interest income"),
                          ("total_dividends", "Box 6a Ordinary dividends"), ("qualified_dividends", "Box 6b Qualified dividends"),
                          ("short_term_gain", "Box 8 Net short-term capital gain (loss)"),
                          ("long_term_gain", "Box 9a Net long-term capital gain (loss)")]),
}
ORDER = list(SHEETS)
SALE_HEADINGS = ["Description of property", "Date acquired", "Date sold", "Proceeds", "Cost or other basis",
                 "Adjustment code", "Adjustment amount", "Gain or (loss)", "Term", "Form 8949 box", "Payer", "Source file"]


def _value(data: dict, field: str):
    if field in data and not str(field).startswith("_proposed"):
        return data[field]
    accepted = set(data.get("_accepted") or [])
    proposal = (data.get("_proposed") or {}).get(field)
    return proposal["value"] if proposal and field in accepted else None


def _documents(store, return_id: str) -> list[dict]:
    docs = store.get_return_documents(return_id)
    for d in docs:
        d["data"] = d.get("extracted_data") or {}
        d["file"] = d["data"].get("_source_name") or Path(d.get("file_path") or "").name
        d["reviewed"] = (d.get("review_status") or "to_review") == "reviewed"
    return sorted(docs, key=lambda d: (ORDER.index(d["type"]) if d["type"] in ORDER else 99, d["file"]))


def _client(store, return_id: str) -> dict:
    row = store.conn.execute(
        "SELECT t.first_name, t.last_name, t.ssn_encrypted, t.address, t.city, t.state, t.zip, r.filing_status, y.year, "
        "t.id FROM tax_returns r JOIN taxpayers t ON t.id = r.taxpayer_id JOIN tax_years y ON y.id = r.tax_year_id "
        "WHERE r.id = ?", [return_id]).fetchone()
    if not row:
        raise ValueError("Return not found")
    from .secure import mask_ssn
    details = store.get_taxpayer_details(row[9])
    return {"name": f"{row[0]} {row[1]}".strip(), "first_name": row[0], "last_name": row[1], "ssn": mask_ssn(row[2]),
            "address": row[3] or "", "city": row[4] or "", "state": row[5] or "", "zip": row[6] or "",
            "filing_status": row[7], "year": row[8], "taxpayer_id": row[9],
            "spouse": f"{details.get('spouse_first_name') or ''} {details.get('spouse_last_name') or ''}".strip(),
            "spouse_ssn": mask_ssn(details.get("spouse_ssn_encrypted")),
            "dependents": store.get_dependents(row[9])}


def file_stem(client: dict) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", client["name"]).strip("_") + f"_{client['year']}"


def sales(store, return_id: str) -> list[list]:
    """One row per 1099-B sale, in SALE_HEADINGS order. Box A/D assume the broker reported basis to the IRS (box 12),
    as the app's Form 8949 does."""
    rows = []
    for d in _documents(store, return_id):
        if d["type"] != "1099_b":
            continue
        data = d["data"]
        proceeds, cost = _value(data, "proceeds"), _value(data, "cost_basis")
        term = data.get("_term")
        gain = round(float(proceeds) - float(cost), 2) if proceeds is not None and cost is not None else None
        rows.append([_value(data, "description") or "Sales reported on Form 1099-B", _value(data, "date_acquired") or "",
                     _value(data, "date_sold") or "", proceeds, cost, "", "", gain,
                     {"short": "Short-term", "long": "Long-term"}.get(term, "Unknown"),
                     {"short": "A", "long": "D"}.get(term, ""), _value(data, "payer") or "", d["file"]])
    return rows


def input_sheet(store, return_id: str) -> bytes:
    """The input sheet workbook for one return."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    from .prior_year import checklist
    from .returns import stored_form_1040
    client = _client(store, return_id)
    docs = _documents(store, return_id)
    result, form = stored_form_1040(store, return_id)
    bold, head = Font(bold=True), PatternFill("solid", fgColor="E8EEF2")
    wb = Workbook()
    ws = wb.active
    ws.title = "Client"
    rows = [("Taxpayer", client["name"]), ("SSN", client["ssn"] or "enter from the client's records"),
            ("Spouse", client["spouse"]), ("Spouse SSN", client["spouse_ssn"]),
            ("Filing status", client["filing_status"].replace("_", " ")), ("Tax year", client["year"]),
            ("Address", client["address"]), ("City, state, ZIP", f"{client['city']} {client['state']} {client['zip']}".strip()),
            ("Dependents", "; ".join(f"{d['first_name']} {d['last_name']} ({d.get('relationship') or ''})"
                                     for d in client["dependents"]) or "none on file"),
            ("", ""), ("From yoraito-tax", "Every amount below is from a document the preparer reviewed in yoraito-tax, "
                                           "with the file it came from."),
            ("Unreviewed documents", ", ".join(d["file"] for d in docs if not d["reviewed"]) or "none")]
    for label, value in rows:
        ws.append([label, value])
        ws.cell(ws.max_row, 1).font = bold
    ws.column_dimensions["A"].width = 24
    ws.column_dimensions["B"].width = 90

    where = wb.create_sheet("Where to enter")
    where.append(["Form", *PRODUCTS, "Sheet in this file"])
    for c in where[1]:
        c.font, c.fill = bold, head
    for kind in ORDER:
        if any(d["type"] == kind for d in docs):
            where.append([SHEETS[kind][0], *[WHERE[kind][p] or "(not in the vendor's help)" for p in PRODUCTS],
                          SHEETS[kind][0]])
    where.append([])
    where.append([CCH_NOTE])
    where.append([])
    where.append(["Sources"])
    where.cell(where.max_row, 1).font = bold
    for name, url in SOURCES:
        where.append([name, url])
    for i, w in enumerate((16, 38, 44, 34, 34, 18), start=1):
        where.column_dimensions[get_column_letter(i)].width = w

    for kind in ORDER:
        mine = [d for d in docs if d["type"] == kind]
        if not mine:
            continue
        title, columns = SHEETS[kind]
        sheet = wb.create_sheet(title)
        sheet.append([f"{title}: enter in " + " | ".join(f"{p}: {WHERE[kind][p]}" for p in PRODUCTS if WHERE[kind][p])])
        sheet.cell(1, 1).font = bold
        sheet.append([])
        sheet.append(["Source file", "Reviewed", *[h for _, h in columns]])
        for c in sheet[3]:
            c.font, c.fill = bold, head
            c.alignment = Alignment(wrap_text=True, vertical="top")
        for d in mine:
            values = []
            for field, _ in columns:
                v = _value(d["data"], field)
                values.append({"short": "Short-term", "long": "Long-term"}.get(v, v) if field == "_term" else v)
            sheet.append([d["file"], "yes" if d["reviewed"] else "NO", *values])
        sheet.column_dimensions["A"].width = 26
        for i in range(3, len(columns) + 3):
            sheet.column_dimensions[get_column_letter(i)].width = 18
        for row in sheet.iter_rows(min_row=4):
            for c in row[2:]:
                if isinstance(c.value, (int, float)):
                    c.number_format = "#,##0.00"

    if any(d["type"] == "1099_b" for d in docs):
        s = wb.create_sheet("Form 8949 sales")
        s.append(SALE_HEADINGS)
        for c in s[1]:
            c.font, c.fill = bold, head
        for r in sales(store, return_id):
            s.append(r)

    tie = wb.create_sheet("Form 1040 to tie out")
    tie.append(["After entering, the software's Form 1040 should show these lines (whole dollars), as yoraito-tax "
                "worked them out."])
    tie.cell(1, 1).font = bold
    tie.append([])
    tie.append(["Line", "Amount", "From"])
    for c in tie[3]:
        c.font, c.fill = bold, head
    order = lambda k: (int(re.match(r"\d+", k).group()), k)          # noqa: E731
    for line in sorted(form["lines"], key=order):
        entry = form["lines"][line]
        tie.append([line, entry["amount"], "; ".join(entry["from"])])
    tie.column_dimensions["A"].width = 8
    tie.column_dimensions["B"].width = 14
    tie.column_dimensions["C"].width = 100
    if result.get("state_info", {}).get("name"):
        state = result["state_info"]
        tie.append([])
        tie.append([f"{state['name']} tax", round(state.get("tax") or 0), f"{state.get('status')}: {state.get('source')}"])

    expected = checklist(store, return_id)
    if expected["items"]:
        e = wb.create_sheet("Still expected")
        e.append(["Document", "Why", "Status"])
        for c in e[1]:
            c.font, c.fill = bold, head
        for item in expected["items"]:
            e.append([item["what"], item["why"], item["status"]])
        e.column_dimensions["A"].width = 60
        e.column_dimensions["B"].width = 50
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def sales_csv(store, return_id: str) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(SALE_HEADINGS)
    for r in sales(store, return_id):
        writer.writerow(["" if v is None else v for v in r])
    return buffer.getvalue().encode("utf-8")


def sales_workbook(store, return_id: str) -> bytes:
    """Form 8949 sales on the first (only) sheet, as ProConnect's spreadsheet import reads."""
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Form 8949 sales"
    ws.append(SALE_HEADINGS)
    for r in sales(store, return_id):
        ws.append(r)
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def source_documents(store, return_id: str) -> bytes | None:
    """The client's documents in form order, one bookmark each: form, payer, file."""
    from pypdf import PdfWriter
    docs = [d for d in _documents(store, return_id) if d.get("file_path") and Path(d["file_path"]).exists()]
    if not docs:
        return None
    writer = PdfWriter()
    for d in docs:
        title = SHEETS.get(d["type"], (d["type"].upper(),))[0]
        payer = _value(d["data"], "payer") or _value(d["data"], "employer") or ""
        mark = f"{title}: {payer} ({d['file']})" if payer else f"{title} ({d['file']})"
        if not d["reviewed"]:
            mark += " - not reviewed"
        writer.append(d["file_path"], outline_item=mark)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def export_files(store, return_id: str) -> dict[str, bytes]:
    """file name -> bytes, for one return."""
    stem = file_stem(_client(store, return_id))
    out = {f"{stem} input sheet.xlsx": input_sheet(store, return_id)}
    pdf = source_documents(store, return_id)
    if pdf:
        out[f"{stem} source documents.pdf"] = pdf
    if sales(store, return_id):
        out[f"{stem} Form 8949 sales.xlsx"] = sales_workbook(store, return_id)
        out[f"{stem} Form 8949 sales.csv"] = sales_csv(store, return_id)
    return out


def export_zip(store, return_ids: list[str]) -> bytes:
    """One folder per client, with each return's files."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        for rid in return_ids:
            stem = file_stem(_client(store, rid))
            for name, data in export_files(store, rid).items():
                z.writestr(f"{stem}/{name}", data)
        z.writestr("README.txt", "\n".join([
            "yoraito-tax: data for your tax software", "",
            "Each client's folder holds:",
            "- input sheet.xlsx: every document's box values, one sheet per form, headed with the screen each is",
            "  entered on in Lacerte, ProConnect Tax, Drake Tax and UltraTax CS; the Form 1040 lines to tie out to;",
            "- source documents.pdf: the documents in form order, bookmarked, for the software's PDF import",
            "  (Lacerte Tax Import, Intuit Link / SmartReturn, SurePrep 1040SCAN, CCH Axcess Scan, GruntWorx);",
            "- Form 8949 sales.xlsx / .csv: one row per sale, for Lacerte's Schedule D Import, ProConnect's",
            "  spreadsheet import or an UltraTax CS statement import (map the columns on import).", "",
            CCH_NOTE]))
    return buffer.getvalue()


def write_files(store, return_id: str, folder: str) -> list[str]:
    target = Path(folder)
    target.mkdir(parents=True, exist_ok=True)
    written = []
    for name, data in export_files(store, return_id).items():
        (target / name).write_bytes(data)
        written.append(str(target / name))
    return written
