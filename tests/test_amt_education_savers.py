"""Form 6251 (AMT), Form 8863 (education credits), Form 8880 (Saver's Credit) and the order of the credits."""

import pytest

from yoraito_tax.calculator import alternative_minimum_tax, calculate_full_return, education_credits, savers_credit


def test_amt_on_an_incentive_stock_option_exercise():
    # Single, 2025: taxable income 134,250 (wages 150,000), regular tax 25,067, ISO spread 200,000.
    r = alternative_minimum_tax(134250, 25067, "single", 2025, standard_deduction_taken=15750, iso_spread=200000)
    # AMTI 350,000; exemption 88,100; 28% x 261,900 - 2% x 239,100 = 68,550
    assert (r["amti"], r["exemption"], r["tentative_minimum_tax"], r["amt"]) == (350000, 88100, 68550, 43483)


def test_the_exemption_phases_out_at_the_year_rate():
    # 2025: 25% of AMTI over 626,350; 2026: 50% over 500,000 (P.L. 119-21)
    assert alternative_minimum_tax(700000, 0, "single", 2025)["exemption"] == pytest.approx(88100 - 0.25 * 73650)
    assert alternative_minimum_tax(700000, 0, "single", 2026)["exemption"] == 0
    assert alternative_minimum_tax(100000, 0, "qualifying_surviving_spouse", 2025)["exemption"] == 137000


def test_no_amt_for_an_ordinary_wage_earner():
    assert alternative_minimum_tax(59250, 7955, "single", 2025, standard_deduction_taken=15750)["amt"] == 0


def test_part_iii_measures_the_capital_gain_bands_from_regular_ordinary_income():
    # Taxable income 60,000 of which 40,000 is long-term gain (regular ordinary income 20,000); ISO spread 200,000.
    r = alternative_minimum_tax(60000, 5000, "single", 2025, iso_spread=200000, capital_gain_income=40000)
    # AMTI 260,000; excess 171,900: ordinary 131,900 at 26% = 34,294; 0% on 48,350 - 20,000 = 28,350;
    # 15% on the other 11,650 = 1,747.50
    assert r["tentative_minimum_tax"] == pytest.approx(36041.50)
    assert r["amt"] == pytest.approx(31041.50)


def test_amt_is_on_the_return():
    r = calculate_full_return("single", [{"type": "wages", "amount": 150000}], [], [], tax_year=2025,
                              iso_exercise_spread=200000)
    assert r["amt"]["amt"] == 43483
    assert r["total_tax"] == pytest.approx(68550)
    assert any(c["line"] == "17" for c in r["calculations"])


def test_education_credits_and_their_phase_out():
    e = education_credits([4000, 1500], 5000, 85000, "single", 2025)
    # AOTC 2,500 + 1,500 = 4,000 and LLC 1,000, both halved at MAGI 85,000 (80,000 to 90,000)
    assert (e["aotc"], e["aotc_refundable"], e["aotc_nonrefundable"], e["llc"]) == (2000, 800, 1200, 500)
    assert e["nonrefundable"] == 1700
    assert education_credits([4000], 0, 170000, "married_filing_jointly", 2026)["aotc"] == 1250
    assert education_credits([4000], 10000, 50000, "married_filing_separately", 2025)["nonrefundable"] == 0


@pytest.mark.parametrize("year,status,agi,mine,spouse,expected", [
    (2025, "single", 24000, 3000, 0, 400),                     # 20% tier (23,750 < AGI <= 25,500)
    (2026, "single", 24000, 3000, 0, 1000),                    # 50% tier in 2026 (<= 24,250)
    (2025, "married_filing_jointly", 50000, 3000, 3000, 800),  # 20% of 2 x 2,000
    (2025, "head_of_household", 59000, 2000, 0, 200),          # 10% tier
    (2025, "single", 40000, 2000, 0, 0),
    (2025, "single", 20000, 1000, 5000, 500),                  # a spouse counts only on a joint return
])
def test_savers_credit(year, status, agi, mine, spouse, expected):
    assert savers_credit(mine, spouse, agi, status, year) == expected


def test_schedule_3_credits_come_before_the_child_tax_credit():
    # Head of household, 2025, wages 40,000, one child, AOTC on 4,000 of tuition. Taxable income 16,375.
    r = calculate_full_return("head_of_household", [{"type": "wages", "amount": 40000}], [], [], tax_year=2025,
                              num_qualifying_children=1, aotc_expenses=[4000])
    c = r["credits"]
    tax = r["federal_tax"]
    # Education (1,500 nonrefundable) comes off the tax first; the child tax credit takes what is left
    assert c["other_nonrefundable"] == 1500
    assert c["nonrefundable_child_credits"] == pytest.approx(tax - 1500)
    # The unused child tax credit is refunded up to $1,700, and 40% of the AOTC is refundable
    assert c["additional_child_tax_credit"] == 1700
    assert c["education"]["aotc_refundable"] == 1000
    assert r["total_payments"] == pytest.approx(1700 + 1000 + c["earned_income_credit"])
