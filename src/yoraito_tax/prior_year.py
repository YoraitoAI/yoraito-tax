"""Last year's return starts this year's: the client's details, and the documents to expect.

``read_prior_year(path)`` reads a prior-year Form 1040 PDF with its schedules, as tax software prints it (flattened
text) or as a filled IRS form, by position as the app reads W-2s: each amount is the number to the right of its line
number, each name or address is the text under its label. It works on the 2024 and 2025 forms.

What it reads:
* the taxpayer, spouse, address, filing status (the ticked box) and dependents;
* the Form 1040 amounts (1a to 38);
* Schedule B payers (interest and dividends), Schedule 1 lines, Schedule C business, Schedule D totals,
  Schedule E properties and partnerships, and whether Form 8863 is attached.

``expected_documents(facts)`` turns it into this year's checklist: a 1099-INT from each interest payer on last year's
Schedule B, an SSA-1099 if there were Social Security benefits, a K-1 from each partnership, estimated tax payment
records, and so on, each with the line it came from. ``checklist(store, return_id)`` marks each as received or still
expected, from the documents read so far, and lists documents that arrived but were not expected.

SSNs read from the return go to the client record (encrypted); the facts kept with the return hold only the last
four digits.
"""

from __future__ import annotations

import re
import uuid
from pathlib import Path

from .extract import _field_words, _lines, _tokens, readable

LINE_IDS = ["1a", "1b", "1c", "1d", "1e", "1f", "1g", "1h", "1i", "1z", "2a", "2b", "3a", "3b", "4a", "4b", "5a", "5b",
            "6a", "6b", "7", "7a", "8", "9", "10", "11", "11a", "11b", "12", "12e", "13", "13a", "13b", "14", "15", "16", "17",
            "18", "19", "20", "21", "22", "23", "24", "25a", "25b", "25c", "25d", "26", "27", "28", "29", "30", "31",
            "32", "33", "34", "35a", "36", "37", "38"]
SCHEDULE_1_IDS = ["1", "2a", "3", "4", "5", "6", "7", "8z", "9", "10", "11", "13", "15", "16", "17", "19a", "20", "21",
                  "25", "26"]
STATUSES = [("Married filing jointly", "married_filing_jointly"), ("Married filing separately", "married_filing_separately"),
            ("Head of household", "head_of_household"), ("Qualifying surviving spouse", "qualifying_surviving_spouse"),
            ("Single", "single")]
_AMOUNT = re.compile(r"^\(?-?\$?\d{1,3}(,\d{3})*(\.\d{1,2})?\)?$|^\(?-?\$?\d+(\.\d{1,2})?\)?$")
_TICK = {"X", "x", "✓", "✔", "4"}


class PriorYearError(ValueError):
    pass


# ---------------------------------------------------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------------------------------------------------

def _amount(text: str) -> float:
    t = text.replace("$", "").replace(",", "").strip()
    negative = t.startswith("(") or t.startswith("-")
    value = float(t.strip("()-"))
    return -value if negative else value


def _page_words(path: str) -> list[list[dict]]:
    """Each page's printed words, the values typed in its form fields, and an "X" on each ticked checkbox."""
    import pdfplumber
    from pypdf import PdfReader
    typed = _field_words(path)
    ticked: dict[int, list[dict]] = {}
    try:
        for index, page in enumerate(PdfReader(path).pages):
            height = float(page.mediabox.height)
            for annot in page.get("/Annots") or []:
                a = annot.get_object()
                if a.get("/Subtype") == "/Widget" and a.get("/AS") not in (None, "/Off"):
                    x0, y0, x1, y1 = (float(v) for v in a["/Rect"])
                    ticked.setdefault(index, []).append({"text": "X", "x0": x0, "x1": x1, "top": height - y1,
                                                         "bottom": height - y0, "field": True})
    except Exception:
        pass
    out = []
    with pdfplumber.open(path) as pdf:
        for index, page in enumerate(pdf.pages):
            out.append(readable(page).extract_words() + typed.get(index, []) + ticked.get(index, []))
    return out


