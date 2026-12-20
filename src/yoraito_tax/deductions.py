"""Deduction calculations for yoraito-tax (Schedule A, Schedule 1)."""

from __future__ import annotations

from decimal import Decimal


def calculate_itemized_deductions(
    medical_expenses: float = 0.0,
    agi: float = 0.0,
    salt: float = 0.0,
    mortgage_interest: float = 0.0,
    charitable_cash: float = 0.0,
    charitable_noncash: float = 0.0,
    casualty_loss: float = 0.0,
    other_deductions: float = 0.0,
    filing_status: str = "",
    tax_year: int = 2025,
    mortgage_debt: float = 0.0,
    mortgage_grandfathered: bool = False,
) -> dict:
    """Calculate itemized deductions (Schedule A) with the tax year's SALT cap.

    agi is also the MAGI for the SALT reduction. mortgage_debt is the average balance of the home acquisition debt;
    when given, interest is limited to the share on the first $750,000 ($375,000 MFS; $1,000,000 / $500,000 for debt
    from before 16 December 2017). When it is not given, all the interest is taken.
    Returns dict with individual deduction amounts and total.
    """
    from .tax_data import by_status, year_data
    salt_rules = year_data(tax_year)["salt"]
    status = filing_status or "single"
    # Medical: only amount above 7.5% of AGI
    medical_threshold = agi * 0.075
    medical_deduction = max(0, medical_expenses - medical_threshold)

    # SALT (§ 164(b)(7)): the year's cap, reduced by 30% of MAGI over the threshold, but not below the floor
    cap = float(by_status(salt_rules["cap"], status))
    over = max(0.0, agi - by_status(salt_rules["magi_threshold"], status))
    salt_cap = max(float(by_status(salt_rules["floor"], status)), cap - float(salt_rules["reduction_rate"]) * over)
    salt_capped = min(salt, salt_cap)

    # Mortgage interest on home acquisition debt up to the limit (§ 163(h)(3)(F))
    limit = (1000000.0 if mortgage_grandfathered else 750000.0) / (2 if status == "married_filing_separately" else 1)
    mortgage_deduction = mortgage_interest
    if mortgage_debt > limit:
        mortgage_deduction = mortgage_interest * limit / mortgage_debt

    # Charitable: cash limited to 60% of AGI, non-cash to 30% of AGI
    charitable_cash_capped = min(charitable_cash, agi * 0.60)
    charitable_noncash_capped = min(charitable_noncash, agi * 0.30)
    charitable_total = charitable_cash_capped + charitable_noncash_capped
    # P.L. 119-21 § 170(b)(1)(I), from 2026: gifts count only above 0.5% of the contribution base (AGI)
    charitable_rules = year_data(tax_year).get("charitable")
    charitable_floor = float(charitable_rules["itemizer_floor_rate"]) * agi if charitable_rules else 0.0
    charitable_total = max(0.0, charitable_total - charitable_floor)

    # Casualty loss: only federally declared disasters, amount above 10% of AGI
    casualty_threshold = agi * 0.10
    casualty_deduction = max(0, casualty_loss - casualty_threshold)

    total = (medical_deduction + salt_capped + mortgage_deduction +
             charitable_total + casualty_deduction + other_deductions)

    return {
        "medical_expenses": round(medical_expenses, 2),
        "mortgage_interest_paid": round(mortgage_interest, 2),
        "medical": round(medical_deduction, 2),
        "medical_threshold": round(medical_threshold, 2),
        "salt": round(salt_capped, 2),
        "salt_uncapped": round(salt, 2),
        "salt_cap": round(salt_cap, 2),
        "mortgage_debt_limit": limit,
        "mortgage": round(mortgage_deduction, 2),
        "charitable_cash": round(charitable_cash_capped, 2),
        "charitable_noncash": round(charitable_noncash_capped, 2),
        "charitable_floor": round(charitable_floor, 2),
        "charitable_total": round(charitable_total, 2),
        "casualty": round(casualty_deduction, 2),
        "other": round(other_deductions, 2),
        "total_itemized": round(total, 2),
    }


