"""State income tax for yoraito-tax: all 50 states and DC, tax years 2025 and 2026.

Each state starts from its own base and applies its own deductions, exemptions, rate schedule and surtaxes:

- base: "federal_agi" (most states), "federal_taxable_income" (CO, MT, ND, SC: the federal deductions are already in
  it, so no state standard deduction is taken again) or "own" (AL, AR, MA, MS, NJ, PA compute their own income;
  federal AGI stands in for it and the difference is listed in not_modelled).
- schedule: rows (over, tax at that amount, rate on the excess), as the states print them, so a schedule with a step
  (Ohio's $342 at $26,050) is followed exactly.
- status: "verified" when the 2025 figures were checked against the state's own 2025 instructions (source names
  the document), else "estimate": the Tax Foundation's 2025 table (rates and brackets as of 1 January 2025), with what
  is known to differ in notes. Every result carries the status, so an estimate is never shown as a final figure.

Tax year 2026 is a layer over 2025: OVERRIDES_2026 holds, per state, only what changed for 2026 (merged over the
2025 entry) with its own status, source and notes. A 2026 entry is "verified" only when the 2026 figures were
checked against the state's own 2026 publication (named in source); otherwise it is an "estimate" from the Tax
Foundation's 2026 table (rates and brackets as of 1 January 2026) plus 2026 law changes enacted later, with what is
uncertain in notes. A state with no 2026 override keeps its 2025 figures for 2026, marked "estimate".

Years before 2025 use the 2025 figures and years after 2026 use the 2026 figures; either way the result is marked
"estimate" and the notes say which year's figures were used.

STATE_TAX_DATA keeps the earlier shape (name, type, brackets as (upper limit, rate), standard_deduction,
personal_exemption, flat_rate, notes) for existing callers and holds the 2025 figures; STATE_TAX_DATA_BY_YEAR holds
both years. calculate_state_tax() keeps its signature.
"""

from __future__ import annotations

import math

INF = float("inf")

SINGLE = "single"
MFJ = "married_filing_jointly"
MFS = "married_filing_separately"
HOH = "head_of_household"
STATUSES = (SINGLE, MFJ, MFS, HOH)

FIGURES_YEAR = 2025
TAX_FOUNDATION_2025 = ("Tax Foundation, State Individual Income Tax Rates and Brackets, 2025 "
                       "(taxfoundation.org/data/all/state/state-income-tax-rates/), as of 1 January 2025")
LATEST_FIGURES_YEAR = 2026
FIGURES_YEARS = (FIGURES_YEAR, LATEST_FIGURES_YEAR)
TAX_FOUNDATION_2026 = ("Tax Foundation, State Individual Income Tax Rates and Brackets, 2026 "
                       "(taxfoundation.org/data/all/state/state-income-tax-rates-2026/), as of 1 January 2026")
FEDERAL_SD_NOTE = ("The federal standard deduction for 2025 rose to $15,750 / $31,500 in July 2025; whether this "
                   "state follows the increase depends on its conformity date. The $15,000 / $30,000 figures are "
                   "used.")


def _marginal(rows):
    """[(over, rate)] marginal brackets -> [(over, tax at that amount, rate)]."""
    out, tax = [], 0.0
    for i, (over, rate) in enumerate(rows):
        if i:
            prev_over, prev_rate = rows[i - 1]
            tax += (over - prev_over) * prev_rate
        out.append((over, round(tax, 2), rate))
    return out


def _flat(rate, over=0):
    return [(0, 0.0, 0.0), (over, 0.0, rate)] if over else [(0, 0.0, rate)]


def _by_status(single, mfj, mfs=None, hoh=None):
    return {SINGLE: single, MFJ: mfj, MFS: single if mfs is None else mfs, HOH: single if hoh is None else hoh}


def _sd(single, mfj, mfs=None, hoh=None):
    """Standard deduction by status; a state on the federal amounts gets the federal head of household amount."""
    if hoh is None:
        hoh = 22500 if single == 15000 else single
    return _by_status(single, mfj, mfs, hoh)


# ---------------------------------------------------------------------------------------------------------------------
# Verified against the state's own 2025 instructions
# ---------------------------------------------------------------------------------------------------------------------

CA_X = [(0, 0.00, .01), (11079, 110.79, .02), (26264, 414.49, .04), (41452, 1022.01, .06), (57542, 1987.41, .08),
        (72724, 3201.97, .093), (371479, 30986.19, .103), (445771, 38638.27, .113), (742953, 72219.84, .123)]
CA_Y = [(0, 0.00, .01), (22158, 221.58, .02), (52528, 828.98, .04), (82904, 2044.02, .06), (115084, 3974.82, .08),
        (145448, 6403.94, .093), (742958, 61972.37, .103), (891542, 77276.52, .113), (1485906, 144439.65, .123)]
CA_Z = [(0, 0.00, .01), (22173, 221.73, .02), (52530, 828.87, .04), (67716, 1436.31, .06), (83805, 2401.65, .08),
        (98990, 3616.45, .093), (505208, 41394.72, .103), (606251, 51802.15, .113), (1010417, 97472.91, .123)]

NY_SINGLE = [(0, 0, .04), (8500, 340, .045), (11700, 484, .0525), (13900, 600, .055), (80650, 4271, .06),
             (215400, 12356, .0685), (1077550, 71413, .0965), (5000000, 449929, .103), (25000000, 2509929, .109)]
NY_MFJ = [(0, 0, .04), (17150, 686, .045), (23600, 976, .0525), (27900, 1202, .055), (161550, 8553, .06),
          (323200, 18252, .0685), (2155350, 143754, .0965), (5000000, 418263, .103), (25000000, 2478263, .109)]
NY_HOH = [(0, 0, .04), (12800, 512, .045), (17650, 730, .0525), (20900, 901, .055), (107650, 5672, .06),
          (269300, 15371, .0685), (1616450, 107651, .0965), (5000000, 434163, .103), (25000000, 2494163, .109)]


def _nj(rows):
    """NJ prints 'multiply by the rate, subtract'; the tax at each threshold is over * rate - subtract."""
    return [(over, round(over * rate - subtract, 2), rate) for over, rate, subtract in rows]


NJ_A = _nj([(0, .014, 0), (20000, .0175, 70), (35000, .035, 682.50), (40000, .05525, 1492.50),
            (75000, .0637, 2126.25), (500000, .0897, 15126.25), (1000000, .1075, 32926.25)])
NJ_B = _nj([(0, .014, 0), (20000, .0175, 70), (50000, .0245, 420), (70000, .035, 1154.50), (80000, .05525, 2775),
            (150000, .0637, 4042.50), (500000, .0897, 17042.50), (1000000, .1075, 34842.50)])

