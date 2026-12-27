"""Tax calculator for yoraito-tax. All calculations use Decimal, never float for money."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from .state_tax import calculate_state_tax, state_return  # noqa: F401  (calculate_state_tax kept for importers)
from .deductions import calculate_itemized_deductions, calculate_above_the_line, calculate_capital_gains, schedule_1a
from .self_employment import calculate_schedule_c, calculate_rental_income, calculate_retirement_distribution
from typing import Any
from . import tax_data
from .tax_data import by_status, bracket_tax, regular_tax, table_status, year_data

DEFAULT_TAX_YEAR = 2025

# 2025 Tax Brackets (for 2025 tax year, filed in 2026)
# Source: IRS Rev. Proc. 2024-40. Kept for code that imports it; the calculator reads tax_data by the return's year.
TAX_BRACKETS_2025 = {
    "single": [
        (11925, Decimal("0.10")),
        (48475, Decimal("0.12")),
        (103350, Decimal("0.22")),
        (197300, Decimal("0.24")),
        (250525, Decimal("0.32")),
        (626350, Decimal("0.35")),
        (float("inf"), Decimal("0.37")),
    ],
    "married_filing_jointly": [
        (23850, Decimal("0.10")),
        (96950, Decimal("0.12")),
        (206700, Decimal("0.22")),
        (394600, Decimal("0.24")),
        (501050, Decimal("0.32")),
        (751600, Decimal("0.35")),
        (float("inf"), Decimal("0.37")),
    ],
    "married_filing_separately": [
        (11925, Decimal("0.10")),
        (48475, Decimal("0.12")),
        (103350, Decimal("0.22")),
        (197300, Decimal("0.24")),
        (250525, Decimal("0.32")),
        (375800, Decimal("0.35")),
        (float("inf"), Decimal("0.37")),
    ],
    "head_of_household": [
        (17000, Decimal("0.10")),
        (64850, Decimal("0.12")),
        (103350, Decimal("0.22")),
        (197300, Decimal("0.24")),
        (250500, Decimal("0.32")),
        (626350, Decimal("0.35")),
        (float("inf"), Decimal("0.37")),
    ],
    "qualifying_surviving_spouse": [
        (23850, Decimal("0.10")),
        (96950, Decimal("0.12")),
        (206700, Decimal("0.22")),
        (394600, Decimal("0.24")),
        (501050, Decimal("0.32")),
        (751600, Decimal("0.35")),
        (float("inf"), Decimal("0.37")),
    ],
}

# 2025 Standard Deduction, as P.L. 119-21 set it (Rev. Proc. 2025-32 section 3.01). Kept for code that imports it.
STANDARD_DEDUCTION_2025 = {status: Decimal(by_status(year_data(2025)["standard_deduction"], status))
                           for status in tax_data.STATUSES}

# Additional standard deduction for age 65+ or blind
ADDITIONAL_STANDARD_DEDUCTION_2025 = {
    "single": Decimal("2000"),
    "married_filing_jointly": Decimal("1600"),
    "married_filing_separately": Decimal("1600"),
    "head_of_household": Decimal("2000"),
    "qualifying_surviving_spouse": Decimal("1600"),
}


def calculate_federal_tax(taxable_income: float, filing_status: str, tax_year: int = DEFAULT_TAX_YEAR) -> tuple[float, float, list[dict]]:
    """Calculate federal income tax using the progressive brackets of the tax year (tax_data).

    Returns: (total_tax, marginal_rate, bracket_breakdown)
    """
    income = Decimal(str(taxable_income))
    tops = year_data(tax_year)["brackets"][table_status(filing_status)]
    brackets = [(top, Decimal(rate)) for top, rate in zip(tops + [float("inf")], tax_data.RATES)]

    total_tax = Decimal("0")
    prev_limit = Decimal("0")
    marginal_rate = Decimal("0")
    breakdown = []

    for limit, rate in brackets:
        limit_d = Decimal(str(limit)) if limit != float("inf") else None
        if limit_d is None:
            taxable_in_bracket = income - prev_limit
        else:
            taxable_in_bracket = min(income, limit_d) - prev_limit

        if taxable_in_bracket <= 0:
            break

        tax_in_bracket = taxable_in_bracket * rate
        total_tax += tax_in_bracket
        marginal_rate = rate

        breakdown.append({
            "bracket": f"${prev_limit:,.0f} - ${limit_d:,.0f}" if limit_d else f"Over ${prev_limit:,.0f}",
            "rate": float(rate),
            "taxable": float(taxable_in_bracket),
            "tax": float(tax_in_bracket),
        })

        if limit_d is None:
            break
        prev_limit = limit_d

    return float(total_tax), float(marginal_rate), breakdown


def calculate_standard_deduction(filing_status: str, age_65_plus: bool = False, blind: bool = False,
                                 tax_year: int = DEFAULT_TAX_YEAR, spouse_65_plus: bool = False,
                                 spouse_blind: bool = False, dependent_earned_income: float | None = None) -> float:
    """Standard deduction for the tax year: the basic amount plus the additional amount for each of age 65 or over and
    blindness, for the taxpayer and (on a joint return) the spouse. The additional amount is the married figure unless
    the taxpayer is unmarried and not a surviving spouse (§ 63(f))."""
    data = year_data(tax_year)
    base = Decimal(by_status(data["standard_deduction"], filing_status))
    if dependent_earned_income is not None:
        # Someone another taxpayer can claim: the greater of $1,350 and earned income plus $450, no more than the
        # basic amount (§ 63(c)(5)); the aged and blind amounts are still added.
        dep = data["dependent_standard_deduction"]
        base = min(base, max(Decimal(dep["minimum"]), Decimal(str(dependent_earned_income)) + Decimal(dep["earned_income_plus"])))
    unmarried = filing_status in (tax_data.SINGLE, tax_data.HOH)
    per_item = Decimal(data["additional_aged_blind"]["unmarried" if unmarried else "married"])
    items = int(age_65_plus) + int(blind)
    if filing_status == tax_data.MFJ:
        items += int(spouse_65_plus) + int(spouse_blind)
    return float(base + per_item * items)


def schedule_se(net_profit: float, tax_year: int = DEFAULT_TAX_YEAR, social_security_wages: float = 0.0) -> dict:
    """Schedule SE: net earnings are 92.35% of the profit; none under $400. Social Security tax (12.4%) applies only up
    to the year's wage base less the W-2 Social Security wages already taxed; Medicare tax (2.9%) to all of it. Half
    the tax is an adjustment to income (Schedule 1 line 15)."""
    data = year_data(tax_year)
    earnings = Decimal(str(max(net_profit, 0))) * Decimal(data["se_net_earnings_factor"])
    if earnings < data["se_minimum_net_earnings"]:
        return {"net_earnings": 0.0, "social_security": 0.0, "medicare": 0.0, "tax": 0.0, "deduction": 0.0}
    room = max(Decimal("0"), Decimal(data["social_security_wage_base"]) - Decimal(str(max(social_security_wages, 0))))
    social_security = min(earnings, room) * Decimal(data["se_social_security_rate"])
    medicare = earnings * Decimal(data["se_medicare_rate"])
    tax = social_security + medicare
    return {"net_earnings": float(earnings), "social_security": float(social_security), "medicare": float(medicare),
            "tax": float(tax), "deduction": float(tax / 2)}


def calculate_self_employment_tax(net_profit: float, tax_year: int = DEFAULT_TAX_YEAR,
                                  social_security_wages: float = 0.0) -> tuple[float, float]:
    """Calculate self-employment tax (Schedule SE).

    Returns: (se_tax, se_deduction) where se_deduction is the deductible portion.
    """
    se = schedule_se(net_profit, tax_year, social_security_wages)
    return se["tax"], se["deduction"]


def additional_medicare_tax(medicare_wages: float, se_net_earnings: float, filing_status: str,
                            tax_year: int = DEFAULT_TAX_YEAR) -> float:
    """Form 8959: 0.9% of Medicare wages over the threshold ($250,000 joint, $125,000 separate, $200,000 other), plus
    0.9% of self-employment earnings over what is left of the threshold after wages."""
    data = year_data(tax_year)
    threshold = by_status(data["additional_medicare_threshold"], filing_status)
    on_wages = max(0.0, medicare_wages - threshold)
    on_se = max(0.0, max(se_net_earnings, 0.0) - max(0.0, threshold - medicare_wages))
    return round((on_wages + on_se) * float(data["additional_medicare_rate"]), 2)


def net_investment_income_tax(net_investment_income: float, magi: float, filing_status: str,
                              tax_year: int = DEFAULT_TAX_YEAR) -> float:
    """Form 8960: 3.8% of the smaller of net investment income and modified AGI over the threshold ($250,000 joint
    or surviving spouse, $125,000 separate, $200,000 other)."""
    data = year_data(tax_year)
    threshold = by_status(data["niit_threshold"], filing_status)
    return round(max(0.0, min(net_investment_income, magi - threshold)) * float(data["niit_rate"]), 2)


def qualified_dividends_capital_gain_tax(taxable_income: float, qualified_dividends: float, net_capital_gain: float,
                                        filing_status: str, tax_year: int = DEFAULT_TAX_YEAR) -> dict:
    """The Qualified Dividends and Capital Gain Tax Worksheet (Form 1040 instructions, line 16), line by line.

    Qualified dividends and net capital gain are taxed at 0% up to the year's zero-rate amount, 15% up to the
    15%-rate amount and 20% above; the rest of taxable income at the ordinary rates. The tax is the smaller of that
    and the ordinary tax on all of taxable income. (Unrecaptured section 1250 gain and 28% gain are not separated.)
    """
    data = year_data(tax_year)
    zero_max, fifteen_max = (Decimal(v) for v in by_status(data["capital_gains"], filing_status))
    line1 = Decimal(str(taxable_income))
    line4 = Decimal(str(qualified_dividends)) + Decimal(str(net_capital_gain))
    line5 = max(Decimal("0"), line1 - line4)
    line7 = min(line1, zero_max)
    line8 = min(line5, line7)
    line9 = line7 - line8                             # taxed at 0%
    line10 = min(line1, line4)
    line12 = line10 - line9
    line14 = min(line1, fifteen_max)
    line16 = max(Decimal("0"), line14 - (line5 + line9))
    line17 = min(line12, line16)
    line18 = line17 * Decimal("0.15")
    line20 = line10 - (line9 + line17)
    line21 = line20 * Decimal("0.20")
    line22 = regular_tax(line5, filing_status, tax_year)          # Tax Table under $100,000
    line23 = line18 + line21 + line22
    line24 = regular_tax(line1, filing_status, tax_year)
    tax = min(line23, line24)
    return {"tax": float(tax), "ordinary_income": float(line5), "taxed_at_0": float(line9), "taxed_at_15": float(line17),
            "taxed_at_20": float(line20), "tax_on_ordinary_income": float(line22), "tax_without_worksheet": float(line24)}


def qualified_business_income_deduction(qbi: float, taxable_income_before_qbi: float, net_capital_gain: float,
                                        filing_status: str, tax_year: int = DEFAULT_TAX_YEAR) -> dict:
    """Form 8995 / 8995-A for a business with no W-2 wages or qualified property (a sole proprietor or 1099 worker).

    Up to the year's threshold: 20% of QBI, limited to 20% of taxable income less net capital gain. Over it, the
    deduction phases down across the phase-in range to the wage and property limit, which is zero for such a business
    (Form 8995-A Part III). From 2026, at least $400 when QBI is $1,000 or more (P.L. 119-21). W-2 wages and property
    of a business, and losses carried forward, are not entered here.
    """
    data = year_data(tax_year)["qbi"]
    component = 0.20 * max(qbi, 0.0)
    threshold = by_status(data["threshold"], filing_status)
    end = by_status(data["phase_in_end"], filing_status)
    if taxable_income_before_qbi > threshold:
        share = min(1.0, (taxable_income_before_qbi - threshold) / (end - threshold))
        component = component * (1 - share)
    income_limit = 0.20 * max(0.0, taxable_income_before_qbi - net_capital_gain)
    deduction = min(component, income_limit)
    if data.get("minimum_qbi") and qbi >= data["minimum_qbi"]:
        deduction = max(deduction, float(data["minimum_deduction"]))
    deduction = min(deduction, max(0.0, taxable_income_before_qbi))
    return {"qbi": round(qbi, 2), "component": round(component, 2), "income_limit": round(income_limit, 2),
            "deduction": round(deduction, 2)}


def alternative_minimum_tax(taxable_income: float, regular_tax: float, filing_status: str, tax_year: int = DEFAULT_TAX_YEAR,
                            itemized_taxes: float = 0.0, standard_deduction_taken: float = 0.0, iso_spread: float = 0.0,
                            private_activity_bond_interest: float = 0.0, other_adjustments: float = 0.0,
                            capital_gain_income: float = 0.0, seniors_deduction: float = 0.0) -> dict:
    """Form 6251. AMTI is taxable income plus the taxes deducted on Schedule A (or the standard deduction when not
    itemizing), the bargain element of incentive stock options exercised and held, private activity bond interest and
    any other adjustments. The exemption is reduced by the year's rate (25% for 2025, 50% from 2026) of AMTI over the
    phase-out start. The tentative minimum tax is 26% up to the year's breakpoint and 28% above, with qualified dividends
    and net capital gain (capital_gain_income, the worksheet's line 4) at 0%, 15% and 20% as in Part III: the 0% and 15%
    bands are measured from the ordinary income of the regular-tax return, not from AMTI. AMT is the excess over the
    regular tax. Of the Schedule 1-A deductions only the seniors deduction is added back (2025 Form 6251 line 1a);
    tips, overtime and car loan interest stay deducted. The MFS add-back for very high AMTI, the 25% rate on
    unrecaptured section 1250 gain and the AMT foreign tax credit are not computed."""
    data = year_data(tax_year)["amt"]
    key = "unmarried" if filing_status in ("single", "head_of_household") else filing_status
    # Form 6251 line 1a takes only the Schedule 1-A seniors deduction (line 37) back out of 1040 line 14
    amti = (taxable_income + itemized_taxes + standard_deduction_taken + iso_spread + private_activity_bond_interest
            + other_adjustments + seniors_deduction)
    start = by_status(data["phaseout_start"], key)
    exemption = max(0.0, by_status(data["exemption"], key) - float(data["phaseout_rate"]) * max(0.0, amti - start))
    excess = max(0.0, amti - exemption)
    breakpoint = by_status(data["rate_28_above"], filing_status)

    def at_26_28(amount):
        return 0.26 * amount if amount <= breakpoint else 0.28 * amount - 0.02 * breakpoint

    tentative = at_26_28(excess)
    if capital_gain_income > 0 and excess > 0:
        gains = min(capital_gain_income, excess)                                        # line 22
        ordinary = excess - gains                                                       # line 17
        regular_ordinary = max(0.0, taxable_income - min(capital_gain_income, taxable_income))  # worksheet line 5
        zero_max, fifteen_max = by_status(year_data(tax_year)["capital_gains"], filing_status)
        at_0 = min(gains, max(0.0, zero_max - regular_ordinary))                       # line 23
        at_15 = min(gains - at_0, max(0.0, fifteen_max - max(zero_max, regular_ordinary)))  # lines 26 to 31
        at_20 = gains - at_0 - at_15
        tentative = min(tentative, at_26_28(ordinary) + 0.15 * at_15 + 0.20 * at_20)
    amt = max(0.0, tentative - regular_tax)
    return {"amti": round(amti, 2), "exemption": round(exemption, 2), "tentative_minimum_tax": round(tentative, 2),
            "amt": round(amt, 2)}


def education_credits(aotc_expenses: list | None, llc_expenses: float, magi: float, filing_status: str,
                      tax_year: int = DEFAULT_TAX_YEAR) -> dict:
    """Form 8863: the American opportunity credit per eligible student (100% of the first $2,000 and 25% of the next
    $2,000, 40% refundable) and the lifetime learning credit (20% of up to $10,000 a return), both reduced across the
    MAGI range. None when married filing separately. The student's eligibility (first four years, half-time, no felony
    drug conviction) is the preparer's to confirm."""
    data = year_data(tax_year)["education"]
    if filing_status == "married_filing_separately":
        return {"aotc": 0.0, "aotc_refundable": 0.0, "aotc_nonrefundable": 0.0, "llc": 0.0, "nonrefundable": 0.0}
    second_rate = float(data["aotc_second_rate"])
    aotc = sum(min(max(e, 0.0), data["aotc_first"]) + second_rate * min(max(e - data["aotc_first"], 0.0), data["aotc_second"])
               for e in (aotc_expenses or []))
    llc = float(data["llc_rate"]) * min(max(llc_expenses, 0.0), data["llc_max_expenses"])
    low, high = by_status(data["phaseout"], filing_status)
    share = 1.0 if magi <= low else max(0.0, (high - magi) / (high - low))
    aotc, llc = aotc * share, llc * share
    refundable = aotc * float(data["aotc_refundable_rate"])
    return {"aotc": round(aotc, 2), "aotc_refundable": round(refundable, 2), "aotc_nonrefundable": round(aotc - refundable, 2),
            "llc": round(llc, 2), "nonrefundable": round(aotc - refundable + llc, 2)}


