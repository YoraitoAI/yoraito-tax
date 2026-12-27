"""Bulk upload for CPA firms: a client list (Excel or CSV) fills in each client's details and creates their return;
then a season's documents, uploaded together (PDFs or a ZIP), are sorted to their clients.

A document goes to the client whose SSN (or spouse's SSN) is printed on it. A copy that shows only the last four
digits matches when the client's last name is on it too; otherwise the full name of the client or spouse. Anything
else is left unmatched and listed, to be assigned by hand: nothing is guessed. The SSNs are compared on this
computer, at upload, and are never stored in clear text.
"""

from __future__ import annotations

import csv
import io
import re
import uuid
import zipfile
from datetime import date, datetime
from pathlib import Path

# Client list columns: the name used here -> headings accepted (compared without case, spaces or punctuation)
COLUMNS = {
    "first_name": ["first name", "first", "taxpayer first name", "client first name", "given name"],
    "last_name": ["last name", "last", "surname", "taxpayer last name", "client last name", "family name"],
    "ssn": ["ssn", "social security number", "taxpayer ssn", "ssn itin", "tin", "taxpayer tin"],
    "date_of_birth": ["date of birth", "dob", "birth date", "taxpayer date of birth", "taxpayer dob"],
    "spouse_first_name": ["spouse first name", "spouse first"],
    "spouse_last_name": ["spouse last name", "spouse last"],
    "spouse_ssn": ["spouse ssn", "spouse social security number", "spouse tin"],
    "spouse_date_of_birth": ["spouse date of birth", "spouse dob", "spouse birth date"],
    "filing_status": ["filing status", "status"],
    "address": ["address", "street", "street address", "address line 1", "home address"],
    "city": ["city", "town"],
    "state": ["state", "state of residence", "resident state"],
    "zip": ["zip", "zip code", "postal code", "zipcode"],
    "email": ["email", "e mail", "email address"],
    "tax_year": ["tax year", "year"],
}
_ALIAS = {re.sub(r"[^a-z0-9]", "", a): key for key, aliases in COLUMNS.items() for a in aliases + [key]}

FILING_STATUS = {
    "single": "single", "s": "single",
    "marriedfilingjointly": "married_filing_jointly", "mfj": "married_filing_jointly", "joint": "married_filing_jointly",
    "marriedjointly": "married_filing_jointly", "married": "married_filing_jointly",
    "marriedfilingseparately": "married_filing_separately", "mfs": "married_filing_separately",
    "headofhousehold": "head_of_household", "hoh": "head_of_household",
    "qualifyingsurvivingspouse": "qualifying_surviving_spouse", "qss": "qualifying_surviving_spouse",
    "qualifyingwidower": "qualifying_surviving_spouse", "qw": "qualifying_surviving_spouse",
}
DETAIL_COLUMNS = ("spouse_first_name", "spouse_last_name", "spouse_ssn", "date_of_birth", "spouse_date_of_birth",
                  "email")
MAX_FILES_IN_ZIP = 500


# ---------------------------------------------------------------------------------------------------------------------
# The client list
# ---------------------------------------------------------------------------------------------------------------------

def _ssn(value) -> str:
    """An SSN as ###-##-####. A spreadsheet stores 000-12-3401 typed as a number as 123401: leading zeros put back."""
    if value in (None, ""):
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    digits = re.sub(r"\D", "", str(value))
    if isinstance(value, int) or (digits and len(digits) < 9 and str(value).strip().isdigit()):
        digits = digits.zfill(9)
    if len(digits) != 9:
        raise ValueError(f"SSN {value!r} is not nine digits")
    return f"{digits[:3]}-{digits[3:5]}-{digits[5:]}"


def _date(value) -> str:
    if value in (None, ""):
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).strip()
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%m-%d-%Y", "%d %b %Y", "%b %d, %Y"):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    raise ValueError(f"date {text!r} is not a date (use YYYY-MM-DD or MM/DD/YYYY)")


