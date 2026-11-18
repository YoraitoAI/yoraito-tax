"""Tests for batch document ingestion."""

import sys
from pathlib import Path

sys.path.insert(0, "src")

from yoraito_tax.batch_ingest import ingest_batch, ingest_from_directory
import tempfile, os


def test_ingest_batch_empty():
    results = ingest_batch([], "tp1", 2025)
    assert results == []


def test_ingest_from_directory_missing():
    results = ingest_from_directory("/nonexistent/dir", "tp1", 2025)
    assert len(results) == 1
    assert "error" in results[0]


def test_ingest_batch_with_files():
    # Create a temp text file (not PDF, will fail gracefully)
    tmp = tempfile.mkdtemp()
    fpath = os.path.join(tmp, "test.txt")
    with open(fpath, "w") as f:
        f.write("test")
    results = ingest_batch([fpath], "tp1", 2025)
    assert len(results) == 1
    # parse_pdf will fail on txt file, but should not crash
    assert "error" in results[0] or results[0].get("doc_id") is not None
