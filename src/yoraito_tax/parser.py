"""Document parser for yoraito-tax. Parses W-2, 1099, K-1, etc. from PDF/CSV.

parse_pdf (the ingest path) takes values without a model first: the amount printed under each IRS box label, from
the page text or from the values typed into a fillable PDF (extract.extract_boxes), each with the label and number as
its quote. A model is asked only for what the boxes did not give, on the whole text in chunks, redacted when the model
is not local; its values are proposals (`_proposed`), kept only when their quote is in the document, and they reach a
return only when a person confirms them. Table cells and unnamed form fields are proposals too.

parse_w2, parse_1099_int, parse_1099_div and parse_1099_nec are text helpers outside the ingest path; their values are
not checked against the document.
"""

from __future__ import annotations

import json
import re

from .models import DocumentType
from .llm import get_llm_call
from .extract import readable


def detect_document_type(text: str) -> DocumentType:
    """Auto-detect document type from text content.

    Uses simple substring checks (not regex) on well-known form titles.
    This is the one place where keyword matching is acceptable because
    form titles are standardized by the IRS.
    """
    text_lower = text.lower()
    # Form titles only: a W-2 that mentions unemployment or a student loan is still a W-2
    if "ssa-1099" in text_lower or "social security benefit statement" in text_lower:
        return DocumentType.SSA_1099
    if "schedule k-1" in text_lower:          # before the 1099s: a K-1 prints "Interest income" (box 5)
        return DocumentType.K1
    if "1099-b" in text_lower or "proceeds from broker" in text_lower:
        return DocumentType.FORM_1099_B
    if "1098-t" in text_lower or "tuition statement" in text_lower:
        return DocumentType.FORM_1098_T
    if "1099-int" in text_lower:
        return DocumentType.FORM_1099_INT
    if "1099-div" in text_lower:
        return DocumentType.FORM_1099_DIV
    if "1099-nec" in text_lower:
        return DocumentType.FORM_1099_NEC
    if "w-2" in text_lower or "wage and tax statement" in text_lower:
        return DocumentType.W2
    if "1099-int" in text_lower or "interest income" in text_lower:
        return DocumentType.FORM_1099_INT
    if "1099-div" in text_lower or "dividends and distributions" in text_lower:
        return DocumentType.FORM_1099_DIV
    if "1099-nec" in text_lower or "nonemployee compensation" in text_lower:
        return DocumentType.FORM_1099_NEC
    if "1099-misc" in text_lower:
        return DocumentType.FORM_1099_MISC
    if "1099-g" in text_lower or "certain government payments" in text_lower:
        return DocumentType.FORM_1099_G
    if "1099-r" in text_lower or "distributions from pensions" in text_lower:
        return DocumentType.FORM_1099_R
    if "1098-e" in text_lower or "student loan interest statement" in text_lower:
        return DocumentType.FORM_1098_E
    if "1098" in text_lower and "mortgage" in text_lower:
        return DocumentType.FORM_1098
    if "k-1" in text_lower or "schedule k-1" in text_lower:
        return DocumentType.K1
    return DocumentType.OTHER


def _ticked_term(path: str) -> str | None:
    """Form 1099-B box 2 on a fillable form: "short" or "long" when exactly one of the "Short-term gain or loss" /
    "Long-term gain or loss" checkboxes is ticked (the checkbox sits on the label's line, to its right)."""
    try:
        import pdfplumber
        from pypdf import PdfReader
        reader = PdfReader(path)
        found = set()
        with pdfplumber.open(path) as pdf:
            for page, plumbed in zip(reader.pages, pdf.pages):
                height = float(page.mediabox.height)
                words = readable(plumbed).extract_words()
                for annot in page.get("/Annots") or []:
                    a = annot.get_object()
                    state = a.get("/AS")
                    if a.get("/Subtype") != "/Widget" or state in (None, "/Off"):
                        continue
                    x0, _, _, y1 = (float(v) for v in a["/Rect"])
                    top = height - y1
                    left = [w for w in words if abs(w["top"] - top) <= 5 and x0 - 120 <= w["x0"] < x0]
                    for w in left:
                        text = w["text"].lower()
                        if text.startswith("short-term"):
                            found.add("short")
                        elif text.startswith("long-term"):
                            found.add("long")
        return found.pop() if len(found) == 1 else None
    except Exception:
        return None