def savers_credit(contributions: float, spouse_contributions: float, agi: float, filing_status: str,
                  tax_year: int = DEFAULT_TAX_YEAR) -> float:
    """Form 8880: 50%, 20% or 10% of up to $2,000 of retirement contributions per person, by AGI. The age, student
    and dependent tests, and distributions that reduce the contributions, are the preparer's to apply."""
    data = year_data(tax_year)["savers_credit"]
    limits = by_status(data["limits"], filing_status)
    rate = next((float(r) for limit, r in zip(limits, data["rates"]) if agi <= limit), 0.0)
    cap = data["max_contribution"]
    eligible = min(max(contributions, 0.0), cap) + (min(max(spouse_contributions, 0.0), cap) if filing_status == "married_filing_jointly" else 0.0)
    return round(eligible * rate, 2)


def _poverty_line(tax_year: int, family_size: int, state: str = "") -> int:
    """Form 8962 line 4: the poverty line for the family size (48 states and DC, Alaska or Hawaii)."""
    table = year_data(tax_year)["ptc"]["poverty_line"]
    region = (state or "").strip().upper()
    region = {"ALASKA": "AK", "HAWAII": "HI"}.get(region, region)
    first, each = table.get(region, table["contiguous"])
    return first + each * (max(1, family_size) - 1)


