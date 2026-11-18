"""Tests for yoraito-tax parser."""

import sys
from pathlib import Path

sys.path.insert(0, "src")

from yoraito_tax.parser import detect_document_type, parse_w2, parse_1099_int, parse_1099_div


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


def test_parse_w2():
    text = "W-2 Wage and Tax Statement\nEmployer: Acme Corp\nBox 1 Wages: $75,000.00\nBox 2 Federal tax withheld: $12,000.00"
    data = parse_w2(text)
    assert data.get("wages") == 75000.0
    assert data.get("federal_withheld") == 12000.0
    assert data.get("employer") == "Acme Corp"


def test_parse_1099_int():
    text = "Form 1099-INT\nBox 1 Interest income: $500.00\nBox 4 Federal tax withheld: $50.00"
    data = parse_1099_int(text)
    assert data.get("interest") == 500.0
    assert data.get("federal_withheld") == 50.0


def test_parse_1099_div():
    text = "Form 1099-DIV\nBox 1a Total dividends: $1,000.00\nBox 1b Qualified dividends: $800.00"
    data = parse_1099_div(text)
    assert data.get("total_dividends") == 1000.0
    assert data.get("qualified_dividends") == 800.0
