"""Document parser for yoraito-tax. Parses W-2, 1099, K-1, etc. from PDF/CSV.

Uses a multi-layer extraction approach (no regex):
1. LLM-based extraction (most robust, requires AI)
2. pdfplumber table extraction (structured cells)
3. Simple keyword + amount matching (fallback, no regex)
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .models import Document, DocumentType, IncomeItem
from .llm import get_llm_call


# Known field labels for each document type
W2_FIELDS = {
    "wages": ["wages", "tips", "other compensation", "box 1"],
    "federal_withheld": ["federal income tax withheld", "box 2"],
    "ss_wages": ["social security wages", "box 3"],
    "ss_withheld": ["social security tax withheld", "box 4"],
    "medicare_wages": ["medicare wages", "box 5"],
    "medicare_withheld": ["medicare tax withheld", "box 6"],
    "state_wages": ["state wages", "box 16"],
    "state_withheld": ["state income tax", "state tax withheld", "box 17"],
    "employer": ["employer", "company"],
    "employer_ein": ["employer identification", "ein"],
}

INT_FIELDS = {
    "interest": ["interest income", "box 1"],
    "early_withdrawal_penalty": ["early withdrawal penalty", "box 2"],
    "us_bond_interest": ["interest on u.s. savings bonds", "box 3"],
    "federal_withheld": ["federal income tax withheld", "box 4"],
    "payer": ["payer"],
}

DIV_FIELDS = {
    "total_dividends": ["total ordinary dividends", "box 1a", "total dividends"],
    "qualified_dividends": ["qualified dividends", "box 1b"],
    "capital_gain_distributions": ["total capital gain distributions", "box 2a"],
    "federal_withheld": ["federal income tax withheld", "box 4"],
}

NEC_FIELDS = {
    "nonemployee_compensation": ["nonemployee compensation", "box 1"],
    "federal_withheld": ["federal income tax withheld", "box 4"],
    "payer": ["payer"],
}


def detect_document_type(text: str) -> DocumentType:
    """Auto-detect document type from text content."""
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


def _extract_amounts_from_line(line: str) -> list[float]:
    """Extract dollar amounts from a line of text without regex.

    Prioritizes amounts preceded by $ sign. Falls back to numbers with
    decimal points. Ignores bare integers like box numbers.
    """
    amounts = []
    # First pass: amounts preceded by $
    if "$" in line:
        for part in line.split("$"):
            if part.strip():
                clean = part.strip().split()[0].replace(",", "") if part.strip().split() else ""
                try:
                    val = float(clean)
                    if val not in amounts:
                        amounts.append(val)
                except ValueError:
                    pass
    # Second pass: numbers with decimal points (e.g., 75000.00 without $)
    if not amounts:
        for token in line.split():
            clean = token.strip().replace(",", "").strip()
            if "." in clean:
                try:
                    val = float(clean)
                    if val not in amounts:
                        amounts.append(val)
                except ValueError:
                    pass
    return amounts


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


def _llm_extract(text: str, doc_type: DocumentType) -> dict | None:
    """Use LLM to extract structured fields from document text."""
    llm = get_llm_call()
    if llm is None:
        return None

    field_descriptions = {
        DocumentType.W2: "wages (box 1), federal_withheld (box 2), ss_wages (box 3), ss_withheld (box 4), medicare_wages (box 5), medicare_withheld (box 6), state_wages (box 16), state_withheld (box 17), employer, employer_ein",
        DocumentType.FORM_1099_INT: "interest (box 1), early_withdrawal_penalty (box 2), us_bond_interest (box 3), federal_withheld (box 4), payer",
        DocumentType.FORM_1099_DIV: "total_dividends (box 1a), qualified_dividends (box 1b), capital_gain_distributions (box 2a), federal_withheld (box 4)",
        DocumentType.FORM_1099_NEC: "nonemployee_compensation (box 1), federal_withheld (box 4), payer",
    }

    fields = field_descriptions.get(doc_type, "all relevant fields")
    system = "You are a tax document data extractor. Extract fields from the document text and return ONLY valid JSON. Use null for missing fields. Numbers should be numeric (not strings)."
    prompt = "Extract these fields from this " + doc_type.value + " document: " + fields + "\n\nDocument text:\n" + text[:3000] + "\n\nReturn only a JSON object with the extracted fields. No markdown, no explanation."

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


def _table_extract(text: str, doc_type: DocumentType, tables: list) -> dict:
    """Extract fields from PDF tables."""
    data = {}
    all_cells = []
    for table in tables:
        for row in table:
            if row:
                all_cells.extend([str(c).strip() if c else "" for c in row])

    field_maps = {
        DocumentType.W2: W2_FIELDS,
        DocumentType.FORM_1099_INT: INT_FIELDS,
        DocumentType.FORM_1099_DIV: DIV_FIELDS,
        DocumentType.FORM_1099_NEC: NEC_FIELDS,
    }
    fields = field_maps.get(doc_type, {})

    for field_name, labels in fields.items():
        for i, cell in enumerate(all_cells):
            cell_lower = cell.lower()
            for label in labels:
                if label in cell_lower:
                    amounts = _extract_amounts_from_line(cell)
                    if not amounts and i + 1 < len(all_cells):
                        amounts = _extract_amounts_from_line(all_cells[i + 1])
                    if amounts:
                        data[field_name] = amounts[0]
                        break
            if field_name in data:
                break

    for cell in all_cells:
        cell_lower = cell.lower()
        if "employer:" in cell_lower or "employer name" in cell_lower:
            data["employer"] = cell.split(":")[-1].strip() if ":" in cell else cell.strip()
        if "payer:" in cell_lower or "payer name" in cell_lower:
            data["payer"] = cell.split(":")[-1].strip() if ":" in cell else cell.strip()
        if "ein" in cell_lower:
            for token in cell.split():
                if "-" in token and len(token.replace("-", "")) == 9:
                    data["employer_ein"] = token
                    break

    return data


def _keyword_extract(text: str, doc_type: DocumentType) -> dict:
    """Fallback: extract fields using simple keyword matching (no regex)."""
    data = {}
    lines = text.split("\n")

    field_maps = {
        DocumentType.W2: W2_FIELDS,
        DocumentType.FORM_1099_INT: INT_FIELDS,
        DocumentType.FORM_1099_DIV: DIV_FIELDS,
        DocumentType.FORM_1099_NEC: NEC_FIELDS,
    }
    fields = field_maps.get(doc_type, {})

    for field_name, labels in fields.items():
        for line in lines:
            line_lower = line.lower()
            for label in labels:
                if label in line_lower:
                    amounts = _extract_amounts_from_line(line)
                    if amounts:
                        data[field_name] = amounts[0]
                        break
            if field_name in data:
                break

    for line in lines:
        line_lower = line.lower()
        if "employer:" in line_lower:
            data["employer"] = line.split(":")[-1].strip()
        if "payer:" in line_lower:
            data["payer"] = line.split(":")[-1].strip()
        if "ein" in line_lower:
            for token in line.split():
                if "-" in token and len(token.replace("-", "")) == 9:
                    data["employer_ein"] = token

    return data


def _extract_with_fallback(text: str, doc_type: DocumentType, tables: list = None) -> dict:
    """Try LLM extraction first, then table, then keyword."""
    # Layer 1: LLM (most robust)
    result = _llm_extract(text, doc_type)
    if result and len(result) >= 2:
        return result

    # Layer 2: Table extraction
    if tables:
        result = _table_extract(text, doc_type, tables)
        if result and len(result) >= 2:
            return result

    # Layer 3: Keyword matching (no regex)
    result = _keyword_extract(text, doc_type)
    return result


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

    doc_type = detect_document_type(text)

    parsers = {
        DocumentType.W2: lambda t: _extract_with_fallback(t, DocumentType.W2, tables),
        DocumentType.FORM_1099_INT: lambda t: _extract_with_fallback(t, DocumentType.FORM_1099_INT, tables),
        DocumentType.FORM_1099_DIV: lambda t: _extract_with_fallback(t, DocumentType.FORM_1099_DIV, tables),
        DocumentType.FORM_1099_NEC: lambda t: _extract_with_fallback(t, DocumentType.FORM_1099_NEC, tables),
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