def _extract_text_from_pdf(path: str) -> str:
    """Extract raw text from PDF using pdfplumber."""
    try:
        import pdfplumber
    except ImportError:
        raise ImportError("pdfplumber required. Install: pip install pdfplumber")

    from .extract import page_unreadable
    text = ""
    with pdfplumber.open(path) as pdf:
        for index, page in enumerate(pdf.pages):
            page_text = readable(page).extract_text() or ""
            text += page_text + "\n"
            if page_unreadable(page):                      # what OCR reads there (nothing without Tesseract)
                from .ocr import page_text as ocr_text, page_words
                words = page_words(path, index)
                if words:
                    text += ocr_text(words) + "\n"
            tables = readable(page).extract_tables()
            for table in tables:
                for row in table:
                    if row:
                        text += " | ".join(str(c).strip() if c else "" for c in row) + "\n"
    return text


def _extract_tables_from_pdf(path: str) -> list:
    """Extract tables from PDF using pdfplumber."""
    try:
        import pdfplumber
    except ImportError:
        return []
    tables = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            page_tables = readable(page).extract_tables()
            if page_tables:
                tables.extend(page_tables)
    return tables


def _extract_acroform_fields(path: str) -> dict:
    """Extract AcroForm fields from PDF (structured data, no parsing needed).

    Real IRS forms downloaded from irs.gov have named form fields.
    This is the most reliable non-LLM extraction method.
    """
    try:
        from pypdf import PdfReader
        reader = PdfReader(path)
        fields = reader.get_fields()
        if fields:
            return {k: v.get("/V", "") for k, v in fields.items() if v.get("/V")}
    except Exception:
        pass

    result = {}
    try:
        import pdfplumber
        with pdfplumber.open(path) as pdf:
            for page in pdf.pages:
                if hasattr(page, 'annots') and page.annots:
                    for annot in page.annots:
                        if 'T' in annot and 'V' in annot:
                            result[annot['T']] = annot['V']
    except Exception:
        pass
    return result


def _llm_extract(text: str, doc_type: DocumentType) -> dict | None:
    """Use LLM to extract structured fields from document text.

    This is the primary extraction method. The LLM understands document
    structure and can handle any formatting variation.
    """
    llm = get_llm_call()
    if llm is None:
        return None

    system = (
        "You are a tax document data extractor. Extract ALL relevant fields from "
        "the document text and return ONLY valid JSON. Use null for missing fields. "
        "Numbers should be numeric (not strings). Do not include any explanation."
    )
    prompt = (
        "Extract all tax-relevant fields from this " + doc_type.value + " document.\n\n"
        "Document text:\n" + text[:4000] + "\n\n"
        "Return a JSON object with field names as keys and extracted values. "
        "Common fields: wages, federal_withheld, ss_wages, ss_withheld, medicare_wages, "
        "medicare_withheld, state_wages, state_withheld, employer, employer_ein, "
        "interest, early_withdrawal_penalty, us_bond_interest, payer, "
        "total_dividends, qualified_dividends, capital_gain_distributions, "
        "nonemployee_compensation, rents_received, distributions, taxable_amount.\n"
        "Return only JSON, no markdown."
    )

    try:
        result = llm(system, prompt)
        start = result.find("{")
        end = result.rfind("}") + 1
        if start >= 0 and end > start:
            data = json.loads(result[start:end])
            return {k: v for k, v in data.items() if v is not None}
    except (json.JSONDecodeError, Exception):
        pass
    return None


def _acroform_to_standard(fields: dict) -> dict:
    """Map AcroForm field names to standard field names."""
    mapping = {
        "f1_01": "employer", "f1_02": "employer_ein",
        "f2_01": "ssn", "f2_02": "wages",
        "f2_03": "federal_withheld", "f2_04": "ss_wages",
        "f2_05": "ss_withheld", "f2_06": "medicare_wages",
        "f2_07": "medicare_withheld", "f2_16": "state_wages",
        "f2_17": "state_withheld",
    }
    result = {}
    for k, v in fields.items():
        if k in mapping:
            result[mapping[k]] = v
        else:
            try:
                result[k] = float(str(v).replace(",", "").replace("$", ""))
            except (ValueError, TypeError):
                result[k] = v
    return result