VERIFIED = {
    "CA": {"name": "California", "base": "federal_agi", "itemized": True,
           "schedule": {SINGLE: CA_X, MFS: CA_X, MFJ: CA_Y, HOH: CA_Z},
           "standard_deduction": _by_status(5706, 11412, 5706, 11412),
           "exemption_credit": _by_status(153, 306, 153, 153), "dependent_credit": 475,
           "surtax": [(1000000, .01, "Behavioral health services tax, 1% of taxable income over $1,000,000")],
           "source": "FTB 2025 Form 540 booklet: 2025 California Tax Rate Schedules (page 75), standard deduction "
                     "(line 18), exemption credits $153 / $306 and $475 per dependent (line 7, 10)",
           "not_modelled": ["Exemption credits phase out at high federal AGI",
                            "California adjustments (Schedule CA), including no deduction for state income tax "
                            "when itemizing"]},
    "NY": {"name": "New York", "base": "federal_agi", "itemized": True,
           "schedule": {SINGLE: NY_SINGLE, MFS: NY_SINGLE, MFJ: NY_MFJ, HOH: NY_HOH},
           "standard_deduction": _by_status(8000, 16050, 8000, 11200), "dependent_exemption": 1000,
           "source": "NY 2025 IT-201-I: New York State tax rate schedule (page 33), standard deduction (line 34), "
                     "dependent exemption $1,000 (line 36)",
           "not_modelled": ["The recapture worksheets for New York AGI over $107,650 (the tax is understated there)",
                            "New York City and Yonkers income tax", "New York additions and subtractions"]},
    "IL": {"name": "Illinois", "base": "federal_agi", "itemized": False, "schedule": _flat(.0495),
           "standard_deduction": _by_status(0, 0), "exemption": _by_status(2850, 5700), "dependent_exemption": 2850,
           "exemption_agi_limit": _by_status(250000, 500000),
           "source": "IL 2025 IL-1040 instructions: rate 4.95%, exemption $2,850 each, none above federal AGI "
                     "$250,000 ($500,000 joint)",
           "not_modelled": ["Illinois subtractions (retirement income, Social Security)",
                            "The additional $1,000 exemption for 65 or older or blind"]},
    "PA": {"name": "Pennsylvania", "base": "own", "itemized": False, "schedule": _flat(.0307),
           "standard_deduction": _by_status(0, 0),
           "source": "PA 2025 PA-40 instructions: rate 3.07%, no standard deduction or exemptions",
           "not_modelled": ["Pennsylvania's eight classes of income: retirement income, Social Security and "
                            "unemployment are not taxed, 401(k) deferrals are; federal AGI stands in",
                            "Local earned income tax"]},
    "NC": {"name": "North Carolina", "base": "federal_agi", "itemized": True, "schedule": _flat(.0425),
           "standard_deduction": _by_status(12750, 25500, 12750, 19125),
           "source": "NC 2025 D-401 instructions: rate 4.25%, standard deduction $12,750 / $25,500 / $19,125",
           "not_modelled": ["North Carolina itemized deductions differ from federal (mortgage and property tax "
                            "capped at $20,000 together, charitable, medical); federal itemized stand in",
                            "Child deduction"]},
    "GA": {"name": "Georgia", "base": "federal_agi", "itemized": True, "schedule": _flat(.0519),
           "standard_deduction": _by_status(12000, 24000, 12000, 12000), "dependent_exemption": 4000,
           "source": "GA 2025 IT-511 booklet: rate 5.19% (HB 111), standard deduction $12,000 / $24,000 (head of "
                     "household and separate $12,000), dependent exemption $4,000",
           "not_modelled": ["Retirement income exclusion", "Georgia additions and subtractions"]},
    "MI": {"name": "Michigan", "base": "federal_agi", "itemized": False, "schedule": _flat(.0425),
           "standard_deduction": _by_status(0, 0), "exemption": _by_status(5800, 11600), "dependent_exemption": 5800,
           "source": "MI 2025 MI-1040 instructions: rate 4.25%, personal exemption $5,800 each",
           "not_modelled": ["Retirement and pension subtraction", "City income tax (Detroit and others)"]},
    "OH": {"name": "Ohio", "base": "federal_agi", "itemized": False,
           "schedule": [(0, 0.0, 0.0), (26050, 342.00, .0275), (100000, 2394.32, .03125)],
           "standard_deduction": _by_status(0, 0),
           "exemption_by_agi": [(40000, 2400), (80000, 2150), (749999, 1900), (INF, 0)],
           "source": "OH 2025 IT 1040 booklet: nonbusiness income tax brackets (page 18, as printed: $342 plus "
                     "2.75% over $26,050; $2,394.32 plus 3.125% over $100,000) and exemption by modified AGI "
                     "(page 17)",
           "not_modelled": ["Business income deduction and 3% rate on business income", "Joint filing credit, "
                            "exemption credit and other Ohio credits", "School district income tax"]},
    "NJ": {"name": "New Jersey", "base": "own", "itemized": False,
           "schedule": {SINGLE: NJ_A, MFS: NJ_A, MFJ: NJ_B, HOH: NJ_B},
           "standard_deduction": _by_status(0, 0), "exemption": _by_status(1000, 2000), "dependent_exemption": 1500,
           "source": "NJ 2025 NJ-1040 instructions: Tax Rate Schedules, Tables A and B (page 63), exemptions $1,000 "
                     "each, $1,500 per dependent",
           "not_modelled": ["New Jersey gross income differs from federal AGI (no deduction for 401(k) "
                            "contributions outside 401(k) plans, pension exclusion); federal AGI stands in",
                            "Property tax deduction or credit", "Age 65, blind and college student exemptions"]},
    "VA": {"name": "Virginia", "base": "federal_agi", "itemized": True,
           "schedule": [(0, 0, .02), (3000, 60, .03), (5000, 120, .05), (17000, 720, .0575)],
           "standard_deduction": _by_status(8750, 17500, 8750, 8750),
           "exemption": _by_status(930, 1860), "dependent_exemption": 930,
           "source": "VA 2025 Form 760 instructions: tax rate schedule (page 35: $720 plus 5.75% over $17,000), "
                     "standard deduction $8,750 / $17,500, exemption $930 each",
           "not_modelled": ["Age 65 and blind exemptions ($800 each)", "Age deduction and other subtractions"]},
    "MA": {"name": "Massachusetts", "base": "own", "itemized": False, "schedule": _flat(.05),
           "standard_deduction": _by_status(0, 0), "exemption": _by_status(4400, 8800, 4400, 6800),
           "dependent_exemption": 1000,
           "surtax": [(1083150, .04, "4% surtax on taxable income over $1,083,150")],
           "source": "MA 2025 Form 1 instructions: Part B rate 5%, personal exemption $4,400 / $8,800 / $6,800 head "
                     "of household, $1,000 per dependent, 4% surtax over $1,083,150",
           "not_modelled": ["Short-term capital gains at 8.5% and collectibles at 12% (Part A / Part C)",
                            "Massachusetts deductions (rent, commuter, Social Security and retirement "
                            "contributions)"]},
    "CO": {"name": "Colorado", "base": "federal_taxable_income", "itemized": False, "schedule": _flat(.044),
           "standard_deduction": _by_status(0, 0),
           "source": "CO 2025 Book 104: rate 4.4% (4.25% was for 2024 only), line 1 is federal taxable income",
           "not_modelled": ["Colorado additions (state income tax deducted federally above the limit) and "
                            "subtractions (pension, Social Security)"]},
}

NO_INCOME_TAX = {
    "AK": ("Alaska", "No state income tax"),
    "FL": ("Florida", "No state income tax"),
    "NV": ("Nevada", "No state income tax"),
    "NH": ("New Hampshire", "No tax on wages; the interest and dividends tax was repealed from 2025"),
    "SD": ("South Dakota", "No state income tax"),
    "TN": ("Tennessee", "No state income tax (interest and dividends tax repealed from 2021)"),
    "TX": ("Texas", "No state income tax"),
    "WA": ("Washington", "No tax on wages; Washington's capital gains excise tax (7% over $270,000 of long-term "
                         "gains, 9.9% over $1,000,000 from 2025) is not computed"),
    "WY": ("Wyoming", "No state income tax"),
}

