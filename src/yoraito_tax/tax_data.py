"""Tax-year figures for yoraito-tax: one table per year, every value from a cited source.

The calculators read their figures from here, by the return's tax year, so a new year is a new table and no code
changes. Supported: 2025 (as amended by P.L. 119-21 of 4 July 2025) and 2026.

Sources:
- Rev. Proc. 2024-40 (2025 inflation adjustments, as in effect on 22 Oct 2024)
- Rev. Proc. 2025-32, section 3 (2025 items changed by P.L. 119-21) and section 4 (2026 inflation adjustments)
- P.L. 119-21 (OBBBA) for statutory amounts that are not indexed: SALT cap, Schedule 1-A deductions, CTC per child
  for 2025
- Internal Revenue Code for statutory thresholds that are not indexed: § 1411 (NIIT) and § 3101(b)(2) (Additional
  Medicare Tax), § 24(b)(2) (CTC phase-out), § 24(d)(1)(B)(i) ($2,500 ACTC earned income floor)
- Social Security Administration contribution and benefit base, https://www.ssa.gov/oact/COLA/cbb.html

Amounts are whole dollars unless noted; rates are fractions. Filing status keys are the app's own values.
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

SINGLE = "single"
MFJ = "married_filing_jointly"
MFS = "married_filing_separately"
HOH = "head_of_household"
QSS = "qualifying_surviving_spouse"
STATUSES = (SINGLE, MFJ, MFS, HOH, QSS)
RATES = ("0.10", "0.12", "0.22", "0.24", "0.32", "0.35", "0.37")

# Statutory amounts that are the same every year until the law changes.
_NOT_INDEXED = {
    # § 1411(b): net investment income tax threshold; § 3101(b)(2): Additional Medicare Tax threshold.
    "niit_threshold": {MFJ: 250000, QSS: 250000, MFS: 125000, SINGLE: 200000, HOH: 200000},
    "additional_medicare_threshold": {MFJ: 250000, QSS: 200000, MFS: 125000, SINGLE: 200000, HOH: 200000},
    "niit_rate": "0.038",
    "additional_medicare_rate": "0.009",
    # § 1401: self-employment tax rates; § 1402(a)(12): the 92.35% net earnings factor; § 6017: $400 minimum.
    "se_social_security_rate": "0.124",
    "se_medicare_rate": "0.029",
    "se_net_earnings_factor": "0.9235",
    "se_minimum_net_earnings": 400,
    # § 1211(b): capital loss limit against ordinary income.
    "capital_loss_limit": {MFS: 1500, "other": 3000},
}

# P.L. 119-21, from tax year 2026 (not indexed). A year without these keys (2025) has none of the three rules.
# § 170(p) (§ 70424): a return that does not itemize deducts cash gifts to charity, up to $1,000 ($2,000 joint),
# on Form 1040 line 12f. § 170(b)(1)(I) (§ 70425): an itemizer's gifts count only above 0.5% of the contribution
# base (AGI). § 68 (§ 70111): itemized deductions are reduced by 2/37 of the lesser of the deductions and taxable
# income (before this rule, plus the deductions) above the start of the 37% bracket.
_CHARITABLE_2026 = {"nonitemizer_max": {MFJ: 2000, QSS: 1000, "other": 1000}, "itemizer_floor_rate": "0.005"}
_ITEMIZED_LIMITATION_2026 = {"rate": "2/37"}

# § 25A: education credits (not indexed since 2021): AOTC 100% of the first $2,000 and 25% of the next $2,000 per
# student, 40% refundable; lifetime learning 20% of up to $10,000 per return; both phased out over MAGI ranges.
_EDUCATION = {"aotc_first": 2000, "aotc_second": 2000, "aotc_second_rate": "0.25", "aotc_refundable_rate": "0.40",
              "llc_rate": "0.20", "llc_max_expenses": 10000,
              "phaseout": {MFJ: [160000, 180000], "other": [80000, 90000]}}

# HHS poverty guidelines (Federal Register 2024-00796 and 2025-01377): the amount for one person and for each
# additional person. Form 8962 uses the guidelines published in the year before the tax year.
_FPL_2024 = {"contiguous": [15060, 5380], "AK": [18810, 6730], "HI": [17310, 6190]}
_FPL_2025 = {"contiguous": [15650, 5500], "AK": [19550, 6880], "HI": [17990, 6330]}

# P.L. 119-21: Schedule 1-A deductions for 2025 through 2028 (not indexed).
_SCHEDULE_1A = {
    "qualified_tips": {"max": 25000, "phaseout_start": {MFJ: 300000, "other": 150000}, "reduce_per_1000": 100},
    "qualified_overtime": {"max": {MFJ: 25000, "other": 12500}, "phaseout_start": {MFJ: 300000, "other": 150000},
                           "reduce_per_1000": 100},
    "car_loan_interest": {"max": 10000, "phaseout_start": {MFJ: 200000, "other": 100000}, "reduce_per_1000": 200},
    "senior": {"per_person": 6000, "phaseout_start": {MFJ: 150000, "other": 75000}, "phaseout_rate": "0.06"},
}

TAX_YEAR_DATA: dict[int, dict[str, Any]] = {
    2025: {
        "year": 2025,
        "source": "Rev. Proc. 2024-40, as modified by Rev. Proc. 2025-32 section 3 (P.L. 119-21)",
        "last_updated": "2026-11-25",
        # Rev. Proc. 2024-40 § 2.01: the top of each bracket for 10%, 12%, 22%, 24%, 32%, 35% (37% above the last).
        "brackets": {
            SINGLE: [11925, 48475, 103350, 197300, 250525, 626350],
            MFJ: [23850, 96950, 206700, 394600, 501050, 751600],
            MFS: [11925, 48475, 103350, 197300, 250525, 375800],
            HOH: [17000, 64850, 103350, 197300, 250500, 626350],
        },
        # The tax at the top of each bracket as the revenue procedure states it, checked against the brackets.
        "bracket_base_tax": {
            SINGLE: ["1192.50", "5578.50", "17651", "40199", "57231", "188769.75"],
            MFJ: ["2385", "11157", "35302", "80398", "114462", "202154.50"],
            MFS: ["1192.50", "5578.50", "17651", "40199", "57231", "101077.25"],
            HOH: ["1700", "7442", "15912", "38460", "55484", "187031.50"],
        },
        # Rev. Proc. 2025-32 § 3.01 (P.L. 119-21 replaced the Rev. Proc. 2024-40 amounts of $15,000 / $30,000 / $22,500).
        "standard_deduction": {SINGLE: 15750, MFJ: 31500, MFS: 15750, HOH: 23625},
        "additional_aged_blind": {"married": 1600, "unmarried": 2000},          # Rev. Proc. 2024-40 § 2.15(3)
        "dependent_standard_deduction": {"minimum": 1350, "earned_income_plus": 450},   # § 2.15(2)
        # Rev. Proc. 2024-40 § 2.03: maximum zero-rate and 15%-rate amounts.
        "capital_gains": {MFJ: [96700, 600050], MFS: [48350, 300000], HOH: [64750, 566700], SINGLE: [48350, 533400]},
        "child_tax_credit": {
            "per_child": 2200,               # P.L. 119-21 § 70104 (Rev. Proc. 2025-32 § 2.03)
            "refundable_max": 1700,          # Rev. Proc. 2024-40 § 2.05
            "other_dependent": 500,          # § 24(h)(4)
            "earned_income_floor": 2500,     # § 24(d)(1)(B)(i)
            "refundable_rate": "0.15",
            "phaseout_start": {MFJ: 400000, "other": 200000},   # § 24(h)(3)
            "reduce_per_1000": 50,
        },
        # Rev. Proc. 2024-40 § 2.06; keys are the number of qualifying children (3 means three or more).
        "eitc": {
            "earned_income_amount": {0: 8490, 1: 12730, 2: 17880, 3: 17880},
            "max_credit": {0: 649, 1: 4328, 2: 7152, 3: 8046},
            "phaseout_start": {"joint": {0: 17730, 1: 30470, 2: 30470, 3: 30470}, "other": {0: 10620, 1: 23350, 2: 23350, 3: 23350}},
            "phaseout_end": {"joint": {0: 26214, 1: 57554, 2: 64430, 3: 68675}, "other": {0: 19104, 1: 50434, 2: 57310, 3: 61555}},
            "investment_income_limit": 11950,
        },
        "social_security_wage_base": 176100,                       # SSA
        # Rev. Proc. 2024-40 § 2.27.
        "qbi": {"threshold": {MFJ: 394600, MFS: 197300, "other": 197300}, "phase_in_end": {MFJ: 494600, MFS: 247300, "other": 247300}},
        # Rev. Proc. 2024-40 § 2.11.
        "amt": {
            "exemption": {MFJ: 137000, QSS: 137000, MFS: 68500, "unmarried": 88100},
            "phaseout_start": {MFJ: 1252700, QSS: 1252700, MFS: 626350, "unmarried": 626350},
            "phaseout_rate": "0.25",
            "rate_28_above": {MFS: 119550, "other": 239100},
        },
        # P.L. 119-21 § 70120 (§ 164(b)(7)): cap, reduced by 30% of MAGI over the threshold, not below the floor.
        "salt": {"cap": {MFS: 20000, "other": 40000}, "magi_threshold": {MFS: 250000, "other": 500000},
                 "reduction_rate": "0.30", "floor": {MFS: 5000, "other": 10000}},
        "student_loan_interest": {"max": 2500, "phaseout": {"joint": [170000, 200000], "other": [85000, 100000]}},  # § 2.30
        "educator_expenses": 300,            # Rev. Proc. 2024-40 § 2.13
        "hsa": {"self": 4300, "family": 8550, "catch_up_55": 1000},          # Rev. Proc. 2024-25
        # Notice 2024-80: Saver's Credit AGI limits for the 50%, 20% and 10% rates (§ 25B(b)); $2,000 per person.
        "savers_credit": {"limits": {MFJ: [47500, 51000, 79000], HOH: [35625, 38250, 59250], "other": [23750, 25500, 39500]},
                          "rates": ["0.50", "0.20", "0.10"], "max_contribution": 2000},
        "education": _EDUCATION,
        # Form 8962. Applicable Percentage Table, Rev. Proc. 2024-35 (§ 36B(b)(3)(A)(iii), ARPA/IRA): bands of household
        # income as a percent of the poverty line [from, to, initial %, final %]; 8.5% at 400% and above. Repayment
        # limits on excess advance payments, Rev. Proc. 2024-40 § 3.07 [below % of FPL, single, any other status].
        "ptc": {"poverty_line": _FPL_2024,
                "applicable_percentage": [[0, 150, "0", "0"], [150, 200, "0", "2.00"], [200, 250, "2.00", "4.00"],
                                          [250, 300, "4.00", "6.00"], [300, 400, "6.00", "8.50"]],
                "above_400": "8.50",
                "repayment_limit": [[200, 375, 750], [300, 975, 1950], [400, 1625, 3250]]},
        "ira": {"limit": 7000, "catch_up_50": 1000},                         # Notice 2024-80
        "kiddie_tax_unearned": 1350,         # § 2.02
        "schedule_1a": _SCHEDULE_1A,
        **_NOT_INDEXED,
    },
    2026: {
        "year": 2026,
        "source": "Rev. Proc. 2025-32 section 4 (law as of 9 Oct 2025)",
        "last_updated": "2026-11-25",
        "brackets": {
            SINGLE: [12400, 50400, 105700, 201775, 256225, 640600],
            MFJ: [24800, 100800, 211400, 403550, 512450, 768700],
            MFS: [12400, 50400, 105700, 201775, 256225, 384350],
            HOH: [17700, 67450, 105700, 201750, 256200, 640600],
        },
        "bracket_base_tax": {
            SINGLE: ["1240", "5800", "17966", "41024", "58448", "192979.25"],
            MFJ: ["2480", "11600", "35932", "82048", "116896", "206583.50"],
            MFS: ["1240", "5800", "17966", "41024", "58448", "103291.75"],
            HOH: ["1770", "7740", "16155", "39207", "56631", "191171"],
        },
        "standard_deduction": {SINGLE: 16100, MFJ: 32200, MFS: 16100, HOH: 24150},   # § 4.14(1)
        "additional_aged_blind": {"married": 1650, "unmarried": 2050},          # § 4.14(3)
        "dependent_standard_deduction": {"minimum": 1350, "earned_income_plus": 450},
        "capital_gains": {MFJ: [98900, 613700], MFS: [49450, 306850], HOH: [66200, 579600], SINGLE: [49450, 545500]},  # § 4.03
        "child_tax_credit": {
            "per_child": 2200, "refundable_max": 1700,                         # § 4.05
            "other_dependent": 500, "earned_income_floor": 2500, "refundable_rate": "0.15",
            "phaseout_start": {MFJ: 400000, "other": 200000}, "reduce_per_1000": 50,
        },
        "eitc": {                                                              # § 4.06
            "earned_income_amount": {0: 8680, 1: 13020, 2: 18290, 3: 18290},
            "max_credit": {0: 664, 1: 4427, 2: 7316, 3: 8231},
            "phaseout_start": {"joint": {0: 18140, 1: 31160, 2: 31160, 3: 31160}, "other": {0: 10860, 1: 23890, 2: 23890, 3: 23890}},
            "phaseout_end": {"joint": {0: 26820, 1: 58863, 2: 65899, 3: 70244}, "other": {0: 19540, 1: 51593, 2: 58629, 3: 62974}},
            "investment_income_limit": 12200,
        },
        "social_security_wage_base": 184500,                       # SSA
        # § 4.26; P.L. 119-21 § 70105 widened the phase-in and added a $400 minimum deduction from 2026.
        "qbi": {"threshold": {MFJ: 403500, MFS: 201775, "other": 201750}, "phase_in_end": {MFJ: 553500, MFS: 276775, "other": 276750},
                "minimum_deduction": 400, "minimum_qbi": 1000},
        # § 4.10; the completed-phaseout amounts imply the 50% phase-out rate set by P.L. 119-21 from 2026.
        "amt": {
            "exemption": {MFJ: 140200, QSS: 140200, MFS: 70100, "unmarried": 90100},
            "phaseout_start": {MFJ: 1000000, QSS: 1000000, MFS: 500000, "unmarried": 500000},
            "phaseout_rate": "0.50",
            "rate_28_above": {MFS: 122250, "other": 244500},
        },
        # § 164(b)(7): the 2025 amounts increased by 1% for 2026.
        "salt": {"cap": {MFS: 20200, "other": 40400}, "magi_threshold": {MFS: 252500, "other": 505000},
                 "reduction_rate": "0.30", "floor": {MFS: 5000, "other": 10000}},
        "student_loan_interest": {"max": 2500, "phaseout": {"joint": [175000, 205000], "other": [85000, 100000]}},  # § 4.29
        "educator_expenses": 350,            # § 4.12
        "hsa": {"self": 4400, "family": 8750, "catch_up_55": 1000},          # Rev. Proc. 2025-19
        # Notice 2025-67.
        "savers_credit": {"limits": {MFJ: [48500, 52500, 80500], HOH: [36375, 39375, 60375], "other": [24250, 26250, 40250]},
                          "rates": ["0.50", "0.20", "0.10"], "max_contribution": 2000},
        "education": _EDUCATION,
        # Rev. Proc. 2025-25: the enhanced credit has ended, so the table is indexed again and there is no credit
        # above 400% of the poverty line. P.L. 119-21 § 71305 removes the repayment limit from 2026 (Rev. Proc. 2025-32
        # § 2.04): all excess advance payments are repaid.
        "ptc": {"poverty_line": _FPL_2025,
                "applicable_percentage": [[0, 133, "2.10", "2.10"], [133, 150, "3.14", "4.19"], [150, 200, "4.19", "6.60"],
                                          [200, 250, "6.60", "8.44"], [250, 300, "8.44", "9.96"], [300, 401, "9.96", "9.96"]],
                "above_400": None,
                "repayment_limit": None},
        "ira": {"limit": 7500, "catch_up_50": 1100},                         # Notice 2025-67
        "kiddie_tax_unearned": 1350,         # § 4.02
        "schedule_1a": _SCHEDULE_1A,
        "charitable": _CHARITABLE_2026,
        "itemized_limitation": _ITEMIZED_LIMITATION_2026,
        **_NOT_INDEXED,
    },
}


def get_tax_year_data(year: int) -> dict | None:
    """Get tax data for a specific year."""
    return TAX_YEAR_DATA.get(year)


def year_data(year: int) -> dict[str, Any]:
    """The figures for a tax year; an unsupported year is refused with the years that are supported."""
    data = TAX_YEAR_DATA.get(int(year))
    if data is None:
        raise ValueError(f"no tax tables for {year}; supported years: {', '.join(str(y) for y in list_supported_years())}")
    return data


def table_status(filing_status: str) -> str:
    """The rate-table status for a filing status: a qualifying surviving spouse uses the joint tables."""
    if filing_status not in STATUSES:
        raise ValueError(f"unknown filing status {filing_status!r}; use one of {', '.join(STATUSES)}")
    return MFJ if filing_status == QSS else filing_status


def by_status(table: dict, filing_status: str):
    """A value keyed by filing status, falling back to the joint row for a surviving spouse and then to "other"."""
    if filing_status in table:
        return table[filing_status]
    status = table_status(filing_status)
    if status in table:
        return table[status]
    return table["other"]


def bracket_tax(taxable_income, filing_status: str, year: int) -> Decimal:
    """Tax from the rate table, in Decimal, for taxable income (not rounded; the caller rounds the form line)."""
    income = Decimal(str(taxable_income))
    if income <= 0:
        return Decimal("0")
    tops = year_data(year)["brackets"][table_status(filing_status)]
    tax, bottom = Decimal("0"), Decimal("0")
    for top, rate in zip(tops + [None], RATES):
        upper = income if top is None else min(income, Decimal(top))
        if upper > bottom:
            tax += (upper - bottom) * Decimal(rate)
        if top is None or income <= top:
            break
        bottom = Decimal(top)
    return tax


TAX_TABLE_LIMIT = 100000


def tax_table_tax(taxable_income, filing_status: str, year: int) -> Decimal:
    """Tax from the IRS Tax Table in the Form 1040 instructions, for taxable income under $100,000: the tax on the
    midpoint of the table row the income falls in, rounded to the whole dollar. Rows are $5, $10 and $10 wide up to
    $25, $25 wide up to $3,000, and $50 wide up to $100,000."""
    income = Decimal(str(taxable_income))
    if income >= TAX_TABLE_LIMIT:
        raise ValueError("the Tax Table covers taxable income under $100,000; use the Tax Computation Worksheet")
    if income < 5:
        return Decimal("0")
    if income < 15:
        midpoint = Decimal("10")
    elif income < 25:
        midpoint = Decimal("20")
    elif income < 3000:
        midpoint = (income - 25) // 25 * 25 + 25 + Decimal("12.5")
    else:
        midpoint = income // 50 * 50 + 25
    return bracket_tax(midpoint, filing_status, year).quantize(Decimal("1"), rounding="ROUND_HALF_UP")


def regular_tax(taxable_income, filing_status: str, year: int) -> Decimal:
    """Form 1040 line 16 without capital gain rates: the Tax Table under $100,000, the Tax Computation Worksheet
    (the exact rate table) from $100,000."""
    if Decimal(str(taxable_income)) < TAX_TABLE_LIMIT:
        return tax_table_tax(taxable_income, filing_status, year)
    return bracket_tax(taxable_income, filing_status, year)


def list_supported_years() -> list[int]:
    """List all supported tax years."""
    return sorted(TAX_YEAR_DATA.keys())


def validate_tax_data(year: int) -> dict:
    """Validate that tax data is complete for a given year: every table is present and the bracket base taxes the
    revenue procedure states match the brackets."""
    data = get_tax_year_data(year)
    if not data:
        return {"valid": False, "error": f"No data for tax year {year}"}
    problems = []
    for status, tops in data["brackets"].items():
        for top, stated in zip(tops, data["bracket_base_tax"][status]):
            worked = bracket_tax(top, status, year)
            if worked != Decimal(stated):
                problems.append(f"{status}: tax at ${top:,} works out to ${worked} but the source states ${stated}")
    result = {"valid": not problems, "year": year, "source": data.get("source"), "last_updated": data.get("last_updated")}
    if problems:
        result["problems"] = problems
    return result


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
    """Load tax data for a year from a JSON file with the same keys as TAX_YEAR_DATA (filing-status keys are
    strings; EITC child counts may be strings and are turned into numbers)."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    year = data.get("year")
    if year:
        eitc = data.get("eitc")
        if isinstance(eitc, dict):
            for key, value in eitc.items():
                if isinstance(value, dict):
                    eitc[key] = {k: ({int(n): v for n, v in inner.items()} if isinstance(inner, dict) else inner)
                                 for k, inner in value.items()} if key in ("phaseout_start", "phaseout_end") else {int(n): v for n, v in value.items()}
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
To add a tax year:

