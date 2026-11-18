"""Document parser for yoraito-tax. Parses W-2, 1099, K-1, etc. from PDF/CSV."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from .models import Document, DocumentType, IncomeItem


def detect_document_type(text: str) -> DocumentType:
    """Auto-detect document type from text content."""
    text_lower = text.lower()
    if "w-2" in text_lower or "wage and tax statement" in text_lower:
        return DocumentType.W2
    if "1099-int" in text_lower or "interest income" in text_lower:
        return DocumentType.FORM_1099_INT
    if "1099-div" in text_lower or "dividends" in text_lower:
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


def parse_w2(text: str) -> dict:
    """Extract fields from W-2 text."""
    import re
    data = {}
    # Box 1: Wages
    m = re.search(r'(?:box\s*1[^$]*?)\$?([\d,]+\.?\d*)', text, re.IGNORECASE)
    if m:
        data["wages"] = float(m.group(1).replace(",", ""))
    # Box 2: Federal tax withheld
    m = re.search(r'(?:box\s*2[^$]*?)\$?([\d,]+\.?\d*)', text, re.IGNORECASE)
    if m:
        data["federal_withheld"] = float(m.group(1).replace(",", ""))
    # Box 3: Social Security wages
    m = re.search(r'(?:box\s*3|social security wages)[:\s]*\$?([\d,]+\.?\d*)', text, re.IGNORECASE)
    if m:
        data["ss_wages"] = float(m.group(1).replace(",", ""))
    # Box 4: Social Security tax withheld
    m = re.search(r'(?:box\s*4|social security tax)[:\s]*\$?([\d,]+\.?\d*)', text, re.IGNORECASE)
    if m:
        data["ss_withheld"] = float(m.group(1).replace(",", ""))
    # Box 5: Medicare wages
    m = re.search(r'(?:box\s*5|medicare wages)[:\s]*\$?([\d,]+\.?\d*)', text, re.IGNORECASE)
    if m:
        data["medicare_wages"] = float(m.group(1).replace(",", ""))
    # Box 6: Medicare tax withheld
    m = re.search(r'(?:box\s*6|medicare tax)[:\s]*\$?([\d,]+\.?\d*)', text, re.IGNORECASE)
    if m:
        data["medicare_withheld"] = float(m.group(1).replace(",", ""))
    # Box 16: State wages
    m = re.search(r'(?:box\s*16|state wages)[:\s]*\$?([\d,]+\.?\d*)', text, re.IGNORECASE)
    if m:
        data["state_wages"] = float(m.group(1).replace(",", ""))
    # Box 17: State tax withheld
    m = re.search(r'(?:box\s*17|state.*withheld)[:\s]*\$?([\d,]+\.?\d*)', text, re.IGNORECASE)
    if m:
        data["state_withheld"] = float(m.group(1).replace(",", ""))
    # Employer name
    m = re.search(r'(?:employer|company)[:\s]*([A-Za-z0-9 ,.&\'-]+)', text, re.IGNORECASE)
    if m:
        data["employer"] = m.group(1).strip()
    # Employer EIN
    m = re.search(r'(?:ein|employer identification)[:\s]*(\d{2}-?\d{7})', text, re.IGNORECASE)
    if m:
        data["employer_ein"] = m.group(1)
    return data


def parse_1099_int(text: str) -> dict:
    """Extract fields from 1099-INT text."""
    import re
    data = {}
    m = re.search(r'(?:box\s*1[^$]*?)\$?([\d,]+\.?\d*)', text, re.IGNORECASE)
    if m:
        data["interest"] = float(m.group(1).replace(",", ""))
    m = re.search(r'(?:box\s*2|early withdrawal)[:\s]*\$?([\d,]+\.?\d*)', text, re.IGNORECASE)
    if m:
        data["early_withdrawal_penalty"] = float(m.group(1).replace(",", ""))
    m = re.search(r'(?:box\s*3|interest on.*bonds)[:\s]*\$?([\d,]+\.?\d*)', text, re.IGNORECASE)
    if m:
        data["us_bond_interest"] = float(m.group(1).replace(",", ""))
    m = re.search(r'(?:box\s*4[^$]*?)\$?([\d,]+\.?\d*)', text, re.IGNORECASE)
    if m:
        data["federal_withheld"] = float(m.group(1).replace(",", ""))
    m = re.search(r'(?:payer)[:\s]*([A-Za-z0-9 ,.&\'-]+)', text, re.IGNORECASE)
    if m:
        data["payer"] = m.group(1).strip()
    return data


def parse_1099_div(text: str) -> dict:
    """Extract fields from 1099-DIV text."""
    import re
    data = {}
    m = re.search(r'(?:box\s*1a|total.*dividends)[:\s]*\$?([\d,]+\.?\d*)', text, re.IGNORECASE)
    if m:
        data["total_dividends"] = float(m.group(1).replace(",", ""))
    m = re.search(r'(?:box\s*1b|qualified.*dividends)[:\s]*\$?([\d,]+\.?\d*)', text, re.IGNORECASE)
    if m:
        data["qualified_dividends"] = float(m.group(1).replace(",", ""))
    m = re.search(r'(?:box\s*2a|total.*capital gain)[:\s]*\$?([\d,]+\.?\d*)', text, re.IGNORECASE)
    if m:
        data["capital_gain_distributions"] = float(m.group(1).replace(",", ""))
    m = re.search(r'(?:box\s*4[^$]*?)\$?([\d,]+\.?\d*)', text, re.IGNORECASE)
    if m:
        data["federal_withheld"] = float(m.group(1).replace(",", ""))
    return data


def parse_pdf(path: str) -> tuple[str, dict]:
    """Parse a PDF tax document. Returns (doc_type, extracted_data)."""
    try:
        import pdfplumber
    except ImportError:
        raise ImportError("pdfplumber required. Install: pip install pdfplumber")

    text = ""
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            page_text = page.extract_text() or ""
            text += page_text + "\n"
            # Also try table extraction
            tables = page.extract_tables()
            for table in tables:
                for row in table:
                    text += " ".join(str(c) for c in row if c) + "\n"

    doc_type = detect_document_type(text)

    # Parse based on type
    parsers = {
        DocumentType.W2: parse_w2,
        DocumentType.FORM_1099_INT: parse_1099_int,
        DocumentType.FORM_1099_DIV: parse_1099_div,
    }

    parser = parsers.get(doc_type)
    if parser:
        data = parser(text)
    else:
        data = {"raw_text": text[:5000]}

    data["_document_type"] = doc_type.value
    data["_page_count"] = len(pdfplumber.open(path).pages) if False else 1
    try:
        with pdfplumber.open(path) as pdf:
            data["_page_count"] = len(pdf.pages)
    except Exception:
        pass

    return doc_type, data


def parse_csv(path: str) -> list[dict]:
    """Parse a CSV file (for manual data entry)."""
    rows = []
    with open(path, "r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            rows.append(dict(row))
    return rows
