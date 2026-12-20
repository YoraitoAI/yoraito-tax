"""Pick up a new tax year's figures from the IRS, so a new year is a reviewed data file and not hand typing.

Every October or November the IRS publishes a revenue procedure with the next tax year's inflation adjustments
("SECTION n. <year> ADJUSTED ITEMS"), and each spring a second one with the HSA limits. This module finds them on
irs.gov, reads the figures the calculators use, and builds a year table in the same shape as tax_data.TAX_YEAR_DATA:

- extracted: read from an IRS document, with the item it came from
- statutory: worked out from the Code (amounts the law sets or indexes by a fixed rule, such as the SALT cap)
- carried forward: copied from the latest year because no source here covers it; flagged for a person to check
  (IRA and saver's credit limits come from an IRS notice, the premium tax credit table from its own revenue
  procedure, poverty lines from HHS, and the Social Security wage base from the SSA, whose site refuses scripts)

Nothing changes a return until the table is written to data/tax_years/<year>.json and released: the scheduled
workflow (.github/workflows/tax-rules.yml) opens a pull request with the file and this module's report, and a person
merges it. A figure that could not be read is never guessed.
"""

from __future__ import annotations

import copy
import io
import json
import re
import urllib.error
import urllib.request
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from . import tax_data as td
from .tax_data import HOH, MFJ, MFS, QSS, RATES, SINGLE

YEARS_DIR = Path(__file__).parent / "data" / "tax_years"
IRS_DROP = "https://www.irs.gov/pub/irs-drop"
USER_AGENT = "yoraito-tax rules updater (+https://github.com/YoraitoAI/yoraito-tax)"


class ExtractError(ValueError):
    """A figure the document should hold could not be read."""


# -- reading the documents ---------------------------------------------------------------------------------------

def pdf_text(data: bytes) -> str:
    from pypdf import PdfReader

    return "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(data)).pages)


def _flat(text: str) -> str:
    """One line, single spaces, without the page numbers that sit on lines of their own between table rows."""
    text = re.sub(r"(?m)^\s*\d{1,3}\s*$", " ", text)
    return re.sub(r"\s+", " ", text.replace("\u00a7", "§")).strip()


def _money(value: str) -> Decimal:
    return Decimal(value.replace(",", "").rstrip("."))


def _whole(value: str) -> int:
    amount = _money(value)
    if amount != amount.to_integral_value():
        raise ExtractError(f"expected a whole-dollar amount, got {value}")
    return int(amount)


def adjusted_section(text: str, year: int) -> str:
    """The body of "SECTION n. <year> ADJUSTED ITEMS" (the table of contents carries the same heading; the body is
    the last one), up to the next section."""
    heads = list(re.finditer(rf"SECTION (\d+)\.\s+{year}\s+ADJUSTED ITEMS", text))
    if not heads:
        raise ExtractError(f"no 'SECTION n. {year} ADJUSTED ITEMS' in this document")
    start = heads[-1]
    following = re.search(rf"\nSECTION {int(start.group(1)) + 1}\.", text[start.end():])
    return text[start.start(): start.end() + following.start()] if following else text[start.start():]


def item(section: str, title: str) -> str:
    """One numbered item (".15 Standard Deduction. ...") of an adjusted-items section, found by its title because
    the numbers move from year to year."""
    # The PDF text sometimes splits a word ("U nearned", "Se ction"), so a space may sit between any two letters.
    pattern = r"\s?".join(re.escape(ch) if ch != " " else r"\s+" for ch in title)
    found = re.search(r"\n\s*\.\s?\d{2}\s+" + pattern, section)
    if not found:
        raise ExtractError(f"no item titled {title!r}")
    following = re.search(r"\n\s*\.\s?\d{2}\s+[A-Z]", section[found.end():])
    return _flat(section[found.start(): found.end() + following.start()] if following else section[found.start():])


def _amounts(text: str) -> list[str]:
    return re.findall(r"\$([\d,]+(?:\.\d+)?)", text)


def _after(text: str, label: str, count: int) -> list[int]:
    """The first `count` dollar amounts after a label."""
    at = text.find(label)
    if at < 0:
        raise ExtractError(f"no {label!r}")
    found = _amounts(text[at + len(label):])[:count]
    if len(found) < count:
        raise ExtractError(f"fewer than {count} amounts after {label!r}")
    return [_whole(v) for v in found]


# -- one reader per group of figures ---------------------------------------------------------------------------