def applicable_figure(fpl_percent: int, tax_year: int = DEFAULT_TAX_YEAR):
    """Form 8962 line 7 (Table 2): the share of household income the family pays, interpolated within the band and
    rounded to four places; None when the household income is too high for any credit."""
    data = year_data(tax_year)["ptc"]
    for low, high, initial, final in data["applicable_percentage"]:
        if fpl_percent < high:
            start, end = Decimal(initial), Decimal(final)
            share = start + (end - start) * Decimal(max(fpl_percent, low) - low) / Decimal(high - low)
            return (share / 100).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    return None if data["above_400"] is None else (Decimal(data["above_400"]) / 100).quantize(Decimal("0.0001"))


def premium_tax_credit(household_income: float, family_size: int, enrollment_premium, slcsp, advance_payments,
                       filing_status: str, tax_year: int = DEFAULT_TAX_YEAR, state: str = "",
                       mfs_relief: bool = False) -> dict:
    """Form 8962. household_income is line 3 (the modified AGI of the tax family). The three Form 1095-A columns are
    each a yearly total (line 11) or twelve monthly amounts (lines 12 to 23): A enrollment premiums, B the second
    lowest cost silver plan, C advance payments. Married filing separately gets no credit unless the domestic abuse or
    abandonment relief applies. Shared policies, the alternative calculation for the year of marriage and
    self-employed health insurance are not handled.

    Returns the net credit (Schedule 3 line 9, a payment) or the repayment (Schedule 2 line 1a, added to the tax)."""
    data = year_data(tax_year)["ptc"]

    def months(value):
        if isinstance(value, (list, tuple)):
            return [float(v or 0) for v in value] + [0.0] * (12 - len(value))
        return None

    monthly = any(isinstance(v, (list, tuple)) for v in (enrollment_premium, slcsp, advance_payments))
    advance = sum(months(advance_payments)) if monthly and months(advance_payments) else float(advance_payments or 0)
    line4 = _poverty_line(tax_year, family_size, state)
    line5 = int(Decimal(str(household_income)) * 100 / Decimal(line4))          # drop the decimals
    figure = applicable_figure(line5, tax_year)
    eligible = figure is not None and not (filing_status == "married_filing_separately" and not mfs_relief)
    # Under 100% of the poverty line there is a credit only if advance payments were made (instructions, line 5).
    if line5 < 100 and advance <= 0:
        eligible = False
    contribution = int((Decimal(str(household_income)) * (figure or 0)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    if not eligible:
        allowed = 0.0
    elif monthly:
        per_month = int((Decimal(contribution) / 12).quantize(Decimal("1"), rounding=ROUND_HALF_UP))   # line 8b
        premiums = months(enrollment_premium) or [float(enrollment_premium or 0) / 12] * 12
        benchmarks = months(slcsp) or [float(slcsp or 0) / 12] * 12
        allowed = sum(min(p, max(0.0, b - per_month)) for p, b in zip(premiums, benchmarks) if p > 0)
    else:
        allowed = min(float(enrollment_premium or 0), max(0.0, float(slcsp or 0) - contribution))
    net = max(0.0, allowed - advance)                                            # line 26
    excess = max(0.0, advance - allowed)                                         # line 27
    limit = None
    if data["repayment_limit"] is not None:
        for below, single, other in data["repayment_limit"]:
            if line5 < below:
                limit = single if filing_status == "single" else other
                break
    repayment = excess if limit is None else min(excess, limit)                  # line 29
    return {"household_income": round(household_income, 2), "family_size": family_size, "poverty_line": line4,
            "fpl_percent": line5, "applicable_figure": float(figure) if figure is not None else None,
            "annual_contribution": contribution, "eligible": eligible, "premium_tax_credit": round(allowed, 2),
            "advance_payments": round(advance, 2), "net_premium_tax_credit": round(net, 2),
            "excess_advance_payments": round(excess, 2), "repayment_limit": limit, "repayment": round(repayment, 2)}


def taxable_social_security(benefits: float, other_income: float, filing_status: str,
                            mfs_lived_apart: bool = False) -> dict:
    """Social Security Benefits Worksheet (1040 instructions, lines 6a and 6b; Pub. 915). other_income is the
    income other than the benefits less the adjustments other than student loan interest, plus tax-exempt interest.
    The base amounts are in the statute (§ 86) and not indexed: $25,000 and $34,000; $32,000 and $44,000 joint; none
    for married filing separately unless the spouses lived apart all year."""
    half = benefits / 2
    provisional = other_income + half
    if filing_status == "married_filing_jointly":
        first, second = 32000.0, 44000.0
    elif filing_status == "married_filing_separately" and not mfs_lived_apart:
        first, second = 0.0, 0.0
    else:
        first, second = 25000.0, 34000.0
    over = max(0.0, provisional - first)                               # worksheet line 9
    if over <= 0:
        return {"benefits": round(benefits, 2), "provisional_income": round(provisional, 2), "taxable": 0.0}
    band = second - first                                              # line 10
    above = max(0.0, over - band)                                      # line 11
    part = min(min(over, band) / 2, half)                              # lines 12 to 14
    taxable = min(part + 0.85 * above, 0.85 * benefits)                # lines 15 to 18
    return {"benefits": round(benefits, 2), "provisional_income": round(provisional, 2), "taxable": round(taxable, 2)}


def calculate_effective_rate(total_tax: float, total_income: float) -> float:
    """Calculate effective tax rate."""
    if total_income == 0:
        return 0.0
    return round(total_tax / total_income * 100, 2)


def calculate_ctc(num_qualifying_children: int, agi: float, filing_status: str, tax_year: int = DEFAULT_TAX_YEAR) -> float:
    """Calculate Child Tax Credit: the tax year's amount per qualifying child under 17 ($2,200 for 2025 and 2026)."""
    return child_credits(num_qualifying_children, 0, agi, filing_status, tax_year)["child_tax_credit"]


def child_credits(num_children: int, num_other_dependents: int, magi: float, filing_status: str,
                  tax_year: int = DEFAULT_TAX_YEAR) -> dict:
    """Schedule 8812 lines 4-12: the child tax credit and the credit for other dependents after the phase-out.

    The phase-out takes $50 for each $1,000, or fraction of $1,000, of modified AGI over $400,000 (joint) or $200,000
    (§ 24(b)); it reduces the child credit first, then the other-dependent credit.
    """
    import math
    ctc = year_data(tax_year)["child_tax_credit"]
    child = num_children * ctc["per_child"]
    other = num_other_dependents * ctc["other_dependent"]
    start = by_status(ctc["phaseout_start"], filing_status)
    reduction = math.ceil(max(0.0, magi - start) / 1000) * ctc["reduce_per_1000"] if magi > start else 0
    child_after = max(0, child - reduction)
    other_after = max(0, other - max(0, reduction - child))
    return {"child_tax_credit": float(child_after), "other_dependent_credit": float(other_after), "phaseout": float(reduction)}


def additional_child_tax_credit(num_children: int, unused_child_credit: float, earned_income: float,
                                tax_year: int = DEFAULT_TAX_YEAR) -> float:
    """Schedule 8812 Part II-A: the refundable part of the child credit that the tax did not use, up to $1,700 per child
    and 15% of earned income over $2,500. (The Part II-B alternative for three or more children, based on Social
    Security and Medicare taxes paid, is not computed.)"""
    ctc = year_data(tax_year)["child_tax_credit"]
    cap = num_children * ctc["refundable_max"]
    by_earnings = max(0.0, earned_income - ctc["earned_income_floor"]) * float(ctc["refundable_rate"])
    return float(round(max(0.0, min(unused_child_credit, cap, by_earnings)), 2))


EITC_RATES = {0: ("0.0765", "0.0765"), 1: ("0.34", "0.1598"), 2: ("0.40", "0.2106"), 3: ("0.45", "0.2106")}   # § 32(b)(1)


def earned_income_credit(earned_income: float, agi: float, filing_status: str, num_children: int,
                         tax_year: int = DEFAULT_TAX_YEAR, investment_income: float = 0.0) -> float:
    """The earned income credit from the year's table (§ 32): the phase-in rate on earned income up to the maximum,
    reduced by the phase-out rate on earned income or AGI, whichever is larger, over the threshold. No credit when
    investment income is over the year's limit or the return is married filing separately. (The IRS EIC Table rounds
    income to $50 bands, so it can differ by a few dollars; the qualifying-child and age tests are the preparer's.)"""
    if filing_status == "married_filing_separately":
        return 0.0
    data = year_data(tax_year)["eitc"]
    if investment_income > data["investment_income_limit"]:
        return 0.0
    kids = min(max(int(num_children), 0), 3)
    rate_in, rate_out = (Decimal(r) for r in EITC_RATES[kids])
    group = "joint" if filing_status == "married_filing_jointly" else "other"
    maximum = Decimal(data["max_credit"][kids])
    start = Decimal(data["phaseout_start"][group][kids])

    def credit(amount):
        amount = Decimal(str(max(amount, 0)))
        return max(Decimal("0"), min(rate_in * amount, maximum) - rate_out * max(Decimal("0"), amount - start))

    result = credit(earned_income)
    if Decimal(str(agi)) > start:
        result = min(result, credit(agi))
    return float(round(result, 2))


def calculate_eitc(agi: float, filing_status: str, num_children: int, tax_year: int = DEFAULT_TAX_YEAR,
                   earned_income: float | None = None, investment_income: float = 0.0) -> float:
    """Earned Income Tax Credit for the tax year. Earned income defaults to AGI when not given."""
    return earned_income_credit(agi if earned_income is None else earned_income, agi, filing_status, num_children,
                                tax_year, investment_income)


def _old_simplified_eitc(agi: float, filing_status: str, num_children: int) -> float:
    """The earlier simplified estimate (2024 maximums, invented phase-outs). Not used; kept only for reference."""
    # Simplified EITC calculation
    # Max credits: no children $632, 1 child $4,213, 2 children $6,960, 3+ $7,830
    max_credits = {0: 632, 1: 4213, 2: 6960, 3: 7830}
    children = min(num_children, 3)
    max_credit = max_credits.get(children, 7830)

    # Phase-out thresholds (simplified)
    if filing_status == "married_filing_jointly":
        phase_out = 26260 if children == 0 else 30470 if children == 1 else 30470 if children == 2 else 30470
    else:
        phase_out = 18591 if children == 0 else 22720 if children == 1 else 22720 if children == 2 else 22720

    if agi > phase_out:
        return 0.0
    # Simplified: linear phase-in
    if agi < 10000:
        return max_credit * (agi / 10000)
    return max_credit


def calculate_full_return(
    filing_status: str,
    income_items: list[dict],
    deductions_list: list[dict],
    credits_list: list[dict],
    use_standard: bool = True,
    age_65_plus: bool = False,
    blind: bool = False,
    num_dependents: int = 0,
    num_qualifying_children: int = 0,
    state: str = "",
    # Schedule A itemized deductions
    medical_expenses: float = 0.0,
    salt: float = 0.0,
    mortgage_interest: float = 0.0,
    charitable_cash: float = 0.0,
    charitable_noncash: float = 0.0,
    casualty_loss: float = 0.0,
    other_itemized: float = 0.0,
    # Schedule 1 above-the-line
    student_loan_interest: float = 0.0,
    educator_expenses: float = 0.0,
    hsa_contributions: float = 0.0,
    ira_contributions: float = 0.0,
    alimony_paid: float = 0.0,
    # Schedule C self-employment
    se_gross_receipts: float = 0.0,
    se_expenses: float = 0.0,
    # Schedule D capital gains
    short_term_gains: float = 0.0,
    short_term_losses: float = 0.0,
    long_term_gains: float = 0.0,
    long_term_losses: float = 0.0,
    # Schedule E rental
    rental_income: float = 0.0,
    rental_expenses: float = 0.0,
    # Itemized vs standard
    use_itemized: bool = False,
    # Form 6251, Form 8863 and Form 8880 inputs
    iso_exercise_spread: float = 0.0,
    private_activity_bond_interest: float = 0.0,
    aotc_expenses: list | None = None,
    llc_expenses: float = 0.0,
    retirement_contributions: float = 0.0,
    spouse_retirement_contributions: float = 0.0,
    # Social Security Benefits Worksheet: married filing separately and lived apart all year
    mfs_lived_apart: bool = False,
    # Form 8962: Form 1095-A columns (yearly totals or twelve monthly amounts) and the household income items
    marketplace_coverage: dict | None = None,
    ptc_family_size: int = 0,
    household_income_additions: float = 0.0,
    dependents_magi: float = 0.0,
    mfs_ptc_relief: bool = False,
    # Schedule A details and Schedule 1-A (2025 to 2028)
    mortgage_debt: float = 0.0,
    mortgage_grandfathered: bool = False,
    qualified_tips: float = 0.0,
    qualified_overtime: float = 0.0,
    car_loan_interest: float = 0.0,
    spouse_65_plus: bool = False,
    # 1099-R code 1: an exception to the 10% additional tax applies (Form 5329 is then needed to claim it)
    early_distribution_exception: bool = False,
    spouse_blind: bool = False,
    claimed_as_dependent: bool = False,
    # Schedule 1 details
    hsa_family_coverage: bool = False,
    age_50_plus: bool = False,
    age_55_plus: bool = False,
    educators: int = 1,
    # The return's tax year: every figure comes from tax_data for this year
    tax_year: int = DEFAULT_TAX_YEAR,
) -> dict:
    """Calculate a full tax return.

    Returns a dict with all calculations, line items, and summary.
    """
    year_data(tax_year)                  # refuse an unsupported year before calculating anything
    # Gains and rents entered as amounts (not from documents), for Form 8949 and Schedule E
    capital_gain_inputs = {"short": short_term_gains - short_term_losses, "long": long_term_gains - long_term_losses}
    calculations = []

    # Total income: every item except payments (withholding and estimated tax are 1040 lines 25 and 26, not income)
    from .ingest import is_payment
    # Qualified dividends are part of ordinary dividends (1099-DIV box 1b of box 1a) and capital gain distributions go
    # through Schedule D, so neither is added to income on its own.
    # Social security benefits are taxed through their worksheet; 1099-B and K-1 gains go through Schedule D.
    # A 1099-R's gross distribution (box 1) is not income: its taxable part (box 2a) is.
    not_income = ("qualified_dividends", "capital_gain_distributions", "social_security_wages", "medicare_wages",
                  "social_security", "tax_exempt_interest", "short_term_gain", "long_term_gain",
                  "ira_gross", "pension_gross", "early_distribution")
    total_income = sum(item.get("amount", 0) for item in income_items
                       if not is_payment(item) and item.get("type") not in not_income)
    qualified_dividends = sum(item.get("amount", 0) for item in income_items if item.get("type") == "qualified_dividends")
    long_term_gains = long_term_gains + sum(item.get("amount", 0) for item in income_items
                                            if item.get("type") == "capital_gain_distributions")
    for kind in ("short_term_gain", "long_term_gain"):
        net = sum(item.get("amount", 0) for item in income_items if item.get("type") == kind)
        if kind == "short_term_gain":
            short_term_gains, short_term_losses = short_term_gains + max(net, 0), short_term_losses + max(-net, 0)
        else:
            long_term_gains, long_term_losses = long_term_gains + max(net, 0), long_term_losses + max(-net, 0)
    calculations.append({"line": "9", "description": "Total income", "amount": total_income})

    adjustments = 0.0                    # Schedule 1 adjustments: added up once all income is known (below)

    # Self-employment income: Schedule C plus 1099-NEC items (already in total income). One Schedule SE on all of it;
    # half the SE tax is an adjustment however the income came in.
    schedule_c_profit = 0.0
    if se_gross_receipts > 0:
        se_result = calculate_schedule_c(gross_receipts=se_gross_receipts, other_expenses=se_expenses)
        schedule_c_profit = se_result["net_profit"]
        total_income += schedule_c_profit
    se_income = schedule_c_profit + sum(item.get("amount", 0) for item in income_items if item.get("type") == "self_employment")
    wages_total = sum(item.get("amount", 0) for item in income_items if item.get("type") == "wages")
    # W-2 boxes 3 and 5 when the documents give them; otherwise box 1 wages stand in for both.
    social_security_wages = sum(item.get("amount", 0) for item in income_items if item.get("type") == "social_security_wages") \
        or wages_total
    medicare_wages = sum(item.get("amount", 0) for item in income_items if item.get("type") == "medicare_wages") or wages_total
    schedule_se_result = schedule_se(se_income, tax_year, social_security_wages)
    se_tax, se_deduction = schedule_se_result["tax"], schedule_se_result["deduction"]
    adjustments += se_deduction

    # Capital gains
    # Schedule D: the net gain, or the loss up to $3,000 ($1,500 MFS); the rest carries over to next year.
    cap_gains = calculate_capital_gains(short_term_gains, short_term_losses, long_term_gains, long_term_losses, filing_status)
    total_income += cap_gains["schedule_d_line"]

    # Rental income
    rental_net = 0.0
    if rental_income > 0 or rental_expenses > 0:
        from .self_employment import calculate_rental_income
        rental_result = calculate_rental_income(rents_received=rental_income, other=rental_expenses)
        total_income += rental_result["net_income"]
        rental_net = rental_result["net_income"]

    # Schedule 1 adjustments, now that all income is known. The student loan phase-out uses MAGI: income less the
    # other adjustments, before the student loan interest deduction itself.
    schedule_1 = dict(educator_expenses=educator_expenses, hsa_contributions=hsa_contributions, ira_contributions=ira_contributions,
                      se_tax_deduction=se_deduction, alimony_paid=alimony_paid, filing_status=filing_status, tax_year=tax_year,
                      hsa_family_coverage=hsa_family_coverage, age_55_plus=age_55_plus or age_65_plus,
                      age_50_plus=age_50_plus or age_55_plus or age_65_plus, educators=educators)
    before_loan = calculate_above_the_line(student_loan_interest=0, agi=0, **schedule_1)["total_above_the_line"]
    # Social Security Benefits Worksheet: the taxable part of the benefits, from the other income less the
    # adjustments other than student loan interest, plus tax-exempt interest
    ss_benefits = sum(item.get("amount", 0) for item in income_items if item.get("type") == "social_security")
    ss_result = None
    if ss_benefits > 0:
        tax_exempt = sum(item.get("amount", 0) for item in income_items if item.get("type") == "tax_exempt_interest")
        ss_result = taxable_social_security(ss_benefits, total_income - before_loan + tax_exempt, filing_status,
                                            mfs_lived_apart)
        total_income += ss_result["taxable"]
    atl = calculate_above_the_line(student_loan_interest=student_loan_interest, agi=total_income - before_loan, **schedule_1)
    adjustments = atl["total_above_the_line"]

    # Recalculate AGI with all adjustments
    agi = total_income - adjustments
    calculations.append({"line": "11", "description": "Adjusted Gross Income (AGI)", "amount": agi})

    # Deductions
    if use_itemized:
        itemized = calculate_itemized_deductions(
            medical_expenses=medical_expenses, agi=agi,
            salt=salt, mortgage_interest=mortgage_interest,
            charitable_cash=charitable_cash, charitable_noncash=charitable_noncash,
            casualty_loss=casualty_loss, other_deductions=other_itemized,
            filing_status=filing_status, tax_year=tax_year, mortgage_debt=mortgage_debt,
            mortgage_grandfathered=mortgage_grandfathered,
        )
        deduction_amount = itemized["total_itemized"]
    elif use_standard:
        earned_for_dependent = (sum(item.get("amount", 0) for item in income_items if item.get("type") == "wages")
                                + max(0.0, se_income - se_deduction)) if claimed_as_dependent else None
        deduction_amount = calculate_standard_deduction(filing_status, age_65_plus, blind, tax_year, spouse_65_plus,
                                                        spouse_blind, earned_for_dependent)
    else:
        deduction_amount = sum(d.get("amount", 0) for d in deductions_list if not d.get("type", "").startswith("adjustment_"))

    calculations.append({"line": "12", "description": "Standard/Itemized deduction", "amount": deduction_amount})

    # Schedule 1-A (line 13b; 13a from 2026): tips, overtime, car loan interest, seniors; taken with either deduction
    seniors = int(age_65_plus) + (int(spouse_65_plus) if filing_status == "married_filing_jointly" else 0)
    schedule_1a_result = schedule_1a(qualified_tips, qualified_overtime, car_loan_interest, seniors, agi, filing_status, tax_year)
    if schedule_1a_result["total"] > 0:
        calculations.append({"line": "13a" if tax_year >= 2026 else "13b", "description": "Schedule 1-A deductions",
                             "amount": schedule_1a_result["total"]})

    # P.L. 119-21 § 170(p), from 2026: a return that does not itemize deducts cash gifts to charity, up to $1,000
    # ($2,000 joint), on Form 1040 line 12f.
    year_rules = year_data(tax_year)
    charitable_rules = year_rules.get("charitable")
    nonitemizer_charitable = 0.0
    if charitable_rules and use_standard and not use_itemized and charitable_cash > 0:
        nonitemizer_charitable = min(float(charitable_cash),
                                     float(by_status(charitable_rules["nonitemizer_max"], filing_status)))
        calculations.append({"line": "12f", "description": "Charitable contribution deduction for non-itemizers",
                             "amount": nonitemizer_charitable})

    def taxable_and_qbi(deduction: float) -> tuple[float, dict]:
        before_qbi = max(0, agi - deduction - nonitemizer_charitable - schedule_1a_result["total"])
        # QBI deduction (Form 8995): 20% of qualified business income (self-employment profit less the deductible
        # half of SE tax), limited to 20% of taxable income before it less net capital gain and qualified dividends.
        result = qualified_business_income_deduction(
            max(0.0, se_income - se_deduction) if se_income > 0 else 0.0, before_qbi,
            cap_gains["net_capital_gain"] + qualified_dividends, filing_status, tax_year)
        return max(0, before_qbi - result["deduction"]), result

    # Taxable income
    taxable_income, qbi_result = taxable_and_qbi(deduction_amount)
    # P.L. 119-21 § 68, from 2026: itemized deductions are reduced by 2/37 of the lesser of the deductions and the
    # taxable income worked out without this rule, plus the deductions, above the start of the 37% bracket.
    limitation = year_rules.get("itemized_limitation")
    if limitation and use_itemized and deduction_amount > 0:
        numerator, denominator = (int(part) for part in limitation["rate"].split("/"))
        top_bracket_start = year_rules["brackets"][table_status(filing_status)][-1]
        over_top = max(0.0, taxable_income + deduction_amount - top_bracket_start)
        reduction = round(min(deduction_amount, over_top) * numerator / denominator, 2)
        itemized["section_68_reduction"] = reduction
        if reduction > 0:
            deduction_amount = round(deduction_amount - reduction, 2)
            itemized["total_itemized"] = deduction_amount
            calculations.append({"line": "12e", "description": f"Itemized deductions after the § 68 limitation "
                                 f"(reduced by {reduction:,.2f})", "amount": deduction_amount})
            taxable_income, qbi_result = taxable_and_qbi(deduction_amount)
    qbi = qbi_result["deduction"]
    calculations.append({"line": "15", "description": "Taxable income", "amount": taxable_income})

    # Federal tax: the rate table, or the Qualified Dividends and Capital Gain Tax Worksheet when there are qualified
    # dividends or a net capital gain (0%, 15% and 20% rates).
    federal_tax, marginal_rate, bracket_breakdown = calculate_federal_tax(taxable_income, filing_status, tax_year)
    # Line 16 is the Tax Table amount under $100,000 (1040 instructions); the breakdown still shows the rate table.
    federal_tax = float(regular_tax(taxable_income, filing_status, tax_year))
    capital_gain_worksheet = None
    if qualified_dividends > 0 or cap_gains["net_capital_gain"] > 0:
        capital_gain_worksheet = qualified_dividends_capital_gain_tax(
            taxable_income, qualified_dividends, cap_gains["net_capital_gain"], filing_status, tax_year)
        federal_tax = capital_gain_worksheet["tax"]
    calculations.append({"line": "16", "description": "Federal income tax", "amount": federal_tax})

    # Form 8962: the net premium tax credit is a payment (Schedule 3 line 9); excess advance payments are repaid on
    # Schedule 2 line 1a. Household income is AGI plus tax-exempt interest, untaxed social security and excluded
    # foreign income (household_income_additions) and the modified AGI of dependents who must file.
    ptc = None
    if marketplace_coverage:
        size = ptc_family_size or (1 + (filing_status == "married_filing_jointly") + num_qualifying_children + num_dependents)
        ptc = premium_tax_credit(agi + household_income_additions + dependents_magi, size,
                                 marketplace_coverage.get("enrollment_premium", 0), marketplace_coverage.get("slcsp", 0),
                                 marketplace_coverage.get("advance_payments", 0), filing_status, tax_year, state,
                                 mfs_ptc_relief)
    aptc_repayment = ptc["repayment"] if ptc else 0.0
    net_ptc = ptc["net_premium_tax_credit"] if ptc else 0.0
    if aptc_repayment > 0:
        calculations.append({"line": "17", "description": "Excess advance premium tax credit repayment (Form 8962)",
                             "amount": aptc_repayment})

    # Line 17: alternative minimum tax (Form 6251, Schedule 2 line 2). Form 6251 line 10 counts Schedule 2 line 1z
    # (the APTC repayment) as regular tax.
    amt_result = alternative_minimum_tax(
        taxable_income, federal_tax + aptc_repayment, filing_status, tax_year,
        itemized_taxes=itemized["salt"] if use_itemized else 0.0,
        standard_deduction_taken=deduction_amount if not use_itemized and use_standard else 0.0,
        iso_spread=iso_exercise_spread, private_activity_bond_interest=private_activity_bond_interest,
        capital_gain_income=cap_gains["net_capital_gain"] + qualified_dividends,
        seniors_deduction=schedule_1a_result["seniors"])
    amt = amt_result["amt"]
    if amt > 0:
        calculations.append({"line": "17", "description": "Alternative minimum tax (Form 6251)", "amount": amt})

    # Schedule 2: self-employment tax (line 4), Additional Medicare Tax (Form 8959, line 11), NIIT (Form 8960, line 12)
    if se_tax > 0:
        calculations.append({"line": "23", "description": "Self-employment tax", "amount": se_tax})
    additional_medicare = additional_medicare_tax(medicare_wages, schedule_se_result["net_earnings"], filing_status, tax_year)
    if additional_medicare > 0:
        calculations.append({"line": "23", "description": "Additional Medicare Tax (Form 8959)", "amount": additional_medicare})
    # Net investment income: interest, dividends, Schedule D gain (or allowed loss) and net rental income.
    rental_nii = rental_net + sum(item.get("amount", 0) for item in income_items if item.get("type") in ("rental", "royalties"))
    net_investment_income = max(0.0, sum(item.get("amount", 0) for item in income_items if item.get("type") in ("interest", "dividends", "capital_gains"))
                                + cap_gains["schedule_d_line"] + rental_nii)
    niit = net_investment_income_tax(net_investment_income, agi, filing_status, tax_year)
    if niit > 0:
        calculations.append({"line": "23", "description": "Net investment income tax (Form 8960)", "amount": niit})

    # Schedule 2 line 8 (2026: line 5): 10% of the taxable part of an early distribution (1099-R code 1). With code 1
    # shown and no exception claimed, Form 5329 is not required: the amount goes straight on the line and its box is
    # checked (Form 5329 instructions; Pub. 575). An exception needs Form 5329, which this return does not prepare.
    early_base = sum(item.get("amount", 0) for item in income_items if item.get("type") == "early_distribution")
    early_tax = 0.0 if early_distribution_exception else round(early_base * 0.10, 2)
    if early_tax > 0:
        calculations.append({"line": "23", "description": "Additional tax on early distributions (10%)", "amount": early_tax})

    # Total tax before credits
    total_tax_before_credits = federal_tax + aptc_repayment + amt + se_tax + additional_medicare + niit + early_tax
    calculations.append({"line": "24", "description": "Total tax", "amount": total_tax_before_credits})

    # Credits in the order of the form. Nonrefundable credits (line 19 CTC and ODC, Schedule 3 line 8) reduce only the
    # income tax (line 18) and never below zero; the other taxes (line 23: SE tax, Additional Medicare Tax, NIIT) are
    # added after. Refundable credits (EITC line 27, ACTC line 28) are payments on line 33, so they can be refunded.
    # A credit given in credits_list with type "ctc" or "eitc" replaces the computed one; other given credits are
    # nonrefundable.
    earned_income = sum(item.get("amount", 0) for item in income_items if item.get("type") == "wages") \
        + max(0.0, se_income - se_deduction)
    investment_income = sum(item.get("amount", 0) for item in income_items if item.get("type") in ("interest", "dividends")) \
        + max(0.0, cap_gains["schedule_d_line"])
    given = {c.get("type"): c.get("amount", 0) for c in credits_list if c.get("type") in ("ctc", "eitc")}
    other_nonrefundable = sum(c.get("amount", 0) for c in credits_list if c.get("type") not in ("ctc", "eitc"))
    kids = child_credits(num_qualifying_children, num_dependents, agi, filing_status, tax_year)
    child_credit = given.get("ctc", kids["child_tax_credit"])
    education = education_credits(aotc_expenses, llc_expenses, agi, filing_status, tax_year)
    savers = savers_credit(retirement_contributions, spouse_retirement_contributions, agi, filing_status, tax_year)
    line18 = federal_tax + aptc_repayment + amt
    # Schedule 3 credits (education, Saver's, others given) come off line 18 first: the child tax credit is limited
    # to what they leave (Schedule 8812 Credit Limit Worksheet A), and the rest of it can be refunded as ACTC.
    nonrefundable_other = min(line18, other_nonrefundable + education["nonrefundable"] + savers)
    if nonrefundable_other > 0:
        calculations.append({"line": "20", "description": "Schedule 3 nonrefundable credits", "amount": nonrefundable_other})
    nonrefundable_child = min(line18 - nonrefundable_other, child_credit + kids["other_dependent_credit"])
    if nonrefundable_child > 0:
        calculations.append({"line": "19", "description": "Child tax credit and credit for other dependents", "amount": nonrefundable_child})
    line22 = max(0.0, line18 - nonrefundable_child - nonrefundable_other)
    other_taxes = se_tax + additional_medicare + niit + early_tax
    total_tax = line22 + other_taxes
    calculations.append({"line": "24", "description": "Tax after credits", "amount": total_tax})

    # Schedule 8812 line 16a: the credit not used against the tax (capped by $1,700 a child below)
    unused_child = max(0.0, child_credit + kids["other_dependent_credit"] - nonrefundable_child) if num_qualifying_children else 0.0
    actc = additional_child_tax_credit(num_qualifying_children, unused_child, earned_income, tax_year)
    eitc = given.get("eitc", earned_income_credit(earned_income, agi, filing_status, num_qualifying_children, tax_year,
                                                  investment_income))
    if eitc > 0:
        calculations.append({"line": "27", "description": "Earned Income Credit", "amount": eitc})
    if actc > 0:
        calculations.append({"line": "28", "description": "Additional child tax credit", "amount": actc})
    aotc_refundable = education["aotc_refundable"]
    if aotc_refundable > 0:
        calculations.append({"line": "29", "description": "American opportunity credit, refundable part", "amount": aotc_refundable})
    if net_ptc > 0:
        calculations.append({"line": "31", "description": "Net premium tax credit (Form 8962)", "amount": net_ptc})
    total_credits = nonrefundable_child + nonrefundable_other + eitc + actc + aotc_refundable + net_ptc

    # Payments: federal tax withheld and estimated tax payments (line 25, 26) and refundable credits (27, 28)
    withheld = sum(item.get("amount", 0) for item in income_items if is_payment(item))
    total_payments = withheld + eitc + actc + aotc_refundable + net_ptc
    calculations.append({"line": "33", "description": "Total payments", "amount": total_payments})

    # Refund or owed
    refund_or_owed = total_payments - total_tax
    calculations.append({"line": "34", "description": "Refund" if refund_or_owed >= 0 else "Amount owed", "amount": abs(refund_or_owed)})

    effective_rate = calculate_effective_rate(total_tax, total_income)

    # State tax: from the state's own starting point (federal AGI, or federal taxable income for the states that start
    # there), with its own deductions and exemptions; it used to start every state from federal taxable income
    state_tax = 0.0
    state_info = {}
    if state:
        itemized_for_state = deduction_amount if use_itemized else 0.0
        state_result = state_return(state, filing_status, agi, taxable_income,
                                    dependents=num_qualifying_children + num_dependents,
                                    itemized_deductions=itemized_for_state, tax_year=tax_year)
        state_tax = state_result.get("tax", 0.0)
        state_info = state_result

    return {
        "filing_status": filing_status,
        "tax_year": tax_year,
        "total_income": total_income,
        "agi": agi,
        "taxable_income": taxable_income,
        "federal_tax": federal_tax,
        "self_employment_tax": se_tax,
        "additional_medicare": additional_medicare,
        "niit": niit,
        "early_distribution_tax": early_tax, "early_distribution_base": round(early_base, 2),
        "early_distribution_exception": bool(early_distribution_exception and early_base),
        "total_tax_before_credits": total_tax_before_credits,
        "total_credits": total_credits,
        "credits": {"child_tax_credit": child_credit, "other_dependent_credit": kids["other_dependent_credit"],
                    "nonrefundable_child_credits": nonrefundable_child, "other_nonrefundable": nonrefundable_other,
                    "additional_child_tax_credit": actc, "earned_income_credit": eitc,
                    "education": education, "savers_credit": savers,
                    "earned_income": earned_income, "investment_income": investment_income},
        "total_tax": total_tax,
        "total_payments": total_payments,
        "refund_or_owed": refund_or_owed,
        "effective_rate": effective_rate,
        "marginal_rate": marginal_rate,
        "state_tax": state_tax,
        "state_info": state_info,
        "bracket_breakdown": bracket_breakdown,
        "calculations": calculations,
        "standard_deduction": deduction_amount if use_standard else 0,
        "itemized_deduction": deduction_amount if use_itemized else 0,
        "nonitemizer_charitable": nonitemizer_charitable,
        "above_the_line": adjustments,
        "schedule_1": atl,
        "qbi": qbi_result,
        "amt": amt_result,
        "premium_tax_credit": ptc,
        "itemized_breakdown": itemized if use_itemized else None,
        "schedule_1a": schedule_1a_result,
        "schedule_1a_inputs": {"qualified_tips": qualified_tips, "qualified_overtime": qualified_overtime,
                               "car_loan_interest": car_loan_interest, "you_65": age_65_plus,
                               "spouse_65": spouse_65_plus and filing_status == "married_filing_jointly"},
        # Form 1040 page 2, lines 12a and 12d: the boxes behind the standard deduction's extra amounts
        "line_12_boxes": {"born_before": age_65_plus, "blind": blind, "you_dependent": claimed_as_dependent,
                          **({"spouse_born_before": spouse_65_plus, "spouse_blind": spouse_blind}
                             if filing_status == "married_filing_jointly" else {})},
        "capital_gains": cap_gains,
        "capital_gain_tax_worksheet": capital_gain_worksheet,
        "qualified_dividends": qualified_dividends,
        "self_employment": {"net_profit": se_income, "se_tax": se_tax} if se_gross_receipts > 0 else None,
        "schedule_se": schedule_se_result if se_income else None,
        "medicare_wages": medicare_wages, "net_investment_income": net_investment_income,
        "rental_net": rental_net,
        "capital_gain_inputs": capital_gain_inputs,
        "rental_income_entered": rental_income, "rental_expenses_entered": rental_expenses,
        "rental_nii": rental_nii,
        "social_security": ss_result,
        "ptc_inputs": {"coverage": marketplace_coverage, "additions": household_income_additions,
                       "dependents_magi": dependents_magi, "state": state},
        "education_inputs": {"aotc_expenses": list(aotc_expenses or []), "llc_expenses": llc_expenses},
        "amt_inputs": {"iso_spread": iso_exercise_spread, "private_activity_bond_interest": private_activity_bond_interest},
        "dependent_counts": {"qualifying_children": num_qualifying_children, "other_dependents": num_dependents},
        "savers_inputs": {"you": retirement_contributions, "spouse": spouse_retirement_contributions},
        "schedule_c": se_result if se_gross_receipts > 0 else None,
        "social_security_wages": social_security_wages,
    }
