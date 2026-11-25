"""Golden returns: whole returns whose 1040 lines were worked out by hand from the IRS rules, one case per situation.

Each case states its inputs the way the documents give them (W-2 boxes, 1099 amounts, Schedule C, children) and the
lines a correct 2025 or 2026 Form 1040 shows, with the arithmetic in the comment. An adapter feeds the inputs to
calculate_full_return as it is today. A line the calculator gets wrong is marked as an expected failure naming the
review finding (docs: "yoraito-tax review and plan"); the marks are strict, so the PR that fixes a finding must remove
them. Amounts are compared to the dollar (IRS lines are whole dollars), with $2 allowed for rounding.

Tax on taxable income under $100,000 comes from the IRS Tax Table, which taxes the midpoint of each $50 row (1040
instructions, line 16); at $100,000 and over, from the Tax Computation Worksheet (the exact formula).
"""

from dataclasses import dataclass, field

import pytest

from yoraito_tax.calculator import calculate_full_return

TOLERANCE = 2


@dataclass
class Case:
    name: str
    year: int
    status: str
    wages: float = 0.0              # W-2 box 1
    withheld: float = 0.0           # W-2 box 2 and 1099 box 4
    interest: float = 0.0           # 1099-INT box 1
    dividends: float = 0.0          # 1099-DIV box 1a
    qualified_dividends: float = 0.0  # 1099-DIV box 1b (part of box 1a)
    long_term: float = 0.0          # Schedule D net long-term (negative for a loss)
    short_term: float = 0.0         # Schedule D net short-term
    schedule_c_profit: float = 0.0  # Schedule C line 31
    children: int = 0               # qualifying children under 17 who also qualify for EITC
    salt: float = 0.0               # Schedule A
    mortgage_interest: float = 0.0
    iso_spread: float = 0.0         # Form 3921: fair market value less exercise price, shares held at year end
    aotc_students: list = field(default_factory=list)   # Form 1098-T qualified expenses per AOTC student
    form_1095a: dict = field(default_factory=dict)      # yearly totals: enrollment_premium, slcsp, advance_payments
    expected: dict = field(default_factory=dict)   # 1040 line -> amount
    wrong: dict = field(default_factory=dict)      # 1040 line -> finding the calculator fails on


def run(case: Case) -> dict:
    """The calculator's 1040 lines for a case, through the API as it is."""
    items = []
    if case.wages:
        items.append({"type": "wages", "amount": case.wages})
    if case.interest:
        items.append({"type": "interest", "amount": case.interest})
    if case.dividends:
        items.append({"type": "dividends", "amount": case.dividends})
    if case.qualified_dividends:
        items.append({"type": "qualified_dividends", "amount": case.qualified_dividends})
    if case.withheld:
        items.append({"type": "withholding", "amount": case.withheld})
    r = calculate_full_return(
        case.status, items, [], [], tax_year=case.year, num_qualifying_children=case.children,
        long_term_gains=max(case.long_term, 0), long_term_losses=max(-case.long_term, 0),
        short_term_gains=max(case.short_term, 0), short_term_losses=max(-case.short_term, 0),
        se_gross_receipts=case.schedule_c_profit, use_itemized=bool(case.salt or case.mortgage_interest),
        use_standard=not (case.salt or case.mortgage_interest), salt=case.salt, mortgage_interest=case.mortgage_interest,
        iso_exercise_spread=case.iso_spread, aotc_expenses=case.aotc_students, marketplace_coverage=case.form_1095a or None,
    )
    owed = -r["refund_or_owed"]
    return {"9 total income": r["total_income"], "11 AGI": r["agi"], "15 taxable income": r["taxable_income"],
            "16 tax": r["federal_tax"], "17 Schedule 2 part I": r["amt"]["amt"] + ((r["premium_tax_credit"] or {}).get("repayment") or 0), "24 total tax": r["total_tax"], "33 payments": r["total_payments"],
            "34 refund": max(-owed, 0), "37 owed": max(owed, 0)}