def schedule_1a(qualified_tips: float = 0.0, qualified_overtime: float = 0.0, car_loan_interest: float = 0.0,
                seniors: int = 0, magi: float = 0.0, filing_status: str = "", tax_year: int = 2025) -> dict:
    """Schedule 1-A (P.L. 119-21, tax years 2025 to 2028): deductions taken whether or not the return itemizes.

    Tips up to $25,000 and overtime premium up to $12,500 ($25,000 joint), each reduced by $100 for each $1,000 of
    MAGI over $150,000 ($300,000 joint), not available when married filing separately; car loan interest up to $10,000,
    reduced by $200 for each $1,000 or part of $1,000 over $100,000 ($200,000 joint); $6,000 for each taxpayer or spouse
    65 or older, each reduced by 6% of MAGI over $75,000 ($150,000 joint), not available when married filing
    separately. The tips and overtime reductions count whole $1,000s of excess.
    """
    import math
    from .tax_data import by_status, year_data
    data = year_data(tax_year).get("schedule_1a")
    status = filing_status or "single"
    if not data or tax_year > 2028:
        return {"tips": 0.0, "overtime": 0.0, "car_loan_interest": 0.0, "seniors": 0.0, "total": 0.0}
    separate = status == "married_filing_separately"

    def reduced(amount, rule, cap, round_up=False):
        over = max(0.0, magi - by_status(rule["phaseout_start"], status))
        thousands = math.ceil(over / 1000) if round_up else math.floor(over / 1000)
        return max(0.0, min(amount, cap) - thousands * rule["reduce_per_1000"])

    tips = 0.0 if separate else reduced(qualified_tips, data["qualified_tips"], data["qualified_tips"]["max"])
    overtime = 0.0 if separate else reduced(qualified_overtime, data["qualified_overtime"],
                                            by_status(data["qualified_overtime"]["max"], status))
    # § 163(h)(4)(C): $200 for each $1,000 "or portion thereof" (Schedule 1-A line 28 rounds up)
    car = reduced(car_loan_interest, data["car_loan_interest"], data["car_loan_interest"]["max"], round_up=True)
    senior_rule = data["senior"]
    senior = 0.0
    if seniors and not separate:
        over = max(0.0, magi - by_status(senior_rule["phaseout_start"], status))
        # each senior's $6,000 is reduced on its own (Schedule 1-A lines 35, 36a and 36b)
        senior = seniors * max(0.0, senior_rule["per_person"] - float(senior_rule["phaseout_rate"]) * over)
    total = tips + overtime + car + senior
    return {"tips": round(tips, 2), "overtime": round(overtime, 2), "car_loan_interest": round(car, 2),
            "seniors": round(senior, 2), "total": round(total, 2)}


