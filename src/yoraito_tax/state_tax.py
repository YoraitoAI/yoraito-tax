"""State income tax for yoraito-tax: all 50 states and DC, tax year 2025.

Each state starts from its own base and applies its own deductions, exemptions, rate schedule and surtaxes:

- base: "federal_agi" (most states), "federal_taxable_income" (CO, MT, ND, SC: the federal deductions are already in
  it, so no state standard deduction is taken again) or "own" (AL, AR, MA, MS, NJ, PA compute their own income;
  federal AGI stands in for it and the difference is listed in not_modelled).
- schedule: rows (over, tax at that amount, rate on the excess), as the states print them, so a schedule with a step
  (Ohio's $342 at $26,050) is followed exactly.
- status: "verified" when the 2025 figures were checked against the state's own 2025 instructions (source names
  the document), else "estimate": the Tax Foundation's 2025 table (rates and brackets as of 1 January 2025), with what
  is known to differ in notes. Every result carries the status, so an estimate is never shown as a final figure.

For tax years after 2025 the 2025 figures are used and the result is marked "estimate".

STATE_TAX_DATA keeps the earlier shape (name, type, brackets as (upper limit, rate), standard_deduction,
personal_exemption, flat_rate, notes) for existing callers; calculate_state_tax() keeps its signature.
"""

from __future__ import annotations

INF = float("inf")

SINGLE = "single"
MFJ = "married_filing_jointly"
MFS = "married_filing_separately"
HOH = "head_of_household"
STATUSES = (SINGLE, MFJ, MFS, HOH)

FIGURES_YEAR = 2025
TAX_FOUNDATION_2025 = ("Tax Foundation, State Individual Income Tax Rates and Brackets, 2025 "
                       "(taxfoundation.org/data/all/state/state-income-tax-rates/), as of 1 January 2025")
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


def _schedule_for(entry: dict, status: str) -> list:
    schedule = entry["schedule"]
    if isinstance(schedule, list):
        return schedule
    return schedule.get(status) or schedule[SINGLE]


def _legacy_brackets(rows: list) -> list:
    return [(rows[i + 1][0] if i + 1 < len(rows) else INF, rate) for i, (_, _, rate) in enumerate(rows)]


def _build() -> dict:
    data: dict[str, dict] = {}
    for code, (name, note) in NO_INCOME_TAX.items():
        data[code] = {"name": name, "abbr": code, "type": "none", "brackets": {}, "standard_deduction": {},
                      "personal_exemption": 0, "notes": note, "status": "verified", "base": "none",
                      "source": "No individual income tax on wages", "not_modelled": []}
    for status_label, table in (("verified", VERIFIED), ("estimate", ESTIMATES)):
        for code, entry in table.items():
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
                "source": entry.get("source", TAX_FOUNDATION_2025),
                "not_modelled": entry.get("not_modelled", []),
            }
    return dict(sorted(data.items(), key=lambda kv: (kv[0] == "DC", kv[1]["name"])))


STATE_TAX_DATA = _build()

STATUS_ALIASES = {"SINGLE": SINGLE, "MFJ": MFJ, "MFS": MFS, "HOH": HOH, "qualifying_surviving_spouse": MFJ,
                  "QSS": MFJ, "qualifying_widow": MFJ}


def _status(filing_status: str) -> str:
    status = STATUS_ALIASES.get(filing_status, filing_status)
    if status not in STATUSES:
        status = STATUS_ALIASES.get(str(status).upper(), str(status).lower())
    return status if status in STATUSES else SINGLE


def get_state_info(state_code: str) -> dict | None:
    """Get tax info for a state."""
    return STATE_TAX_DATA.get((state_code or "").upper())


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
    if info.get("itemized") and itemized > std:
        deduction, deduction_type = float(itemized), "itemized"
    else:
        deduction, deduction_type = std, "standard"
    exemption, exemption_credit = _exemptions(info, status, dependents, agi)
    taxable = max(0.0, start - deduction - exemption)
    rows = info["schedules"][status]
    tax = schedule_tax(rows, taxable)
    surtaxes = []
    for over, rate, label in info.get("surtax", []):
        if taxable > over:
            amount = (taxable - over) * rate
            tax += amount
            surtaxes.append({"description": label, "amount": round(amount, 2)})
    tax = max(0.0, tax - exemption_credit)
    status_label = info["status"] if tax_year == FIGURES_YEAR else "estimate"
    notes = list(info.get("not_modelled", [])) + [n for n in info["notes"].split("; ") if n]
    if info["status"] == "estimate" and status in (HOH, MFS) and isinstance(info["schedule"], dict)             and status not in info["schedule"]:
        notes.append(f"{status.replace('_', ' ').capitalize()} uses the single brackets")
    if tax_year != FIGURES_YEAR:
        notes.insert(0, f"{FIGURES_YEAR} state figures are used for {tax_year}")
    result = {"state": code, "name": info["name"], "type": info["type"], "tax": round(tax, 2),
              "taxable_income": round(taxable, 2), "standard_deduction": std,
              "personal_exemption": info["personal_exemption"], "deduction_type": deduction_type,
              "deduction_used": deduction, "exemptions": exemption, "exemption_credit": exemption_credit,
              "surtaxes": surtaxes, "status": status_label, "source": info["source"], "figures_year": FIGURES_YEAR,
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
    info = get_state_info(state_code)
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
    info = get_state_info(state_code)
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


def get_all_states() -> list[dict]:
    """Get list of all states with basic info."""
    return [{"code": code, "name": info["name"], "type": info["type"], "status": info["status"]}
            for code, info in STATE_TAX_DATA.items()]


def get_states_with_income_tax() -> list[str]:
    """Get list of state codes that have income tax."""
    return [code for code, info in STATE_TAX_DATA.items() if info["type"] != "none"]


def get_states_without_income_tax() -> list[str]:
    """Get list of state codes with no income tax."""
    return [code for code, info in STATE_TAX_DATA.items() if info["type"] == "none"]


def verified_states() -> list[str]:
    """States whose 2025 figures were checked against the state's own 2025 instructions."""
    return [code for code, info in STATE_TAX_DATA.items() if info["status"] == "verified"]
