"""A form for another tax year is flagged on the return, and the checks name the return's own year."""
from pathlib import Path

import pytest

from yoraito_tax.assistant import checks
from yoraito_tax.parser import _extract_text_from_pdf, form_year

DOCS = Path(__file__).resolve().parents[1] / "examples" / "documents"


@pytest.mark.parametrize("name, year", [
    ("rivera-w2-jordan.pdf", 2025),   # "Wage and Tax Statement 2025"
    ("chen-1099-r.pdf", 2025),        # the year beside the OMB number
    ("okafor-1098-t.pdf", 2025),
    ("chen-k1-1065.pdf", 2025),
    ("chen-ssa-1099.pdf", 2025),
    ("rivera-1099-int.pdf", None),    # continuous use: "Rev. January 2024" is not the tax year
    ("rivera-1099-g.pdf", None),      # "Rev. December 2026" is not the tax year either
    ("rivera-1098.pdf", None),
])
def test_form_year_reads_only_what_the_form_states(name, year):
    assert form_year(_extract_text_from_pdf(str(DOCS / name))) == year


def test_form_year_reads_a_filled_calendar_year_box():
    assert form_year("Form 1099-INT For calendar year 2026 Interest Income") == 2026
    assert form_year("For calendar year 20 | 26") == 2026
    assert form_year("(Rev. January 2024) September 1, 2004 12/31/2025") is None


def _checks(year, documents, credits=None):
    result = {"tax_year": year, "credits": credits or {}, "refund_or_owed": 0}
    return checks(result, {"lines": {}}, documents, [])


def test_a_form_for_another_year_is_flagged():
    notes = _checks(2026, [
        {"doc_id": "a", "review": "reviewed", "file": "w2-2025.pdf", "form_year": 2025},
        {"doc_id": "b", "review": "reviewed", "file": "w2-2026.pdf", "form_year": 2026},
        {"doc_id": "c", "review": "reviewed", "file": "1099-int.pdf"},
    ])
    flagged = [n for n in notes if "form, but this is a" in n]
    assert flagged == ["w2-2025.pdf is a 2025 form, but this is a 2026 return: use the 2026 form, or remove it."]


def test_eitc_investment_limit_is_the_return_years():
    credits = {"earned_income_credit": 500, "investment_income": 12000}
    assert any("2025 limit of $11,950" in n for n in _checks(2025, [], credits))
    assert not any("EITC" in n for n in _checks(2026, [], credits))   # 2026 limit is $12,200
    assert any("2026 limit of $12,200" in n for n in _checks(2026, [], {**credits, "investment_income": 12300}))
