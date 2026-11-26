"""The sample client list for the three sample clients, as a CPA firm would keep it in Excel (and the same as CSV).
Fictional people; the SSNs start with 000, which is never issued.

    uv run python examples/make_client_list.py examples
"""
import csv
import sys
from datetime import date
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "examples")
HEADINGS = ["First name", "Last name", "SSN", "Date of birth", "Filing status", "Spouse first name", "Spouse last name",
            "Spouse SSN", "Spouse date of birth", "Address", "City", "State", "ZIP", "Email", "Tax year"]
CLIENTS = [
    ["Jordan", "Rivera", "000-12-3401", date(1986, 3, 14), "MFJ", "Casey", "Rivera", "000-12-3402", date(1988, 9, 22),
     "48 Oak Ridge Dr", "Springfield", "IL", "62704", "jordan.rivera@example.com", 2025],
    ["Sam", "Okafor", "000-12-3403", date(1995, 7, 8), "Single", "", "", "", None,
     "77 Lakeshore Ave", "Oakland", "CA", "94610", "sam.okafor@example.com", 2025],
    ["Margaret", "Chen", "000-12-3404", date(1963, 4, 2), "Single", "", "", "", None,
     "12 Gulf Breeze Ln", "Sarasota", "FL", "34236", "m.chen@example.com", 2025],
]

wb = Workbook()
ws = wb.active
ws.title = "Clients 2025"
ws.append(HEADINGS)
for row in CLIENTS:
    ws.append(row)
for cell in ws[1]:
    cell.font = Font(bold=True)
for row in ws.iter_rows(min_row=2, min_col=4, max_col=4):
    row[0].number_format = "yyyy-mm-dd"
for row in ws.iter_rows(min_row=2, min_col=9, max_col=9):
    row[0].number_format = "yyyy-mm-dd"
for column, width in zip("ABCDEFGHIJKLMNO", (12, 12, 13, 13, 12, 16, 16, 13, 18, 20, 12, 7, 8, 27, 9)):
    ws.column_dimensions[column].width = width
wb.save(OUT / "clients-2025.xlsx")
with open(OUT / "clients-2025.csv", "w", newline="", encoding="utf-8") as fh:
    writer = csv.writer(fh)
    writer.writerow(HEADINGS)
    for row in CLIENTS:
        writer.writerow([v.isoformat() if isinstance(v, date) else ("" if v is None else v) for v in row])
print("wrote", OUT / "clients-2025.xlsx", "and", OUT / "clients-2025.csv")
