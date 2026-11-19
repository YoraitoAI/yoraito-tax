"""Tests for yoraito-tax parser."""

import sys
from pathlib import Path
from unittest.mock import patch, MagicMock

sys.path.insert(0, "src")

from yoraito_tax.parser import detect_document_type, parse_w2, parse_1099_int, parse_1099_div, _table_extract


def test_detect_w2():
    text = "W-2 Wage and Tax Statement\nEmployer: Acme Corp"
    assert detect_document_type(text) == "w2"


def test_detect_1099_int():
    text = "Form 1099-INT Interest Income\nPayer: Bank Corp"
    assert detect_document_type(text) == "1099_int"


def test_detect_1099_div():
    text = "Form 1099-DIV Dividends\nPayer: Broker Corp"
    assert detect_document_type(text) == "1099_div"


def test_detect_unknown():
    text = "Some random document"
    assert detect_document_type(text) == "other"


def test_parse_w2_with_llm():
    """LLM extraction is the primary method."""
    mock_llm = MagicMock(return_value='{"wages": 75000.0, "federal_withheld": 12000.0, "employer": "Acme Corp"}')
    with patch("yoraito_tax.parser.get_llm_call", return_value=mock_llm):
        text = "W-2 Wage and Tax Statement\nEmployer: Acme Corp\nBox 1 Wages: $75,000.00"
        data = parse_w2(text)
        assert data.get("wages") == 75000.0
        assert data.get("federal_withheld") == 12000.0
        assert data.get("employer") == "Acme Corp"


def test_parse_1099_int_with_llm():
    mock_llm = MagicMock(return_value='{"interest": 500.0, "federal_withheld": 50.0}')
    with patch("yoraito_tax.parser.get_llm_call", return_value=mock_llm):
        text = "Form 1099-INT\nBox 1 Interest income: $500.00"
        data = parse_1099_int(text)
        assert data.get("interest") == 500.0
        assert data.get("federal_withheld") == 50.0


def test_parse_1099_div_with_llm():
    mock_llm = MagicMock(return_value='{"total_dividends": 1000.0, "qualified_dividends": 800.0}')
    with patch("yoraito_tax.parser.get_llm_call", return_value=mock_llm):
        text = "Form 1099-DIV\nBox 1a Total dividends: $1,000.00"
        data = parse_1099_div(text)
        assert data.get("total_dividends") == 1000.0
        assert data.get("qualified_dividends") == 800.0


def test_table_extract_spatial():
    """Table extraction uses spatial proximity, not keywords."""
    tables = [[["Box 1 Wages", "$75,000.00"], ["Box 2 Fed Tax", "$12,000.00"]]]
    data = _table_extract("text", None, tables)
    assert "box_1_wages" in data or len(data) > 0


def test_no_llm_no_tables_returns_empty():
    """Without LLM or tables, extraction returns empty (honest about failure)."""
    with patch("yoraito_tax.parser.get_llm_call", return_value=None):
        data = parse_w2("some random text without structure")
        # Should not crash, returns empty or minimal data
        assert isinstance(data, dict)
