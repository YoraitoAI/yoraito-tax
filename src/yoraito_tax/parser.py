"""Document parser for yoraito-tax. Parses W-2, 1099, K-1, etc. from PDF/CSV.

Extraction strategy (no regex, no keyword matching):
1. LLM-based extraction (primary) - AI understands document structure
2. AcroForm field extraction (secondary) - structured PDF form fields
3. Table structure extraction (tertiary) - pdfplumber table cells

Keyword matching and regex have been removed because they are brittle.
If no LLM is available and the PDF has no form fields, extraction is best-effort.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .models import Document, DocumentType, IncomeItem
from .llm import get_llm_call


def detect_document_type(text: str) -> DocumentType:
    """Auto-detect document type from text content.

    Uses simple substring checks (not regex) on well-known form titles.
    This is the one place where keyword matching is acceptable because
    form titles are standardized by the IRS.
    """
    text_lower = text.lower()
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
    if "1099-g" in text_lower or "unemployment" in text_lower:
        return DocumentType.FORM_1099_G
    if "1099-r" in text_lower or "distributions from pensions" in text_lower:
        return DocumentType.FORM_1099_R
    if "1098" in text_lower and "mortgage" in text_lower:
        return DocumentType.FORM_1098
    if "1098-e" in text_lower or "student loan" in text_lower:
        return DocumentType.FORM_1098_E
    if "k-1" in text_lower or "schedule k-1" in text_lower:
        return DocumentType.K1
    return DocumentType.OTHER


def _extract_text_from_pdf(path: str) -> str:
    """Extract raw text from PDF using pdfplumber."""
    try:
        import pdfplumber
    except ImportError:
        raise ImportError("pdfplumber required. Install: pip install pdfplumber")

    text = ""
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            page_text = page.extract_text() or ""
            text += page_text + "\n"
            tables = page.extract_tables()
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
            page_tables = page.extract_tables()
            if page_tables:
                tables.extend(page_tables)
    return tables


def _extract_acroform_fields(path: str) -> dict:
    """Extract AcroForm fields from PDF (structured data, no parsing needed).

    Real IRS forms downloaded from irs.gov have named form fields.
    This is the most reliable non-LLM extraction method.
    """
    try:
        from PyPDF2 import PdfReader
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


def parse_pdf(path: str) -> tuple:
    """Parse a PDF tax document. Returns (doc_type, extracted_data)."""
    try:
        import pdfplumber
    except ImportError:
        raise ImportError("pdfplumber required. Install: pip install pdfplumber")

    text = _extract_text_from_pdf(path)
    tables = _extract_tables_from_pdf(path)
    acroform = _extract_acroform_fields(path)

    doc_type = detect_document_type(text)

    parsers = {
        DocumentType.W2: lambda t: _extract_with_fallback(t, DocumentType.W2, tables, acroform),
        DocumentType.FORM_1099_INT: lambda t: _extract_with_fallback(t, DocumentType.FORM_1099_INT, tables, acroform),
        DocumentType.FORM_1099_DIV: lambda t: _extract_with_fallback(t, DocumentType.FORM_1099_DIV, tables, acroform),
        DocumentType.FORM_1099_NEC: lambda t: _extract_with_fallback(t, DocumentType.FORM_1099_NEC, tables, acroform),
    }

    parser = parsers.get(doc_type)
    if parser:
        data = parser(text)
    else:
        data = {"raw_text": text[:5000]}

    data["_document_type"] = doc_type.value
    try:
        with pdfplumber.open(path) as pdf:
            data["_page_count"] = len(pdf.pages)
    except Exception:
        data["_page_count"] = 1

    # If extraction failed and LLM is available, try harder
    if not data or len([k for k in data if not k.startswith("_")]) < 2:
        llm_result = _llm_extract(text, doc_type)
        if llm_result:
            data.update(llm_result)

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