_ROW = re.compile(r"Over \$([\d,]+)(?: but not over \$([\d,]+))? \$([\d,]+(?:\.\d+)?) plus (\d+)% of the excess over \$([\d,]+)")
_FIRST = re.compile(r"Not over \$([\d,]+) 10% of the taxable income")


def rate_tables(section: str) -> dict:
    """The four rate tables of § 1(j)(2). The PDF text interleaves them (two tables side by side, one split over a
    page), so rows are not read in order: every row is collected, and each table is rebuilt by following its
    brackets, where a row continues the one whose top it starts from and whose tax it carries on. A table is the
    filing status its shape says: joint has the widest first bracket, head of household the one in between, and of
    the two that share the narrowest, married filing separately has the lower 35% top. Rows are taken from the
    whole section, because the layout can push a table's last rows past the next item's heading (Rev. Proc.
    2025-32); only chains that run 10% to 37% count, which leaves out the estates and trusts table."""
    item(section, "Tax Rate Tables")  # the item must be there
    text = _flat(section)
    firsts = sorted({_whole(m.group(1)) for m in _FIRST.finditer(text)})
    rows, printed = set(), {}
    for m in _ROW.finditer(text):
        lower, upper, base, rate, over = m.groups()
        if lower != over:
            raise ExtractError(f"rate row over ${lower} names a different base ${over}")
        rows.add((_whole(lower), _whole(upper) if upper else None, _money(base), Decimal(rate) / 100))
        printed[_money(base)] = base.replace(",", "")  # kept as the IRS prints it: "206583.50"

    chains = []

    def follow(chain):
        lower, upper, base, rate = chain[-1]
        if upper is None:
            chains.append(chain)
            return
        carried = base + (Decimal(upper) - Decimal(lower)) * rate
        for row in rows:
            if row[0] == upper and row[2] == carried:
                follow(chain + [row])

    for first in firsts:
        follow([(0, first, Decimal("0"), Decimal("0.10"))])
    wanted = [Decimal(r) for r in RATES]
    tables = {tuple(c) for c in chains if [r[3] for r in c] == wanted}
    if len(tables) != 4:
        raise ExtractError(f"expected 4 individual rate tables, rebuilt {len(tables)}")
    by_first = sorted(tables, key=lambda c: c[0][1])
    joint, hoh = by_first[3], by_first[2]
    narrow = sorted(by_first[:2], key=lambda c: c[-2][1])
    separate, single = narrow[0], narrow[1]
    if joint[0][1] <= hoh[0][1] or single[0][1] != separate[0][1]:
        raise ExtractError("the rebuilt rate tables do not have the shapes of the four filing statuses")
    out_brackets, out_base = {}, {}
    for status, chain in ((SINGLE, single), (MFJ, joint), (MFS, separate), (HOH, hoh)):
        out_brackets[status] = [row[1] for row in chain[:-1]]
        out_base[status] = [printed[row[2]] for row in chain[1:]]
    return {"brackets": out_brackets, "bracket_base_tax": out_base}


def standard_deduction(section: str) -> dict:
    text = item(section, "Standard Deduction")
    joint, hoh, single, separate = _after(text, "Standard Deduction", 4)
    dependent = re.search(r"greater of \(1\) \$([\d,]+), or \(2\) the sum of \$([\d,]+)", text)
    aged = re.search(r"aged or the blind is \$([\d,]+)\. .*?increased to \$([\d,]+)", text)
    if not dependent or not aged:
        raise ExtractError("standard deduction: no dependent or aged/blind amounts")
    return {
        "standard_deduction": {SINGLE: single, MFJ: joint, MFS: separate, HOH: hoh},
        "dependent_standard_deduction": {"minimum": _whole(dependent.group(1)), "earned_income_plus": _whole(dependent.group(2))},
        "additional_aged_blind": {"married": _whole(aged.group(1)), "unmarried": _whole(aged.group(2))},
    }


def kiddie_tax(section: str) -> dict:
    found = re.search(r"subject to the \"?kiddie tax,?\"? is \$([\d,]+)", item(section, "Unearned Income"))
    if not found:
        raise ExtractError("kiddie tax: no amount")
    return {"kiddie_tax_unearned": _whole(found.group(1))}


def capital_gains(section: str) -> dict:
    text = item(section, "Maximum Capital Gains Rate")
    joint = _after(text, "Surviving Spouse", 2)
    separate = _after(text, "Filing Separate Returns", 2)
    hoh = _after(text, "Heads of Household", 2)  # "Household" in 2026, "Households" in 2027
    other = _after(text, "All Other Individuals", 2)
    return {"capital_gains": {MFJ: joint, MFS: separate, HOH: hoh, SINGLE: other}}