# ---------------------------------------------------------------------------------------------------------------------
# Estimates: Tax Foundation 2025 table (single, joint), head of household and separate on the single figures unless
# noted; known 2025 changes after 1 January applied where the rate is certain
# ---------------------------------------------------------------------------------------------------------------------

ESTIMATES = {
    "AL": {"name": "Alabama", "base": "own", "itemized": True,
           "schedule": {SINGLE: _marginal([(0, .02), (500, .04), (3000, .05)]),
                        MFJ: _marginal([(0, .02), (1000, .04), (6000, .05)])},
           "standard_deduction": _sd(3000, 8500, 4250, 5200), "exemption": _by_status(1500, 3000, 1500, 3000),
           "dependent_exemption": 1000,
           "notes": ["Alabama allows a deduction for federal income tax paid; it is not taken here, so the tax is "
                     "overstated", "The standard deduction and dependent exemption phase down with income"]},
    "AZ": {"name": "Arizona", "base": "federal_agi", "itemized": True, "schedule": _flat(.025),
           "standard_deduction": _sd(15000, 30000), "dependent_credit": 100, "notes": [FEDERAL_SD_NOTE]},
    "AR": {"name": "Arkansas", "base": "own", "itemized": True,
           "schedule": _marginal([(0, .02), (4500, .039)]), "standard_deduction": _sd(2410, 4820),
           "exemption_credit": _by_status(29, 58), "dependent_credit": 29,
           "notes": ["Arkansas's low-income tax tables are not applied"]},
    "CT": {"name": "Connecticut", "base": "federal_agi", "itemized": False,
           "schedule": {SINGLE: _marginal([(0, .02), (10000, .045), (50000, .055), (100000, .06), (200000, .065),
                                           (250000, .069), (500000, .0699)]),
                        MFJ: _marginal([(0, .02), (20000, .045), (100000, .055), (200000, .06), (400000, .065),
                                        (500000, .069), (1000000, .0699)])},
           "standard_deduction": _by_status(0, 0), "exemption": _by_status(15000, 24000, 12000, 19000),
           "notes": ["The personal exemption phases out with income, and the 2% rate phase-out and benefit "
                     "recapture are not applied"]},
    "DE": {"name": "Delaware", "base": "federal_agi", "itemized": True,
           "schedule": _marginal([(0, 0.0), (2000, .022), (5000, .039), (10000, .048), (20000, .052),
                                  (25000, .0555), (60000, .066)]),
           "standard_deduction": _sd(3250, 6500), "exemption_credit": _by_status(110, 220), "dependent_credit": 110},
    "HI": {"name": "Hawaii", "base": "federal_agi", "itemized": True,
           "schedule": {SINGLE: _marginal([(0, .014), (9600, .032), (14400, .055), (19200, .064), (24000, .068),
                                           (36000, .072), (48000, .076), (125000, .079), (175000, .0825),
                                           (225000, .09), (275000, .10), (325000, .11)]),
                        MFJ: _marginal([(0, .014), (19200, .032), (28800, .055), (38400, .064), (48000, .068),
                                        (72000, .072), (96000, .076), (250000, .079), (350000, .0825),
                                        (450000, .09), (550000, .10), (650000, .11)])},
           "standard_deduction": _sd(4400, 8800), "exemption": _by_status(1144, 2288), "dependent_exemption": 1144},
    "ID": {"name": "Idaho", "base": "federal_agi", "itemized": True,
           "schedule": {SINGLE: _flat(.053, 4673), MFJ: _flat(.053, 9346)},
           "standard_deduction": _sd(15000, 30000),
           "notes": ["Rate 5.3% from H.B. 40 (2025, retroactive to 1 January 2025); the zero-rate amount is the "
                     "Tax Foundation's", FEDERAL_SD_NOTE]},
    "IN": {"name": "Indiana", "base": "federal_agi", "itemized": False, "schedule": _flat(.03),
           "standard_deduction": _by_status(0, 0), "exemption": _by_status(1000, 2000), "dependent_exemption": 1000,
           "notes": ["County income tax is not computed", "The additional $1,500 exemption for dependent children is "
                     "not taken"]},
    "IA": {"name": "Iowa", "base": "federal_taxable_income", "itemized": False, "schedule": _flat(.038),
           "standard_deduction": _by_status(0, 0), "exemption_credit": _by_status(40, 80), "dependent_credit": 40,
           "notes": ["From 2023 Iowa starts from federal taxable income; that is used here"]},
    "KS": {"name": "Kansas", "base": "federal_agi", "itemized": True,
           "schedule": {SINGLE: _marginal([(0, .052), (23000, .0558)]), MFJ: _marginal([(0, .052), (46000, .0558)])},
           "standard_deduction": _sd(3605, 8240, 4120, 6180), "exemption": _by_status(9160, 18320, 9160, 9160),
           "dependent_exemption": 2320},
    "KY": {"name": "Kentucky", "base": "federal_agi", "itemized": True, "schedule": _flat(.04),
           "standard_deduction": _sd(3270, 6540)},
    "LA": {"name": "Louisiana", "base": "federal_agi", "itemized": False, "schedule": _flat(.03),
           "standard_deduction": _sd(12500, 25000)},
    "ME": {"name": "Maine", "base": "federal_agi", "itemized": True,
           "schedule": {SINGLE: _marginal([(0, .058), (26800, .0675), (63450, .0715)]),
                        MFJ: _marginal([(0, .058), (53600, .0675), (126900, .0715)])},
           "standard_deduction": _sd(15000, 30000), "exemption": _by_status(5150, 10300), "dependent_credit": 300,
           "notes": [FEDERAL_SD_NOTE]},
    "MD": {"name": "Maryland", "base": "federal_agi", "itemized": True,
           "schedule": {SINGLE: _marginal([(0, .02), (1000, .03), (2000, .04), (3000, .0475), (100000, .05),
                                           (125000, .0525), (150000, .055), (250000, .0575)]),
                        MFJ: _marginal([(0, .02), (1000, .03), (2000, .04), (3000, .0475), (150000, .05),
                                        (175000, .0525), (225000, .055), (300000, .0575)])},
           "standard_deduction": _sd(2700, 5450), "exemption": _by_status(3200, 6400), "dependent_exemption": 3200,
           "notes": ["County income tax (2.25% to 3.3%) is not computed",
                     "Maryland added 6.25% and 6.5% brackets for high incomes in 2025, retroactive to 1 January "
                     "2025; they are not loaded, so high-income tax is understated"]},
    "MN": {"name": "Minnesota", "base": "federal_agi", "itemized": True,
           "schedule": {SINGLE: _marginal([(0, .0535), (32570, .068), (106990, .0785), (198630, .0985)]),
                        MFJ: _marginal([(0, .0535), (47620, .068), (189180, .0785), (330410, .0985)])},
           "standard_deduction": _sd(14950, 29900), "dependent_exemption": 5200},
    "MS": {"name": "Mississippi", "base": "own", "itemized": True, "schedule": _flat(.044, 10000),
           "standard_deduction": _sd(2300, 4600, 2300, 3400), "exemption": _by_status(6000, 12000, 6000, 9500),
           "dependent_exemption": 1500},
    "MO": {"name": "Missouri", "base": "federal_agi", "itemized": True,
           "schedule": _marginal([(0, 0.0), (1313, .02), (2626, .025), (3939, .03), (5252, .035), (6565, .04),
                                  (7878, .045), (9191, .047)]),
           "standard_deduction": _sd(15000, 30000),
           "notes": [FEDERAL_SD_NOTE, "Missouri's deduction for part of federal income tax is not taken"]},
    "MT": {"name": "Montana", "base": "federal_taxable_income", "itemized": False,
           "schedule": {SINGLE: _marginal([(0, .047), (21100, .059)]), MFJ: _marginal([(0, .047), (42200, .059)])},
           "standard_deduction": _by_status(0, 0),
           "notes": ["From 2024 Montana starts from federal taxable income"]},
    "NE": {"name": "Nebraska", "base": "federal_agi", "itemized": True,
           "schedule": {SINGLE: _marginal([(0, .0246), (4030, .0351), (24120, .0501), (38870, .052)]),
                        MFJ: _marginal([(0, .0246), (8040, .0351), (48250, .0501), (77730, .052)])},
           "standard_deduction": _sd(8600, 17200), "exemption_credit": _by_status(171, 342),
           "dependent_credit": 171},
    "NM": {"name": "New Mexico", "base": "federal_agi", "itemized": True,
           "schedule": {SINGLE: _marginal([(0, .015), (5500, .032), (16500, .043), (33500, .047), (66500, .049),
                                           (210000, .059)]),
                        MFJ: _marginal([(0, .015), (8000, .032), (25000, .043), (50000, .047), (100000, .049),
                                        (315000, .059)])},
           "standard_deduction": _sd(15000, 30000), "dependent_exemption": 4000, "notes": [FEDERAL_SD_NOTE]},
    "ND": {"name": "North Dakota", "base": "federal_taxable_income", "itemized": False,
           "schedule": {SINGLE: _marginal([(0, 0.0), (48475, .0195), (244825, .025)]),
                        MFJ: _marginal([(0, 0.0), (80975, .0195), (298075, .025)])},
           "standard_deduction": _by_status(0, 0)},
    "OK": {"name": "Oklahoma", "base": "federal_agi", "itemized": True,
           "schedule": {SINGLE: _marginal([(0, .0025), (1000, .0075), (2500, .0175), (3750, .0275), (4900, .0375),
                                           (7200, .0475)]),
                        MFJ: _marginal([(0, .0025), (2000, .0075), (5000, .0175), (7500, .0275), (9800, .0375),
                                        (14400, .0475)])},
           "standard_deduction": _sd(6350, 12700, 6350, 9350), "exemption": _by_status(1000, 2000),
           "dependent_exemption": 1000,
           "notes": ["The 2025 law moving Oklahoma to three brackets with a 4.5% top rate applies from 2026"]},
    "OR": {"name": "Oregon", "base": "federal_agi", "itemized": True,
           "schedule": {SINGLE: _marginal([(0, .0475), (4400, .0675), (11050, .0875), (125000, .099)]),
                        MFJ: _marginal([(0, .0475), (8800, .0675), (22100, .0875), (250000, .099)])},
           "standard_deduction": _sd(2800, 5600), "exemption_credit": _by_status(250, 500),
           "dependent_credit": 250,
           "notes": ["Oregon's subtraction for federal income tax (up to about $8,500) is not taken, so the tax is "
                     "overstated"]},
    "RI": {"name": "Rhode Island", "base": "federal_agi", "itemized": True,
           "schedule": _marginal([(0, .0375), (79900, .0475), (181650, .0599)]),
           "standard_deduction": _sd(10900, 21800), "exemption": _by_status(5100, 10200),
           "dependent_exemption": 5100},
    "SC": {"name": "South Carolina", "base": "federal_taxable_income", "itemized": False,
           "schedule": _marginal([(0, 0.0), (3560, .03), (17830, .062)]),
           "standard_deduction": _by_status(0, 0), "dependent_exemption": 4790},
    "UT": {"name": "Utah", "base": "federal_agi", "itemized": False, "schedule": _flat(.0455),
           "standard_deduction": _by_status(0, 0), "exemption_credit": _by_status(900, 1800),
           "notes": ["Utah's taxpayer credit (6% of federal deductions and $2,046 per dependent) phases out with "
                     "income; a fixed credit is used"]},
    "VT": {"name": "Vermont", "base": "federal_agi", "itemized": False,
           "schedule": {SINGLE: _marginal([(0, .0335), (47900, .066), (116000, .076), (242000, .0875)]),
                        MFJ: _marginal([(0, .0335), (79950, .066), (193300, .076), (294600, .0875)])},
           "standard_deduction": _sd(7400, 14850), "exemption": _by_status(5100, 10200),
           "dependent_exemption": 5100},
    "WV": {"name": "West Virginia", "base": "federal_agi", "itemized": False,
           "schedule": _marginal([(0, .0222), (10000, .0296), (25000, .0333), (40000, .0444), (60000, .0482)]),
           "standard_deduction": _by_status(0, 0), "exemption": _by_status(2000, 4000), "dependent_exemption": 2000,
           "notes": ["Rate cuts enacted during 2025 are not loaded"]},
    "WI": {"name": "Wisconsin", "base": "federal_agi", "itemized": False,
           "schedule": {SINGLE: _marginal([(0, .035), (14680, .044), (29370, .053), (323290, .0765)]),
                        MFJ: _marginal([(0, .035), (19580, .044), (39150, .053), (431060, .0765)])},
           "standard_deduction": _sd(13560, 25110), "exemption": _by_status(700, 1400),
           "dependent_exemption": 700,
           "notes": ["Wisconsin's sliding-scale standard deduction phases out with income; the maximum is used"]},
    "DC": {"name": "District of Columbia", "base": "federal_agi", "itemized": True,
           "schedule": _marginal([(0, .04), (10000, .06), (40000, .065), (60000, .085), (250000, .0925),
                                  (500000, .0975), (1000000, .1075)]),
           "standard_deduction": _sd(15000, 30000), "notes": [FEDERAL_SD_NOTE]},
}