def _text(words: list[dict]) -> str:
    return " ".join(w["text"] for w in sorted(words, key=lambda w: (round(w["top"]), w["x0"])))


def _kind(words: list[dict]) -> str | None:
    """Which form a page is, from its printed title."""
    head = " ".join(w["text"] for w in sorted([w for w in words if w["top"] < 70 and not w.get("field")],
                                              key=lambda w: (round(w["top"]), w["x0"])))
    plain = " " + " ".join(_tokens(head)) + " "
    if " schedule b " in plain:
        return "schedule_b"
    if " schedule 1 " in plain:
        return "schedule_1"
    if " schedule c " in plain:
        return "schedule_c"
    if " schedule d " in plain:
        return "schedule_d"
    if " schedule e " in plain:
        return "schedule_e"
    if " 8863 " in plain or "education credits" in plain:
        return "form_8863"
    if "individual income tax return" in plain:
        return "1040_p1"
    if " form 1040 " in plain and " page " in plain:                # "2" prints just above "Page"
        return "1040_p2"
    return None


def _line_values(words: list[dict], ids: list[str], min_x: float = 200) -> dict[str, float]:
    """The amount entered for each line: the number right of the line number's box, in an amount column (the line
    numbers inside the descriptions, such as "line 8" or "2024 estimated tax", sit further left or have a dot leader
    between them and the next number)."""
    found: dict[str, float] = {}
    for token in sorted(words, key=lambda w: -w["x0"]):
        if token.get("field") or token["text"] not in ids or token["text"] in found or token["x0"] < min_x:
            continue
        row = sorted([w for w in words if abs(w["top"] - token["top"]) <= 4.5
                      and token["x1"] < w["x0"] <= token["x1"] + 125], key=lambda w: w["x0"])
        if not row or not _AMOUNT.match(row[0]["text"]):
            continue                                                  # the next word must be the amount itself
        before = [w for w in words if abs(w["top"] - token["top"]) <= 3 and token["x0"] - 30 < w["x1"] <= token["x0"]]
        if before and max(before, key=lambda w: w["x1"])["text"].lower() in ("line", "lines"):
            continue                                                  # "Line 3a": a reference, not the line's box
        found[token["text"]] = _amount(row[0]["text"])
    return found


def _label(lines: list[list[dict]], label: str, after: dict | None = None) -> dict | None:
    """Where a label's words appear in a row (after another label on the same line, if given)."""
    want = _tokens(label)
    for line in lines:
        if after and abs(line[0]["top"] - after["top"]) > 4:
            continue
        flat = [(t, w) for w in line for t in _tokens(w["text"])]
        for i in range(len(flat) - len(want) + 1):
            if [t for t, _ in flat[i:i + len(want)]] == want:
                ws = [w for _, w in flat[i:i + len(want)]]
                if after and ws[0]["x0"] <= after["x0"]:
                    continue
                return {"x0": ws[0]["x0"], "x1": ws[-1]["x1"], "top": min(w["top"] for w in ws),
                        "bottom": max(w["bottom"] for w in ws)}
    return None


def _under(words: list[dict], label: dict | None, right_edge: float, depth: float = 17, left: float | None = None) -> str:
    """The first line of text written under a label, up to the next column (from `left` when the box starts left
    of its label, as Schedule C's lettered lines do)."""
    if not label:
        return ""
    start = label["x0"] - 4 if left is None else left
    found = [w for w in words if label["bottom"] + 0.5 <= w["top"] <= label["bottom"] + depth
             and start <= w["x0"] < right_edge - 6]
    if not found:
        return ""
    first = min(w["top"] for w in found)
    return _text([w for w in found if w["top"] <= first + 3]).strip()


def _ssn(text: str) -> str:
    """###-##-#### from '0 0 0 1 2 3 4 0 1', '000-12-3401' or a masked 'XXX-XX-3401' (kept masked)."""
    compact = re.sub(r"\s+", "", text)
    digits = re.sub(r"\D", "", compact)
    if len(digits) == 9:
        return f"{digits[:3]}-{digits[3:5]}-{digits[5:]}"
    masked = re.search(r"[X*x•]{3}-?[X*x•]{2}-?(\d{4})", compact)
    return f"XXX-XX-{masked.group(1)}" if masked else ""


