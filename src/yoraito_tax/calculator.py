"""Tax calculator for yoraito-tax. All calculations use Decimal, never float for money."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from .state_tax import calculate_state_tax
from .deductions import calculate_itemized_deductions, calculate_above_the_line, calculate_capital_gains
from .self_employment import calculate_schedule_c, calculate_rental_income, calculate_retirement_distribution
from typing import Any
from . import tax_data
from .tax_data import by_status, bracket_tax, table_status, year_data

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
                                 spouse_blind: bool = False) -> float:
    """Standard deduction for the tax year: the basic amount plus the additional amount for each of age 65 or over and
    blindness, for the taxpayer and (on a joint return) the spouse. The additional amount is the married figure unless
    the taxpayer is unmarried and not a surviving spouse (§ 63(f))."""
    data = year_data(tax_year)
    base = Decimal(by_status(data["standard_deduction"], filing_status))
    unmarried = filing_status in (tax_data.SINGLE, tax_data.HOH)
    per_item = Decimal(data["additional_aged_blind"]["unmarried" if unmarried else "married"])
    items = int(age_65_plus) + int(blind)
    if filing_status == tax_data.MFJ:
        items += int(spouse_65_plus) + int(spouse_blind)
    return float(base + per_item * items)


def calculate_self_employment_tax(net_profit: float) -> tuple[float, float]:
    """Calculate self-employment tax (Schedule SE).

    Returns: (se_tax, se_deduction) where se_deduction is the deductible portion.
    """
    profit = Decimal(str(net_profit))
    # SE tax = 15.3% of 92.35% of net profit
    se_base = profit * Decimal("0.9235")
    se_tax = se_base * Decimal("0.153")
    se_deduction = se_tax / 2  # half of SE tax is deductible
    return float(se_tax), float(se_deduction)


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
    line22 = bracket_tax(line5, filing_status, tax_year)
    line23 = line18 + line21 + line22
    line24 = bracket_tax(line1, filing_status, tax_year)
    tax = min(line23, line24)
    return {"tax": float(tax), "ordinary_income": float(line5), "taxed_at_0": float(line9), "taxed_at_15": float(line17),
            "taxed_at_20": float(line20), "tax_on_ordinary_income": float(line22), "tax_without_worksheet": float(line24)}


def calculate_effective_rate(total_tax: float, total_income: float) -> float:
    """Calculate effective tax rate."""
    if total_income == 0:
        return 0.0
    return round(total_tax / total_income * 100, 2)


def calculate_ctc(num_qualifying_children: int, agi: float, filing_status: str, tax_year: int = DEFAULT_TAX_YEAR) -> float:
    """Calculate Child Tax Credit: the tax year's amount per qualifying child under 17 ($2,200 for 2025 and 2026)."""
    base_credit = num_qualifying_children * year_data(tax_year)["child_tax_credit"]["per_child"]
    # Phase-out starts at $200K (single) / $400K (MFJ)
    phase_out_threshold = 400000 if filing_status == "married_filing_jointly" else 200000
    if agi > phase_out_threshold:
        excess = agi - phase_out_threshold
        reduction = int(excess / 1000) * 50
        base_credit = max(0, base_credit - reduction)
    return float(base_credit)