def _table_extract(text: str, doc_type: DocumentType, tables: list) -> dict:
    """Extract fields from PDF table structure.

    Uses table cell positions to identify label-value pairs.
    No keyword matching - relies on spatial proximity.
    """
    data = {}
    for table in tables:
        for row in table:
            if not row or len(row) < 2:
                continue
            cells = [str(c).strip() if c else "" for c in row]
            for i in range(len(cells) - 1):
                left = cells[i]
                right = cells[i + 1]
                try:
                    val = float(right.replace("$", "").replace(",", "").strip())
                    if left and val > 0:
                        key = left.lower().strip().replace(" ", "_").replace("-", "")
                        if key and key not in data:
                            data[key] = val
                except ValueError:
                    pass
    return data


def _extract_with_fallback(text: str, doc_type: DocumentType, tables: list = None, acroform: dict = None) -> dict:
    """Try extraction methods in order of reliability.

    1. LLM (most robust, requires AI)
    2. AcroForm fields (structured PDF data)
    3. Table structure (spatial analysis)
    """
    # Layer 1: LLM (primary)
    result = _llm_extract(text, doc_type)
    if result and len(result) >= 2:
        return result

    # Layer 2: AcroForm (structured, no parsing)
    if acroform:
        result = _acroform_to_standard(acroform)
        if result and len(result) >= 2:
            return result

    # Layer 3: Table structure
    if tables:
        result = _table_extract(text, doc_type, tables)
        if result and len(result) >= 2:
            return result

    # If nothing worked, return empty (honest about failure)
    return {}


def parse_w2(text: str) -> dict:
    """Extract fields from W-2 text."""
    return _extract_with_fallback(text, DocumentType.W2)


def parse_1099_int(text: str) -> dict:
    """Extract fields from 1099-INT text."""
    return _extract_with_fallback(text, DocumentType.FORM_1099_INT)


def parse_1099_div(text: str) -> dict:
    """Extract fields from 1099-DIV text."""
    return _extract_with_fallback(text, DocumentType.FORM_1099_DIV)


def parse_1099_nec(text: str) -> dict:
    """Extract fields from 1099-NEC text."""
    return _extract_with_fallback(text, DocumentType.FORM_1099_NEC)


# Where a form states the tax year it is for. A continuous-use form (1099-INT, -DIV, -MISC, -NEC, -G, 1098) prints only
# its revision ("Rev. January 2024") and leaves "For calendar year 20__" for the payer to fill in, so its year is read
# only from that box; revision years and dates elsewhere on a form are never taken as the tax year.
_FORM_YEAR = [
    re.compile(r"Wage and Tax Statement\s*(20\d\d)\b"),                              # W-2
    re.compile(r"[Ff]or calendar year\s*(20\d\d)\b"),                                # K-1, a filled 1099 box
    re.compile(r"[Ff]or calendar year\s*20\s*\|?\s*(\d\d)\b"),                        # "For calendar year 20 25"
    re.compile(r"OMB No\.?\s*[\d-]+\s*\|?\s*(20\d\d)\b"),                           # 1099-R, 1098-E, 1098-T, 1099-B
    re.compile(r"Schedule K-1\s*(?:\(Form \d+\)\s*)?(20\d\d)\b"),                    # K-1
    re.compile(r"BENEFIT STATEMENT\s*\|?\s*(20\d\d)\b"),                               # SSA-1099
    re.compile(r"Benefits Paid in\s*(20\d\d)\b"),                                    # SSA-1099
]


def form_year(text: str) -> int | None:
    """The tax year a form says it is for, or None when it does not say (a continuous-use form left blank)."""
    for pattern in _FORM_YEAR:
        match = pattern.search(text or "")
        if match:
            value = match.group(1)
            return int(value) if len(value) == 4 else 2000 + int(value)
    return None


# Form 1099-R box 7 codes whose distribution is usually not taxable: G and H direct rollovers, Q a qualified Roth
# distribution, 6 a tax-free exchange
ROLLOVER_OR_TAX_FREE = {"G", "H", "Q", "6"}


