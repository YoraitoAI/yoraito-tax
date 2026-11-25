"""States on their own base: the 2025 figures checked against the states' own worked examples, the starting income
each state uses, exemptions and surtaxes, the verified / estimate status, and stored returns taking the taxpayer's
state."""

import pytest

from yoraito_tax.calculator import calculate_full_return
from yoraito_tax.models import IncomeItem, TaxReturn, Taxpayer
from yoraito_tax.returns import calculate_stored_return
from yoraito_tax.state_tax import (STATE_TAX_DATA, calculate_state_tax, get_all_states, schedule_tax, state_return,
                                   verified_states)
from yoraito_tax.storage import TaxStore

MFJ = "married_filing_jointly"


def rows(code, status="single"):
    return STATE_TAX_DATA[code]["schedules"][status]


# The states' own worked examples and tables (2025 instructions)
def test_ohio_booklet_example():
    assert schedule_tax(rows("OH"), 68050) == pytest.approx(1497)        # IT 1040 booklet: Mitchell, $68,050
    assert schedule_tax(rows("OH"), 26050) == 0                          # "more than $26,050"


def test_california_booklet_example():
    assert schedule_tax(rows("CA", MFJ), 125000) == pytest.approx(4768.10)  # Chris and Pat Smith, Schedule Y


def test_new_york_schedule():
    assert schedule_tax(rows("NY"), 50000) == pytest.approx(600 + 36100 * .055)
    assert schedule_tax(rows("NY", MFJ), 200000) == pytest.approx(8553 + 38450 * .06)


def test_new_jersey_tables_a_and_b_match_the_tax_table():
    assert round(schedule_tax(rows("NJ"), 76025)) == 2717                # tax table, 76,000-76,050, status 1
    assert round(schedule_tax(rows("NJ", MFJ), 76025)) == 1506            # same row, status 2 (Table B)


def test_virginia_example():
    assert schedule_tax(rows("VA"), 90000) == pytest.approx(720 + 73000 * .0575)   # 760 instructions, $90,000


# Starting income
def test_colorado_starts_from_federal_taxable_income_without_a_second_deduction():
    r = state_return("CO", "single", agi=100000, federal_taxable_income=85000)
    assert r["base"] == "federal_taxable_income" and r["starting_income"] == 85000
    assert r["deduction_used"] == 0 and r["tax"] == pytest.approx(85000 * .044)


def test_most_states_start_from_federal_agi():
    r = state_return("NC", "single", agi=100000, federal_taxable_income=85000)
    assert r["base"] == "federal_agi" and r["tax"] == pytest.approx((100000 - 12750) * .0425, abs=.01)


def test_full_return_uses_the_state_base():
    result = calculate_full_return("single", [{"type": "wages", "amount": 100000}], [], [], state="CO")
    assert result["state_info"]["starting_income"] == result["taxable_income"]
    result = calculate_full_return("single", [{"type": "wages", "amount": 100000}], [], [], state="GA",
                                   num_qualifying_children=2)
    assert result["state_tax"] == pytest.approx((100000 - 12000 - 2 * 4000) * .0519)


# Exemptions and surtaxes
def test_illinois_exemption_stops_above_the_agi_limit():
    assert state_return("IL", "single", 100000, 0)["tax"] == pytest.approx((100000 - 2850) * .0495, abs=.01)
    assert state_return("IL", "single", 260000, 0)["tax"] == pytest.approx(260000 * .0495, abs=.01)


def test_ohio_exemption_by_income():
    assert state_return("OH", "single", 50000, 0)["exemptions"] == 2150
    assert state_return("OH", MFJ, 30000, 0, dependents=1)["exemptions"] == 3 * 2400


def test_surtaxes():
    ma = state_return("MA", "single", 2000000, 0)
    assert ma["tax"] == pytest.approx((2000000 - 4400) * .05 + (2000000 - 4400 - 1083150) * .04)
    ca = state_return("CA", "single", 1500000, 0)
    assert ca["surtaxes"][0]["amount"] == pytest.approx((1500000 - 5706 - 1000000) * .01)


def test_exemption_credits():
    ca = state_return("CA", MFJ, 100000, 0, dependents=1)
    assert ca["exemption_credit"] == 306 + 475


# Verified or estimate
def test_every_state_is_verified_or_estimate():
    states = get_all_states()
    assert len(states) == 51 and {s["status"] for s in states} == {"verified", "estimate"}
    assert set(verified_states()) >= {"CA", "NY", "IL", "PA", "NC", "GA", "MI", "OH", "NJ", "VA", "MA", "CO", "TX",
                                      "FL"}
    for code, info in STATE_TAX_DATA.items():
        assert info["source"], code


def test_estimates_say_so():
    r = state_return("AL", "single", 60000, 45000)
    assert r["status"] == "estimate" and "federal income tax" in r["notes"]
    assert "single brackets" in state_return("MN", "head_of_household", 60000, 0)["notes"]


def test_later_years_are_marked_estimate():
    r = state_return("CA", "single", 60000, 45000, tax_year=2026)
    assert r["status"] == "estimate" and r["notes"].startswith("2025 state figures are used for 2026")


def test_the_earlier_interface_still_works():
    r = calculate_state_tax("NJ", 50000, "SINGLE")
    assert r["type"] == "progressive" and r["tax"] == pytest.approx(schedule_tax(rows("NJ"), 49000))
    assert calculate_state_tax("XX", 1, "single")["error"] == "State not found"
    assert STATE_TAX_DATA["CA"]["brackets"]["single"][0] == (11079, .01)


# Stored returns take the taxpayer's state
def test_stored_return_uses_the_taxpayer_s_state():
    store = TaxStore()
    try:
        store.save_taxpayer(Taxpayer(id="ts", first_name="A", last_name="B", filing_status="single", state="il"))
        store.conn.execute("INSERT INTO tax_years (id, year, status, created_at) VALUES ('ys', 2025, 'draft', now())")
        store.save_return(TaxReturn(id="rs", taxpayer_id="ts", tax_year_id="ys", filing_status="single"))
        store.save_income_item(IncomeItem(id="is1", return_id="rs", type="wages", amount=80000, description="Wages"))
        result = calculate_stored_return(store, "rs")
        assert result["state_info"]["state"] == "IL"
        assert result["state_tax"] == pytest.approx((80000 - 2850) * .0495, abs=.01)
        assert calculate_stored_return(store, "rs", "TX")["state_tax"] == 0                  # asked for another
    finally:
        store.close()


def test_the_return_facts_show_the_state_and_flag_an_estimate():
    from yoraito_tax.assistant import return_facts
    store = TaxStore()
    try:
        store.save_taxpayer(Taxpayer(id="ta", first_name="A", last_name="B", filing_status="single", state="AL"))
        store.conn.execute("INSERT INTO tax_years (id, year, status, created_at) VALUES ('ya', 2025, 'draft', now())")
        store.save_return(TaxReturn(id="ra", taxpayer_id="ta", tax_year_id="ya", filing_status="single"))
        store.save_income_item(IncomeItem(id="ia1", return_id="ra", type="wages", amount=50000, description="Wages"))
        facts = return_facts(store, "ra")
        assert facts["state"]["code"] == "AL" and facts["state"]["status"] == "estimate" and facts["state"]["tax"] > 0
        assert any("Alabama tax is an estimate" in c for c in facts["checks"])
    finally:
        store.close()