def _identity(words: list[dict]) -> dict:
    lines = _lines([w for w in words if not w.get("field")])
    first = _label(lines, "Your first name and middle initial")
    last = _label(lines, "Last name", first) if first else None
    ssn = _label(lines, "Your social security number")
    sfirst = _label(lines, "If joint return, spouse's first name")
    slast = _label(lines, "Last name", sfirst) if sfirst else None
    sssn = _label(lines, "Spouse's social security number")
    street = _label(lines, "Home address (number and street)")
    apt = _label(lines, "Apt. no.")
    city = _label(lines, "City, town, or post office")
    state = _label(lines, "State", city) if city else None
    zip_code = _label(lines, "ZIP code", city) if city else None
    edge = lambda nxt: nxt["x0"] if nxt else 470                     # noqa: E731
    out = {"first_name": _under(words, first, edge(last)), "last_name": _under(words, last, edge(ssn)),
           "ssn": _ssn(_under(words, ssn, 612)),
           "spouse_first_name": _under(words, sfirst, edge(slast)), "spouse_last_name": _under(words, slast, edge(sssn)),
           "spouse_ssn": _ssn(_under(words, sssn, 612)),
           "address": _under(words, street, edge(apt)), "apt": _under(words, apt, 470),
           "city": _under(words, city, edge(state)), "state": _under(words, state, edge(zip_code)).upper()[:2],
           "zip": _under(words, zip_code, 470)}
    if out["apt"]:
        out["address"] = f"{out['address']} {out['apt']}".strip()
    out.pop("apt")
    out["filing_status"] = None
    ticks = [w for w in words if w["text"] in _TICK]
    for label, status in STATUSES:
        where = _label(lines, label)
        if where and any(abs(t["top"] - where["top"]) <= 5 and where["x0"] - 22 <= t["x0"] < where["x0"] for t in ticks):
            out["filing_status"] = status
            break
    out["dependents"] = _dependents(words, lines)
    return out


def _dependents(words: list[dict], lines) -> list[dict]:
    """Dependents rows, read by content: the name, then the SSN (digits, printed spaced or with dashes), then the
    relationship. The 2024 and 2025 forms print first and last name in one field; a word under the "Last name"
    heading, or else the last word, is the last name."""
    head = _label(lines, "(1) First name")
    if not head:
        return []
    last = _label(lines, "Last name", head)
    income = _label(lines, "Total amount from Form(s) W-2") or {"top": head["top"] + 70}
    rows = _lines([w for w in words if head["bottom"] + 1 < w["top"] < income["top"] - 3
                   and head["x0"] - 6 <= w["x0"] < 430])
    out = []
    for row in rows:
        digits = [i for i, w in enumerate(row) if re.fullmatch(r"[\dX*\-]+", w["text"]) and re.search(r"\d", w["text"])]
        if not digits:
            continue
        name = [w for w in row[:digits[0]] if re.search(r"[A-Za-z]", w["text"])]
        if not name:
            continue
        surname = [w for w in name if last and w["x0"] >= last["x0"] - 6] or name[-1:]
        first = [w for w in name if w not in surname]
        out.append({"first_name": _text(first), "last_name": _text(surname),
                    "ssn": _ssn(" ".join(row[i]["text"] for i in digits)),
                    "relationship": _text(row[digits[-1] + 1:])})
    return out


def _payers(words: list[dict], start_label: str, end_line: str, after_top: float = 0) -> list[dict]:
    """Schedule B payer rows: the name and its amount, from the "List name of payer" label to the total line."""
    lines = _lines([w for w in words if not w.get("field") and w["top"] > after_top])
    start = _label(lines, start_label)
    if not start:
        return []
    end = [w for w in words if w["text"] == end_line and w["x0"] > 470 and w["top"] > start["top"]]
    stop = min((w["top"] for w in end), default=start["top"] + 200)
    rows = _lines([w for w in words if start["top"] - 3 <= w["top"] < stop - 3 and w["x0"] >= 128])
    out = []
    for row in rows:
        amount = [w for w in row if w["x0"] > 480 and _AMOUNT.match(w["text"])]
        name = _text([w for w in row if w["x0"] < 470 and not re.fullmatch(r"\.+", w["text"])])
        name = re.sub(r"^List name of payer.*?:\s*", "", name, flags=re.I).strip()
        if amount and name:
            out.append({"name": name, "amount": _amount(amount[-1]["text"])})
    return out


