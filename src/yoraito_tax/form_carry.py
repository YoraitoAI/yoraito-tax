"""Carry the IRS form field maps in forms.py to a new tax year's PDFs.

The IRS renames and moves fillable fields from one year to the next, so the 2025 map (line -> field name) cannot be
used on the 2026 file as it is. This module finds, for every field the 2025 map uses, the field in the new year's PDF
that sits beside the same printed line number, and checks that the words printed on that row did not change. A
field without a line number (name, SSN, table cells) is matched by position.

`carry(year)` writes data/irs/field_map_<year>.json: for each form whose every field matched, the old -> new field
names. Forms with any field that did not match cleanly are left out, listed with the reason, and stay unavailable for
that year (the return then falls back to the summary PDF). forms.py loads the file at import.

Run it with `yoraito-tax tax-data --carry-forms 2026` after putting the IRS's PDFs in data/irs as <file>_<year>.pdf
(or point --forms-dir at a folder holding them). A renumbered form (the 2026 Form 1040, Schedule 2, Form 8959) is mapped by hand in forms.py.
"""

from __future__ import annotations

import difflib
import json
import re
from pathlib import Path

IRS_DIR = Path(__file__).parent / "data" / "irs"
BASE_YEAR = 2025
_LINE = re.compile(r"^(\d{1,2}[a-z]?)$")
_NEAR = 6.0          # points: a field this close to where it was is the same field
_FAR = 40.0          # points: beyond this, position alone is not enough
_SAME_WORDS = 0.75   # row wording similarity needed to accept a match

# Lines a person compared on both years' forms. REVIEWED: same line, the wording only reads differently (or the text
# extraction is noisy), so the line-number match is accepted. DROPPED: the line no longer exists; it is left out of
# the new year's map (the app must never fill it). Keyed by year, then form.
REVIEWED = {2026: {
    "schedule_8812": {"22": "same wording; row text extraction picks up the line above"},
    "schedule_1": {"14": "now 'Armed Forces and the intelligence community'; same line"},
    "form_8960": {"6": "CFCs and PFICs now spelled out; same line"},
    "form_8962": {"27": "now also says 'and on Schedule 2, line 1a' (the repayment limit is gone); same line"},
}}
DROPPED = {2026: {
    "schedule_3": {"5b": "Reserved for future use: the § 25C energy efficient home improvement credit ended after 2025"},
    "form_8962": {"28": "Reserved for future use: no repayment limitation from 2026 (P.L. 119-21 § 71305)",
                  "29": "Reserved for future use: line 27 goes to Schedule 2 line 1a"},
}}


def _tokens(page) -> list[tuple[float, float, str]]:
    toks: list[tuple[float, float, str]] = []

    def visit(text, cm, tm, _font, size):
        if not text.strip():
            return
        x = tm[4] * cm[0] + cm[4]
        y = tm[5] * cm[3] + cm[5]
        for m in re.finditer(r"\S+", text):
            toks.append((x + m.start() * (size or 8) * 0.5 * abs(cm[0] or 1), y, m.group()))

    page.extract_text(visitor_text=visit)
    return toks


def _full_name(annot) -> str:
    parts, node = [], annot
    while node is not None:
        if "/T" in node:
            parts.append(str(node["/T"]))
        parent = node.get("/Parent")
        node = parent.get_object() if parent is not None else None
    return ".".join(reversed(parts))


def _field_type(annot) -> str:
    node = annot
    while node is not None:
        if "/FT" in node:
            return str(node["/FT"])
        parent = node.get("/Parent")
        node = parent.get_object() if parent is not None else None
    return ""


def _states(annot) -> tuple[str, ...]:
    try:
        return tuple(sorted(str(k) for k in annot["/AP"]["/N"].keys() if str(k) != "/Off"))
    except (KeyError, TypeError, AttributeError):
        return ()


def read_fields(path) -> dict[str, dict]:
    """Every widget in the PDF: page, rectangle, field type, check-box states, printed line number and row words."""
    from pypdf import PdfReader

    out: dict[str, dict] = {}
    for page_no, page in enumerate(PdfReader(str(path)).pages):
        toks = _tokens(page)
        for ref in page.get("/Annots") or []:
            annot = ref.get_object()
            if annot.get("/Subtype") != "/Widget":
                continue
            x0, y0, x1, y1 = (float(c) for c in annot["/Rect"])
            label, best = None, None
            row = []
            for tx, ty, text in toks:
                if not (y0 - 3 <= ty <= y1) or tx > x0 + 2:
                    continue
                row.append((tx, text))
                m = _LINE.match(text.rstrip("."))
                if m:
                    score = (x0 - tx) + 20 * abs(ty - (y0 + 2))
                    if best is None or score < best:
                        best, label = score, m.group(1)
            words = " ".join(t for _, t in sorted(row) if not _LINE.match(t.rstrip(".")))
            name = _full_name(annot)
            entry = {"page": page_no, "rect": (x0, y0, x1, y1), "type": _field_type(annot), "label": label,
                     "words": re.sub(r"[^a-z0-9 ]", "", words.lower())[-160:], "states": _states(annot)}
            out.setdefault(name, entry)     # a radio group has several widgets: keep the first
    return out