CASES = [
    Case("single W-2 with withholding", 2025, "single", wages=75000, withheld=12000, expected={
        "9 total income": 75000, "11 AGI": 75000,
        "15 taxable income": 59250,           # 75,000 - 15,750
        "16 tax": 7955,                       # Tax Table row 59,250-59,300: tax on 59,275 = 7,954.50
        "24 total tax": 7955, "33 payments": 12000, "34 refund": 4045},
        wrong={}),
    Case("long-term gain taxed at 0% and 15%", 2025, "single", wages=40000, long_term=50000, expected={
        "9 total income": 90000, "11 AGI": 90000, "15 taxable income": 74250,
        # Qualified Dividends and Capital Gain Tax Worksheet: ordinary 24,250 -> Tax Table 2,675 (on 24,275);
        # 0% on 48,350 - 24,250 = 24,100; 15% on the other 25,900 = 3,885.
        "16 tax": 6560, "24 total tax": 6560, "37 owed": 6560},
        wrong={}),
    Case("capital loss limited to $3,000", 2025, "single", wages=80000, long_term=-50000, expected={
        "9 total income": 77000, "11 AGI": 77000, "15 taxable income": 61250,
        "16 tax": 8395,                       # Tax Table on 61,275: 5,578.50 + 22% x 12,800
        "24 total tax": 8395, "37 owed": 8395},
        wrong={}),
    Case("capital loss limited to $1,500 when married filing separately", 2025, "married_filing_separately",
         wages=60000, short_term=-10000, expected={
        "9 total income": 58500, "11 AGI": 58500, "15 taxable income": 42750,
        "16 tax": 4895,                       # Tax Table on 42,775: 1,192.50 + 12% x 30,850
        "24 total tax": 4895, "37 owed": 4895},
        wrong={}),
    Case("refundable EITC and ACTC", 2025, "head_of_household", wages=20000, withheld=500, children=2, expected={
        "9 total income": 20000, "11 AGI": 20000, "15 taxable income": 0, "16 tax": 0, "24 total tax": 0,
        # 500 withheld + EITC 7,152 (two children, earned income over 17,880, under the 23,350 phase-out)
        # + ACTC 2,625 (15% of 20,000 - 2,500; under the 2 x 1,700 cap)
        "33 payments": 10277, "34 refund": 10277},
        wrong={}),
    Case("qualified dividends at 0%", 2025, "single", wages=30000, dividends=5000, qualified_dividends=5000, expected={
        "9 total income": 35000, "11 AGI": 35000, "15 taxable income": 19250,
        # worksheet: ordinary 14,250 -> Tax Table 1,475 (on 14,275); the 5,000 of dividends fits under 48,350 at 0%
        "16 tax": 1475, "24 total tax": 1475, "37 owed": 1475},
        wrong={}),
    Case("joint W-2s in 2026", 2026, "married_filing_jointly", wages=120000, withheld=10000, expected={
        "9 total income": 120000, "11 AGI": 120000,
        "15 taxable income": 87800,           # 120,000 - 32,200
        "16 tax": 10043,                      # Tax Table on 87,825: 2,480 + 12% x 63,025
        "24 total tax": 10043, "33 payments": 10000, "37 owed": 43},
        wrong={}),
    Case("self-employed with QBI", 2025, "single", schedule_c_profit=50000, expected={
        # SE tax: 50,000 x 92.35% = 46,175; x 15.3% = 7,064.78. Half, 3,532.39, is an adjustment.
        "9 total income": 50000, "11 AGI": 46468,
        # QBI: 20% of (50,000 - 3,532.39) = 9,293.52, limited to 20% of 30,717.61 = 6,143.52
        "15 taxable income": 24574,
        "16 tax": 2711,                       # Tax Table on 24,575: 1,192.50 + 12% x 12,650
        "24 total tax": 9776,                 # 2,711 + SE tax 7,065
        "37 owed": 9776},
        wrong={}),
    Case("high income: Additional Medicare Tax and NIIT", 2025, "single", wages=260000, interest=20000, expected={
        "9 total income": 280000, "11 AGI": 280000, "15 taxable income": 264250,
        "16 tax": 62035,                      # worksheet: 57,231 + 35% x 13,725
        # + Additional Medicare 0.9% x 60,000 = 540 + NIIT 3.8% x min(20,000, 80,000) = 760
        "24 total tax": 63335, "37 owed": 63335},
        wrong={}),
    Case("SALT over $10,000 deductible under the 2025 cap", 2025, "single", wages=100000, salt=15000,
         mortgage_interest=12000, expected={
        "9 total income": 100000, "11 AGI": 100000,
        "15 taxable income": 73000,           # itemized 15,000 + 12,000 = 27,000
        "16 tax": 10980,                      # Tax Table on 73,025: 5,578.50 + 22% x 24,550
        "24 total tax": 10980, "37 owed": 10980},
        wrong={}),
    Case("EITC with no children in 2026", 2026, "single", wages=15000, expected={
        "9 total income": 15000, "11 AGI": 15000, "15 taxable income": 0, "16 tax": 0, "24 total tax": 0,
        # 664 - 7.65% x (15,000 - 10,860) = 347.29; the EIC table gives about the same
        "33 payments": 347, "34 refund": 347},
        wrong={}),
    Case("AMT on an incentive stock option exercise", 2025, "single", wages=150000, iso_spread=200000, expected={
        "15 taxable income": 134250,
        "16 tax": 25067,                      # worksheet: 17,651 + 24% x 30,900
        # Form 6251: AMTI 134,250 + 15,750 + 200,000 = 350,000; exemption 88,100; 28% x 261,900 - 4,782 = 68,550
        "17 Schedule 2 part I": 43483,        # AMT
        "24 total tax": 68550, "37 owed": 68550},
        wrong={}),
    Case("American opportunity credit before the child tax credit", 2025, "married_filing_jointly", wages=120000,
         withheld=9000, children=1, aotc_students=[4000], expected={
        "15 taxable income": 88500,           # 120,000 - 31,500
        "16 tax": 10146,                      # Tax Table on 88,525: 2,385 + 12% x 64,675
        # Schedule 3: AOTC 2,500, 60% nonrefundable = 1,500; then the child tax credit 2,200
        "24 total tax": 6446,
        "33 payments": 10000,                 # withholding 9,000 + refundable AOTC 1,000 (line 29)
        "34 refund": 3554},
        wrong={}),
    Case("advance premium tax credit repaid up to the 2025 limit", 2025, "single", wages=45000, withheld=3000,
         form_1095a={"enrollment_premium": 6000, "slcsp": 6500, "advance_payments": 5500}, expected={
        "15 taxable income": 29250,
        "16 tax": 3275,                       # Tax Table on 29,275: 1,192.50 + 12% x 17,350
        # Form 8962: 45,000 / 15,060 = 298%; 0.0592 x 45,000 = 2,664; PTC min(6,000, 6,500 - 2,664) = 3,836;
        # excess 1,664, limited to $975 (single, 200% to 300%) on Schedule 2 line 1a
        "17 Schedule 2 part I": 975,
        "24 total tax": 4250, "33 payments": 3000, "37 owed": 1250},
        wrong={}),
]


def _params():
    for case in CASES:
        for line, amount in case.expected.items():
            marks = [pytest.mark.xfail(reason=f"finding {case.wrong[line]}", strict=True)] if line in case.wrong else []
            yield pytest.param(case, line, amount, id=f"{case.name} | {line}", marks=marks)


@pytest.mark.parametrize("case,line,amount", list(_params()))
def test_golden_return_line(case, line, amount):
    got = run(case)[line]
    assert abs(got - amount) <= TOLERANCE, f"{case.name}: line {line} is {got:,.2f}, should be {amount:,}"