def read_prior_year(path: str) -> dict:
    """The facts of a prior-year return PDF."""
    pages = _page_words(path)
    facts: dict = {"tax_year": None, "lines": {}, "schedule_1": {}, "schedules": [], "interest_payers": [],
                   "dividend_payers": [], "businesses": [], "properties": [], "partnerships": [], "schedule_d": {}}
    found_1040 = False
    for words in pages:
        kind = _kind(words)
        if kind == "1040_p1":
            found_1040 = True
            year = re.search(r"Dec\.?\s*31,\s*(20\d\d)", _text(words))
            facts["tax_year"] = int(year.group(1)) if year else facts["tax_year"]
            facts.update(_identity(words))
            facts["lines"] = {**_line_values(words, LINE_IDS), **facts["lines"]}
        elif kind == "1040_p2":
            facts["lines"] = {**_line_values(words, LINE_IDS), **facts["lines"]}
        elif kind == "schedule_b":
            facts["schedules"].append("schedule_b")
            facts["interest_payers"] += _payers(words, "List name of payer", "2")
            first = _label(_lines([w for w in words if not w.get("field")]), "List name of payer")
            facts["dividend_payers"] += _payers(words, "List name of payer", "6",
                                                after_top=(first["top"] + 30) if first else 0)
        elif kind == "schedule_1":
            facts["schedules"].append("schedule_1")
            facts["schedule_1"].update(_line_values(words, SCHEDULE_1_IDS))
        elif kind == "schedule_c":
            facts["schedules"].append("schedule_c")
            lines = _lines([w for w in words if not w.get("field")])
            name = _label(lines, "Business name. If no separate business name")
            what = _label(lines, "Principal business or profession")
            ein = _label(lines, "Employer ID number")
            amounts = _line_values(words, ["1", "31"], min_x=380)
            facts["businesses"].append({"name": _under(words, name, ein["x0"] if ein else 440, left=33),
                                        "activity": _under(words, what, 440, left=33), "gross_receipts": amounts.get("1"),
                                        "net_profit": amounts.get("31")})
        elif kind == "schedule_d":
            facts["schedules"].append("schedule_d")
            facts["schedule_d"].update(_line_values(words, ["7", "15", "16", "21"], min_x=380))
        elif kind == "schedule_e":
            facts["schedules"].append("schedule_e")
            lines = _lines([w for w in words if not w.get("field")])
            address = _label(lines, "Physical address of each property")
            if address:
                for letter_row in _lines([w for w in words if address["bottom"] < w["top"] < address["bottom"] + 40]):
                    text = _text([w for w in letter_row if 60 < w["x0"]])
                    if letter_row[0]["text"] in ("A", "B", "C") and text:
                        facts["properties"].append({"address": text})
            names = _label(lines, "(a) Name")
            if names:
                ein = _label(lines, "(d) Employer")
                for row in _lines([w for w in words if names["bottom"] + 3 < w["top"] < names["bottom"] + 60]):
                    if row[0]["text"] not in ("A", "B", "C", "D"):
                        continue
                    name = _text([w for w in row if 60 < w["x0"] < 266])
                    number = _text([w for w in row if ein and ein["x0"] - 6 <= w["x0"] < ein["x0"] + 95])
                    if name:
                        facts["partnerships"].append({"name": name, "ein": number})
        elif kind == "form_8863":
            facts["schedules"].append("form_8863")
    if not found_1040:
        raise PriorYearError("No Form 1040 found in the file: it must hold last year's Form 1040.")
    facts["schedules"] = sorted(set(facts["schedules"]))
    return facts