def child_tax_credit(section: str) -> dict:
    text = item(section, "Child Tax Credit")
    out = {}
    per_child = re.search(r"maximum amount of the credit allowed under § ?24\(a\) is \$([\d,]+)", text)
    refundable = re.search(r"may be refundable is \$([\d,]+)", text)
    if not refundable:
        raise ExtractError("child tax credit: no refundable amount")
    out["refundable_max"] = _whole(refundable.group(1))
    if per_child:  # indexed from 2026 (P.L. 119-21); a year without it keeps the statutory amount
        out["per_child"] = _whole(per_child.group(1))
    return {"child_tax_credit": out}


def earned_income_credit(section: str) -> dict:
    """The table's columns are one, two, three or more, and no qualifying children; the app keys them 0 to 3."""
    text = item(section, "Earned Income Credit")

    def row(label):
        one, two, three, none = _after(text, label, 4)
        return {0: none, 1: one, 2: two, 3: three}

    limit = re.search(r"investment income exceeds \$([\d,]+)", text)
    if not limit:
        raise ExtractError("earned income credit: no investment income limit")
    return {"eitc": {
        "earned_income_amount": row("Earned Income Amount"),
        "max_credit": row("Maximum Amount of Credit"),
        "phaseout_start": {"joint": row("Threshold Phaseout Amount (Married Filing Jointly)"),
                           "other": row("Threshold Phaseout Amount (All other filing statuses)")},
        "phaseout_end": {"joint": row("Completed Phaseout Amount (Married Filing Jointly)"),
                         "other": row("Completed Phaseout Amount (All other filing statuses)")},
        "investment_income_limit": _whole(limit.group(1)),
    }}


def alternative_minimum_tax(section: str) -> dict:
    text = item(section, "Exemption Amounts for Alternative Minimum Tax")
    exemption_at = text.find("exemption amounts under")
    rate_at = text.find("28 percent tax rate applies")
    phase_at = text.find("phaseout of the exemption amounts")
    if min(exemption_at, rate_at, phase_at) < 0:
        raise ExtractError("alternative minimum tax: a part is missing")
    exemption, rate28, phase = text[exemption_at:rate_at], text[rate_at:phase_at], text[phase_at:]
    joint = _after(exemption, "Surviving Spouses", 1)[0]
    unmarried = _after(exemption, "(other than Surviving Spouses)", 1)[0]
    separate = _after(exemption, "Separate Returns", 1)[0]
    joint_start = _after(phase, "Surviving Spouses", 1)[0]
    unmarried_start = _after(phase, "(other than Surviving Spouses)", 1)[0]
    separate_start = _after(phase, "Separate Returns", 1)[0]
    return {"amt": {
        "exemption": {MFJ: joint, QSS: joint, MFS: separate, "unmarried": unmarried},
        "phaseout_start": {MFJ: joint_start, QSS: joint_start, MFS: separate_start, "unmarried": unmarried_start},
        "rate_28_above": {MFS: _after(rate28, "Separate Returns", 1)[0], "other": _after(rate28, "All Other Taxpayers", 1)[0]},
    }}


def educator_expenses(section: str) -> dict:
    found = re.search(r"eligible educator.*?is \$([\d,]+)", item(section, "Certain Expenses of Elementary"))
    if not found:
        raise ExtractError("educator expenses: no amount")
    return {"educator_expenses": _whole(found.group(1))}


def qualified_business_income(section: str) -> dict:
    text = item(section, "Qualified Business Income")
    joint = _after(text, "Joint Returns", 2)
    separate = _after(text, "Separate Returns", 2)
    other = _after(text, "All Other Returns", 2)
    minimum_qbi = re.search(r"\"applicable taxpayer\".*?is \$([\d,]+)", text)
    minimum_deduction = re.search(r"minimum deduction amount .*?is \$([\d,]+)", text)
    out = {"threshold": {MFJ: joint[0], MFS: separate[0], "other": other[0]},
           "phase_in_end": {MFJ: joint[1], MFS: separate[1], "other": other[1]}}
    if minimum_qbi:
        out["minimum_qbi"] = _whole(minimum_qbi.group(1))
    if minimum_deduction:
        out["minimum_deduction"] = _whole(minimum_deduction.group(1))
    return {"qbi": out}