# ---------------------------------------------------------------------------------------------------------------------
# Tax year 2026: only what changed, merged over the 2025 entry. "status" is "verified" only where the 2026 figures were
# checked against the state's own 2026 publication named in "source".
# ---------------------------------------------------------------------------------------------------------------------

FEDERAL_SD_2026 = _by_status(16100, 32200, 16100, 24150)
FEDERAL_SD_2026_NOTE = ("Uses the 2026 federal standard deduction ($16,100 / $32,200 / $24,150 head of household), "
                        "which this state follows")

CA_X_2026 = [(0, 0.00, .01), (11456, 114.56, .02), (27157, 428.58, .04), (42861, 1056.74, .06),
             (59498, 2054.96, .08), (75197, 3310.88, .093), (384109, 32039.70, .103), (460927, 39951.95, .113),
             (768213, 74675.27, .123)]
CA_Y_2026 = [(0, 0.00, .01), (22912, 229.12, .02), (54314, 857.16, .04), (85722, 2113.48, .06),
             (118996, 4109.92, .08), (150394, 6621.76, .093), (768218, 64079.39, .103), (921854, 79903.90, .113),
             (1536426, 149350.54, .123)]
CA_Z_2026 = [(0, 0.00, .01), (22927, 229.27, .02), (54316, 857.05, .04), (70018, 1485.13, .06),
             (86654, 2483.29, .08), (102356, 3739.45, .093), (522385, 42802.15, .103), (626864, 53563.49, .113),
             (1044771, 100786.98, .123)]