# ---------------------------------------------------------------------------------------------------------------------
# This year's checklist
# ---------------------------------------------------------------------------------------------------------------------

def _money(value) -> str:
    return f"${abs(value):,.0f}"


def expected_documents(facts: dict) -> list[dict]:
    """The documents last year's return says to expect this year, each with where it came from."""
    lines, s1, year = facts.get("lines", {}), facts.get("schedule_1", {}), facts.get("tax_year") or "last year"
    out = []

    def add(key, doc_type, what, why, payer=""):
        out.append({"key": key, "doc_type": doc_type, "what": what, "why": f"{year} {why}", "payer": payer})

    if lines.get("1a"):
        add("w2", "w2", "Form W-2 from each employer", f"Form 1040 line 1a: wages {_money(lines['1a'])}")
    if facts.get("interest_payers"):
        for p in facts["interest_payers"]:
            add(f"int:{p['name']}", "1099_int", f"Form 1099-INT from {p['name']}",
                f"Schedule B line 1: {_money(p['amount'])}", p["name"])
    elif lines.get("2b"):
        add("int", "1099_int", "Form 1099-INT for interest", f"Form 1040 line 2b: {_money(lines['2b'])}")
    if facts.get("dividend_payers"):
        for p in facts["dividend_payers"]:
            add(f"div:{p['name']}", "1099_div", f"Form 1099-DIV from {p['name']}",
                f"Schedule B line 5: {_money(p['amount'])}", p["name"])
    elif lines.get("3b"):
        add("div", "1099_div", "Form 1099-DIV for dividends", f"Form 1040 line 3b: {_money(lines['3b'])}")
    if lines.get("4a") or lines.get("4b") or lines.get("5a") or lines.get("5b"):
        line, value = ("5a", lines.get("5a") or lines.get("5b")) if lines.get("5a") or lines.get("5b") else \
            ("4a", lines.get("4a") or lines.get("4b"))
        add("1099r", "1099_r", "Form 1099-R for each pension or IRA distribution",
            f"Form 1040 line {line}: {_money(value)}")
    if lines.get("6a"):
        add("ssa", "ssa_1099", "Form SSA-1099", f"Form 1040 line 6a: Social Security {_money(lines['6a'])}")
    if lines.get("7a") and not lines.get("7"):
        lines = {**lines, "7": lines["7a"]}                          # the 2025 form calls it 7a
    if lines.get("7") and "schedule_d" in facts.get("schedules", []):
        add("1099b", "1099_b", "Form 1099-B (or consolidated statement) for sales",
            f"Form 1040 line 7: capital gain {_money(lines['7'])} (Schedule D)")
    elif lines.get("7"):
        add("cgd", "1099_div", "Form 1099-DIV with capital gain distributions",
            f"Form 1040 line 7: {_money(lines['7'])}")
    if s1.get("1"):
        add("1099g-refund", "1099_g", "Form 1099-G for the state refund", f"Schedule 1 line 1: {_money(s1['1'])}")
    if s1.get("7"):
        add("1099g", "1099_g", "Form 1099-G for unemployment", f"Schedule 1 line 7: {_money(s1['7'])}")
    for b in facts.get("businesses", []):
        name = b.get("name") or b.get("activity") or "the business"
        add(f"business:{name}", "1099_nec", f"Forms 1099-NEC / 1099-K and income and expense records for {name}",
            f"Schedule C: net profit {_money(b.get('net_profit') or 0)}", name)
    for p in facts.get("properties", []):
        add(f"rental:{p['address']}", "rental_records", f"Rent and expense records for {p['address']}",
            "Schedule E line 1a: rental property", p["address"])
    for p in facts.get("partnerships", []):
        add(f"k1:{p['name']}", "k1", f"Schedule K-1 from {p['name']}", "Schedule E Part II: partnership", p["name"])
    if s1.get("21"):
        add("1098e", "1098_e", "Form 1098-E for student loan interest", f"Schedule 1 line 21: {_money(s1['21'])}")
    if "form_8863" in facts.get("schedules", []):
        add("1098t", "1098_t", "Form 1098-T from each school", "Form 8863: education credit")
    if lines.get("26"):
        add("estimates", "estimated_payments", "Records of this year's estimated tax payments",
            f"Form 1040 line 26: {_money(lines['26'])} paid in estimates")
    if lines.get("36"):
        add("applied", "estimated_payments", f"{_money(lines['36'])} of last year's refund applied to this year",
            "Form 1040 line 36")
    return out


