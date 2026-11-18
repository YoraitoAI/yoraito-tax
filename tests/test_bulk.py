"""Tests for yoraito-tax bulk submission mode."""

import sys
from pathlib import Path

sys.path.insert(0, "src")

from yoraito_tax.storage import TaxStore


def test_save_bulk_batch(tmp_path):
    store = TaxStore(str(tmp_path / "test.duckdb"))
    store.save_bulk_batch("b1", "Q1 2026 Returns", 5)
    batches = store.get_bulk_batches()
    assert len(batches) == 1
    assert batches[0]["name"] == "Q1 2026 Returns"
    assert batches[0]["total_returns"] == 5
    store.close()


def test_add_bulk_item(tmp_path):
    store = TaxStore(str(tmp_path / "test.duckdb"))
    store.save_bulk_batch("b1", "Test Batch", 2)
    store.add_bulk_item("i1", "b1", "r1", "John Doe")
    store.add_bulk_item("i2", "b1", "r2", "Jane Smith")
    items = store.get_bulk_items("b1")
    assert len(items) == 2
    assert items[0]["taxpayer_name"] == "John Doe"
    store.close()


def test_update_bulk_item(tmp_path):
    store = TaxStore(str(tmp_path / "test.duckdb"))
    store.save_bulk_batch("b1", "Test Batch", 1)
    store.add_bulk_item("i1", "b1", "r1", "John Doe")
    store.update_bulk_item("i1", "completed")
    items = store.get_bulk_items("b1")
    assert items[0]["status"] == "completed"
    store.close()


def test_bulk_item_error(tmp_path):
    store = TaxStore(str(tmp_path / "test.duckdb"))
    store.save_bulk_batch("b1", "Test Batch", 1)
    store.add_bulk_item("i1", "b1", "r1", "John Doe")
    store.update_bulk_item("i1", "failed", "Missing W-2")
    items = store.get_bulk_items("b1")
    assert items[0]["status"] == "failed"
    assert items[0]["error_message"] == "Missing W-2"
    store.close()