def _rows(data: bytes, filename: str) -> list[list]:
    suffix = Path(filename or "").suffix.lower()
    if suffix in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook
        sheet = load_workbook(io.BytesIO(data), read_only=True, data_only=True).worksheets[0]
        return [list(row) for row in sheet.iter_rows(values_only=True)]
    if suffix in (".csv", ".txt"):
        text = data.decode("utf-8-sig", errors="replace")
        return [row for row in csv.reader(io.StringIO(text))]
    raise ValueError("The client list must be an Excel workbook (.xlsx) or a CSV file.")


def read_client_list(data: bytes, filename: str) -> dict:
    """The clients in a spreadsheet: {"clients": [{row, first_name, ...}], "errors": [{row, error}],
    "columns": {heading: field}, "ignored": [headings not used]}."""
    rows = [r for r in _rows(data, filename) if any(c not in (None, "") for c in r)]
    if not rows:
        return {"clients": [], "errors": [{"row": 0, "error": "The file has no rows."}], "columns": {}, "ignored": []}
    header = [str(c or "").strip() for c in rows[0]]
    fields = [_ALIAS.get(re.sub(r"[^a-z0-9]", "", h.lower())) for h in header]
    columns = {h: f for h, f in zip(header, fields) if f}
    clients, errors = [], []
    if "first_name" not in fields or "last_name" not in fields:
        return {"clients": [], "errors": [{"row": 1, "error": "The first row needs First name and Last name headings."}],
                "columns": columns, "ignored": [h for h, f in zip(header, fields) if h and not f]}
    for number, row in enumerate(rows[1:], start=2):
        raw = {f: row[i] for i, f in enumerate(fields) if f and i < len(row)}
        try:
            client = {"row": number, "first_name": str(raw.get("first_name") or "").strip(),
                      "last_name": str(raw.get("last_name") or "").strip()}
            if not client["first_name"] or not client["last_name"]:
                raise ValueError("first and last name are needed")
            status = re.sub(r"[^a-z]", "", str(raw.get("filing_status") or "single").lower())
            if status not in FILING_STATUS:
                raise ValueError(f"filing status {raw.get('filing_status')!r} is not one of Single, MFJ, MFS, HOH, QSS")
            client["filing_status"] = FILING_STATUS[status]
            client["ssn"] = _ssn(raw.get("ssn"))
            client["spouse_ssn"] = _ssn(raw.get("spouse_ssn"))
            client["date_of_birth"] = _date(raw.get("date_of_birth"))
            client["spouse_date_of_birth"] = _date(raw.get("spouse_date_of_birth"))
            state = str(raw.get("state") or "").strip().upper()
            if state:
                from .state_tax import STATE_TAX_DATA
                if state not in STATE_TAX_DATA:
                    raise ValueError(f"state {state!r} is not a US state code")
            client["state"] = state
            zip_code = raw.get("zip")
            if isinstance(zip_code, (int, float)):
                zip_code = str(int(zip_code)).zfill(5)          # 02134 typed as a number
            client["zip"] = str(zip_code or "").strip()
            for key in ("spouse_first_name", "spouse_last_name", "address", "city", "email"):
                client[key] = str(raw.get(key) or "").strip()
            year = raw.get("tax_year")
            client["tax_year"] = int(float(year)) if year not in (None, "") else None
            clients.append(client)
        except (ValueError, TypeError) as error:
            errors.append({"row": number, "error": str(error)})
    return {"clients": clients, "errors": errors, "columns": columns,
            "ignored": [h for h, f in zip(header, fields) if h and not f]}


def _existing_client(store, client: dict) -> str | None:
    from .secure import reveal_ssn
    rows = store.conn.execute("SELECT id, ssn_encrypted, first_name, last_name FROM taxpayers").fetchall()
    if client.get("ssn"):
        for tid, ssn, _, _ in rows:
            try:
                if reveal_ssn(ssn) == client["ssn"]:
                    return tid
            except Exception:
                continue
    for tid, ssn, first, last in rows:
        if (first or "").strip().lower() == client["first_name"].lower() and \
                (last or "").strip().lower() == client["last_name"].lower():
            return tid
    return None


