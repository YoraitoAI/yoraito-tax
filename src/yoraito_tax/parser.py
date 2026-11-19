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
    lines = text.split("\n")
    # Look for $ amounts on lines containing box numbers
    for line in lines:
        ll = line.lower()
        # Find dollar amounts in this line
        amounts = re.findall(r'\$([\d,]+\.\d{2})', line)
        if "box 1" in ll and "wage" in ll and amounts:
            data["wages"] = float(amounts[0].replace(",", ""))
        if "box 2" in ll and "federal" in ll and amounts:
            data["federal_withheld"] = float(amounts[0].replace(",", ""))
        if "box 3" in ll and "social security wage" in ll and amounts:
            data["ss_wages"] = float(amounts[0].replace(",", ""))
        if "box 4" in ll and "social security tax" in ll and amounts:
            data["ss_withheld"] = float(amounts[0].replace(",", ""))
        if "box 5" in ll and "medicare wage" in ll and amounts:
            data["medicare_wages"] = float(amounts[0].replace(",", ""))
        if "box 6" in ll and "medicare tax" in ll and amounts:
            data["medicare_withheld"] = float(amounts[0].replace(",", ""))
        if "box 16" in ll and "state wage" in ll and amounts:
            data["state_wages"] = float(amounts[0].replace(",", ""))
        if "box 17" in ll and "state" in ll and "tax" in ll and amounts:
            data["state_withheld"] = float(amounts[0].replace(",", ""))
    # Employer name
    for line in lines:
        if "employer:" in line.lower():
            data["employer"] = line.split(":", 1)[-1].strip()
        m = re.search(r'(?:ein|employer identification)[:\s]*(\d{2}-?\d{7})', line, re.IGNORECASE)
        if m:
            data["employer_ein"] = m.group(1)
    return data


def parse_1099_int(text: str) -> dict:
    """Extract fields from 1099-INT text."""
    import re
    data = {}
    lines = text.split("\n")
    for line in lines:
        ll = line.lower()
        amounts = re.findall(r'\$([\d,]+\.\d{2})', line)
        if "box 1" in ll and "interest" in ll and amounts:
            data["interest"] = float(amounts[0].replace(",", ""))
        if "box 2" in ll and "early withdrawal" in ll and amounts:
            data["early_withdrawal_penalty"] = float(amounts[0].replace(",", ""))
        if "box 3" in ll and "bonds" in ll and amounts:
            data["us_bond_interest"] = float(amounts[0].replace(",", ""))
        if "box 4" in ll and "federal" in ll and amounts:
            data["federal_withheld"] = float(amounts[0].replace(",", ""))
    for line in lines:
        if "payer:" in line.lower():
            data["payer"] = line.split(":", 1)[-1].strip()
    return data


def parse_1099_div(text: str) -> dict:
    """Extract fields from 1099-DIV text."""
    import re
    data = {}
    lines = text.split("\n")
    for line in lines:
        ll = line.lower()
        amounts = re.findall(r'\$([\d,]+\.\d{2})', line)
        if "box 1a" in ll and ("ordinary" in ll or "total" in ll or "dividend" in ll) and amounts:
            data["total_dividends"] = float(amounts[0].replace(",", ""))
        if "box 1b" in ll and "qualified" in ll and amounts:
            data["qualified_dividends"] = float(amounts[0].replace(",", ""))
        if "box 2a" in ll and "capital gain" in ll and amounts:
            data["capital_gain_distributions"] = float(amounts[0].replace(",", ""))
        if "box 4" in ll and "federal" in ll and amounts:
            data["federal_withheld"] = float(amounts[0].replace(",", ""))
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