def reading_warnings(text: str, doc_type: str, boxes: dict, ocr: dict | None = None) -> list[str]:
    """What a person must know before trusting what was read: a text layer that is partly unreadable (values may be
    missing or wrong), what OCR read in its place (ocr: field -> value, proposals only), a W-2 whose tax boxes do not
    fit its wage boxes, and a known form that gave no amount at all (it would add nothing to the return, silently)."""
    from .extract import BOX_LABELS, ID_FIELDS, UNREADABLE_MIN, control_characters
    from .ocr import available
    kind = {"w2": "W-2", "k1": "K-1"}.get(doc_type, doc_type.upper().replace("_", "-"))
    ocr = ocr or {}
    warnings = []
    if ocr:
        warnings.append("Part of this PDF's text cannot be read (its fonts have no map back to letters), so it was read "
                        "from the page image (OCR). OCR can misread a digit: check each value against the paper form, "
                        "then accept it. Nothing read this way counts until you do.")
    elif control_characters(text) >= UNREADABLE_MIN:
        warnings.append("Part of this PDF's text cannot be read (its fonts have no map back to letters), so values may "
                        "be missing or wrong. Check every box against the paper form."
                        + ("" if available() else " Installing Tesseract OCR lets Yoraito read such pages."))
    if doc_type == "w2":
        warnings += _w2_arithmetic({**{f: b["value"] for f, b in boxes.items()}, **ocr})
    amounts = [f for f in list(boxes) + list(ocr) if f in BOX_LABELS.get(doc_type, {}) and f not in ID_FIELDS]
    if doc_type in BOX_LABELS and not amounts:
        warnings.append(f"No amounts could be read from this {kind}. Nothing from it counts in the return until each "
                        "box is entered.")
    return warnings


def _w2_arithmetic(values: dict) -> list[str]:
    """Box 4 is 6.2% of box 3 and box 6 is 1.45% of box 5 (plus 0.9% of the part over $200,000), to within a dollar or
    so of rounding: a box read wrong, by OCR or by hand, usually breaks this."""
    out = []
    def num(f):
        try:
            return float(values[f]) if values.get(f) not in (None, "") else None
        except (TypeError, ValueError):
            return None
    for tax, base, rate, label in (("ss_withheld", "ss_wages", 0.062, "6.2%"), ("medicare_withheld", "medicare_wages", 0.0145, "1.45%")):
        t, b = num(tax), num(base)
        if t is None or not b:
            continue
        expected = b * rate + (max(0.0, b - 200000) * 0.009 if tax == "medicare_withheld" else 0)
        if abs(t - expected) > max(2.0, 0.01 * expected):
            box_t, box_b = ("4", "3") if tax == "ss_withheld" else ("6", "5")
            out.append(f"W-2 box {box_t} ({t:,.2f}) is not {label} of box {box_b} ({b:,.2f}, which gives {expected:,.2f}). "
                       f"One of them may be misread: check both against the form.")
    return out