def import_clients(store, clients: list[dict], year: int = 2025) -> list[dict]:
    """Each client created (or, if the SSN or name is already there, its blank details filled in), with a return for
    the year (the row's Tax year if given)."""
    from .models import TaxReturn, Taxpayer
    from .returns import _year_id
    out = []
    for client in clients:
        tax_year = client.get("tax_year") or year
        tid = _existing_client(store, client)
        status = "existing" if tid else "created"
        if tid is None:
            tid = uuid.uuid4().hex[:8]
            store.save_taxpayer(Taxpayer(id=tid, ssn_encrypted=client.get("ssn", ""), first_name=client["first_name"],
                                         last_name=client["last_name"], address=client.get("address", ""),
                                         city=client.get("city", ""), state=client.get("state", ""),
                                         zip_code=client.get("zip", ""), filing_status=client["filing_status"],
                                         created_at=datetime.now().isoformat()))
        else:
            filled = store.fill_taxpayer_blanks(tid, {k: client.get(k, "") for k in
                                                      ("ssn", "address", "city", "state", "zip")})
            if filled:
                status = "updated"
        store.set_taxpayer_details(tid, {k: client.get(k, "") for k in DETAIL_COLUMNS})
        year_id = _year_id(store, tax_year)
        row = store.conn.execute("SELECT id FROM tax_returns WHERE taxpayer_id = ? AND tax_year_id = ?",
                                 [tid, year_id]).fetchone()
        if row:
            return_id = row[0]
        else:
            return_id = uuid.uuid4().hex[:8]
            store.save_return(TaxReturn(id=return_id, taxpayer_id=tid, tax_year_id=year_id,
                                        filing_status=client["filing_status"]))
        out.append({"row": client["row"], "name": f"{client['first_name']} {client['last_name']}", "taxpayer_id": tid,
                    "return_id": return_id, "year": tax_year, "status": status,
                    "filing_status": client["filing_status"], "state": client.get("state", "")})
    return out


def client_list_template() -> bytes:
    """An Excel client list to fill in: the headings, one example row (fictional), and a sheet explaining each one."""
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.title = "Clients"
    headings = ["First name", "Last name", "SSN", "Date of birth", "Filing status", "Spouse first name",
                "Spouse last name", "Spouse SSN", "Spouse date of birth", "Address", "City", "State", "ZIP", "Email",
                "Tax year"]
    ws.append(headings)
    ws.append(["Alex", "Example", "000-00-0001", "1980-05-17", "MFJ", "Sam", "Example", "000-00-0002", "1982-11-03",
               "1 Main St", "Springfield", "IL", "62701", "alex@example.com", 2025])
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for column, width in zip("ABCDEFGHIJKLMNO", (14, 14, 14, 14, 13, 17, 17, 14, 19, 22, 14, 7, 8, 24, 9)):
        ws.column_dimensions[column].width = width
    notes = wb.create_sheet("How to fill it in")
    for line in [
        ["Column", "What to enter"],
        ["First name, Last name", "Required. The taxpayer as on their Social Security card."],
        ["SSN", "###-##-#### (or 9 digits). Used to sort uploaded documents to the client; stored encrypted."],
        ["Date of birth", "YYYY-MM-DD or MM/DD/YYYY. Used for the 65-or-older rules."],
        ["Filing status", "Single, MFJ, MFS, HOH or QSS (or the words in full)."],
        ["Spouse first name, last name, SSN, date of birth", "For a joint return: the spouse's documents are matched "
                                                              "by the spouse's SSN."],
        ["Address, City, State, ZIP", "State is the 2-letter code; it sets the state tax."],
        ["Tax year", "Optional; otherwise the year chosen when importing."],
        ["", "Delete the example row before importing. Extra columns are ignored."],
    ]:
        notes.append(line)
    notes["A1"].font = notes["B1"].font = Font(bold=True)
    notes.column_dimensions["A"].width = 44
    notes.column_dimensions["B"].width = 90
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


# ---------------------------------------------------------------------------------------------------------------------
# Sorting documents to clients
# ---------------------------------------------------------------------------------------------------------------------

