"""Self-employment calculations for yoraito-tax (Schedule C, Schedule SE)."""

from __future__ import annotations

from decimal import Decimal


def calculate_schedule_c(
    gross_receipts: float = 0.0,
    cost_of_goods_sold: float = 0.0,
    advertising: float = 0.0,
    car_truck: float = 0.0,
    commissions: float = 0.0,
    contract_labor: float = 0.0,
    depreciation: float = 0.0,
    insurance: float = 0.0,
    interest_mortgage: float = 0.0,
    interest_other: float = 0.0,
    legal_professional: float = 0.0,
    office_expense: float = 0.0,
    rent_lease: float = 0.0,
    repairs: float = 0.0,
    supplies: float = 0.0,
    taxes_licenses: float = 0.0,
    travel: float = 0.0,
    meals: float = 0.0,  # 50% deductible
    utilities: float = 0.0,
    wages: float = 0.0,
    other_expenses: float = 0.0,
    home_office: float = 0.0,
) -> dict:
    """Calculate Schedule C (Profit or Loss from Business).

    Returns dict with gross income, expenses, and net profit.
    """
    gross_income = gross_receipts - cost_of_goods_sold

    total_expenses = (
        advertising + car_truck + commissions + contract_labor + depreciation +
        insurance + interest_mortgage + interest_other + legal_professional +
        office_expense + rent_lease + repairs + supplies + taxes_licenses +
        travel + (meals * 0.5) + utilities + wages + other_expenses + home_office
    )

    net_profit = gross_income - total_expenses

    return {
        "gross_receipts": round(gross_receipts, 2),
        "cost_of_goods_sold": round(cost_of_goods_sold, 2),
        "gross_income": round(gross_income, 2),
        "expenses": {
            "advertising": round(advertising, 2),
            "car_truck": round(car_truck, 2),
            "commissions": round(commissions, 2),
            "contract_labor": round(contract_labor, 2),
            "depreciation": round(depreciation, 2),
            "insurance": round(insurance, 2),
            "interest_mortgage": round(interest_mortgage, 2),
            "interest_other": round(interest_other, 2),
            "legal_professional": round(legal_professional, 2),
            "office_expense": round(office_expense, 2),
            "rent_lease": round(rent_lease, 2),
            "repairs": round(repairs, 2),
            "supplies": round(supplies, 2),
            "taxes_licenses": round(taxes_licenses, 2),
            "travel": round(travel, 2),
            "meals_50pct": round(meals * 0.5, 2),
            "utilities": round(utilities, 2),
            "wages": round(wages, 2),
            "other_expenses": round(other_expenses, 2),
            "home_office": round(home_office, 2),
            "total": round(total_expenses, 2),
        },
        "net_profit": round(net_profit, 2),
        "net_loss": round(-net_profit, 2) if net_profit < 0 else 0.0,
    }


def calculate_rental_income(
    rents_received: float = 0.0,
    advertising: float = 0.0,
    auto_travel: float = 0.0,
    cleaning: float = 0.0,
    commissions: float = 0.0,
    insurance: float = 0.0,
    legal: float = 0.0,
    management_fees: float = 0.0,
    mortgage_interest: float = 0.0,
    repairs: float = 0.0,
    supplies: float = 0.0,
    taxes: float = 0.0,
    utilities: float = 0.0,
    depreciation: float = 0.0,
    other: float = 0.0,
) -> dict:
    """Calculate Schedule E (Supplemental Income and Loss) for rental property."""
    total_expenses = (advertising + auto_travel + cleaning + commissions + insurance +
                      legal + management_fees + mortgage_interest + repairs + supplies +
                      taxes + utilities + depreciation + other)

    net_income = rents_received - total_expenses

    return {
        "rents_received": round(rents_received, 2),
        "expenses": {
            "advertising": round(advertising, 2),
            "auto_travel": round(auto_travel, 2),
            "cleaning": round(cleaning, 2),
            "commissions": round(commissions, 2),
            "insurance": round(insurance, 2),
            "legal": round(legal, 2),
            "management_fees": round(management_fees, 2),
            "mortgage_interest": round(mortgage_interest, 2),
            "repairs": round(repairs, 2),
            "supplies": round(supplies, 2),
            "taxes": round(taxes, 2),
            "utilities": round(utilities, 2),
            "depreciation": round(depreciation, 2),
            "other": round(other, 2),
            "total": round(total_expenses, 2),
        },
        "net_income": round(net_income, 2),
        "net_loss": round(-net_income, 2) if net_income < 0 else 0.0,
    }


def calculate_retirement_distribution(
    gross_distribution: float = 0.0,
    taxable_amount: float = 0.0,
    federal_withheld: float = 0.0,
    distribution_type: str = "normal",  # normal, early, rollover, roth
) -> dict:
    """Calculate 1099-R retirement distribution impact."""
    taxable = taxable_amount if taxable_amount > 0 else gross_distribution

    # Early withdrawal penalty (10% if under 59.5)
    penalty = 0.0
    if distribution_type == "early":
        penalty = taxable * 0.10

    return {
        "gross_distribution": round(gross_distribution, 2),
        "taxable_amount": round(taxable, 2),
        "federal_withheld": round(federal_withheld, 2),
        "early_withdrawal_penalty": round(penalty, 2),
        "distribution_type": distribution_type,
    }