def student_loan_interest(section: str) -> dict:
    text = item(section, "Interest on Education Loans")
    found = re.search(r"in excess of \$([\d,]+) \(\$([\d,]+) for joint returns\).*?\$([\d,]+) or more \(\$([\d,]+) or more for joint", text)
    if not found:
        raise ExtractError("student loan interest: no phase-out range")
    other_start, joint_start, other_end, joint_end = (_whole(v) for v in found.groups())
    return {"student_loan_interest": {"phaseout": {"joint": [joint_start, joint_end], "other": [other_start, other_end]}}}


INFLATION_READERS = (rate_tables, standard_deduction, kiddie_tax, capital_gains, child_tax_credit,
                     earned_income_credit, alternative_minimum_tax, educator_expenses, qualified_business_income,
                     student_loan_interest)


def hsa_limits(text: str, year: int) -> dict:
    """The HSA revenue procedure (published in spring for the next calendar year)."""
    flat = _flat(text)
    self_only = re.search(rf"calendar year {year}, the annual limitation on deductions under (?:section|§) ?223\(b\)\(2\)\(A\).*?is \$([\d,]+)", flat)
    family = re.search(rf"calendar year {year}, the annual limitation on deductions under (?:section|§) ?223\(b\)\(2\)\(B\).*?is \$([\d,]+)", flat)
    if not self_only or not family:
        raise ExtractError(f"HSA: no {year} contribution limits")
    return {"self": _whole(self_only.group(1)), "family": _whole(family.group(1))}


# -- amounts the Code sets by a fixed rule -----------------------------------------------------------------------