NY_SINGLE_2026 = [(0, 0, .039), (8500, 332, .044), (11700, 473, .0515), (13900, 586, .054), (80650, 4191, .059),
                  (215400, 12141, .0685), (1077550, 71198, .0965), (5000000, 449714, .103),
                  (25000000, 2509714, .109)]
NY_MFJ_2026 = [(0, 0, .039), (17150, 669, .044), (23600, 953, .0515), (27900, 1174, .054), (161550, 8391, .059),
               (323200, 17928, .0685), (2155350, 143430, .0965), (5000000, 417939, .103), (25000000, 2477939, .109)]
NY_HOH_2026 = [(0, 0, .039), (12800, 499, .044), (17650, 712, .0515), (20900, 879, .054), (107650, 5564, .059),
               (269300, 15101, .0685), (1616450, 107381, .0965), (5000000, 433894, .103), (25000000, 2493894, .109)]

OK_SINGLE_2026 = [(0, 0.0, 0.0), (3750, 0.0, .025), (4900, 28.75, .035), (7200, 109.25, .045)]
OK_JOINT_2026 = [(0, 0.0, 0.0), (7500, 0.0, .025), (9800, 57.50, .035), (14400, 218.50, .045)]

WV_2026 = [(0, 0.0, .0211), (10000, 211.00, .0281), (25000, 632.50, .0316), (40000, 1106.50, .0422),
           (60000, 1950.50, .0458)]
WV_MFS_2026 = [(0, 0.0, .0211), (5000, 105.50, .0281), (12500, 316.25, .0316), (20000, 553.25, .0422),
               (30000, 975.25, .0458)]

ME_SINGLE_2026 = [(0, 0, .058), (27400, 1589, .0675), (64850, 4117, .0715)]
ME_HOH_2026 = [(0, 0, .058), (41100, 2384, .0675), (97300, 6178, .0715)]
ME_MFJ_2026 = [(0, 0, .058), (54850, 3181, .0675), (129750, 8237, .0715)]

NE_SINGLE_2026 = [(0, 0.0, .0246), (4130, 101.60, .0351), (24760, 825.71, .0455), (39900, 1514.58, .0455)]
NE_MFJ_2026 = [(0, 0.0, .0246), (8250, 202.95, .0351), (49530, 1651.88, .0455), (79800, 3029.16, .0455)]
NE_HOH_2026 = [(0, 0.0, .0246), (7700, 189.42, .0351), (39620, 1309.81, .0455), (59160, 2198.88, .0455)]

MD_SINGLE_2026 = _marginal([(0, .02), (1000, .03), (2000, .04), (3000, .0475), (100000, .05), (125000, .0525),
                            (150000, .055), (250000, .0575), (500000, .0625), (1000000, .065)])
MD_JOINT_2026 = _marginal([(0, .02), (1000, .03), (2000, .04), (3000, .0475), (150000, .05), (175000, .0525),
                           (225000, .055), (300000, .0575), (600000, .0625), (1200000, .065)])

