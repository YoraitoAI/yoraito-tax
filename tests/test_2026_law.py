"""P.L. 119-21 rules that start in tax year 2026: the non-itemizer charitable deduction (§ 170(p)), the 0.5% floor on
an itemizer's charitable gifts (§ 170(b)(1)(I)) and the 2/37 limitation on itemized deductions (§ 68). Expected
figures are worked by hand in the comments; 2025 must not change."""

import pytest

from yoraito_tax.calculator import calculate_full_return
from yoraito_tax.deductions import calculate_itemized_deductions

WAGES = lambda amount: [{"type": "wages", "amount": amount}]  # noqa: E731


@pytest.mark.parametrize("status,gift,expected", [
    ("single", 1500, 1000), ("single", 400, 400), ("married_filing_jointly", 3000, 2000),
    ("married_filing_separately", 3000, 1000), ("head_of_household", 3000, 1000),
    ("qualifying_surviving_spouse", 3000, 1000),          # $2,000 is for a joint return only
])
def test_a_return_that_does_not_itemize_deducts_cash_gifts_from_2026(status, gift, expected):
    with_gift = calculate_full_return(status, WAGES(90000), [], [], charitable_cash=gift, tax_year=2026)
    without = calculate_full_return(status, WAGES(90000), [], [], tax_year=2026)
    assert with_gift["nonitemizer_charitable"] == expected
    assert without["taxable_income"] - with_gift["taxable_income"] == pytest.approx(expected)
    assert with_gift["agi"] == without["agi"]                                       # below the line: line 12f, not AGI
    assert any(c["line"] == "12f" for c in with_gift["calculations"])


def test_there_is_no_non_itemizer_deduction_in_2025():
    r = calculate_full_return("single", WAGES(90000), [], [], charitable_cash=1500, tax_year=2025)
    assert r["nonitemizer_charitable"] == 0 and r["taxable_income"] == 90000 - 15750


def test_an_itemizer_gets_no_non_itemizer_deduction():
    r = calculate_full_return("single", WAGES(90000), [], [], use_standard=False, use_itemized=True,
                              mortgage_interest=20000, charitable_cash=1500, tax_year=2026)
    assert r["nonitemizer_charitable"] == 0


def test_an_itemizers_gifts_count_only_above_half_a_percent_of_agi_from_2026():
    # AGI 200,000: floor 1,000, so 5,000 of gifts gives 4,000; 2025 has no floor
    assert calculate_itemized_deductions(charitable_cash=5000, agi=200000, tax_year=2026)["charitable_total"] == 4000
    assert calculate_itemized_deductions(charitable_cash=500, agi=200000, tax_year=2026)["charitable_total"] == 0
    assert calculate_itemized_deductions(charitable_cash=5000, agi=200000, tax_year=2025)["charitable_total"] == 5000
    assert calculate_itemized_deductions(charitable_cash=5000, agi=200000, tax_year=2027)["charitable_total"] == 4000


def test_itemized_deductions_are_reduced_by_two_37ths_in_the_top_bracket():
    # Single, AGI 1,000,000. Gifts 50,000 less the 5,000 floor = 45,000, plus 20,000 mortgage interest = 65,000.
    # Taxable income before § 68: 935,000. 935,000 + 65,000 - 640,600 (37% starts) = 359,400; the lesser is 65,000.
    # Reduction 65,000 x 2/37 = 3,513.51, so the deduction is 61,486.49 and taxable income 938,513.51.
    r = calculate_full_return("single", WAGES(1000000), [], [], use_standard=False, use_itemized=True,
                              mortgage_interest=20000, charitable_cash=50000, tax_year=2026)
    assert r["itemized_breakdown"]["section_68_reduction"] == pytest.approx(3513.51)
    assert r["itemized_deduction"] == pytest.approx(61486.49)
    assert r["taxable_income"] == pytest.approx(938513.51)


def test_the_reduction_uses_the_income_above_the_top_bracket_when_that_is_less():
    # Joint, AGI 790,000, 30,000 mortgage interest: 760,000 + 30,000 - 768,700 = 21,300 (less than 30,000).
    # Reduction 21,300 x 2/37 = 1,151.35.
    r = calculate_full_return("married_filing_jointly", WAGES(790000), [], [], use_standard=False, use_itemized=True,
                              mortgage_interest=30000, tax_year=2026)
    assert r["itemized_breakdown"]["section_68_reduction"] == pytest.approx(1151.35)
    assert r["taxable_income"] == pytest.approx(790000 - (30000 - 1151.35))


def test_no_reduction_below_the_top_bracket_or_in_2025():
    below = calculate_full_return("single", WAGES(300000), [], [], use_standard=False, use_itemized=True,
                                  mortgage_interest=30000, tax_year=2026)
    assert below["itemized_breakdown"]["section_68_reduction"] == 0 and below["itemized_deduction"] == 30000
    old = calculate_full_return("single", WAGES(1000000), [], [], use_standard=False, use_itemized=True,
                                mortgage_interest=20000, charitable_cash=50000, tax_year=2025)
    assert "section_68_reduction" not in old["itemized_breakdown"] and old["itemized_deduction"] == 70000