def calculate_above_the_line(
    student_loan_interest: float = 0.0,
    educator_expenses: float = 0.0,
    hsa_contributions: float = 0.0,
    ira_contributions: float = 0.0,
    se_tax_deduction: float = 0.0,
    se_health_insurance: float = 0.0,
    alimony_paid: float = 0.0,
    moving_expenses: float = 0.0,
    agi: float = 0.0,
    filing_status: str = "",
    tax_year: int = 2025,
    hsa_family_coverage: bool = False,
    age_55_plus: bool = False,
    age_50_plus: bool = False,
    educators: int = 1,
) -> dict:
    """Calculate above-the-line deductions (Schedule 1, Part II), with the tax year's limits from tax_data.

    agi is the modified AGI for the student loan phase-out: income before the student loan interest deduction.
    Returns dict with individual amounts and total.
    """
    from .tax_data import year_data
    data = year_data(tax_year)
    # Student loan interest: up to $2,500, phased out over the year's MAGI range (joint or other); none for MFS.
    loan = data["student_loan_interest"]
    student_loan = min(student_loan_interest, float(loan["max"]))
    low, high = loan["phaseout"]["joint" if filing_status == "married_filing_jointly" else "other"]
    if filing_status == "married_filing_separately":
        student_loan = 0.0
    elif agi > low:
        student_loan = max(0.0, student_loan * (1 - min(1.0, (agi - low) / (high - low))))

    # Educator expenses: the year's amount per eligible educator, two on a joint return
    educator = min(educator_expenses, float(data["educator_expenses"]) * max(1, min(educators, 2 if filing_status == "married_filing_jointly" else 1)))

    # HSA: the year's self-only or family limit, plus the catch-up from age 55
    hsa_limit = data["hsa"]["family" if hsa_family_coverage else "self"] + (data["hsa"]["catch_up_55"] if age_55_plus else 0)
    hsa = min(hsa_contributions, float(hsa_limit))

    # IRA: the year's limit plus the catch-up from age 50. The deductible amount also phases out for someone covered
    # by a workplace plan; that is not computed here (see ira_phaseout_not_applied).
    ira = min(ira_contributions, float(data["ira"]["limit"] + (data["ira"]["catch_up_50"] if age_50_plus else 0)))

    total = (student_loan + educator + hsa + ira + se_tax_deduction +
             se_health_insurance + alimony_paid + moving_expenses)

    return {
        "student_loan_interest": round(student_loan, 2),
        "educator_expenses": round(educator, 2),
        "hsa": round(hsa, 2),
        "ira": round(ira, 2),
        "se_tax_deduction": round(se_tax_deduction, 2),
        "se_health_insurance": round(se_health_insurance, 2),
        "alimony_paid": round(alimony_paid, 2),
        "moving_expenses": round(moving_expenses, 2),
        "total_above_the_line": round(total, 2),
        "ira_phaseout_not_applied": ira > 0,
    }


def calculate_capital_gains(
    short_term_gains: float = 0.0,
    short_term_losses: float = 0.0,
    long_term_gains: float = 0.0,
    long_term_losses: float = 0.0,
    filing_status: str = "",
) -> dict:
    """Calculate capital gains/losses (Schedule D).

    Returns dict with net gains/losses, the loss deductible this year ($3,000, or $1,500 when married filing
    separately, § 1211(b)) and the carryover. "schedule_d_line" is what goes on Form 1040 line 7: the net gain, or the
    deductible loss.
    """
    net_short = short_term_gains - short_term_losses
    net_long = long_term_gains - long_term_losses

    # Net capital gain/loss
    if net_short > 0 and net_long < 0:
        # Short-term gain, long-term loss: offset
        if abs(net_long) >= net_short:
            net_long += net_short
            net_short = 0
        else:
            net_short -= abs(net_long)
            net_long = 0
    elif net_short < 0 and net_long > 0:
        if abs(net_short) >= net_long:
            net_short += net_long
            net_long = 0
        else:
            net_long -= abs(net_short)
            net_short = 0

    total_net = net_short + net_long

    # Capital loss deduction: max $3,000 ($1,500 MFS)
    limit = 1500 if filing_status == "married_filing_separately" else 3000
    deductible_loss = min(0, total_net)
    deductible_loss = max(-limit, deductible_loss)
    carryover = total_net - deductible_loss

    return {
        "net_short_term": round(net_short, 2),
        "net_long_term": round(net_long, 2),
        "total_net": round(total_net, 2),
        "deductible_loss": round(deductible_loss, 2),
        "carryover": round(carryover, 2),
        "is_gain": total_net > 0,
        "loss_limit": limit,
        "schedule_d_line": round(total_net if total_net > 0 else deductible_loss, 2),
        # Net capital gain for the tax worksheet: the net long-term gain, no more than the total net gain (Schedule D
        # lines 15 and 16), never below zero.
        "net_capital_gain": round(max(0.0, min(net_long, total_net)), 2),
    }