_SSN_FULL = re.compile(r"(?<!\d)(\d{3})-?(\d{2})-?(\d{4})(?!\d)")
_SSN_MASKED = re.compile(r"[X*•x#]{3}-?[X*•x#]{2}-?(\d{4})(?!\d)")


def _norm(text: str) -> str:
    return " " + re.sub(r"[^a-z0-9]+", " ", text.lower()).strip() + " "


def _document_text(path: str) -> str:
    """The document's printed text and the values typed into its form fields."""
    import pdfplumber
    from .extract import _field_words, readable
    parts = []
    try:
        with pdfplumber.open(path) as pdf:
            for page in pdf.pages:
                parts.append(readable(page).extract_text() or "")
    except Exception:
        pass
    for words in _field_words(path).values():
        parts.extend(w["text"] for w in words)
    return "\n".join(parts)


def _clients_for_matching(store, year: int) -> list[dict]:
    from .returns import _year_id
    from .secure import reveal_ssn
    year_id = _year_id(store, year)
    rows = store.conn.execute(
        "SELECT t.id, t.first_name, t.last_name, t.ssn_encrypted, t.spouse_first_name, t.spouse_last_name, "
        "t.spouse_ssn_encrypted, r.id FROM taxpayers t LEFT JOIN tax_returns r ON r.taxpayer_id = t.id "
        "AND r.tax_year_id = ?", [year_id]).fetchall()
    clients = []
    for tid, first, last, ssn, sfirst, slast, sssn, rid in rows:
        def clear(value):
            try:
                return re.sub(r"\D", "", reveal_ssn(value)) if value else ""
            except Exception:
                return ""
        people = [(first or "", last or "", clear(ssn))]
        if sfirst or slast or sssn:
            people.append((sfirst or "", slast or last or "", clear(sssn)))
        clients.append({"taxpayer_id": tid, "return_id": rid, "name": f"{first} {last}".strip(), "people": people})
    return clients


def match_document(path: str, clients: list[dict]) -> dict:
    """{"taxpayer_id", "name", "matched_by"} for the client the document belongs to, or {"taxpayer_id": None,
    "reason": ...}. The SSN shown in matched_by is masked to its last four digits."""
    text = _document_text(path)
    plain = _norm(text)
    full = {"".join(m) for m in _SSN_FULL.findall(text)}
    hits = [(c, p) for c in clients for p in c["people"] if p[2] and p[2] in full]
    if len({c["taxpayer_id"] for c, _ in hits}) == 1:
        client, person = hits[0]
        who = "the spouse's" if person is not client["people"][0] else "the"
        return {"taxpayer_id": client["taxpayer_id"], "name": client["name"],
                "matched_by": f"{who} SSN ending {person[2][-4:]} on the document"}
    last4 = set(_SSN_MASKED.findall(text))
    hits = [(c, p) for c in clients for p in c["people"]
            if p[2] and p[2][-4:] in last4 and p[1] and _norm(p[1]) in plain]
    if len({c["taxpayer_id"] for c, _ in hits}) == 1:
        client, person = hits[0]
        return {"taxpayer_id": client["taxpayer_id"], "name": client["name"],
                "matched_by": f"SSN ending {person[2][-4:]} and the name {person[1]} on the document"}
    hits = [(c, p) for c in clients for p in c["people"] if p[0] and p[1] and
            (_norm(f"{p[0]} {p[1]}") in plain or _norm(f"{p[1]} {p[0]}") in plain)]
    if len({c["taxpayer_id"] for c, _ in hits}) == 1:
        client, person = hits[0]
        return {"taxpayer_id": client["taxpayer_id"], "name": client["name"],
                "matched_by": f"the name {person[0]} {person[1]} on the document"}
    if hits:
        return {"taxpayer_id": None, "reason": "the name fits more than one client"}
    return {"taxpayer_id": None, "reason": "no client's SSN or name is on it"}


