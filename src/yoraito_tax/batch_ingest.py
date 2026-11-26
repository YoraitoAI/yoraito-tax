"""Batch document ingestion for yoraito-tax."""

from __future__ import annotations

import uuid
from datetime import datetime
from pathlib import Path

from yoraito_tax.parser import parse_pdf
from yoraito_tax.storage import TaxStore


def ingest_batch(file_paths: list[str], taxpayer_id: str, year: int, names: list[str] | None = None) -> list[dict]:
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

    from .returns import ingest_document
    for index, fp in enumerate(file_paths):
        try:
            source = names[index] if names and index < len(names) else None      # the uploaded file's own name
            done = ingest_document(store, fp, taxpayer_id, year, parse=lambda path, names=None: parse_pdf(path),
                                   source_name=source)
            results.append({"file": fp, "doc_id": done["doc_id"], "type": done["type"], "extracted": done["values"],
                             "proposed": done["proposed"], "income_created": bool(done["items"]), "error": None})
        except Exception as e:
            results.append({"file": fp, "doc_id": None, "type": None, "extracted": {}, "income_created": False,
                            "error": str(e)})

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