Automatically: yoraito-tax tax-data --update [YEAR] --write finds the IRS revenue procedures for YEAR on irs.gov,
reads the figures, checks them and writes src/yoraito_tax/data/tax_years/YEAR.json with a report of where each figure
came from (the Tax rules workflow runs it every week and opens a pull request). Enter what it marks "carried forward"
with --set KEY=JSON (for example social_security_wage_base=192300), then review and merge.

By hand:

1. Copy the latest year's entry in TAX_YEAR_DATA (src/yoraito_tax/tax_data.py) and change the year.
2. Fill it from the IRS revenue procedure for that year's inflation adjustments (published each October or
   November, https://www.irs.gov/newsroom/irs-provides-tax-inflation-adjustments): rate tables and the tax at
   each bracket, standard deduction, capital gains rate amounts, child tax credit, earned income credit, AMT,
   qualified business income, student loan interest, educator expenses, kiddie tax.
3. The Social Security wage base comes from the SSA: https://www.ssa.gov/oact/COLA/cbb.html
4. Check amounts set by statute rather than indexed (SALT cap, Schedule 1-A, NIIT and Additional Medicare Tax
   thresholds) against any new legislation.
5. Run: yoraito-tax tax-data --validate YEAR, then pytest tests/test_tax_data.py.

State tax data: state revenue departments (see state_tax.py).
"""


# Years added as data: data/tax_years/<year>.json, written by rules_update from the IRS revenue procedures and merged
# after review. A year already in TAX_YEAR_DATA above keeps its hand-checked table.
YEARS_DIR = Path(__file__).parent / "data" / "tax_years"
FILE_YEARS: set[int] = set()


def _load_year_files() -> None:
    for path in sorted(YEARS_DIR.glob("*.json")) if YEARS_DIR.is_dir() else []:
        if not path.stem.isdigit() or int(path.stem) in TAX_YEAR_DATA:
            continue
        data = load_tax_data_from_file(str(path))
        if data.get("year") != int(path.stem):
            TAX_YEAR_DATA.pop(data.get("year"), None)
            raise ValueError(f"{path.name} holds the figures for {data.get('year')}, not {path.stem}")
        FILE_YEARS.add(int(path.stem))


_load_year_files()
