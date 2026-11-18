"""Tests for e-file integration."""

import sys
from pathlib import Path

sys.path.insert(0, "src")

from yoraito_tax.efile import prepare_efile_package, validate_efile_eligibility, generate_efile_xml
from yoraito_tax.storage import TaxStore
import tempfile, os


def test_prepare_efile_not_found():
    result = prepare_efile_package("nonexistent")
    assert "error" in result


def test_validate_efile_not_found():
    result = validate_efile_eligibility("nonexistent")
    assert "error" in result


def test_generate_efile_xml_not_found():
    result = generate_efile_xml("nonexistent")
    assert "error" in result