def _centre(rect) -> tuple[float, float]:
    return (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2


def _distance(a, b) -> float:
    (ax, ay), (bx, by) = _centre(a), _centre(b)
    return ((ax - bx) ** 2 + (ay - by) ** 2) ** 0.5


def _similar(a: str, b: str) -> float:
    if not a and not b:
        return 1.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def match_field(old: dict, new_fields: dict[str, dict], taken: set[str], reviewed: dict | None = None) -> tuple[str | None, str]:
    """The new field for one old field, and why (or why not). reviewed: line -> note for lines checked by a person."""
    pool = {n: f for n, f in new_fields.items() if n not in taken and f["type"] == old["type"]
            and (not old["states"] or f["states"] == old["states"])}
    if old["label"]:
        same_label = {n: f for n, f in pool.items() if f["label"] == old["label"]}
        if same_label:
            name = min(same_label, key=lambda n: (same_label[n]["page"] != old["page"],
                                                  abs(_centre(same_label[n]["rect"])[0] - _centre(old["rect"])[0])))
            words = _similar(old["words"], same_label[name]["words"])
            if words < _SAME_WORDS and old["label"] in (reviewed or {}):
                return name, f"line {old['label']} (reviewed: {reviewed[old['label']]})"
            if words < _SAME_WORDS:
                return None, f"line {old['label']} wording changed ({words:.2f})"
            return name, f"line {old['label']}"
        return None, f"line {old['label']} not found"
    same_page = {n: f for n, f in pool.items() if f["page"] == old["page"]}
    if not same_page:
        return None, "no field of this type on the page"
    name = min(same_page, key=lambda n: _distance(same_page[n]["rect"], old["rect"]))
    dist = _distance(same_page[name]["rect"], old["rect"])
    if dist <= _NEAR:
        return name, f"same position ({dist:.1f}pt)"
    if dist <= _FAR and _similar(old["words"], same_page[name]["words"]) >= _SAME_WORDS:
        return name, f"moved {dist:.0f}pt, same wording"
    return None, f"nearest field is {dist:.0f}pt away"


def _strings(obj) -> list[str]:
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, dict):
        return [s for v in obj.values() for s in _strings(v)]
    if isinstance(obj, (list, tuple)):
        return [s for v in obj for s in _strings(v)]
    return []


def base_maps() -> dict[str, dict]:
    """Each form in forms.py: its BASE_YEAR file, the root of its names and every field name its maps use."""
    from . import forms

    out = {"form_1040": {"file": forms.FORM_FILES[BASE_YEAR], "root": forms._ROOT,
                         "fields": sorted(set(_strings([forms.LINE_FIELDS[BASE_YEAR], forms.HEADER_FIELDS[BASE_YEAR],
                                                         forms.CHECKBOXES[BASE_YEAR],
                                                         forms.DEPENDENT_FIELDS[BASE_YEAR]])))}}
    for kind, years in forms.SCHEDULE_FIELDS.items():
        if BASE_YEAR in years and BASE_YEAR in forms.SCHEDULE_FILES.get(kind, {}):
            out[kind] = {"file": forms.SCHEDULE_FILES[kind][BASE_YEAR], "root": forms.SCHEDULE_ROOTS[kind],
                         "fields": sorted(set(_strings(years[BASE_YEAR])))}
    return out


def new_file_name(base_file: str, year: int) -> str:
    return base_file.replace(f"_{BASE_YEAR}.pdf", f"_{year}.pdf")


def _printed_year(path) -> int | None:
    from pypdf import PdfReader

    text = (PdfReader(str(path)).pages[0].extract_text() or "")[:800]
    # Not \b: PDF text extraction can run the year into the next word ("Form 8949 2025Sales").
    years = [int(y) for y in re.findall(r"(?<!\d)(20[2-9]\d)(?!\d)", text)]
    return max(years) if years else None


def carry_form(base_path, new_path, root: str, names: list[str], reviewed: dict | None = None,
               dropped: dict | None = None) -> dict:
    old_fields, new_fields = read_fields(base_path), read_fields(new_path)
    renames, problems, taken, gone = {}, [], set(), []
    dropped = dropped or {}
    # labelled fields first, so position matching cannot take a field another line needs
    for name in sorted(names, key=lambda n: old_fields.get(root + n, {}).get("label") is None):
        old = old_fields.get(root + name)
        if old is None:
            problems.append(f"{name}: not in the {BASE_YEAR} file")
            continue
        if old["label"] in dropped:
            gone.append(name)
            continue
        new, why = match_field(old, new_fields, taken, reviewed)
        if new is None:
            problems.append(f"{name}: {why}")
            continue
        if not new.startswith(root):
            problems.append(f"{name}: matched {new}, outside {root}")
            continue
        taken.add(new)
        renames[name] = new[len(root):]
    return {"renames": renames, "problems": problems, "dropped": gone}