OVERRIDES_2026 = {
    # Verified against the state's own 2026 publication
    "CA": {"status": "verified", "schedule": {SINGLE: CA_X_2026, MFS: CA_X_2026, MFJ: CA_Y_2026, HOH: CA_Z_2026},
           "standard_deduction": _by_status(5900, 11800, 5900, 11800),
           "exemption_credit": _by_status(158, 316, 158, 158), "dependent_credit": 491,
           "source": "FTB Tax News, October 2026, '2026 Indexing': 2026 California tax rate schedules X, Y and Z, "
                     "standard deduction $5,900 / $11,800, exemption credits $158 / $316 and $491 per dependent "
                     "(ftb.ca.gov/about-ftb/newsroom/tax-news/2026/10.html); matches the FTB 2026 Form 540 tax table"},
    "NY": {"status": "verified", "schedule": {SINGLE: NY_SINGLE_2026, MFS: NY_SINGLE_2026, MFJ: NY_MFJ_2026,
                                              HOH: NY_HOH_2026},
           "source": "NY 2026 IT-201-I: New York State tax rate schedule (lowest five rates cut to 3.9% to 5.9%), "
                     "standard deduction $8,000 / $16,050 / $11,200 head of household (line 34), dependent exemption "
                     "$1,000 (line 36)"},
    "IL": {"status": "verified", "exemption": _by_status(2925, 5850), "dependent_exemption": 2925,
           "source": "IDOR 2026 IL-700-T (effective 1 January 2026): rate 4.95%, exemption allowance $2,925",
           "notes": ["The $250,000 / $500,000 federal AGI limit on the exemption is statutory and was not "
                     "re-checked in a 2026 publication"]},
    "GA": {"status": "verified", "schedule": _flat(.0499),
           "standard_deduction": _by_status(15000, 30000, 15000, 15000), "dependent_exemption": 5000,
           "source": "GA DOR 'Important Tax Updates', 2026 income tax changes: flat rate 4.99%, standard deduction "
                     "$15,000 (single, head of household, married filing separately) / $30,000 joint; HB 463 (2026): "
                     "dependent exemption $5,000",
           "not_modelled": ["Retirement income exclusion", "Overtime and tips exclusions (up to $1,750 each)",
                            "Georgia additions and subtractions"]},
    "OK": {"status": "verified", "schedule": {SINGLE: OK_SINGLE_2026, MFS: OK_SINGLE_2026, MFJ: OK_JOINT_2026,
                                              HOH: OK_JOINT_2026},
           "source": "OTC 2026 Form 511 resident packet: 2026 income tax tables (no tax to $3,750 / $7,500 joint or "
                     "head of household, top rate 4.5%; tax on $95,000 $4,060 single, $3,845 joint), standard "
                     "deduction $6,350 / $12,700 / $9,350, exemption $1,000 each",
           "notes": ["Below $95,000 Oklahoma's table uses $50 income steps; the exact schedule is used here, so the "
                     "tax can differ from the table by a dollar or two"]},
    "WV": {"status": "verified", "schedule": {SINGLE: WV_2026, MFJ: WV_2026, HOH: WV_2026, MFS: WV_MFS_2026},
           "source": "WV Tax Division, Personal Income Tax Reduction Bill (SB 392, 2026): 2026 rate tables (2.11% to "
                     "4.58%, retroactive to 1 January 2026), separate table for married filing separately",
           "notes": ["The $2,000 exemption is statutory and was not re-checked in a 2026 publication"]},
    "KY": {"status": "verified", "schedule": _flat(.035), "standard_deduction": _by_status(3360, 3360),
           "source": "KY DOR 2026 Withholding Formula (rate 3.5%, standard deduction $3,360) and DOR announcement "
                     "of the 2026 standard deduction",
           "notes": ["A joint return takes one $3,360 standard deduction; married couples filing separately on a "
                     "combined return each take one"]},
    "ME": {"status": "verified",
           "schedule": {SINGLE: ME_SINGLE_2026, MFS: ME_SINGLE_2026, MFJ: ME_MFJ_2026, HOH: ME_HOH_2026},
           "standard_deduction": _by_status(15700, 31400, 15700, 23550), "exemption": _by_status(5300, 10600),
           "surtax": {SINGLE: [(1000000, .02, "2% surcharge on Maine taxable income over $1,000,000")],
                      MFS: [(750000, .02, "2% surcharge on Maine taxable income over $750,000")],
                      MFJ: [(1500000, .02, "2% surcharge on Maine taxable income over $1,500,000")],
                      HOH: [(1500000, .02, "2% surcharge on Maine taxable income over $1,500,000")]},
           "source": "Maine Revenue Services, 2026 Individual Income Tax Rates (revised 20 May 2026): rate schedules, "
                     "2% surcharge, personal exemption $5,300, standard deduction $15,700 / $31,400 / $23,550",
           "not_modelled": ["Standard deduction and personal exemption phase-out at higher incomes",
                            "Additional standard deduction for age or blindness"],
           "notes": ["The $300 dependent credit is the 2025 amount; it is not on the 2026 rate schedule"]},
    "MT": {"status": "verified",
           "schedule": {SINGLE: _marginal([(0, .047), (47500, .0565)]), MFS: _marginal([(0, .047), (47500, .0565)]),
                        MFJ: _marginal([(0, .047), (95000, .0565)]), HOH: _marginal([(0, .047), (71250, .0565)])},
           "source": "MT DOR, HB 337 notice: 2026 brackets 4.7% to $47,500 single / $71,250 head of household / "
                     "$95,000 joint, 5.65% above",
           "notes": ["Montana starts from federal taxable income; long-term capital gains have their own lower rates "
                     "(not modelled)"]},

    # Estimates: Tax Foundation 2026 table plus 2026 law changes
    "AR": {"schedule": _marginal([(0, .02), (4600, .037)]), "standard_deduction": _sd(2470, 4940),
           "notes": ["Top rate 3.7% from Act 1 of the 2026 First Extraordinary Session (retroactive to 1 January "
                     "2026); the $4,600 bracket and $2,470 standard deduction are the Tax Foundation's and the DFA "
                     "2026 withholding formula's, which predate the cut",
                     "Arkansas's separate low- and middle-income tax tables are not applied"]},
    "AZ": {"standard_deduction": FEDERAL_SD_2026,
           "notes": ["HB 4168 (2026) couples Arizona with the federal standard deduction ($15,750 / $31,500 / $23,625 "
                     "for 2025); the 2026 inflation-adjusted amount is assumed to equal the federal 2026 amount and "
                     "is unconfirmed"]},
    "HI": {"standard_deduction": _by_status(8000, 16000, 8000, 12000),
           "notes": ["Standard deduction $8,000 / $16,000 / $12,000 head of household for 2026 under Act 46 (2024) "
                     "per Department of Taxation Announcement 2024-03; brackets unchanged until 2027",
                     "Head of household uses the single brackets here; Hawaii has its own head of household "
                     "schedule"]},
    "ID": {"schedule": {SINGLE: _flat(.053, 4811), MFS: _flat(.053, 4811), MFJ: _flat(.053, 9622),
                        HOH: _flat(.053, 9622)},
           "standard_deduction": FEDERAL_SD_2026,
           "notes": ["Rate 5.3%; the zero-rate amounts ($4,811 / $9,622) are the Tax Foundation's 2026 figures",
                     FEDERAL_SD_2026_NOTE + " (Idaho adopted the 2025 federal changes in 2026; its July 2026 "
                     "withholding tables use $16,100 / $32,200)"]},
    "IN": {"schedule": _flat(.0295),
           "notes": ["Rate 2.95% for 2026 (scheduled cut)", "County income tax is not computed",
                     "The additional $1,500 exemption for dependent children is not taken"]},
    "LA": {"standard_deduction": _sd(12875, 25750),
           "notes": ["Standard deduction indexed for 2026 ($12,875 / $25,750, Tax Foundation)"]},
    "MD": {"schedule": {SINGLE: MD_SINGLE_2026, MFS: MD_SINGLE_2026, MFJ: MD_JOINT_2026, HOH: MD_JOINT_2026},
           "standard_deduction": _by_status(3400, 6800, 3400, 6800),
           "notes": ["County income tax (2.25% to 3.3%) is not computed",
                     "6.25% and 6.5% brackets per the Comptroller's 2025 legislative-session tax alert; head of "
                     "household uses the joint brackets",
                     "Standard deduction $3,400 from the Comptroller's 2026 withholding guide; the $6,800 joint and "
                     "head of household amount is assumed (twice the single amount)",
                     "The 2% tax on net capital gains above $350,000 federal AGI and the exemption phase-out are not "
                     "applied"]},
    "MA": {"surtax": [(1107750, .04, "4% surtax on taxable income over $1,107,750")],
           "notes": ["2026 surtax threshold $1,107,750 as certified by the Department of Revenue (reported; the DOR "
                     "pages could not be read directly)"]},
    "MI": {"exemption": _by_status(5900, 11800), "dependent_exemption": 5900,
           "notes": ["Rate 4.25% and personal exemption $5,900 for 2026 per Treasury's 2026 withholding figures "
                     "(reported; the Treasury pages could not be read directly)"]},
    "MN": {"schedule": {SINGLE: _marginal([(0, .0535), (33310, .068), (109430, .0785), (203150, .0985)]),
                        MFJ: _marginal([(0, .0535), (48700, .068), (193480, .0785), (337930, .0985)])},
           "standard_deduction": _sd(15300, 30600), "dependent_exemption": 5300},
    "MS": {"schedule": _flat(.04, 10000), "notes": ["Rate 4% over $10,000 for 2026 (HB 1, 2025)"]},
    "MO": {"schedule": _marginal([(0, 0.0), (1348, .02), (2696, .025), (4044, .03), (5392, .035), (6740, .04),
                                  (8088, .045), (9436, .047)]),
           "standard_deduction": FEDERAL_SD_2026,
           "notes": [FEDERAL_SD_2026_NOTE, "Missouri's deduction for part of federal income tax is not taken"]},
    "NE": {"schedule": {SINGLE: NE_SINGLE_2026, MFS: NE_SINGLE_2026, MFJ: NE_MFJ_2026, HOH: NE_HOH_2026},
           "standard_deduction": _by_status(8850, 17700, 8850, 12950), "exemption_credit": _by_status(176, 352),
           "dependent_credit": 176,
           "notes": ["Figures from the Nebraska DOR's draft 2026 Tax Calculation Schedule and draft Form 1040N "
                     "(draft as of 17 August 2026): top rate 4.55%, standard deduction $8,850 / $17,700 / $12,950, "
                     "exemption credit $176; final forms may differ"]},
    "NM": {"standard_deduction": FEDERAL_SD_2026, "notes": [FEDERAL_SD_2026_NOTE]},
    "NC": {"schedule": _flat(.0399),
           "notes": ["Rate 3.99% for 2026 (final step of the scheduled phase-down); standard deduction unchanged at "
                     "$12,750 / $25,500 / $19,125. The 2026 D-401 instructions were not available to check"]},
    "OH": {"schedule": [(0, 0.0, 0.0), (26050, 332.00, .0275)],
           "exemption_by_agi": [(40000, 2400), (80000, 2150), (499999, 1900), (INF, 0)],
           "notes": ["Flat 2.75% on nonbusiness income over $26,050 from 2026 (HB 96): $332 plus 2.75% over $26,050 "
                     "per R.C. 5747.02 as amended (reported; codes.ohio.gov could not be reached)",
                     "Exemptions not indexed for 2026 and not allowed at modified AGI of $500,000 or more (HB 96)"]},
    "OR": {"schedule": {SINGLE: _marginal([(0, .0475), (4550, .0675), (11400, .0875), (125000, .099)]),
                        MFJ: _marginal([(0, .0475), (9100, .0675), (22800, .0875), (250000, .099)])},
           "standard_deduction": _sd(2910, 5820), "exemption_credit": _by_status(256, 512), "dependent_credit": 256},
    "RI": {"schedule": _marginal([(0, .0375), (82050, .0475), (186450, .0599)]),
           "standard_deduction": _sd(11200, 22400), "exemption": _by_status(5250, 10500), "dependent_exemption": 5250},
    "SC": {"base": "federal_agi", "itemized": False,
           "schedule": [(0, 0.0, .0199), (30000, 597.00, .0521)],
           "standard_deduction": _by_status(15000, 30000, 15000, 22500),
           "sd_phaseout": _by_status((40000, 55000), (80000, 110000), (40000, 55000), (60000, 82500)),
           "dependent_exemption": 4930,
           "notes": ["H. 4216 (2026): 1.99% under $30,000, 5.21% minus $966 from $30,000; starts from federal AGI; "
                     "the South Carolina income-adjusted deduction ($15,000 / $30,000 / $22,500 head of household) "
                     "replaces the federal standard and itemized deductions and phases out over federal AGI of "
                     "$40,000 to $95,000 ($80,000 to $190,000 joint) (SCDOR H. 4216 notice and bill text)",
                     "The $4,930 dependent exemption is the Tax Foundation's 2026 figure; H. 4216 does not change it",
                     "The $30,000 bracket may be indexed; the enacted amount is used"]},
    "UT": {"schedule": _flat(.0445), "exemption_credit": _by_status(966, 1932),
           "notes": ["Rate 4.45% from SB 60 (2026), retroactive to 1 January 2026",
                     "Utah's taxpayer credit (6% of federal deductions and $2,111 per dependent) phases out with "
                     "income; a fixed credit is used"]},
    "VT": {"schedule": {SINGLE: _marginal([(0, .0335), (49400, .066), (119700, .076), (249700, .0875)]),
                        MFJ: _marginal([(0, .0335), (82500, .066), (199450, .076), (304000, .0875)])},
           "standard_deduction": _sd(7650, 15300), "exemption": _by_status(5300, 10600), "dependent_exemption": 5300},
    "WI": {"schedule": {SINGLE: _marginal([(0, .035), (15110, .044), (51950, .053), (332720, .0765)]),
                        MFJ: _marginal([(0, .035), (20150, .044), (69260, .053), (443630, .0765)])},
           "standard_deduction": _sd(13960, 25840)},
    "DC": {"standard_deduction": FEDERAL_SD_2026, "notes": [FEDERAL_SD_2026_NOTE]},
}


