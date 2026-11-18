"""State tax calculation for yoraito-tax.

Covers all 50 US states + DC for tax year 2025.
Data is stored as structured dictionaries for easy updates when tax laws change.

Each state entry has:
- name: Full state name
- abbr: 2-letter abbreviation
- has_income_tax: Whether the state has income tax
- tax_type: "none", "flat", or "progressive"
- brackets: List of (upper_limit, rate) tuples for progressive states
- flat_rate: Flat rate for flat-tax states
- standard_deduction: {filing_status: amount}
- personal_exemption: per-person exemption amount
- notes: Special notes
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

# Filing status keys
SINGLE = "single"
MFJ = "married_filing_jointly"
MFS = "married_filing_separately"
HOH = "head_of_household"

# 2025 State Tax Data
# Sources: State revenue departments, Tax Foundation 2025 state tax brackets
# Last updated: November 2026 (for tax year 2025)

STATE_TAX_DATA = {
    "AL": {"name": "Alabama", "type": "progressive", "brackets": {
        SINGLE: [(500, 0.02), (3000, 0.04), (float("inf"), 0.05)],
        MFJ: [(1000, 0.02), (6000, 0.04), (float("inf"), 0.05)],
        MFS: [(500, 0.02), (3000, 0.04), (float("inf"), 0.05)],
        HOH: [(500, 0.02), (3000, 0.04), (float("inf"), 0.05)],
    }, "standard_deduction": {SINGLE: 3000, MFJ: 8500, MFS: 4250, HOH: 5900}, "personal_exemption": 1500},
    "AK": {"name": "Alaska", "type": "none", "brackets": {}, "standard_deduction": {}, "personal_exemption": 0, "notes": "No state income tax"},
    "AZ": {"name": "Arizona", "type": "flat", "flat_rate": 0.025, "brackets": {}, "standard_deduction": {SINGLE: 14600, MFJ: 29200, MFS: 14600, HOH: 21900}, "personal_exemption": 0},
    "AR": {"name": "Arkansas", "type": "progressive", "brackets": {
        SINGLE: [(5499, 0.02), (10899, 0.04), (27499, 0.044), (87000, 0.047), (float("inf"), 0.039)],
        MFJ: [(5499, 0.02), (10899, 0.04), (27499, 0.044), (87000, 0.047), (float("inf"), 0.039)],
        MFS: [(5499, 0.02), (10899, 0.04), (27499, 0.044), (87000, 0.047), (float("inf"), 0.039)],
        HOH: [(5499, 0.02), (10899, 0.04), (27499, 0.044), (87000, 0.047), (float("inf"), 0.039)],
    }, "standard_deduction": {SINGLE: 2340, MFJ: 4680, MFS: 2340, HOH: 3510}, "personal_exemption": 0, "notes": "Top rate 3.9% (reduced)"},
    "CA": {"name": "California", "type": "progressive", "brackets": {
        SINGLE: [(10756, 0.01), (25499, 0.02), (40245, 0.04), (55866, 0.06), (70606, 0.08), (360659, 0.093), (432787, 0.103), (721314, 0.113), (float("inf"), 0.123)],
        MFJ: [(21512, 0.01), (50998, 0.02), (80490, 0.04), (111732, 0.06), (141212, 0.08), (721318, 0.093), (865574, 0.103), (1442628, 0.113), (float("inf"), 0.123)],
        MFS: [(10756, 0.01), (25499, 0.02), (40245, 0.04), (55866, 0.06), (70606, 0.08), (360659, 0.093), (432787, 0.103), (721314, 0.113), (float("inf"), 0.123)],
        HOH: [(21526, 0.01), (51272, 0.02), (66018, 0.04), (81264, 0.06), (96009, 0.08), (490493, 0.093), (588593, 0.103), (980987, 0.113), (float("inf"), 0.123)],
    }, "standard_deduction": {SINGLE: 5540, MFJ: 11080, MFS: 5540, HOH: 11080}, "personal_exemption": 0, "notes": "12.3% top rate includes 1% mental health surcharge"},
    "CO": {"name": "Colorado", "type": "flat", "flat_rate": 0.0425, "brackets": {}, "standard_deduction": {SINGLE: 14600, MFJ: 29200, MFS: 14600, HOH: 21900}, "personal_exemption": 0},
    "CT": {"name": "Connecticut", "type": "progressive", "brackets": {
        SINGLE: [(10000, 0.03), (50000, 0.05), (100000, 0.055), (200000, 0.06), (250000, 0.065), (500000, 0.069), (float("inf"), 0.0699)],
        MFJ: [(20000, 0.03), (100000, 0.05), (200000, 0.055), (400000, 0.06), (500000, 0.065), (1000000, 0.069), (float("inf"), 0.0699)],
        MFS: [(10000, 0.03), (50000, 0.05), (100000, 0.055), (200000, 0.06), (250000, 0.065), (500000, 0.069), (float("inf"), 0.0699)],
        HOH: [(20000, 0.03), (100000, 0.05), (200000, 0.055), (400000, 0.06), (500000, 0.065), (1000000, 0.069), (float("inf"), 0.0699)],
    }, "standard_deduction": {SINGLE: 0, MFJ: 0, MFS: 0, HOH: 0}, "personal_exemption": 0},
    "DE": {"name": "Delaware", "type": "progressive", "brackets": {
        SINGLE: [(2000, 0.022), (5000, 0.039), (10000, 0.048), (20000, 0.052), (25000, 0.0555), (60000, 0.066), (float("inf"), 0.066)],
        MFJ: [(2000, 0.022), (5000, 0.039), (10000, 0.048), (20000, 0.052), (25000, 0.0555), (60000, 0.066), (float("inf"), 0.066)],
        MFS: [(2000, 0.022), (5000, 0.039), (10000, 0.048), (20000, 0.052), (25000, 0.0555), (60000, 0.066), (float("inf"), 0.066)],
        HOH: [(2000, 0.022), (5000, 0.039), (10000, 0.048), (20000, 0.052), (25000, 0.0555), (60000, 0.066), (float("inf"), 0.066)],
    }, "standard_deduction": {SINGLE: 3250, MFJ: 6500, MFS: 3250, HOH: 3250}, "personal_exemption": 0},
    "FL": {"name": "Florida", "type": "none", "brackets": {}, "standard_deduction": {}, "personal_exemption": 0, "notes": "No state income tax"},
    "GA": {"name": "Georgia", "type": "flat", "flat_rate": 0.0539, "brackets": {}, "standard_deduction": {SINGLE: 12000, MFJ: 24000, MFS: 12000, HOH: 12000}, "personal_exemption": 0, "notes": "Reduced from 5.49%"},
    "HI": {"name": "Hawaii", "type": "progressive", "brackets": {
        SINGLE: [(2400, 0.014), (4800, 0.032), (9600, 0.055), (14400, 0.064), (19200, 0.068), (24000, 0.072), (36000, 0.076), (48000, 0.079), (150000, 0.0825), (175000, 0.09), (200000, 0.10), (300000, 0.11), (float("inf"), 0.11)],
        MFJ: [(4800, 0.014), (9600, 0.032), (19200, 0.055), (28800, 0.064), (38400, 0.068), (48000, 0.072), (72000, 0.076), (96000, 0.079), (300000, 0.0825), (350000, 0.09), (400000, 0.10), (600000, 0.11), (float("inf"), 0.11)],
        MFS: [(2400, 0.014), (4800, 0.032), (9600, 0.055), (14400, 0.064), (19200, 0.068), (24000, 0.072), (36000, 0.076), (48000, 0.079), (150000, 0.0825), (175000, 0.09), (200000, 0.10), (300000, 0.11), (float("inf"), 0.11)],
        HOH: [(3600, 0.014), (7200, 0.032), (14400, 0.055), (21600, 0.064), (28800, 0.068), (36000, 0.072), (54000, 0.076), (72000, 0.079), (225000, 0.0825), (262500, 0.09), (300000, 0.10), (450000, 0.11), (float("inf"), 0.11)],
    }, "standard_deduction": {SINGLE: 2200, MFJ: 4400, MFS: 2200, HOH: 3212}, "personal_exemption": 0},
    "ID": {"name": "Idaho", "type": "flat", "flat_rate": 0.05695, "brackets": {}, "standard_deduction": {SINGLE: 14600, MFJ: 29200, MFS: 14600, HOH: 21900}, "personal_exemption": 0},
    "IL": {"name": "Illinois", "type": "flat", "flat_rate": 0.0495, "brackets": {}, "standard_deduction": {SINGLE: 0, MFJ: 0, MFS: 0, HOH: 0}, "personal_exemption": 2775},
    "IN": {"name": "Indiana", "type": "flat", "flat_rate": 0.0305, "brackets": {}, "standard_deduction": {SINGLE: 0, MFJ: 0, MFS: 0, HOH: 0}, "personal_exemption": 1000, "notes": "County tax additional"},
    "IA": {"name": "Iowa", "type": "flat", "flat_rate": 0.038, "brackets": {}, "standard_deduction": {SINGLE: 0, MFJ: 0, MFS: 0, HOH: 0}, "personal_exemption": 40, "notes": "Reduced from progressive to flat"},
    "KS": {"name": "Kansas", "type": "progressive", "brackets": {
        SINGLE: [(15000, 0.031), (30000, 0.0525), (float("inf"), 0.057)],
        MFJ: [(30000, 0.031), (60000, 0.0525), (float("inf"), 0.057)],
        MFS: [(15000, 0.031), (30000, 0.0525), (float("inf"), 0.057)],
        HOH: [(15000, 0.031), (30000, 0.0525), (float("inf"), 0.057)],
    }, "standard_deduction": {SINGLE: 3500, MFJ: 8000, MFS: 4000, HOH: 6000}, "personal_exemption": 0},
    "KY": {"name": "Kentucky", "type": "flat", "flat_rate": 0.04, "brackets": {}, "standard_deduction": {SINGLE: 3160, MFJ: 3160, MFS: 3160, HOH: 3160}, "personal_exemption": 0, "notes": "Reduced from 4.5%"},
    "LA": {"name": "Louisiana", "type": "progressive", "brackets": {
        SINGLE: [(12500, 0.0185), (50000, 0.035), (float("inf"), 0.0425)],
        MFJ: [(25000, 0.0185), (100000, 0.035), (float("inf"), 0.0425)],
        MFS: [(12500, 0.0185), (50000, 0.035), (float("inf"), 0.0425)],
        HOH: [(12500, 0.0185), (50000, 0.035), (float("inf"), 0.0425)],
    }, "standard_deduction": {SINGLE: 12500, MFJ: 25000, MFS: 12500, HOH: 12500}, "personal_exemption": 0, "notes": "Reduced from 4.25% top rate"},
    "ME": {"name": "Maine", "type": "progressive", "brackets": {
        SINGLE: [(26050, 0.058), (61600, 0.0675), (float("inf"), 0.0715)],
        MFJ: [(52100, 0.058), (123250, 0.0675), (float("inf"), 0.0715)],
        MFS: [(26050, 0.058), (61600, 0.0675), (float("inf"), 0.0715)],
        HOH: [(39050, 0.058), (92450, 0.0675), (float("inf"), 0.0715)],
    }, "standard_deduction": {SINGLE: 14600, MFJ: 29200, MFS: 14600, HOH: 21900}, "personal_exemption": 0},
    "MD": {"name": "Maryland", "type": "progressive", "brackets": {
        SINGLE: [(1000, 0.02), (2000, 0.03), (3000, 0.04), (100000, 0.0475), (125000, 0.05), (150000, 0.0525), (250000, 0.055), (500000, 0.0575), (float("inf"), 0.0575)],
        MFJ: [(1000, 0.02), (2000, 0.03), (3000, 0.04), (100000, 0.0475), (125000, 0.05), (150000, 0.0525), (250000, 0.055), (500000, 0.0575), (float("inf"), 0.0575)],
        MFS: [(1000, 0.02), (2000, 0.03), (3000, 0.04), (100000, 0.0475), (125000, 0.05), (150000, 0.0525), (250000, 0.055), (500000, 0.0575), (float("inf"), 0.0575)],
        HOH: [(1000, 0.02), (2000, 0.03), (3000, 0.04), (100000, 0.0475), (125000, 0.05), (150000, 0.0525), (250000, 0.055), (500000, 0.0575), (float("inf"), 0.0575)],
    }, "standard_deduction": {SINGLE: 2600, MFJ: 5200, MFS: 2600, HOH: 2600}, "personal_exemption": 3200, "notes": "County tax additional (0.8%-3.2%)"},
    "MA": {"name": "Massachusetts", "type": "flat", "flat_rate": 0.05, "brackets": {}, "standard_deduction": {SINGLE: 0, MFJ: 0, MFS: 0, HOH: 0}, "personal_exemption": 4400, "notes": "4% surtax on income over $1M"},
    "MI": {"name": "Michigan", "type": "flat", "flat_rate": 0.0425, "brackets": {}, "standard_deduction": {SINGLE: 0, MFJ: 0, MFS: 0, HOH: 0}, "personal_exemption": 5600},
    "MN": {"name": "Minnesota", "type": "progressive", "brackets": {
        SINGLE: [(31690, 0.0535), (104090, 0.068), (193240, 0.0785), (float("inf"), 0.0985)],
        MFJ: [(46330, 0.0535), (184050, 0.068), (321450, 0.0785), (float("inf"), 0.0985)],
        MFS: [(23165, 0.0535), (92025, 0.068), (160725, 0.0785), (float("inf"), 0.0985)],
        HOH: [(39000, 0.0535), (159400, 0.068), (274320, 0.0785), (float("inf"), 0.0985)],
    }, "standard_deduction": {SINGLE: 14575, MFJ: 29150, MFS: 14575, HOH: 21875}, "personal_exemption": 0},
    "MS": {"name": "Mississippi", "type": "flat", "flat_rate": 0.044, "brackets": {}, "standard_deduction": {SINGLE: 2300, MFJ: 4600, MFS: 2300, HOH: 3400}, "personal_exemption": 6000, "notes": "Reduced from 4.7%"},
    "MO": {"name": "Missouri", "type": "progressive", "brackets": {
        SINGLE: [(1207, 0.02), (2414, 0.025), (3621, 0.03), (4828, 0.035), (6035, 0.04), (7242, 0.045), (8449, 0.048), (float("inf"), 0.0495)],
        MFJ: [(1207, 0.02), (2414, 0.025), (3621, 0.03), (4828, 0.035), (6035, 0.04), (7242, 0.045), (8449, 0.048), (float("inf"), 0.0495)],
        MFS: [(1207, 0.02), (2414, 0.025), (3621, 0.03), (4828, 0.035), (6035, 0.04), (7242, 0.045), (8449, 0.048), (float("inf"), 0.0495)],
        HOH: [(1207, 0.02), (2414, 0.025), (3621, 0.03), (4828, 0.035), (6035, 0.04), (7242, 0.045), (8449, 0.048), (float("inf"), 0.0495)],
    }, "standard_deduction": {SINGLE: 14600, MFJ: 29200, MFS: 14600, HOH: 21900}, "personal_exemption": 0},
    "MT": {"name": "Montana", "type": "progressive", "brackets": {
        SINGLE: [(20500, 0.047), (float("inf"), 0.059)],
        MFJ: [(41000, 0.047), (float("inf"), 0.059)],
        MFS: [(20500, 0.047), (float("inf"), 0.059)],
        HOH: [(20500, 0.047), (float("inf"), 0.059)],
    }, "standard_deduction": {SINGLE: 14600, MFJ: 29200, MFS: 14600, HOH: 21900}, "personal_exemption": 0, "notes": "Reduced from 6.75%"},
    "NE": {"name": "Nebraska", "type": "progressive", "brackets": {
        SINGLE: [(3700, 0.0246), (22170, 0.0351), (35730, 0.0501), (float("inf"), 0.052)],
        MFJ: [(7390, 0.0246), (44350, 0.0351), (71460, 0.0501), (float("inf"), 0.052)],
        MFS: [(3700, 0.0246), (22170, 0.0351), (35730, 0.0501), (float("inf"), 0.052)],
        HOH: [(7390, 0.0246), (44350, 0.0351), (71460, 0.0501), (float("inf"), 0.052)],
    }, "standard_deduction": {SINGLE: 8300, MFJ: 16600, MFS: 8300, HOH: 12500}, "personal_exemption": 0},
    "NV": {"name": "Nevada", "type": "none", "brackets": {}, "standard_deduction": {}, "personal_exemption": 0, "notes": "No state income tax"},
    "NH": {"name": "New Hampshire", "type": "none", "brackets": {}, "standard_deduction": {}, "personal_exemption": 0, "notes": "No tax on wages (interest/dividends tax repealed 2025)"},
    "NJ": {"name": "New Jersey", "type": "progressive", "brackets": {
        SINGLE: [(20000, 0.014), (35000, 0.0175), (40000, 0.035), (75000, 0.05525), (500000, 0.0637), (1000000, 0.0897), (float("inf"), 0.1075)],
        MFJ: [(20000, 0.014), (35000, 0.0175), (40000, 0.035), (75000, 0.05525), (500000, 0.0637), (1000000, 0.0897), (float("inf"), 0.1075)],
        MFS: [(20000, 0.014), (35000, 0.0175), (40000, 0.035), (75000, 0.05525), (500000, 0.0637), (1000000, 0.0897), (float("inf"), 0.1075)],
        HOH: [(20000, 0.014), (35000, 0.0175), (40000, 0.035), (75000, 0.05525), (500000, 0.0637), (1000000, 0.0897), (float("inf"), 0.1075)],
    }, "standard_deduction": {SINGLE: 0, MFJ: 0, MFS: 0, HOH: 0}, "personal_exemption": 1000},
    "NM": {"name": "New Mexico", "type": "progressive", "brackets": {
        SINGLE: [(5500, 0.017), (11000, 0.032), (16000, 0.047), (210000, 0.049), (float("inf"), 0.059)],
        MFJ: [(8000, 0.017), (16000, 0.032), (24000, 0.047), (315000, 0.049), (float("inf"), 0.059)],
        MFS: [(5500, 0.017), (11000, 0.032), (16000, 0.047), (210000, 0.049), (float("inf"), 0.059)],
        HOH: [(8000, 0.017), (16000, 0.032), (24000, 0.047), (315000, 0.049), (float("inf"), 0.059)],
    }, "standard_deduction": {SINGLE: 14600, MFJ: 29200, MFS: 14600, HOH: 21900}, "personal_exemption": 0},
    "NY": {"name": "New York", "type": "progressive", "brackets": {
        SINGLE: [(8500, 0.04), (11700, 0.045), (13900, 0.0525), (80650, 0.055), (215400, 0.06), (1077550, 0.0685), (5000000, 0.0965), (25000000, 0.103), (float("inf"), 0.109)],
        MFJ: [(17150, 0.04), (23600, 0.045), (27900, 0.0525), (161550, 0.055), (323200, 0.06), (2155350, 0.0685), (5000000, 0.0965), (25000000, 0.103), (float("inf"), 0.109)],
        MFS: [(8500, 0.04), (11700, 0.045), (13900, 0.0525), (80650, 0.055), (215400, 0.06), (1077550, 0.0685), (5000000, 0.0965), (25000000, 0.103), (float("inf"), 0.109)],
        HOH: [(12800, 0.04), (17650, 0.045), (20900, 0.0525), (107650, 0.055), (269300, 0.06), (1616450, 0.0685), (5000000, 0.0965), (25000000, 0.103), (float("inf"), 0.109)],
    }, "standard_deduction": {SINGLE: 8000, MFJ: 16050, MFS: 8000, HOH: 11200}, "personal_exemption": 0},
    "NC": {"name": "North Carolina", "type": "flat", "flat_rate": 0.045, "brackets": {}, "standard_deduction": {SINGLE: 12750, MFJ: 25500, MFS: 12750, HOH: 19125}, "personal_exemption": 0, "notes": "Reduced from 4.75%"},
    "ND": {"name": "North Dakota", "type": "progressive", "brackets": {
        SINGLE: [(44725, 0.0195), (109450, 0.025), (float("inf"), 0.025)],
        MFJ: [(74750, 0.0195), (182400, 0.025), (float("inf"), 0.025)],
        MFS: [(37375, 0.0195), (91200, 0.025), (float("inf"), 0.025)],
        HOH: [(59650, 0.0195), (146450, 0.025), (float("inf"), 0.025)],
    }, "standard_deduction": {SINGLE: 14600, MFJ: 29200, MFS: 14600, HOH: 21900}, "personal_exemption": 0},
    "OH": {"name": "Ohio", "type": "progressive", "brackets": {
        SINGLE: [(26050, 0.0275), (46100, 0.035), (92150, 0.0375), (115300, 0.0375), (float("inf"), 0.035)],
        MFJ: [(26050, 0.0275), (46100, 0.035), (92150, 0.0375), (115300, 0.0375), (float("inf"), 0.035)],
        MFS: [(26050, 0.0275), (46100, 0.035), (92150, 0.0375), (115300, 0.0375), (float("inf"), 0.035)],
        HOH: [(26050, 0.0275), (46100, 0.035), (92150, 0.0375), (115300, 0.0375), (float("inf"), 0.035)],
    }, "standard_deduction": {SINGLE: 0, MFJ: 0, MFS: 0, HOH: 0}, "personal_exemption": 0, "notes": "Deduction for AGI"},
    "OK": {"name": "Oklahoma", "type": "progressive", "brackets": {
        SINGLE: [(1000, 0.0025), (2500, 0.0075), (3750, 0.0175), (4900, 0.0275), (7200, 0.0375), (float("inf"), 0.0475)],
        MFJ: [(2000, 0.0025), (5000, 0.0075), (7500, 0.0175), (9800, 0.0275), (12200, 0.0375), (float("inf"), 0.0475)],
        MFS: [(1000, 0.0025), (2500, 0.0075), (3750, 0.0175), (4900, 0.0275), (7200, 0.0375), (float("inf"), 0.0475)],
        HOH: [(2000, 0.0025), (5000, 0.0075), (7500, 0.0175), (9800, 0.0275), (12200, 0.0375), (float("inf"), 0.0475)],
    }, "standard_deduction": {SINGLE: 6350, MFJ: 12700, MFS: 6350, HOH: 9350}, "personal_exemption": 0},
    "OR": {"name": "Oregon", "type": "progressive", "brackets": {
        SINGLE: [(4300, 0.0475), (10750, 0.0675), (125000, 0.0875), (float("inf"), 0.099)],
        MFJ: [(8600, 0.0475), (21500, 0.0675), (250000, 0.0875), (float("inf"), 0.099)],
        MFS: [(4300, 0.0475), (10750, 0.0675), (125000, 0.0875), (float("inf"), 0.099)],
        HOH: [(6450, 0.0475), (16150, 0.0675), (125000, 0.0875), (float("inf"), 0.099)],
    }, "standard_deduction": {SINGLE: 2745, MFJ: 5495, MFS: 2745, HOH: 4420}, "personal_exemption": 0, "notes": "No sales tax"},
    "PA": {"name": "Pennsylvania", "type": "flat", "flat_rate": 0.0307, "brackets": {}, "standard_deduction": {SINGLE: 0, MFJ: 0, MFS: 0, HOH: 0}, "personal_exemption": 0, "notes": "Local tax additional"},
    "RI": {"name": "Rhode Island", "type": "progressive", "brackets": {
        SINGLE: [(75000, 0.0375), (172500, 0.0475), (float("inf"), 0.0599)],
        MFJ: [(75000, 0.0375), (172500, 0.0475), (float("inf"), 0.0599)],
        MFS: [(75000, 0.0375), (172500, 0.0475), (float("inf"), 0.0599)],
        HOH: [(75000, 0.0375), (172500, 0.0475), (float("inf"), 0.0599)],
    }, "standard_deduction": {SINGLE: 10550, MFJ: 21150, MFS: 10550, HOH: 15825}, "personal_exemption": 0},
    "SC": {"name": "South Carolina", "type": "progressive", "brackets": {
        SINGLE: [(3460, 0.0), (17330, 0.03), (float("inf"), 0.063)],
        MFJ: [(3460, 0.0), (17330, 0.03), (float("inf"), 0.063)],
        MFS: [(3460, 0.0), (17330, 0.03), (float("inf"), 0.063)],
        HOH: [(3460, 0.0), (17330, 0.03), (float("inf"), 0.063)],
    }, "standard_deduction": {SINGLE: 14600, MFJ: 29200, MFS: 14600, HOH: 21900}, "personal_exemption": 0, "notes": "0% on first $3,460"},
    "SD": {"name": "South Dakota", "type": "none", "brackets": {}, "standard_deduction": {}, "personal_exemption": 0, "notes": "No state income tax"},
    "TN": {"name": "Tennessee", "type": "none", "brackets": {}, "standard_deduction": {}, "personal_exemption": 0, "notes": "No state income tax (interest/dividends tax repealed 2021)"},
    "TX": {"name": "Texas", "type": "none", "brackets": {}, "standard_deduction": {}, "personal_exemption": 0, "notes": "No state income tax"},
    "UT": {"name": "Utah", "type": "flat", "flat_rate": 0.0455, "brackets": {}, "standard_deduction": {SINGLE: 0, MFJ: 0, MFS: 0, HOH: 0}, "personal_exemption": 2083, "notes": "Nonrefundable credit"},
    "VT": {"name": "Vermont", "type": "progressive", "brackets": {
        SINGLE: [(45400, 0.0335), (110050, 0.066), (229550, 0.076), (float("inf"), 0.0875)],
        MFJ: [(75850, 0.0335), (183400, 0.066), (279450, 0.076), (float("inf"), 0.0875)],
        MFS: [(37925, 0.0335), (91700, 0.066), (139725, 0.076), (float("inf"), 0.0875)],
        HOH: [(63800, 0.0335), (164000, 0.066), (249600, 0.076), (float("inf"), 0.0875)],
    }, "standard_deduction": {SINGLE: 7000, MFJ: 14050, MFS: 7000, HOH: 10500}, "personal_exemption": 5100},
    "VA": {"name": "Virginia", "type": "progressive", "brackets": {
        SINGLE: [(3000, 0.02), (5000, 0.03), (17000, 0.05), (float("inf"), 0.0575)],
        MFJ: [(3000, 0.02), (5000, 0.03), (17000, 0.05), (float("inf"), 0.0575)],
        MFS: [(3000, 0.02), (5000, 0.03), (17000, 0.05), (float("inf"), 0.0575)],
        HOH: [(3000, 0.02), (5000, 0.03), (17000, 0.05), (float("inf"), 0.0575)],
    }, "standard_deduction": {SINGLE: 8000, MFJ: 16000, MFS: 8000, HOH: 8000}, "personal_exemption": 930},
    "WA": {"name": "Washington", "type": "none", "brackets": {}, "standard_deduction": {}, "personal_exemption": 0, "notes": "No state income tax (capital gains tax on high earners)"},
    "WV": {"name": "West Virginia", "type": "progressive", "brackets": {
        SINGLE: [(10000, 0.0222), (25000, 0.0296), (40000, 0.0333), (60000, 0.0444), (float("inf"), 0.0492)],
        MFJ: [(10000, 0.0222), (25000, 0.0296), (40000, 0.0333), (60000, 0.0444), (float("inf"), 0.0492)],
        MFS: [(10000, 0.0222), (25000, 0.0296), (40000, 0.0333), (60000, 0.0444), (float("inf"), 0.0492)],
        HOH: [(10000, 0.0222), (25000, 0.0296), (40000, 0.0333), (60000, 0.0444), (float("inf"), 0.0492)],
    }, "standard_deduction": {SINGLE: 0, MFJ: 0, MFS: 0, HOH: 0}, "personal_exemption": 2000, "notes": "Reduced from 5.12%"},
    "WI": {"name": "Wisconsin", "type": "progressive", "brackets": {
        SINGLE: [(14320, 0.035), (28640, 0.044), (315310, 0.053), (float("inf"), 0.0765)],
        MFJ: [(19090, 0.035), (38190, 0.044), (420420, 0.053), (float("inf"), 0.0765)],
        MFS: [(9550, 0.035), (19090, 0.044), (210210, 0.053), (float("inf"), 0.0765)],
        HOH: [(14320, 0.035), (28640, 0.044), (315310, 0.053), (float("inf"), 0.0765)],
    }, "standard_deduction": {SINGLE: 13230, MFJ: 24490, MFS: 12260, HOH: 17820}, "personal_exemption": 0},
    "WY": {"name": "Wyoming", "type": "none", "brackets": {}, "standard_deduction": {}, "personal_exemption": 0, "notes": "No state income tax"},
    "DC": {"name": "District of Columbia", "type": "progressive", "brackets": {
        SINGLE: [(10000, 0.04), (40000, 0.06), (60000, 0.065), (250000, 0.085), (500000, 0.0925), (1000000, 0.1075), (float("inf"), 0.1075)],
        MFJ: [(10000, 0.04), (40000, 0.06), (60000, 0.065), (250000, 0.085), (500000, 0.0925), (1000000, 0.1075), (float("inf"), 0.1075)],
        MFS: [(10000, 0.04), (40000, 0.06), (60000, 0.065), (250000, 0.085), (500000, 0.0925), (1000000, 0.1075), (float("inf"), 0.1075)],
        HOH: [(10000, 0.04), (40000, 0.06), (60000, 0.065), (250000, 0.085), (500000, 0.0925), (1000000, 0.1075), (float("inf"), 0.1075)],
    }, "standard_deduction": {SINGLE: 14600, MFJ: 29200, MFS: 14600, HOH: 21900}, "personal_exemption": 0},
}


def get_state_info(state_code: str) -> dict | None:
    """Get tax info for a state."""
    return STATE_TAX_DATA.get(state_code.upper())


def calculate_state_tax(state_code: str, taxable_income: float, filing_status: str, itemized_deductions: float = 0.0) -> dict:
    """Calculate state income tax.

    Returns dict with: state, type, tax, brackets_used, notes
    """
    info = get_state_info(state_code)
    if not info:
        return {"state": state_code, "type": "unknown", "tax": 0.0, "error": "State not found"}

    # Normalize filing status
    fs_map = {"SINGLE": "single", "MFJ": "married_filing_jointly", "MFS": "married_filing_separately",
              "HOH": "head_of_household", "single": "single", "married_filing_jointly": "married_filing_jointly",
              "married_filing_separately": "married_filing_separately", "head_of_household": "head_of_household"}
    filing_status = fs_map.get(filing_status, filing_status.lower())

    tax_type = info["type"]
    if tax_type == "none":
        return {"state": state_code, "name": info["name"], "type": "none", "tax": 0.0,
                "deduction_type": "none", "deduction_used": 0.0, "notes": info.get("notes", "No state income tax")}

    # Apply deduction (itemized if provided and greater than standard, else standard)
    std_ded = info.get("standard_deduction", {}).get(filing_status, 0)
    if itemized_deductions > 0 and itemized_deductions > std_ded:
        ded = itemized_deductions
        ded_type = "itemized"
    else:
        ded = std_ded
        ded_type = "standard"
    state_taxable = max(0, taxable_income - ded)

    # Apply personal exemption
    exemption = info.get("personal_exemption", 0)
    state_taxable = max(0, state_taxable - exemption)

    if tax_type == "flat":
        rate = info["flat_rate"]
        tax = state_taxable * rate
        return {"state": state_code, "name": info["name"], "type": "flat", "tax": round(tax, 2),
                "rate": rate, "taxable_income": round(state_taxable, 2),
                "standard_deduction": std_ded, "personal_exemption": exemption, "deduction_type": ded_type, "deduction_used": ded}

    if tax_type == "progressive":
        brackets = info["brackets"].get(filing_status, info["brackets"].get("single", []))
        tax = 0.0
        prev_limit = 0.0
        for limit, rate in brackets:
            if state_taxable <= prev_limit:
                break
            bracket_income = min(state_taxable, limit) - prev_limit
            if bracket_income <= 0:
                break
            tax += bracket_income * rate
            prev_limit = limit
            if limit == float("inf"):
                break

        return {"state": state_code, "name": info["name"], "type": "progressive", "tax": round(tax, 2),
                "taxable_income": round(state_taxable, 2),
                "standard_deduction": std_ded, "personal_exemption": exemption,
                "deduction_type": ded_type, "deduction_used": ded, "notes": info.get("notes", "")}

    return {"state": state_code, "name": info["name"], "type": tax_type, "tax": 0.0, "error": "Unknown tax type"}


def get_all_states() -> list[dict]:
    """Get list of all states with basic info."""
    return [{"code": code, "name": info["name"], "type": info["type"]} for code, info in STATE_TAX_DATA.items()]


def get_states_with_income_tax() -> list[str]:
    """Get list of state codes that have income tax."""
    return [code for code, info in STATE_TAX_DATA.items() if info["type"] != "none"]


def get_states_without_income_tax() -> list[str]:
    """Get list of state codes with no income tax."""
    return [code for code, info in STATE_TAX_DATA.items() if info["type"] == "none"]