def _payer_words(name: str) -> list[str]:
    skip = {"the", "of", "and", "inc", "llc", "lp", "co", "bank", "fund", "na", "corp", "company"}
    return [t for t in _tokens(name) if t not in skip and len(t) > 2] or _tokens(name)


def _document_text(doc: dict) -> str:
    path = doc.get("file_path")
    if not path or not Path(path).exists():
        return ""
    try:
        from .bulk_upload import _document_text as read
        return " " + " ".join(_tokens(read(path))) + " "
    except Exception:
        return ""


def checklist(store, return_id: str) -> dict:
    """Last year's expected documents, each marked received (with the file) or still expected, and documents read this
    year that last year's return did not lead to expect."""
    answers = store.get_answers(return_id)
    facts = answers.get("_prior_year")
    if not facts:
        return {"from_year": None, "items": [], "unexpected": [], "missing": 0}
    docs = store.get_return_documents(return_id)
    texts = {d["id"]: _document_text(d) for d in docs}
    used: set[str] = set()
    items = []
    for item in expected_documents(facts):
        kinds = {"rental_records": ("1099_misc",)}.get(item["doc_type"], (item["doc_type"],))
        shared = item["key"] == "cgd"                              # the same 1099-DIV also carries the dividends
        candidates = [d for d in docs if d["type"] in kinds and (shared or d["id"] not in used)]
        if item["payer"] and item["doc_type"] in ("1099_int", "1099_div", "k1"):   # the payer prints its own name
            words = _payer_words(item["payer"])
            candidates = [d for d in candidates if all(f" {w} " in texts[d["id"]] for w in words)]
        if item["doc_type"] in ("w2", "1099_r", "1099_nec"):
            hits = candidates                                         # one or more of the kind
        else:
            hits = candidates[:1]
        for d in hits:
            used.add(d["id"])
        received = [{"doc_id": d["id"], "file": (d.get("extracted_data") or {}).get("_source_name")} for d in hits]
        status = "received" if hits else ("ask the client" if item["doc_type"] in ("rental_records", "estimated_payments")
                                          else "expected")
        items.append({**item, "status": status, "received": received})
    unexpected = [{"doc_id": d["id"], "type": d["type"], "file": (d.get("extracted_data") or {}).get("_source_name")}
                  for d in docs if d["id"] not in used]
    return {"from_year": facts.get("tax_year"), "items": items, "unexpected": unexpected,
            "missing": sum(i["status"] == "expected" for i in items)}


# ---------------------------------------------------------------------------------------------------------------------
# Importing
# ---------------------------------------------------------------------------------------------------------------------

def _stored_facts(facts: dict) -> dict:
    """The facts kept with the return: SSNs reduced to their last four digits."""
    kept = {k: v for k, v in facts.items() if k not in ("ssn", "spouse_ssn", "dependents")}
    kept["ssn_last4"] = (facts.get("ssn") or "")[-4:]
    kept["spouse_ssn_last4"] = (facts.get("spouse_ssn") or "")[-4:]
    kept["dependents"] = [{k: v for k, v in d.items() if k != "ssn"} for d in facts.get("dependents", [])]
    return kept


def _find_client(store, facts: dict) -> str | None:
    from .bulk_upload import _existing_client
    if facts.get("ssn") and not facts["ssn"].startswith("XXX"):
        found = _existing_client(store, {"ssn": facts["ssn"], "first_name": facts.get("first_name", ""),
                                         "last_name": facts.get("last_name", "")})
        if found:
            return found
    first, last = (facts.get("first_name") or "").split(" ")[0].lower(), (facts.get("last_name") or "").lower()
    for tid, given, surname in store.conn.execute("SELECT id, first_name, last_name FROM taxpayers").fetchall():
        if (surname or "").strip().lower() == last and (given or "").strip().lower().split(" ")[0] == first:
            return tid
    return None


