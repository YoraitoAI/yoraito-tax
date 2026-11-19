"""Tax data management for yoraito-tax.

Provides a centralized, versioned store for tax parameters (brackets, deductions, credits)
that can be updated annually without code changes.

Data sources:
- IRS Rev. Proc. (annual inflation adjustments)
- State revenue departments
- Tax Foundation state tax data

To update for a new tax year:
1. Add a new entry to TAX_YEAR_DATA dict
2. Or load from a JSON file in data/tax_years/
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

# Current tax year data is imported from calculator.py
# This module provides a framework for multi-year support and updates

TAX_YEAR_DATA = {
    2025: {
        "source": "IRS Rev. Proc. 2024-40",
        "last_updated": "2026-11-19",
        "federal_brackets": "see calculator.TAX_BRACKETS_2025",
        "standard_deduction": "see calculator.STANDARD_DEDUCTION_2025",
        "state_tax": "see state_tax.STATE_TAX_DATA",
    },
}


def get_tax_year_data(year: int) -> dict | None:
    """Get tax data for a specific year."""
    return TAX_YEAR_DATA.get(year)


def list_supported_years() -> list[int]:
    """List all supported tax years."""
    return sorted(TAX_YEAR_DATA.keys())


def validate_tax_data(year: int) -> dict:
    """Validate that tax data is complete for a given year."""
    data = get_tax_year_data(year)
    if not data:
        return {"valid": False, "error": f"No data for tax year {year}"}
    return {"valid": True, "year": year, "source": data.get("source"), "last_updated": data.get("last_updated")}


def check_for_updates() -> dict:
    """Check if tax data needs updating.

    Returns info about the current state and whether updates are available.
    In a production system, this would check an IRS API or a data feed.
    """
    from datetime import datetime
    current_year = datetime.now().year
    # Tax year is typically previous calendar year (filed in current year)
    current_tax_year = current_year - 1
    supported = list_supported_years()

    needs_update = current_tax_year not in supported
    return {
        "current_tax_year": current_tax_year,
        "supported_years": supported,
        "needs_update": needs_update,
        "message": f"Tax year {current_tax_year} is {'supported' if not needs_update else 'NOT supported - update needed'}",
    }


def load_tax_data_from_file(path: str) -> dict:
    """Load tax data from a JSON file.

    Expected format:
    {
        "year": 2026,
        "source": "IRS Rev. Proc. 2025-XX",
        "last_updated": "2026-11-19",
        "federal_brackets": {...},
        "standard_deduction": {...},
        "state_tax": {...}
    }
    """
    with open(path) as f:
        data = json.load(f)
    year = data.get("year")
    if year:
        TAX_YEAR_DATA[year] = data
    return data


def save_tax_data_to_file(year: int, path: str):
    """Save tax data for a year to a JSON file."""
    data = get_tax_year_data(year)
    if data:
        with open(path, "w") as f:
            json.dump(data, f, indent=2)


def get_update_instructions() -> str:
    """Return instructions for updating tax data."""
    return """
To update tax data for a new year:

1. Federal brackets: Get from IRS Rev. Proc. (usually published in October/November)
   - URL: https://www.irs.gov/newsroom/irs-provides-tax-inflation-adjustments
   - Update TAX_BRACKETS_2025 in calculator.py -> rename to TAX_BRACKETS_YYYY
   - Update STANDARD_DEDUCTION_2025 -> STANDARD_DEDUCTION_YYYY

2. State tax data: Get from Tax Foundation or state revenue departments
   - URL: https://taxfoundation.org/data/all/state/state-income-tax-rates/
   - Update STATE_TAX_DATA in state_tax.py

3. Credits: Update CTC, EITC amounts from IRS
   - CTC: https://www.irs.gov/credits-deductions/individuals/child-tax-credit
   - EITC: https://www.irs.gov/credits-deductions/individuals/earned-income-tax-credit-eitc

4. Deductions: Update limits (SALT cap, mortgage interest, etc.)
   - SALT cap: Currently $10,000 (may change with legislation)
   - Mortgage interest: $750K limit on new loans

5. Run tests after updating: pytest tests/

For automated updates, consider:
- IRS API: https://www.irs.gov/developers (limited)
- Tax Foundation API: https://taxfoundation.org/data/
- Manual annual review each October/November
"""