def _schedule_for(entry: dict, status: str) -> list:
    schedule = entry["schedule"]
    if isinstance(schedule, list):
        return schedule
    return schedule.get(status) or schedule[SINGLE]


def _legacy_brackets(rows: list) -> list:
    return [(rows[i + 1][0] if i + 1 < len(rows) else INF, rate) for i, (_, _, rate) in enumerate(rows)]


def _figures_year(tax_year) -> int:
    """The year whose figures are used for a tax year: 2025 up to 2025, 2026 from 2026."""
    try:
        year = int(tax_year)
    except (TypeError, ValueError):
        return FIGURES_YEAR
    return FIGURES_YEAR if year <= FIGURES_YEAR else LATEST_FIGURES_YEAR


def _without_2025_only_notes(notes: list) -> list:
    return [n for n in notes if n != FEDERAL_SD_NOTE]


def _entry_2026(code: str, base: dict) -> tuple[dict, str, str]:
    """(entry, status, source) for 2026: the 2026 override merged over the 2025 entry."""
    override = OVERRIDES_2026.get(code)
    if override is None:
        checked = f" (checked for 2025 against: {base['source']})" if "source" in base else ""
        notes = [f"No 2026 change found in the Tax Foundation 2026 table; the 2025 figures are used{checked}"]
        return {**base, "notes": notes + _without_2025_only_notes(base.get("notes", []))}, "estimate", \
            TAX_FOUNDATION_2026
    entry = {**base, **{k: v for k, v in override.items() if k != "status"}}
    if "notes" not in override:
        entry["notes"] = _without_2025_only_notes(base.get("notes", []))
    return entry, override.get("status", "estimate"), override.get("source", TAX_FOUNDATION_2026)


def _build(year: int = FIGURES_YEAR) -> dict:
    data: dict[str, dict] = {}
    for code, (name, note) in NO_INCOME_TAX.items():
        data[code] = {"name": name, "abbr": code, "type": "none", "brackets": {}, "standard_deduction": {},
                      "personal_exemption": 0, "notes": note, "status": "verified", "base": "none",
                      "source": "No individual income tax on wages", "not_modelled": []}
    for table_status, table in (("verified", VERIFIED), ("estimate", ESTIMATES)):
        for code, base in table.items():
            if year == FIGURES_YEAR:
                entry, status_label, source = base, table_status, base.get("source", TAX_FOUNDATION_2025)
            else:
                entry, status_label, source = _entry_2026(code, base)
            schedules = {s: _schedule_for(entry, s) for s in STATUSES}
            flat = all(len([r for r in rows if r[2]]) == 1 for rows in schedules.values()) and \
                len({r[2] for rows in schedules.values() for r in rows if r[2]}) == 1
            rate = next(r[2] for r in schedules[SINGLE] if r[2])
            exemption = entry.get("exemption", {}).get(SINGLE, 0)
            if "exemption_by_agi" in entry:
                exemption = entry["exemption_by_agi"][0][1]
            data[code] = {
                **entry, "abbr": code, "status": status_label, "schedules": schedules,
                "type": "flat" if flat and not entry.get("surtax") else "progressive",
                "flat_rate": rate if flat else None,
                "brackets": {s: _legacy_brackets(rows) for s, rows in schedules.items()},
                "personal_exemption": exemption,
                "notes": "; ".join(entry.get("notes", [])),
                "source": source, "figures_year": year,
                "not_modelled": entry.get("not_modelled", []),
            }
    return dict(sorted(data.items(), key=lambda kv: (kv[0] == "DC", kv[1]["name"])))


STATE_TAX_DATA_BY_YEAR = {year: _build(year) for year in FIGURES_YEARS}
STATE_TAX_DATA = STATE_TAX_DATA_BY_YEAR[FIGURES_YEAR]

STATUS_ALIASES = {"SINGLE": SINGLE, "MFJ": MFJ, "MFS": MFS, "HOH": HOH, "qualifying_surviving_spouse": MFJ,
                  "QSS": MFJ, "qualifying_widow": MFJ}


