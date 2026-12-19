"""Picking up a new tax year from the IRS: the readers reproduce a hand-checked year exactly, read the next year's
figures, refuse what they cannot read, and the year file loads into the calculators."""

import json
from decimal import Decimal
from pathlib import Path

import pytest

from yoraito_tax import rules_update as ru
from yoraito_tax import tax_data as td
from yoraito_tax.tax_data import HOH, MFJ, MFS, SINGLE

FIXTURES = Path(__file__).parent / "fixtures" / "irs"
# The "ADJUSTED ITEMS" sections of the two revenue procedures, as pypdf reads them (public domain IRS text).
RP_2026 = (FIXTURES / "rp-25-32-section.txt").read_text(encoding="utf-8")
RP_2027 = (FIXTURES / "rp-26-35-section.txt").read_text(encoding="utf-8")
HSA_2027 = (FIXTURES / "rp-26-24.txt").read_text(encoding="utf-8")


def _expected(year, key, value):
    want = td.TAX_YEAR_DATA[year][key]
    return {k: want[k] for k in value} if key in ru._PARTIAL else want


@pytest.mark.parametrize("reader", ru.INFLATION_READERS, ids=lambda r: r.__name__)
def test_every_reader_reproduces_the_hand_checked_2026_table_from_rev_proc_2025_32(reader):
    # The 2026 table in tax_data.py was typed and checked by hand from Rev. Proc. 2025-32 section 4.
    section = ru.adjusted_section(RP_2026, 2026)
    for key, value in reader(section).items():
        assert value == _expected(2026, key, value), key


def test_the_2027_figures_are_read_from_rev_proc_2026_35():
    # IR-2026-133 (5 November 2026) states the standard deductions; the rest are from the revenue procedure itself.
    table, report = ru.build_year(2027, RP_2027, inflation_source="Rev. Proc. 2026-35", hsa_text=HSA_2027,
                                  hsa_source="Rev. Proc. 2026-24")
    assert report["problems"] == [] and report["failed"] == {}
    assert table["standard_deduction"] == {SINGLE: 16600, MFJ: 33200, MFS: 16600, HOH: 24925}
    assert table["brackets"][SINGLE] == [12800, 52025, 109125, 208325, 264550, 661375]
    assert table["brackets"][MFS][-1] == 396825 and table["brackets"][MFJ][-1] == 793650
    assert table["child_tax_credit"]["per_child"] == 2300 and table["child_tax_credit"]["refundable_max"] == 1800
    assert table["child_tax_credit"]["other_dependent"] == 500  # statutory, kept
    assert table["eitc"]["max_credit"] == {0: 685, 1: 4573, 2: 7552, 3: 8496}
    assert table["amt"]["exemption"][MFJ] == 144700 and table["amt"]["phaseout_rate"] == "0.50"
    assert table["qbi"]["minimum_qbi"] == 1030 and table["qbi"]["minimum_deduction"] == 415
    assert table["hsa"] == {"self": 4500, "family": 9000, "catch_up_55": 1000}
    # § 164(b)(7): $40,000 x 1.01^2, $500,000 x 1.01^2
    assert table["salt"]["cap"] == {MFS: 20402, "other": 40804}
    assert table["salt"]["magi_threshold"] == {MFS: 255025, "other": 510050}
    assert set(report["carried_forward"]) == {"social_security_wage_base", "ira", "savers_credit", "ptc"}


def test_the_salt_rule_reproduces_2025_and_2026_and_stops_after_2029():
    assert ru.salt_limits(2025)["cap"] == td.year_data(2025)["salt"]["cap"]
    assert ru.salt_limits(2026)["cap"] == td.year_data(2026)["salt"]["cap"]
    assert ru.salt_limits(2026)["magi_threshold"] == td.year_data(2026)["salt"]["magi_threshold"]
    assert ru.salt_limits(2030) is None


def test_a_figure_entered_by_hand_is_reported_as_entered():
    table, report = ru.build_year(2027, RP_2027, inflation_source="x", overrides={"social_security_wage_base": 192300})
    assert table["social_security_wage_base"] == 192300
    assert "social_security_wage_base" in report["entered"]
    assert "social_security_wage_base" not in report["carried_forward"]


def test_a_document_without_the_year_is_refused():
    with pytest.raises(ru.ExtractError, match="2028 ADJUSTED ITEMS"):
        ru.adjusted_section(RP_2027, 2028)


def test_an_unreadable_item_is_reported_and_the_old_figure_kept():
    broken = RP_2027.replace("Standard Deduction", "Standard Allowance")
    table, report = ru.build_year(2027, broken, inflation_source="x")
    assert "standard_deduction" in report["failed"]
    assert table["standard_deduction"] == td.year_data(2026)["standard_deduction"]


def test_a_rate_table_that_does_not_add_up_blocks_the_file():
    table, _ = ru.build_year(2027, RP_2027, inflation_source="x")
    table["bracket_base_tax"][SINGLE][2] = "18550.00"
    problems, _ = ru.check_year(table, td.year_data(2026))
    assert any("single" in p for p in problems)


def test_a_figure_that_falls_is_a_warning():
    table, _ = ru.build_year(2027, RP_2027, inflation_source="x")
    table["educator_expenses"] = 300
    _, warnings = ru.check_year(table, td.year_data(2026))
    assert any(w.startswith("educator_expenses") for w in warnings)


def test_discover_finds_both_procedures_without_knowing_their_numbers(monkeypatch):
    pages = {f"{ru.IRS_DROP}/rp-26-35.pdf": RP_2027, f"{ru.IRS_DROP}/rp-26-24.pdf": HSA_2027,
             f"{ru.IRS_DROP}/rp-26-30.pdf": "SECTION 1. PURPOSE something else"}
    monkeypatch.setattr(ru, "pdf_text", lambda data: data.decode("utf-8"))
    found = ru.discover(2027, fetch=lambda url: pages[url].encode("utf-8") if url in pages else None)
    assert found["inflation"]["name"] == "Rev. Proc. 2026-35"
    assert found["hsa"]["name"] == "Rev. Proc. 2026-24"


def test_update_says_when_the_irs_has_not_published_yet(monkeypatch):
    monkeypatch.setattr(ru, "discover", lambda year, fetch=None: {})
    result = ru.update(2031)
    assert result["status"] == "not_published"


def test_update_leaves_a_hand_written_year_alone():
    assert ru.update(2026)["status"] == "current"


def test_a_written_year_file_loads_and_the_calculator_uses_it(tmp_path, monkeypatch):
    table, report = ru.build_year(2027, RP_2027, inflation_source="x", overrides={"social_security_wage_base": 192300})
    path = ru.write_year(table, tmp_path)
    monkeypatch.delitem(td.TAX_YEAR_DATA, 2027, raising=False)
    loaded = td.load_tax_data_from_file(str(path))
    try:
        assert loaded["eitc"]["max_credit"][3] == 8496  # child counts come back as numbers
        assert td.validate_tax_data(2027)["valid"]
        assert td.bracket_tax(100000, SINGLE, 2027) == Decimal("1280.00") + (Decimal(52025) - 12800) * Decimal("0.12") \
            + (Decimal(100000) - 52025) * Decimal("0.22")
    finally:
        td.TAX_YEAR_DATA.pop(2027, None)
        td._load_year_files()


def test_the_shipped_year_files_are_valid():
    for path in sorted(td.YEARS_DIR.glob("*.json")):
        year = int(path.stem)
        assert json.loads(path.read_text(encoding="utf-8"))["year"] == year
        assert td.validate_tax_data(year)["valid"], path.name
