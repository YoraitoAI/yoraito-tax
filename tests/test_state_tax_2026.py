"""Tax year 2026 state figures: hand-worked checks against the 2026 schedules (flat, graduated and unchanged states),
the verified / estimate status and sources for 2026, later years using the 2026 figures, and the 2025 results left
exactly as they were."""

import pytest

from yoraito_tax import state_tax
from yoraito_tax.state_tax import (STATE_TAX_DATA, STATE_TAX_DATA_BY_YEAR, TAX_FOUNDATION_2026, get_state_info,
                                   schedule_tax, state_return, verified_states)

MFJ = "married_filing_jointly"
MFS = "married_filing_separately"


def tax26(code, status, agi, fti=None, dependents=0):
    return state_return(code, status, agi, agi if fti is None else fti, dependents=dependents, tax_year=2026)


# ---------------------------------------------------------------------------------------------------------------------
# Hand-worked 2026 results
# ---------------------------------------------------------------------------------------------------------------------
def test_georgia_flat_rate_cut_to_4_99_with_the_larger_deductions():
    # 60,000 - 15,000 standard deduction - 5,000 dependent = 40,000 x 4.99%
    r = tax26("GA", "single", 60000, dependents=1)
    assert r["taxable_income"] == 40000 and r["tax"] == 1996.00 and r["rate"] == .0499
    assert r["status"] == "verified" and "GA DOR" in r["source"]


def test_kentucky_flat_rate_cut_to_3_5():
    # (50,000 - 3,360) x 3.5%; a joint return takes one $3,360 deduction
    assert tax26("KY", "single", 50000)["tax"] == 1632.40
    assert tax26("KY", MFJ, 100000)["tax"] == 3382.40


def test_north_carolina_flat_rate_cut_to_3_99():
    # (52,750 - 12,750) x 3.99%
    r = tax26("NC", "single", 52750)
    assert r["tax"] == 1596.00 and r["status"] == "estimate"


def test_oklahoma_three_brackets_with_a_4_5_top_rate():
    # single: 50,000 - 6,350 - 1,000 = 42,650; 109.25 + 4.5% of the excess over 7,200
    assert tax26("OK", "single", 50000)["tax"] == 1704.50
    # joint, two dependents: 100,000 - 12,700 - 4,000 = 83,300; 218.50 + 4.5% of the excess over 14,400
    assert tax26("OK", MFJ, 100000, dependents=2)["tax"] == 3319.00
    # the OTC 2026 table's tax on $95,000: $4,060 single, $3,845 joint
    info = get_state_info("OK", 2026)
    assert int(schedule_tax(info["schedules"]["single"], 95000)) == 4060  # 4,060.25
    assert int(schedule_tax(info["schedules"][MFJ], 95000)) == 3845  # 3,845.50, printed without the cents
    # nothing below $3,750 of taxable income
    assert tax26("OK", "single", 3750 + 6350 + 1000)["tax"] == 0.0


def test_california_2026_indexed_schedule_and_credits():
    # 100,000 - 5,900 = 94,100; 3,310.88 + 9.3% of the excess over 75,197 = 5,068.86, less the $158 credit
    r = tax26("CA", "single", 100000)
    assert r["taxable_income"] == 94100 and r["tax"] == 4910.86 and r["status"] == "verified"


def test_new_york_lower_rates_for_2026():
    # joint, one dependent: 100,000 - 16,050 - 1,000 = 82,950; 1,174 + 5.4% of the excess over 27,900
    assert tax26("NY", MFJ, 100000, dependents=1)["tax"] == 4146.70


def test_west_virginia_sb_392_tables_including_separate_filers():
    # 50,000 - 2,000 = 48,000: 1,106.50 + 4.22% over 40,000; separate table: 975.25 + 4.58% over 30,000
    assert tax26("WV", "single", 50000)["tax"] == 1444.10
    assert tax26("WV", MFS, 50000)["tax"] == 1799.65


def test_montana_wider_4_7_bracket_and_5_65_top_rate():
    # from federal taxable income: 47,500 x 4.7% + 12,500 x 5.65%
    assert tax26("MT", "single", 75000, fti=60000)["tax"] == 2938.75


def test_maine_2026_schedule_and_surcharge():
    # 80,000 - 15,700 - 5,300 = 59,000: 1,589 + 6.75% of the excess over 27,400
    assert tax26("ME", "single", 80000)["tax"] == 3722.00
    r = tax26("ME", MFJ, 2000000)
    taxable = 2000000 - 31400 - 10600
    assert r["surtaxes"] == [{"description": "2% surcharge on Maine taxable income over $1,500,000",
                              "amount": round((taxable - 1500000) * .02, 2)}]