def carry(year: int, irs_dir: Path | None = None, write: bool = True, out_dir: Path | None = None) -> dict:
    """Carry every form's map to `year`, reading the PDFs in irs_dir and writing the map to out_dir (default irs_dir).
    Returns {"forms": {kind: {"file", "renames"}}, "skipped": {kind: [reasons]}}."""
    irs_dir = Path(irs_dir or IRS_DIR)
    from . import forms

    result: dict = {"year": year, "base_year": BASE_YEAR, "forms": {}, "skipped": {}, "mapped_in_forms_py": []}
    for kind, spec in base_maps().items():
        hand = year in forms.FORM_FILES if kind == "form_1040" else year in forms._HAND_MAPPED.get(kind, ())
        if hand:      # a renumbered form is mapped by hand in forms.py
            result["mapped_in_forms_py"].append(kind)
            continue
        base_path, new_name = irs_dir / spec["file"], new_file_name(spec["file"], year)
        new_path = irs_dir / new_name
        if not new_path.is_file():
            result["skipped"][kind] = [f"{new_name} is not available"]
            continue
        printed = _printed_year(new_path)
        if printed != year:
            result["skipped"][kind] = [f"{new_name} is the {printed} edition, not {year}"]
            continue
        carried = carry_form(base_path, new_path, spec["root"], spec["fields"],
                             REVIEWED.get(year, {}).get(kind), DROPPED.get(year, {}).get(kind))
        if carried["problems"]:
            result["skipped"][kind] = carried["problems"]
        else:
            result["forms"][kind] = {"file": new_name, "renames": carried["renames"], "dropped": carried["dropped"]}
    if write:
        (Path(out_dir or irs_dir) / f"field_map_{year}.json").write_text(json.dumps(result, indent=1, sort_keys=True) + "\n",
                                                         encoding="utf-8")
    return result


def report_text(result: dict) -> str:
    lines = [f"Form maps carried from {result['base_year']} to {result['year']}:"]
    lines += [f"  forms.py {kind} (mapped by hand)" for kind in result.get("mapped_in_forms_py", [])]
    for kind in sorted(result["forms"]):
        lines.append(f"  ok       {kind} ({result['forms'][kind]['file']})")
    for kind in sorted(result["skipped"]):
        reasons = result["skipped"][kind]
        lines.append(f"  skipped  {kind}: {len(reasons)} field(s)")
        lines.extend(f"             - {r}" for r in reasons[:12])
        if len(reasons) > 12:
            lines.append(f"             ... and {len(reasons) - 12} more")
    return "\n".join(lines)


IRS_PDF_URL = "https://www.irs.gov/pub/irs-pdf/{name}.pdf"


def fetch_forms(year: int, fetch=None, irs_dir: Path | None = None) -> dict:
    """Download from irs.gov each form the app maps but has not bundled for `year`, keep the ones that are that year's
    edition and carry cleanly, and rewrite field_map_<year>.json. irs.gov serves the current edition at a fixed address,
    so a form still on last year's edition (or published only as a draft) is left out until the final one appears.
    Returns the carry result plus "added": the PDFs kept."""
    import tempfile
    import urllib.request

    from . import forms

    def default_fetch(url: str) -> bytes:
        req = urllib.request.Request(url, headers={"User-Agent": "yoraito-tax form updater"})
        with urllib.request.urlopen(req, timeout=60) as response:
            return response.read()

    fetch = fetch or default_fetch
    irs_dir = Path(irs_dir or IRS_DIR)
    added: list[str] = []
    why_not: dict[str, str] = {}
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        for kind, spec in base_maps().items():
            bundled = year in (forms.FORM_FILES if kind == "form_1040" else forms.SCHEDULE_FILES.get(kind, {}))
            name = new_file_name(spec["file"], year)
            if bundled or (irs_dir / name).is_file():
                continue
            url = IRS_PDF_URL.format(name=spec["file"].replace(f"_{BASE_YEAR}.pdf", ""))
            try:
                data = fetch(url)
            except OSError as error:
                why_not[kind] = f"could not download {url}: {error}"
                continue
            if not data.startswith(b"%PDF"):
                why_not[kind] = f"{url} is not a PDF"
                continue
            (tmp_dir / name).write_bytes(data)
            printed = _printed_year(tmp_dir / name)
            if printed == year:
                (irs_dir / name).write_bytes(data)
                added.append(name)
            else:
                why_not[kind] = f"irs.gov still serves the {printed} edition (not yet {year})"
    result = carry(year, irs_dir=irs_dir)
    for kind, reason in why_not.items():
        if kind in result["skipped"]:
            result["skipped"][kind] = [reason]
    kept = {spec["file"] for spec in result["forms"].values()}
    for name in list(added):
        if name not in kept:            # the right edition, but its lines changed: it needs a hand map in forms.py
            (irs_dir / name).unlink()
            added.remove(name)
    result["added"] = added
    return result
