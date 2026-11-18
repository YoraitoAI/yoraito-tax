"""Tests for yoraito-tax AI intake."""

import sys
from pathlib import Path

sys.path.insert(0, "src")

from yoraito_tax.intake import read_prior_year_return, build_intake_checklist, get_intake_questions, match_documents


def test_read_prior_year():
    docs = [{"type": "w2", "extracted_data": {"wages": 75000}}]
    info = read_prior_year_return(docs)
    assert info.get("had_wages") is True


def test_read_prior_year_interest():
    docs = [{"type": "1099_int", "extracted_data": {"interest": 500}}]
    info = read_prior_year_return(docs)
    assert info.get("had_interest") is True


def test_build_checklist():
    prior_info = {"had_wages": True, "had_interest": True}
    docs = [{"id": "d1", "type": "w2", "extracted_data": {}}]
    checklist = build_intake_checklist(prior_info, docs)
    assert len(checklist) >= 2


def test_get_intake_questions():
    prior_info = {}
    docs = []
    questions = get_intake_questions(prior_info, docs)
    assert len(questions) >= 1


def test_match_documents():
    checklist = [{"item": "W-2", "doc_type": "w2", "status": "expected", "source_doc_id": None}]
    documents = [{"id": "d1", "type": "w2", "extracted_data": {}}]
    result = match_documents(checklist, documents)
    assert result[0]["status"] == "matched"
    assert result[0]["source_doc_id"] == "d1"
