"""Tests for yoraito-tax workpapers and leadsheet."""

import sys
from pathlib import Path

sys.path.insert(0, "src")

from yoraito_tax.workpapers import (
    match_documents_to_checklist as match_documents,
    build_checklist, match_documents_to_checklist, detect_wrong_year_documents,
    detect_duplicate_documents, auto_build_leadsheet, save_workpapers, get_workpapers,
    save_leadsheet, get_leadsheet,
)
from yoraito_tax.storage import TaxStore
from yoraito_tax.models import IncomeItem, Deduction, TaxCredit, Calculation


def test_build_checklist():
    income_items = [{"type": "wages"}, {"type": "interest"}]
    documents = [{"id": "d1", "type": "w2", "extracted_data": {}}]
    checklist = build_checklist("r1", income_items, documents)
    assert len(checklist) >= 2
    w2_item = next(c for c in checklist if c["doc_type"] == "w2")
    assert w2_item["status"] == "matched"


def test_match_documents():
    checklist = [{"item": "W-2", "doc_type": "w2", "status": "missing", "source_doc_id": None}]
    documents = [{"id": "d1", "type": "w2", "extracted_data": {}}]
    result = match_documents_to_checklist(checklist, documents)
    assert result[0]["status"] == "matched"
    assert result[0]["source_doc_id"] == "d1"


def test_detect_wrong_year():
    documents = [{"id": "d1", "type": "w2", "extracted_data": {"year": "2024"}}]
    issues = detect_wrong_year_documents([], documents, 2025)
    assert len(issues) >= 1


def test_detect_duplicates():
    documents = [
        {"id": "d1", "type": "w2", "extracted_data": {"wages": 75000}},
        {"id": "d2", "type": "w2", "extracted_data": {"wages": 75000}},
    ]
    issues = detect_duplicate_documents(documents)
    assert len(issues) >= 1
    assert issues[0]["severity"] == "warning"


def test_auto_build_leadsheet():
    income_items = [{"type": "wages", "amount": 75000, "source_doc_id": "d1"}]
    deductions = [{"type": "standard", "amount": 15000, "source_doc_id": None}]
    credits = [{"type": "ctc", "amount": 2000, "source_doc_id": None}]
    calculations = [{"line_number": "1", "description": "Total income", "amount": 75000}]
    documents = []
    ls = auto_build_leadsheet("r1", income_items, deductions, credits, calculations, documents)
    assert len(ls) == 4
    assert ls[0]["description"] == "Income: wages"


def test_save_and_get_workpapers(tmp_path):
    store = TaxStore(str(tmp_path / "test.duckdb"))
    checklist = [{"item": "W-2", "doc_type": "w2", "status": "matched", "source_doc_id": "d1", "matched_by": "type"}]
    save_workpapers(store, "r1", checklist)
    wps = get_workpapers(store, "r1")
    assert len(wps) == 1
    assert wps[0]["checklist_item"] == "W-2"
    store.close()


def test_save_and_get_leadsheet(tmp_path):
    store = TaxStore(str(tmp_path / "test.duckdb"))
    ls = [{"line_number": "1", "description": "Income: wages", "amount": 75000, "source_doc_id": "d1", "reviewed": False}]
    save_leadsheet(store, "r1", ls)
    result = get_leadsheet(store, "r1")
    assert len(result) == 1
    assert result[0]["description"] == "Income: wages"
    store.close()