def _status(filing_status: str) -> str:
    status = STATUS_ALIASES.get(filing_status, filing_status)
    if status not in STATUSES:
        status = STATUS_ALIASES.get(str(status).upper(), str(status).lower())
    return status if status in STATUSES else SINGLE


def get_state_info(state_code: str, tax_year: int = FIGURES_YEAR) -> dict | None:
    """Get tax info for a state, with the figures used for tax_year (2025 by default)."""
    return STATE_TAX_DATA_BY_YEAR[_figures_year(tax_year)].get((state_code or "").upper())


def schedule_tax(rows: list, amount: float) -> float:
    """Tax from a printed schedule: the tax at the row's threshold plus the rate on the excess."""
    if amount <= 0:
        return 0.0
    over, base, rate = rows[0]
    for row in rows:
        if amount > row[0] or row[0] == 0:
            over, base, rate = row
    return base + (amount - over) * rate


def _exemptions(info: dict, status: str, dependents: int, agi: float) -> tuple[float, float]:
    """(exemption deduction, exemption credit)."""
    people = 2 if status == MFJ else 1
    if "exemption_agi_limit" in info and agi > info["exemption_agi_limit"][status]:
        return 0.0, 0.0
    if "exemption_by_agi" in info:
        each = next(amount for limit, amount in info["exemption_by_agi"] if agi <= limit)
        deduction = each * (people + dependents)
    else:
        deduction = info.get("exemption", {}).get(status, 0) + info.get("dependent_exemption", 0) * dependents
    credit = info.get("exemption_credit", {}).get(status, 0) + info.get("dependent_credit", 0) * dependents
    return float(deduction), float(credit)


def _compute(info: dict, code: str, start: float, status: str, dependents: int, itemized: float, agi: float,
             tax_year: int) -> dict:
    std = float(info.get("standard_deduction", {}).get(status, 0))
    if std and "sd_phaseout" in info:
        # The deduction is reduced by the fraction (AGI - threshold) / range; a reduction that is not a multiple of
        # $10 is rounded down to the next $10 (South Carolina's income-adjusted deduction).
        threshold, span = info["sd_phaseout"][status]
        fraction = (agi - threshold) / span
        if fraction >= 1:
            std = 0.0
        elif fraction > 0:
            std -= math.floor(std * fraction / 10) * 10
    if info.get("itemized") and itemized > std:
        deduction, deduction_type = float(itemized), "itemized"
    else:
        deduction, deduction_type = std, "standard"
    exemption, exemption_credit = _exemptions(info, status, dependents, agi)
    taxable = max(0.0, start - deduction - exemption)
    rows = info["schedules"][status]
    tax = schedule_tax(rows, taxable)
    surtaxes = []
    surtax_rows = info.get("surtax", [])
    if isinstance(surtax_rows, dict):
        surtax_rows = surtax_rows.get(status, [])
    for over, rate, label in surtax_rows:
        if taxable > over:
            amount = (taxable - over) * rate
            tax += amount
            surtaxes.append({"description": label, "amount": round(amount, 2)})
    tax = max(0.0, tax - exemption_credit)
    figures_year = info.get("figures_year", FIGURES_YEAR)
    status_label = info["status"] if tax_year == figures_year else "estimate"
    notes = list(info.get("not_modelled", [])) + [n for n in info["notes"].split("; ") if n]
    if info["status"] == "estimate" and status in (HOH, MFS) and isinstance(info["schedule"], dict)             and status not in info["schedule"]:
        notes.append(f"{status.replace('_', ' ').capitalize()} uses the single brackets")
    if tax_year != figures_year:
        notes.insert(0, f"{figures_year} state figures are used for {tax_year}")
    result = {"state": code, "name": info["name"], "type": info["type"], "tax": round(tax, 2),
              "taxable_income": round(taxable, 2), "standard_deduction": std,
              "personal_exemption": info["personal_exemption"], "deduction_type": deduction_type,
              "deduction_used": deduction, "exemptions": exemption, "exemption_credit": exemption_credit,
              "surtaxes": surtaxes, "status": status_label, "source": info["source"], "figures_year": figures_year,
              "notes": "; ".join(notes)}
    if info["type"] == "flat":
        result["rate"] = info["flat_rate"]
    return result


def _none(info: dict, code: str) -> dict:
    return {"state": code, "name": info["name"], "type": "none", "tax": 0.0, "deduction_type": "none",
            "deduction_used": 0.0, "notes": info.get("notes", "No state income tax"), "status": "verified",
            "source": info["source"], "base": "none"}


def calculate_state_tax(state_code: str, taxable_income: float, filing_status: str, itemized_deductions: float = 0.0,
                        dependents: int = 0, tax_year: int = FIGURES_YEAR) -> dict:
    """State tax on an amount taken as the state's starting income (the earlier interface; state_return() picks the
    starting income for the state).

    Returns dict with: state, type, tax, taxable_income, deduction_type, deduction_used, status, source, notes."""
    info = get_state_info(state_code, tax_year)
    if not info:
        return {"state": state_code, "type": "unknown", "tax": 0.0, "error": "State not found"}
    code = state_code.upper()
    if info["type"] == "none":
        return _none(info, code)
    return _compute(info, code, float(taxable_income), _status(filing_status), dependents, itemized_deductions,
                    float(taxable_income), tax_year)


BASE_LABELS = {"federal_agi": "federal adjusted gross income",
               "federal_taxable_income": "federal taxable income",
               "own": "the state's own income (federal adjusted gross income stands in)"}


def state_return(state_code: str, filing_status: str, agi: float, federal_taxable_income: float,
                 dependents: int = 0, itemized_deductions: float = 0.0, tax_year: int = FIGURES_YEAR) -> dict:
    """State tax from the state's own starting point: federal AGI for most states, federal taxable income for those
    that start there (their federal deductions are already in it)."""
    info = get_state_info(state_code, tax_year)
    if not info:
        return {"state": state_code, "type": "unknown", "tax": 0.0, "error": "State not found"}
    code = state_code.upper()
    if info["type"] == "none":
        return _none(info, code)
    base = info["base"]
    start = federal_taxable_income if base.startswith("federal_taxable_income") else agi
    result = _compute(info, code, float(start), _status(filing_status), dependents,
                      itemized_deductions if base in ("federal_agi", "own") else 0.0, float(agi), tax_year)
    result.update({"base": base, "base_label": BASE_LABELS[base], "starting_income": round(float(start), 2)})
    return result


def get_all_states(tax_year: int = FIGURES_YEAR) -> list[dict]:
    """Get list of all states with basic info (status of the figures used for tax_year)."""
    return [{"code": code, "name": info["name"], "type": info["type"], "status": info["status"]}
            for code, info in STATE_TAX_DATA_BY_YEAR[_figures_year(tax_year)].items()]


def get_states_with_income_tax() -> list[str]:
    """Get list of state codes that have income tax."""
    return [code for code, info in STATE_TAX_DATA.items() if info["type"] != "none"]


def get_states_without_income_tax() -> list[str]:
    """Get list of state codes with no income tax."""
    return [code for code, info in STATE_TAX_DATA.items() if info["type"] == "none"]


def verified_states(tax_year: int = FIGURES_YEAR) -> list[str]:
    """States whose figures for tax_year (2025 by default) were checked against the state's own publication."""
    return [code for code, info in STATE_TAX_DATA_BY_YEAR[_figures_year(tax_year)].items()
            if info["status"] == "verified"]