def test_south_carolina_new_rates_and_income_adjusted_deduction():
    # AGI 60,000: deduction reduced by 15,000 x 20,000 / 55,000 = 5,454.55, rounded down to 5,450 -> 9,550;
    # taxable 50,450 x 5.21% - 966
    r = tax26("SC", "single", 60000, fti=44250)
    assert r["base"] == "federal_agi" and r["standard_deduction"] == 9550
    assert r["taxable_income"] == 50450 and r["tax"] == 1662.44
    # under the threshold the full deduction applies: (30,000 - 15,000) x 1.99%
    assert tax26("SC", "single", 30000)["tax"] == 298.50
    # joint, AGI 200,000: the deduction is gone (fraction over one): 200,000 x 5.21% - 966
    assert tax26("SC", MFJ, 200000)["tax"] == 9454.00


def test_unchanged_state_keeps_its_2025_figures_marked_estimate():
    r26 = tax26("PA", "single", 50000)
    r25 = state_return("PA", "single", 50000, 50000)
    assert r26["tax"] == r25["tax"] == 1535.00
    assert r26["status"] == "estimate" and r26["source"] == TAX_FOUNDATION_2026
    assert "No 2026 change found" in r26["notes"] and r26["figures_year"] == 2026


# ---------------------------------------------------------------------------------------------------------------------
# Status, sources and later years
# ---------------------------------------------------------------------------------------------------------------------
def test_verified_states_for_2026_name_a_2026_document():
    verified = set(verified_states(2026)) - set(state_tax.NO_INCOME_TAX)
    assert verified == {"CA", "GA", "IL", "KY", "ME", "MT", "NY", "OK", "WV"}
    for code in verified:
        assert "2026" in STATE_TAX_DATA_BY_YEAR[2026][code]["source"]


def test_2026_estimates_cite_the_tax_foundation_2026_table():
    for code in ("AR", "NE", "OH", "SC", "UT", "MD"):
        info = get_state_info(code, 2026)
        assert info["status"] == "estimate" and info["source"] == TAX_FOUNDATION_2026 and info["notes"]


def test_years_after_2026_use_the_2026_figures_marked_estimate():
    r = state_return("GA", "single", 60000, 45000, dependents=1, tax_year=2027)
    assert r["tax"] == 1996.00 and r["status"] == "estimate" and r["figures_year"] == 2026
    assert r["notes"].startswith("2026 state figures are used for 2027")


def test_printed_2026_schedules_are_internally_consistent():
    for code in ("CA", "NY", "OK", "WV", "ME", "NE"):
        for status, rows in get_state_info(code, 2026)["schedules"].items():
            for (over0, base0, rate0), (over1, base1, _) in zip(rows, rows[1:]):
                assert abs(base0 + (over1 - over0) * rate0 - base1) <= 1.0, (code, status, over1)


# ---------------------------------------------------------------------------------------------------------------------
# 2025 unchanged
# ---------------------------------------------------------------------------------------------------------------------
# Single, AGI 80,000, federal taxable income 64,250, recorded from the module before the 2026 layer was added.
TAX_2025 = {"CA": 3194.98, "GA": 3529.20, "OK": 3262.38, "NY": 3795.50, "WV": 2921.10, "KY": 3069.20,
            "SC": 3306.14, "ME": 3785.28, "PA": 2456.00, "OH": 1766.50, "MT": 3537.55, "NE": 3063.83}


@pytest.mark.parametrize("code,expected", sorted(TAX_2025.items()))
def test_2025_results_are_unchanged(code, expected):
    r = state_return(code, "single", 80000, 64250, tax_year=2025)
    assert r["tax"] == expected and r["figures_year"] == 2025
    assert state_return(code, "single", 80000, 64250)["tax"] == expected  # the default year is still 2025


def test_2025_data_and_status_are_unchanged():
    assert STATE_TAX_DATA is STATE_TAX_DATA_BY_YEAR[2025]
    assert get_state_info("CA")["source"].startswith("FTB 2025") and get_state_info("CA")["status"] == "verified"
    assert get_state_info("OK")["status"] == "estimate"
    assert set(verified_states()) - set(state_tax.NO_INCOME_TAX) == {"CA", "NY", "IL", "PA", "NC", "GA", "MI", "OH",
                                                                    "NJ", "VA", "MA", "CO"}