def salt_limits(year: int) -> dict | None:
    """§ 164(b)(7) as P.L. 119-21 wrote it: $40,000 cap and $500,000 phase-down threshold for 2025, each 101% of the
    year before for 2026 to 2029 (half for married filing separately); from 2030 the cap is $10,000 again. Returns
    None for a year the rule does not reach, so the caller keeps the latest table's figures and flags them."""
    if not 2025 <= year <= 2029:
        return None
    factor = Decimal("1.01") ** (year - 2025)
    cap = int((Decimal(40000) * factor).to_integral_value(rounding="ROUND_HALF_UP"))
    threshold = int((Decimal(500000) * factor).to_integral_value(rounding="ROUND_HALF_UP"))
    return {"cap": {MFS: cap // 2, "other": cap}, "magi_threshold": {MFS: threshold // 2, "other": threshold}}


# -- building and checking a year --------------------------------------------------------------------------------

_CARRIED = {
    "social_security_wage_base": "SSA contribution and benefit base, https://www.ssa.gov/oact/COLA/cbb.html "
                                 "(the SSA site refuses scripts; enter it with --set)",
    "ira": "IRS notice on retirement plan limits (each November)",
    "savers_credit": "IRS notice on retirement plan limits (§ 25B income limits)",
    "ptc": "premium tax credit applicable percentage revenue procedure, and HHS poverty guidelines",
}
_STATUTORY_COPIED = ("niit_threshold", "additional_medicare_threshold", "niit_rate", "additional_medicare_rate",
                     "se_social_security_rate", "se_medicare_rate", "se_net_earnings_factor", "se_minimum_net_earnings",
                     "capital_loss_limit", "education", "schedule_1a", "charitable", "itemized_limitation")


# Groups a document gives only part of: the rest of the group is statutory and is kept.
_PARTIAL = ("child_tax_credit", "qbi", "student_loan_interest", "amt")


def build_year(year: int, inflation_text: str, *, inflation_source: str, hsa_text: str | None = None,
               hsa_source: str = "", overrides: dict[str, Any] | None = None) -> tuple[dict, dict]:
    """A year table built on the latest supported year, and a report of where each figure came from."""
    base_year = max(y for y in td.list_supported_years() if y < year)  # never the year being built
    table = copy.deepcopy(td.year_data(base_year))
    report: dict[str, Any] = {"year": year, "built_on": base_year, "extracted": {}, "statutory": {}, "carried_forward": {},
                              "entered": {}, "failed": {}}
    section = adjusted_section(inflation_text, year)
    for reader in INFLATION_READERS:
        try:
            found = reader(section)
        except ExtractError as err:
            report["failed"][reader.__name__] = str(err)
            continue
        for key, value in found.items():
            if isinstance(value, dict) and isinstance(table.get(key), dict) and key in _PARTIAL:
                table[key] = {**table[key], **value}  # the document gives part of the group; the rest is statutory
            else:
                table[key] = value
            report["extracted"][key] = f"{inflation_source}, {reader.__name__}"
    if hsa_text:
        try:
            table["hsa"] = {**table["hsa"], **hsa_limits(hsa_text, year)}
            report["extracted"]["hsa"] = hsa_source
        except ExtractError as err:
            report["failed"]["hsa_limits"] = str(err)
    if "hsa" not in report["extracted"]:
        report["carried_forward"]["hsa"] = "HSA revenue procedure not found (published each spring)"
    salt = salt_limits(year)
    if salt:
        table["salt"] = {**table["salt"], **salt}
        report["statutory"]["salt"] = "§ 164(b)(7): 101% of the prior year's cap and threshold, 2026 to 2029"
    else:
        report["carried_forward"]["salt"] = "§ 164(b)(7) has no indexed amount for this year: check the law"
    for key in _STATUTORY_COPIED:
        report["statutory"][key] = f"not indexed: same as {base_year} unless the law changed"
    for key, why in _CARRIED.items():
        report["carried_forward"][key] = why
    for key, value in (overrides or {}).items():
        table[key] = value
        report["entered"][key] = "entered by a person (--set)"
        report["carried_forward"].pop(key, None)
    table["year"] = year
    table["source"] = "; ".join(s for s in (inflation_source, hsa_source) if s) + " (built by yoraito_tax.rules_update)"
    table["last_updated"] = date.today().isoformat()
    report["problems"], report["warnings"] = check_year(table, td.year_data(base_year))
    return table, report


def _numbers(value, path=""):
    if isinstance(value, bool):
        return
    if isinstance(value, (int, float)):
        yield path, Decimal(str(value))
    elif isinstance(value, dict):
        for k, v in value.items():
            yield from _numbers(v, f"{path}.{k}" if path else str(k))
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from _numbers(v, f"{path}[{i}]")


def check_year(table: dict, previous: dict) -> tuple[list[str], list[str]]:
    """Problems block the file: a rate table whose stated taxes do not follow from its brackets, brackets that do
    not rise, a filing status missing. Warnings ask a person to look: an indexed amount that fell, or rose by more
    than 10% on the year before."""
    problems, warnings = [], []
    for status in (SINGLE, MFJ, MFS, HOH):
        tops = table["brackets"].get(status)
        if not tops or len(tops) != 6:
            problems.append(f"brackets: {status} missing or not 6 tops")
            continue
        if tops != sorted(tops):
            problems.append(f"brackets: {status} tops do not rise")
        tax, bottom = Decimal(0), Decimal(0)
        for top, rate, stated in zip(tops, RATES, table["bracket_base_tax"][status]):
            tax += (Decimal(top) - bottom) * Decimal(rate)
            bottom = Decimal(top)
            if tax != Decimal(stated):
                problems.append(f"brackets: {status} tax at ${top:,} works out to {tax} but the source states {stated}")
    old = dict(_numbers(previous))
    for path, value in _numbers(table):
        before = old.get(path)
        if before is None or before == 0 or path.split(".")[0] in ("year",):
            continue
        if value < before:
            warnings.append(f"{path}: {before} -> {value} (fell)")
        elif value > before * Decimal("1.10"):
            warnings.append(f"{path}: {before} -> {value} (rose more than 10%)")
    return problems, warnings


# -- finding the documents on irs.gov ----------------------------------------------------------------------------

def _get(url: str, timeout: int = 60) -> bytes | None:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read()
    except urllib.error.HTTPError as err:
        if err.code == 404:
            return None
        raise


def discover(year: int, fetch=_get, highest: int = 75) -> dict[str, dict]:
    """Find the revenue procedures for a tax year. Both are published in the calendar year before it, as
    rp-<yy>-<n>.pdf with n counting up through the year: the inflation one in the autumn (so the search runs from
    the highest number down), the HSA one in the spring. Returns {"inflation": {"url", "text"}, "hsa": {...}} for
    the ones found."""
    yy = (year - 1) % 100
    found: dict[str, dict] = {}
    for number in range(highest, 0, -1):
        url = f"{IRS_DROP}/rp-{yy:02d}-{number:02d}.pdf"
        data = fetch(url)
        if not data:
            continue
        try:
            text = pdf_text(data)
        except Exception:  # not a PDF this reader can open: not one of ours
            continue
        flat = _flat(text)  # phrases break across lines in the PDF text
        if "inflation" not in found and re.search(rf"SECTION \d+\. {year} ADJUSTED ITEMS", flat):
            found["inflation"] = {"url": url, "text": text, "name": f"Rev. Proc. 20{yy:02d}-{number}"}
        elif "hsa" not in found and "Health Savings Accounts" in flat and f"calendar year {year}" in flat:
            found["hsa"] = {"url": url, "text": text, "name": f"Rev. Proc. 20{yy:02d}-{number}"}
        if len(found) == 2:
            break
    return found


# -- the year file -------------------------------------------------------------------------------------------------

def to_json(table: dict) -> str:
    """Integer keys (EITC child counts) become strings in JSON; tax_data's loader turns them back."""
    return json.dumps(table, indent=2, default=str) + "\n"


def write_year(table: dict, directory: Path = YEARS_DIR) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{table['year']}.json"
    path.write_text(to_json(table), encoding="utf-8")
    return path


def report_markdown(report: dict, table: dict) -> str:
    lines = [f"## Tax year {report['year']} figures", "", f"Built on {report['built_on']}. Source: {table['source']}.", ""]
    if report["problems"]:
        lines += ["### Problems (the file was not written)", ""] + [f"- {p}" for p in report["problems"]] + [""]
    if report["failed"]:
        lines += ["### Could not read (kept from the year before; check by hand)", ""]
        lines += [f"- `{k}`: {v}" for k, v in report["failed"].items()] + [""]
    lines += ["### Read from the IRS", ""] + [f"- `{k}`: {v}" for k, v in report["extracted"].items()] + [""]
    if report["statutory"]:
        lines += ["### Set by the Code", ""] + [f"- `{k}`: {v}" for k, v in report["statutory"].items()] + [""]
    if report["entered"]:
        lines += ["### Entered by a person", ""] + [f"- `{k}`: {v}" for k, v in report["entered"].items()] + [""]
    if report["carried_forward"]:
        lines += ["### Carried forward: check before merging", ""]
        lines += [f"- `{k}`: {v}" for k, v in report["carried_forward"].items()] + [""]
    if report["warnings"]:
        lines += ["### Changes worth a look", ""] + [f"- {w}" for w in report["warnings"]] + [""]
    return "\n".join(lines)


def next_tax_year(today: date | None = None) -> int:
    """The newest year the IRS could have published: next year's figures appear in the autumn."""
    today = today or date.today()
    return today.year + 1 if today.month >= 10 else today.year


def update(year: int | None = None, *, write: bool = False, force: bool = False, inflation_url: str | None = None,
           hsa_url: str | None = None, overrides: dict | None = None, fetch=_get) -> dict:
    """Find, read, check and (with write=True and no problems) save a tax year. Returns
    {"status": "current" | "not_published" | "problems" | "built" | "written", ...}. A year the app already has is
    left alone unless force=True (to rebuild a data file after the IRS corrects a document); a year written by hand
    in tax_data.py is never rebuilt."""
    year = year or next_tax_year()
    if year in td.TAX_YEAR_DATA and year not in td.FILE_YEARS:
        return {"status": "current", "year": year, "message": f"{year} is already in tax_data.py"}
    if year in td.FILE_YEARS and not force:
        return {"status": "current", "year": year, "message": f"{year} is already in data/tax_years/{year}.json"}
    docs: dict[str, dict] = {}
    for key, url in (("inflation", inflation_url), ("hsa", hsa_url)):
        if url:
            data = fetch(url)
            if not data:
                raise ExtractError(f"{url} was not found")
            docs[key] = {"url": url, "text": pdf_text(data), "name": url.rsplit("/", 1)[-1]}
    if "inflation" not in docs:
        docs = {**discover(year, fetch=fetch), **docs}
    if "inflation" not in docs:
        return {"status": "not_published", "year": year,
                "message": f"the IRS has not published {year} inflation adjustments yet (rp-{(year - 1) % 100:02d}-*.pdf)"}
    inflation, hsa = docs["inflation"], docs.get("hsa")
    table, report = build_year(year, inflation["text"], inflation_source=f"{inflation['name']} ({inflation['url']})",
                               hsa_text=hsa["text"] if hsa else None,
                               hsa_source=f"{hsa['name']} ({hsa['url']})" if hsa else "", overrides=overrides)
    result = {"year": year, "table": table, "report": report, "markdown": report_markdown(report, table)}
    if report["problems"]:
        return {**result, "status": "problems"}
    if write:
        result["path"] = str(write_year(table))
        return {**result, "status": "written"}
    return {**result, "status": "built"}