def parse_pdf(path: str, names: list[str] | None = None) -> tuple:
    """Parse a PDF tax document. Returns (doc_type, extracted_data).

    extracted_data holds the values found under the IRS box labels (field -> value), `_sources` (field -> label and
    number as printed, page, method) and, for what the boxes did not give, `_proposed` (field -> value, quote, method):
    a model's quoted proposals, table cells or unnamed form fields, which count only once a person confirms them.
    names (the taxpayer's, the employer's) are redacted before any text goes to a model that is not local.
    """
    from .extract import BOX_LABELS, ID_FIELDS, extract_boxes, model_proposals
    from .llm import llm_is_local
    try:
        import pdfplumber
    except ImportError:
        raise ImportError("pdfplumber required. Install: pip install pdfplumber")

    text = _extract_text_from_pdf(path)
    doc_type = detect_document_type(text)
    boxes = extract_boxes(path, doc_type.value)
    # Values read by OCR are proposals: they count only once a person checks and accepts them
    ocr_read = {f: b for f, b in boxes.items() if b.get("method") == "ocr"}
    boxes = {f: b for f, b in boxes.items() if f not in ocr_read}
    data: dict = {field: found["value"] for field, found in boxes.items()}
    data["_sources"] = boxes
    year = form_year(text)
    if year is not None:
        data["_form_year"] = year  # checked against the return's year (assistant.checks)
    proposed: dict = {f: {"value": b["value"], "quote": b["quote"], "method": "ocr", "page": b["page"]}
                      for f, b in ocr_read.items()}
    # Ask a model only for boxes whose label is not on the page (a scan, another layout): a box whose label is printed
    # and has no value is empty, as most W-2 boxes 7 to 14 are
    from .extract import _tokens
    printed = " " + " ".join(_tokens(text)) + " "
    wanted = [f for f, label in BOX_LABELS.get(doc_type.value, {}).items()
              if f not in boxes and f not in proposed and f not in ID_FIELDS and f" {' '.join(_tokens(label))} " not in printed]
    if wanted or doc_type.value not in BOX_LABELS:
        llm = get_llm_call()
        if llm is not None:
            result = model_proposals(text, doc_type.value, llm, llm_is_local(), names, wanted or None)
            proposed.update({f: {**p, "method": "model"} for f, p in result["proposed"].items() if f not in boxes and f not in proposed})
            data["_model"] = {"chunks": result["chunks"], "redacted": result["redacted"], "rejected": result["rejected"]}
        for field, value in _table_extract(text, doc_type, _extract_tables_from_pdf(path)).items():
            proposed.setdefault(field, {"value": value, "quote": field.replace("_", " "), "method": "table"})
        # Only fields this document type has, with a value: an IRS form's raw field names
        # ("topmostSubform[0].CopyA[0]...") and checkbox states ("/Off") are not proposals
        from .extract import BOX_LABELS
        known = set(BOX_LABELS.get(doc_type.value, {})) | {"employer", "employer_ein", "ssn"}
        for field, value in _acroform_to_standard(_extract_acroform_fields(path)).items():
            if field not in known or str(value).startswith("/") or value in ("", None):
                continue
            if field not in boxes:
                proposed.setdefault(field, {"value": value, "quote": f"form field {field}", "method": "form_field_name"})
    if doc_type.value == "1099_b":
        # Box 2: the term. A statement with only short-term or only long-term sections says which; otherwise a person
        # has to say, and no gain is entered until then.
        lower = text.lower().replace("-", " ")
        terms = [t for t in ("short", "long") if f"{t} term" in lower]
        if len(terms) == 1:
            data["_term"] = terms[0]
        else:
            # The official Form 1099-B prints both, with a checkbox after each: the ticked one says
            ticked = _ticked_term(path)
            if ticked:
                data["_term"] = ticked
    if doc_type.value == "1099_r" and "gross_distribution" in boxes and "taxable_amount" not in boxes \
            and not set(str(data.get("distribution_code", ""))) & ROLLOVER_OR_TAX_FREE:
        # Box 2a blank: the payer did not figure the taxable part. With no after-tax money in the plan all of box 1 is
        # taxable; with some, the Simplified Method gives less. Either way a person decides, so it is only a proposal.
        proposed.setdefault("taxable_amount", {"value": boxes["gross_distribution"]["value"],
                                               "quote": boxes["gross_distribution"]["quote"],
                                               "method": "box 1, as box 2a is blank"})
    warnings = reading_warnings(text, doc_type.value, boxes, {f: b["value"] for f, b in ocr_read.items()})
    if warnings:
        data["_warnings"] = warnings
    if proposed:
        data["_proposed"] = proposed
    # SSNs never reach the store in clear text: the preview and the proposals' quotes are redacted (names stay)
    from .extract import redact
    for p in proposed.values():
        p["quote"] = redact(p["quote"])
    if doc_type.value not in BOX_LABELS:
        data["raw_text"] = redact(text[:5000])
        if len(text) > 5000:
            data["_raw_text_chars"] = len(text)            # raw_text is a preview; the model saw all of it
    data["_document_type"] = doc_type.value
    try:
        with pdfplumber.open(path) as pdf:
            data["_page_count"] = len(pdf.pages)
    except Exception:
        data["_page_count"] = 1
    return doc_type, data


def parse_csv(path: str) -> list:
    """Parse a CSV file (for manual data entry)."""
    import csv
    rows = []
    with open(path, "r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            rows.append(dict(row))
    return rows
