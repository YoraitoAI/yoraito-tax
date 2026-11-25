"""Batch document ingestion for yoraito-tax."""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from yoraito_tax.parser import parse_pdf
from yoraito_tax.models import Document, IncomeItem
from yoraito_tax.storage import TaxStore


def ingest_batch(file_paths: list[str], taxpayer_id: str, year: int) -> list[dict]:
    """Ingest multiple documents at once.

    Returns list of results with doc_id, type, extracted data, and any errors.
    """
    store = TaxStore()
    results = []

    # Ensure tax year exists
    years = store.conn.execute("SELECT id FROM tax_years WHERE year = ?", [year]).fetchone()
    if years:
        year_id = years[0]
    else:
        year_id = str(uuid.uuid4())[:8]
        store.conn.execute("INSERT INTO tax_years (id, year, status, created_at) VALUES (?, ?, ?, ?)",
                           [year_id, year, "draft", datetime.now().isoformat()])

    for fp in file_paths:
        try:
            doc_type, data = parse_pdf(fp)
            doc = Document(
                id=str(uuid.uuid4())[:8],
                taxpayer_id=taxpayer_id,
                tax_year_id=year_id,
                type=doc_type,
                file_path=fp,
                extracted_data=data,
                uploaded_at=datetime.now().isoformat(),
            )
            store.save_document(doc)

            # Create income items from extracted data
            returns = store.conn.execute(
                "SELECT id FROM tax_returns WHERE taxpayer_id = ? AND tax_year_id = ?",
                [taxpayer_id, year_id]).fetchone()

            income_created = False
            if returns:
                from .ingest import items_from_document
                for item in items_from_document(data, returns[0], doc.id):
                    store.save_income_item(item)
                    income_created = True
                from .ingest import deductions_from_document
                for deduction in deductions_from_document(data, returns[0], doc.id):
                    store.save_deduction(deduction)

            results.append({
                "file": fp,
                "doc_id": doc.id,
                "type": doc_type.value if hasattr(doc_type, 'value') else str(doc_type),
                "extracted": data,
                "income_created": income_created,
                "error": None,
            })
        except Exception as e:
            results.append({
                "file": fp,
                "doc_id": None,
                "type": None,
                "extracted": {},
                "income_created": False,
                "error": str(e),
            })

    store.close()
    return results


def ingest_from_directory(directory: str, taxpayer_id: str, year: int) -> list[dict]:
    """Ingest all PDF files from a directory."""
    dir_path = Path(directory)
    if not dir_path.exists():
        return [{"error": "Directory not found: " + directory}]

    files = list(dir_path.glob("*.pdf")) + list(dir_path.glob("*.csv"))
    if not files:
        return [{"error": "No PDF or CSV files found in " + directory}]

    return ingest_batch([str(f) for f in files], taxpayer_id, year)
