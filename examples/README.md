# Sample documents

Seven tax documents for two fictional clients, on the official IRS 2025 forms (Copy B, the recipient's copy), filled in as an employer, bank or lender would. Every name, address and number is made up. The SSNs start with 000 and the EINs with 00; neither prefix is ever issued.

Use them to try the app, to demo it, or to check a change end to end. `tests/test_examples.py` runs both clients through the web app and checks every figure below.

## Jordan and Casey Rivera: married filing jointly, Illinois

| File | Form | What is on it |
|---|---|---|
| `documents/rivera-w2-jordan.pdf` | W-2 | Prairie Health Systems: wages $82,400.00, federal tax withheld $7,900.00, Illinois tax withheld $4,078.80 |
| `documents/rivera-w2-casey.pdf` | W-2 | Lincoln Unified School District: wages $54,300.00, federal tax withheld $4,600.00, Illinois tax withheld $2,687.85 |
| `documents/rivera-1099-int.pdf` | 1099-INT | First Midwest Credit Union: interest $640.00 |
| `documents/rivera-1099-div.pdf` | 1099-DIV | Lakeshore Index Fund: ordinary dividends $1,250.00, qualified $900.00, capital gain distributions $300.00 |
| `documents/rivera-1098.pdf` | 1098 | Heartland Mortgage Co.: mortgage interest $11,800.00, principal $248,000.00 |

The 2025 return, in whole dollars:

| Form 1040 line | Amount |
|---|---|
| 1a Wages (both W-2s) | 136,700 |
| 2b Taxable interest | 640 |
| 3a / 3b Qualified / ordinary dividends | 900 / 1,250 |
| 7a Capital gain distributions | 300 |
| 9 Total income, 11 AGI | 138,890 |
| 12e Standard deduction (larger than the $11,800 of mortgage interest plus state tax) | 31,500 |
| 15 Taxable income | 107,390 |
| 16 Tax (qualified dividends and gains at 15%) | 13,370 |
| 25a Federal tax withheld | 12,500 |
| 37 Amount owed | 870 |

Illinois (verified 2025 figures): ($138,890 AGI - 2 x $2,850 exemptions) x 4.95% = **$6,592.91**.

## Sam Okafor: single, California, freelance designer

| File | Form | What is on it |
|---|---|---|
| `documents/okafor-1099-nec.pdf` | 1099-NEC | Bayview Studio LLC: nonemployee compensation $48,000.00 |
| `documents/okafor-1099-int.pdf` | 1099-INT | Golden State Bank: interest $210.00 |

| Form 1040 line | Amount |
|---|---|
| 8 Schedule C profit (Schedule 1) | 48,000 |
| 10 Half of self-employment tax | 3,392 |
| 11 AGI | 44,818 |
| 12e Standard deduction | 15,750 |
| 13a Qualified business income deduction (Form 8995) | 5,814 |
| 15 Taxable income | 23,254 |
| 16 Tax | 2,555 |
| 23 Self-employment tax (Schedule SE) | 6,783 |
| 37 Amount owed (no estimated payments) | 9,338 |

California (verified 2025 figures): ($44,818.91 AGI - $5,706 standard deduction) on Schedule X, less the $153 exemption credit = **$775.45**.

The app flags the amount owed and asks about estimated payments and Form 2210. Schedule C expenses are not on any document, so none are taken; add them on the return if the client had any.

## Try them

In the web app (`yoraito-tax web`), use **New return** for each client (pick the filing status and state), upload the client's files on the Documents tab, review each one, and answer the digital assets question. The Form 1040 tab then shows the lines above, each with the document it came from.

From the command line:

```
yoraito-tax taxpayer create Jordan Rivera --filing-status married_filing_jointly --state IL
yoraito-tax return create TAXPAYER_ID 2025
yoraito-tax ingest examples/documents/rivera-w2-jordan.pdf --taxpayer-id TAXPAYER_ID --year 2025
yoraito-tax review DOC_ID
yoraito-tax calculate RETURN_ID
yoraito-tax pdf RETURN_ID --out rivera-2025.pdf
```

## Making them again

`make_samples.py` fills the blank IRS forms: each value goes into the form field under its box label, only Copy B is kept, and the app's extractor reads each file back. Its docstring lists the five blank forms to download.