def import_prior_year(store, path: str, year: int = 2025, taxpayer_id: str | None = None,
                      source_name: str | None = None) -> dict:
    """Read last year's return and start this year's: the client found (by SSN or name) or created, blank details
    filled in, dependents added if none are on file, this year's return created if needed, and the facts kept with
    it for the checklist."""
    from .models import Dependent, TaxReturn, Taxpayer
    from .returns import _year_id
    facts = read_prior_year(path)
    if not facts.get("first_name") or not facts.get("last_name"):
        raise PriorYearError("The return's name could not be read.")
    tid = taxpayer_id or _find_client(store, facts)
    status = facts.get("filing_status") or ("married_filing_jointly" if facts.get("spouse_first_name") else "single")
    created = tid is None
    clear_ssn = facts["ssn"] if facts.get("ssn") and not facts["ssn"].startswith("XXX") else ""
    if created:
        tid = uuid.uuid4().hex[:8]
        store.save_taxpayer(Taxpayer(id=tid, ssn_encrypted=clear_ssn, first_name=facts["first_name"],
                                     last_name=facts["last_name"], address=facts.get("address", ""),
                                     city=facts.get("city", ""), state=facts.get("state", ""),
                                     zip_code=facts.get("zip", ""), filing_status=status))
        filled = ["all"]
    else:
        before = store.fill_taxpayer_blanks(tid, {"ssn": clear_ssn, "address": facts.get("address", ""),
                                                  "city": facts.get("city", ""), "state": facts.get("state", ""),
                                                  "zip": facts.get("zip", "")})
        filled = ["address"] if before else []
    spouse_ssn = facts.get("spouse_ssn") if facts.get("spouse_ssn", "") and not facts["spouse_ssn"].startswith("XXX") \
        else ""
    details = store.get_taxpayer_details(tid)
    store.set_taxpayer_details(tid, {k: v for k, v in {
        "spouse_first_name": facts.get("spouse_first_name"), "spouse_last_name": facts.get("spouse_last_name"),
        "spouse_ssn": spouse_ssn}.items() if v and not details.get(k if k != "spouse_ssn" else "spouse_ssn_encrypted")})
    added_dependents = 0
    if facts.get("dependents") and not store.get_dependents(tid):
        for d in facts["dependents"]:
            store.save_dependent(Dependent(id=uuid.uuid4().hex[:8], taxpayer_id=tid, first_name=d["first_name"],
                                           last_name=d["last_name"] or facts["last_name"],
                                           ssn_encrypted=d["ssn"] if not d["ssn"].startswith("XXX") else "",
                                           relationship=d["relationship"]))
            added_dependents += 1
    year_id = _year_id(store, year)
    row = store.conn.execute("SELECT id, filing_status FROM tax_returns WHERE taxpayer_id = ? AND tax_year_id = ?",
                             [tid, year_id]).fetchone()
    if row:
        return_id = row[0]
    else:
        return_id = uuid.uuid4().hex[:8]
        store.save_return(TaxReturn(id=return_id, taxpayer_id=tid, tax_year_id=year_id, filing_status=status))
    kept = _stored_facts(facts)
    kept["file"] = Path(source_name or path).name
    store.set_answer(return_id, "_prior_year", kept)
    listed = checklist(store, return_id)
    notes = []
    if row and facts.get("filing_status") and row[1] != facts["filing_status"]:
        notes.append(f"Last year's filing status was {facts['filing_status'].replace('_', ' ')}; this year's return "
                     f"is {row[1].replace('_', ' ')}.")
    return {"name": f"{facts['first_name']} {facts['last_name']}", "taxpayer_id": tid, "return_id": return_id,
            "client": "created" if created else "existing", "details_filled": bool(filled),
            "from_year": facts.get("tax_year"),
            "filing_status": status, "dependents_added": added_dependents, "expected": len(listed["items"]),
            "missing": listed["missing"], "notes": notes, "file": kept["file"]}