def expand_zip(data: bytes) -> list[tuple[bytes, str]]:
    """The PDFs inside a ZIP, with their names (folders dropped), within the upload size limit each."""
    from .safety import UploadRefused, max_upload_bytes
    out = []
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise UploadRefused("The ZIP file could not be opened.", 415) from None
    members = [m for m in archive.infolist() if not m.is_dir() and m.filename.lower().endswith(".pdf")
               and not Path(m.filename).name.startswith(".")]
    if len(members) > MAX_FILES_IN_ZIP:
        raise UploadRefused(f"The ZIP holds more than {MAX_FILES_IN_ZIP} PDFs.", 413)
    for member in members:
        if member.file_size > max_upload_bytes():
            raise UploadRefused(f"{member.filename} is larger than the upload limit.", 413)
        out.append((archive.read(member), Path(member.filename).name))
    return out


def upload_documents(store, files: list[tuple[str, str]], year: int = 2025) -> dict:
    """Sort uploaded files [(saved path, original name)] to their clients and read each one; returns {"batch_id",
    "results": [...], "matched", "unmatched"}. Unmatched files stay in the uploads folder, listed with a token to
    assign them."""
    from .returns import ingest_document
    clients = _clients_for_matching(store, year)
    batch_id = uuid.uuid4().hex[:8]
    store.save_bulk_batch(batch_id, f"Bulk upload {datetime.now():%Y-%m-%d %H:%M}", len(files))
    results, items = [], {}
    for path, name in files:
        match = match_document(path, clients)
        if not match["taxpayer_id"]:
            results.append({"file": name, "status": "unmatched", "reason": match["reason"], "token": Path(path).name})
            continue
        try:
            done = ingest_document(store, path, match["taxpayer_id"], year, source_name=name)
        except Exception as error:                                 # one bad file never stops the batch
            results.append({"file": name, "status": "error", "client": match["name"], "error": str(error)})
            continue
        results.append({"file": name, "status": "matched", "client": match["name"],
                        "taxpayer_id": match["taxpayer_id"], "matched_by": match["matched_by"],
                        "doc_id": done["doc_id"], "type": done["type"], "return_id": done.get("return_id"),
                        "values": len(done.get("values") or {})})
        if done.get("return_id") and done["return_id"] not in items:
            items[done["return_id"]] = uuid.uuid4().hex[:8]
            store.add_bulk_item(items[done["return_id"]], batch_id, done["return_id"], match["name"])
            store.update_bulk_item(items[done["return_id"]], "ingested")
    return {"batch_id": batch_id, "results": results, "matched": sum(r["status"] == "matched" for r in results),
            "unmatched": sum(r["status"] == "unmatched" for r in results)}


def assign_document(store, token: str, taxpayer_id: str, year: int = 2025, name: str = "") -> dict:
    """An unmatched upload given to a client by hand."""
    from .returns import ingest_document
    from .safety import upload_dir
    path = (upload_dir() / Path(token).name).resolve()
    if path.parent != upload_dir().resolve() or not path.exists():
        raise ValueError("That upload is not waiting to be assigned.")
    row = store.conn.execute("SELECT first_name, last_name FROM taxpayers WHERE id = ?", [taxpayer_id]).fetchone()
    if not row:
        raise ValueError("Client not found")
    done = ingest_document(store, str(path), taxpayer_id, year, source_name=name or path.name)
    # A file from a connected folder, now read: the next sync must not try it again
    store.conn.execute("UPDATE drive_files SET status = 'assigned', token = NULL WHERE token = ?", [path.name])
    return {"file": name or path.name, "status": "matched", "client": f"{row[0]} {row[1]}", "taxpayer_id": taxpayer_id,
            "matched_by": "assigned by hand", "doc_id": done["doc_id"], "type": done["type"],
            "return_id": done.get("return_id"), "values": len(done.get("values") or {})}


def age_65_or_older(dob: str, year: int) -> bool:
    """65 or older for the tax year: born before January 2 of (year - 64), as the 1040 says ("born before January 2,
    1961" for 2025)."""
    try:
        return date.fromisoformat(str(dob)[:10]) < date(year - 64, 1, 2)
    except ValueError:
        return False