def calculate_eitc(agi: float, filing_status: str, num_children: int) -> float:
    """Calculate Earned Income Tax Credit (2025). Simplified."""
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
    # The return's tax year: every figure comes from tax_data for this year
    tax_year: int = DEFAULT_TAX_YEAR,
) -> dict:
    """Calculate a full tax return.

    Returns a dict with all calculations, line items, and summary.
    """
    year_data(tax_year)                  # refuse an unsupported year before calculating anything
    calculations = []

    # Total income: every item except payments (withholding and estimated tax are 1040 lines 25 and 26, not income)
    from .ingest import is_payment
    # Qualified dividends are part of ordinary dividends (1099-DIV box 1b of box 1a) and capital gain distributions go
    # through Schedule D, so neither is added to income on its own.
    not_income = ("qualified_dividends", "capital_gain_distributions")
    total_income = sum(item.get("amount", 0) for item in income_items
                       if not is_payment(item) and item.get("type") not in not_income)
    qualified_dividends = sum(item.get("amount", 0) for item in income_items if item.get("type") == "qualified_dividends")
    long_term_gains = long_term_gains + sum(item.get("amount", 0) for item in income_items
                                            if item.get("type") == "capital_gain_distributions")
    calculations.append({"line": "9", "description": "Total income", "amount": total_income})

    # Above-the-line deductions (Schedule 1)
    atl = calculate_above_the_line(
        student_loan_interest=student_loan_interest,
        educator_expenses=educator_expenses,
        hsa_contributions=hsa_contributions,
        ira_contributions=ira_contributions,
        se_tax_deduction=0,  # calculated below
        agi=total_income,
    )
    adjustments = atl["total_above_the_line"]

    # Self-employment income (adds to total income and adjustments)
    se_income = 0.0
    se_tax = 0.0
    se_deduction = 0.0
    if se_gross_receipts > 0:
        se_result = calculate_schedule_c(gross_receipts=se_gross_receipts, other_expenses=se_expenses)
        se_income = se_result["net_profit"]
        total_income += se_income
        se_tax, se_deduction = calculate_self_employment_tax(se_income)
        adjustments += se_deduction

    # Capital gains
    # Schedule D: the net gain, or the loss up to $3,000 ($1,500 MFS); the rest carries over to next year.
    cap_gains = calculate_capital_gains(short_term_gains, short_term_losses, long_term_gains, long_term_losses, filing_status)
    total_income += cap_gains["schedule_d_line"]

    # Rental income
    if rental_income > 0 or rental_expenses > 0:
        from .self_employment import calculate_rental_income
        rental_result = calculate_rental_income(rents_received=rental_income, other=rental_expenses)
        total_income += rental_result["net_income"]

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
        )
        deduction_amount = itemized["total_itemized"]
    elif use_standard:
        deduction_amount = calculate_standard_deduction(filing_status, age_65_plus, blind, tax_year)
    else:
        deduction_amount = sum(d.get("amount", 0) for d in deductions_list if not d.get("type", "").startswith("adjustment_"))

    calculations.append({"line": "12", "description": "Standard/Itemized deduction", "amount": deduction_amount})

    # Taxable income
    taxable_income = max(0, agi - deduction_amount)
    # QBI deduction (simplified: 20% of qualified business income)
    qbi = 0
    for item in income_items:
        if item.get("type") == "self_employment":
            qbi = item.get("amount", 0) * 0.20
    taxable_income = max(0, taxable_income - qbi)
    calculations.append({"line": "15", "description": "Taxable income", "amount": taxable_income})

    # Federal tax: the rate table, or the Qualified Dividends and Capital Gain Tax Worksheet when there are qualified
    # dividends or a net capital gain (0%, 15% and 20% rates).
    federal_tax, marginal_rate, bracket_breakdown = calculate_federal_tax(taxable_income, filing_status, tax_year)
    capital_gain_worksheet = None
    if qualified_dividends > 0 or cap_gains["net_capital_gain"] > 0:
        capital_gain_worksheet = qualified_dividends_capital_gain_tax(
            taxable_income, qualified_dividends, cap_gains["net_capital_gain"], filing_status, tax_year)
        federal_tax = capital_gain_worksheet["tax"]
    calculations.append({"line": "16", "description": "Federal income tax", "amount": federal_tax})

    # Self-employment tax (from Schedule C or income items)
    if se_gross_receipts == 0:
        for item in income_items:
            if item.get("type") == "self_employment":
                se_income = item.get("amount", 0)
                se_tax, se_deduction = calculate_self_employment_tax(se_income)
                if se_tax > 0:
                    calculations.append({"line": "23", "description": "Self-employment tax", "amount": se_tax})
    else:
        if se_tax > 0:
            calculations.append({"line": "23", "description": "Self-employment tax", "amount": se_tax})

    # Additional Medicare Tax (simplified)
    additional_medicare = 0
    medicare_threshold = 250000 if filing_status == "married_filing_jointly" else 200000
    if total_income > medicare_threshold:
        additional_medicare = (total_income - medicare_threshold) * 0.009
    if additional_medicare > 0:
        calculations.append({"line": "24", "description": "Additional Medicare Tax", "amount": additional_medicare})

    # NIIT (simplified)
    niit = 0
    niit_threshold = 250000 if filing_status == "married_filing_jointly" else 200000
    investment_income = sum(item.get("amount", 0) for item in income_items if item.get("type") in ("interest", "dividends", "capital_gains"))
    if total_income > niit_threshold and investment_income > 0:
        niit = min(investment_income, total_income - niit_threshold) * 0.038
    if niit > 0:
        calculations.append({"line": "24", "description": "Net Investment Income Tax", "amount": niit})

    # Total tax before credits
    total_tax_before_credits = federal_tax + se_tax + additional_medicare + niit
    calculations.append({"line": "24", "description": "Total tax", "amount": total_tax_before_credits})

    # Credits
    total_credits = 0
    for credit in credits_list:
        total_credits += credit.get("amount", 0)

    # CTC (if not already in credits_list)
    ctc = calculate_ctc(num_qualifying_children, agi, filing_status, tax_year)
    if ctc > 0 and not any(c.get("type") == "ctc" for c in credits_list):
        total_credits += ctc
        calculations.append({"line": "19", "description": "Child Tax Credit", "amount": ctc})

    # EITC
    eitc = calculate_eitc(agi, filing_status, num_qualifying_children)
    if eitc > 0 and not any(c.get("type") == "eitc" for c in credits_list):
        total_credits += eitc
        calculations.append({"line": "27", "description": "Earned Income Credit", "amount": eitc})

    total_tax = max(0, total_tax_before_credits - total_credits)
    calculations.append({"line": "24", "description": "Tax after credits", "amount": total_tax})

    # Payments: federal tax withheld and estimated tax payments
    total_payments = sum(item.get("amount", 0) for item in income_items if is_payment(item))
    calculations.append({"line": "33", "description": "Total payments", "amount": total_payments})

    # Refund or owed
    refund_or_owed = total_payments - total_tax
    calculations.append({"line": "34", "description": "Refund" if refund_or_owed >= 0 else "Amount owed", "amount": abs(refund_or_owed)})

    effective_rate = calculate_effective_rate(total_tax, total_income)

    # State tax
    state_tax = 0.0
    state_info = {}
    if state:
        itemized_for_state = deduction_amount if use_itemized else 0.0
        state_result = calculate_state_tax(state, taxable_income, filing_status, itemized_deductions=itemized_for_state)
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
        "total_tax_before_credits": total_tax_before_credits,
        "total_credits": total_credits,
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
        "above_the_line": adjustments,
        "itemized_breakdown": calculate_itemized_deductions(medical_expenses=medical_expenses, agi=agi, salt=salt, mortgage_interest=mortgage_interest, charitable_cash=charitable_cash, charitable_noncash=charitable_noncash, casualty_loss=casualty_loss, other_deductions=other_itemized) if use_itemized else None,
        "capital_gains": cap_gains,
        "capital_gain_tax_worksheet": capital_gain_worksheet,
        "qualified_dividends": qualified_dividends,
        "self_employment": {"net_profit": se_income, "se_tax": se_tax} if se_gross_receipts > 0 else None,
    }
