# Sample documents

Fifteen tax documents for three fictional clients (and one for a person not on the client list), covering every document type the app reads. All but one are the official IRS 2025 forms (Copy B, the recipient's copy), filled in the way an employer, bank, broker or agency fills them. The SSA does not publish a fillable SSA-1099, so that statement is drawn with the form's boxes and wording. Every name, address and number is made up. The SSNs start with 000 and the EINs with 00; neither prefix is ever issued.

Use them to try the app, to demo it, or to check a change end to end. `tests/test_examples.py` runs all three clients through the web app and checks every figure below.

## Jordan and Casey Rivera: married filing jointly, Illinois

| File | Form | What is on it |
|---|---|---|
| `documents/rivera-w2-jordan.pdf` | W-2 | Prairie Health Systems: wages $82,400.00, federal tax withheld $7,900.00, Illinois tax withheld $4,078.80 |
| `documents/rivera-w2-casey.pdf` | W-2 | Lincoln Unified School District: wages $54,300.00, federal tax withheld $4,600.00, Illinois tax withheld $2,687.85 |
| `documents/rivera-1099-g.pdf` | 1099-G | Prairie State Employment Agency (Casey): unemployment $4,200.00, federal tax withheld $420.00 |
| `documents/rivera-1099-int.pdf` | 1099-INT | First Midwest Credit Union: interest $640.00 |
| `documents/rivera-1099-div.pdf` | 1099-DIV | Lakeshore Index Fund: ordinary dividends $1,250.00, qualified $900.00, capital gain distributions $300.00 |
| `documents/rivera-1098.pdf` | 1098 | Heartland Mortgage Co.: mortgage interest $11,800.00, principal $248,000.00 |

| Form 1040 line | Amount |
|---|---|
| 1a Wages (both W-2s) | 136,700 |
| 2b Taxable interest | 640 |
| 3a / 3b Qualified / ordinary dividends | 900 / 1,250 |
| 7a Capital gain distributions | 300 |
| 8 Unemployment (Schedule 1) | 4,200 |
| 9 Total income, 11 AGI | 143,090 |
| 12e Standard deduction (more than the $18,567 they could itemize: mortgage interest plus state tax) | 31,500 |
| 15 Taxable income | 111,590 |
| 16 Tax (qualified dividends and gains at 15%) | 14,294 |
| 25a / 25b / 25d Federal tax withheld: W-2s / 1099-G / total | 12,500 / 420 / 12,920 |
| 37 Amount owed | 1,374 |

Illinois (verified 2025 figures): ($143,090 AGI - 2 x $2,850 exemptions) x 4.95% = **$6,800.81**.

## Sam Okafor: single, California, freelance designer

| File | Form | What is on it |
|---|---|---|
| `documents/okafor-1099-nec.pdf` | 1099-NEC | Bayview Studio LLC: nonemployee compensation $48,000.00 |
| `documents/okafor-1099-int.pdf` | 1099-INT | Golden State Bank: interest $210.00 |
| `documents/okafor-1098-e.pdf` | 1098-E | Cascade Student Loan Servicing: student loan interest $1,850.00 |
| `documents/okafor-1098-t.pdf` | 1098-T | East Bay Community College: tuition paid $3,200.00 |

| Form 1040 line | Amount |
|---|---|
| 8 Schedule C profit (Schedule 1) | 48,000 |
| 10 Adjustments: half of SE tax 3,392 + student loan interest 1,850 | 5,242 |
| 11 AGI | 42,968 |
| 12e Standard deduction | 15,750 |
| 13a Qualified business income deduction (Form 8995, limited to 20% of taxable income) | 5,444 |
| 15 Taxable income | 21,774 |
| 16 Tax | 2,375 |
| 20 American opportunity credit, nonrefundable part (Form 8863: $2,300 in all) | 1,380 |
| 23 Self-employment tax (Schedule SE) | 6,783 |
| 29 American opportunity credit, refundable part | 920 |
| 37 Amount owed (no estimated payments) | 6,858 |

California (verified 2025 figures): ($42,968.91 AGI - $5,706 standard deduction) on Schedule X, less the $153 exemption credit = **$701.45**.

The app flags the amount owed (estimated payments, Form 2210) and asks for the student's details on Form 8863 Part III; the credit assumes the student qualifies. Schedule C expenses are not on any document, so none are taken.

## Margaret Chen: single, 62, Florida, retired teacher

| File | Form | What is on it |
|---|---|---|
| `documents/chen-ssa-1099.pdf` | SSA-1099 (drawn) | net benefits $28,400.00 |
| `documents/chen-1099-r.pdf` | 1099-R | Keystone Teachers Pension Fund: gross and taxable $36,000.00, federal tax withheld $3,600.00, code 7 |
| `documents/chen-1099-b.pdf` | 1099-B | Liberty Point Brokerage: 200 shares sold, proceeds $15,000.00, basis $9,000.00, box 2 long-term |
| `documents/chen-1099-misc.pdf` | 1099-MISC | Harbor Property Management: rents $9,600.00 |
| `documents/chen-k1-1065.pdf` | Schedule K-1 (1065) | Maple Street Partners LP: ordinary business income $6,500 |

| Form 1040 line | Amount |
|---|---|
| 5b Pensions, taxable | 36,000 |
| 6a / 6b Social Security, total / taxable (85%, by the worksheet) | 28,400 / 24,140 |
| 7a Capital gain (Schedule D, Form 8949 box D) | 6,000 |
| 8 Rents and partnership income (Schedule E, through Schedule 1) | 16,100 |
| 9 Total income, 11 AGI | 82,240 |
| 12e Standard deduction | 15,750 |
| 15 Taxable income | 66,490 |
| 16 Tax (the gain at 15%) | 9,119 |
| 25b Federal tax withheld (1099-R) | 3,600 |
| 37 Amount owed | 5,519 |

Florida has no income tax. The app asks for what no document holds: the rental property's address and days rented (Schedule E line 1), the partnership's EIN in Schedule E Part II, and whether the broker reported the basis (1099-B box 12).

## Bulk upload: the client list and the whole season at once

`clients-2025.xlsx` (and the same as `clients-2025.csv`) is the three clients as a firm would keep them in Excel: name, SSN, date of birth, filing status, the spouse for the Riveras, address and state. On the **All clients** page, **Import client list** creates the three clients and their 2025 returns. **Bulk upload documents** with every file in `documents/` (or a ZIP of them) then sorts each document to its client by the SSN printed on it. Casey's W-2 and 1099-G go to the Riveras' joint return by the spouse's SSN.

`documents/lee-1099-int.pdf` is for Daniel Lee, who is not on the list. It is held back as "not matched" rather than guessed, and can be assigned by hand. `tests/test_bulk_upload.py` checks all of this, and that the bulk-uploaded returns come out as above.

From the command line:

```
yoraito-tax bulk import-clients examples/clients-2025.xlsx
yoraito-tax bulk upload examples/documents
```

`make_client_list.py` writes the two client list files again.

## Last year's returns

`prior-year/` holds the three clients' 2024 returns: the official IRS 2024 forms, filled in and flattened to printed text the way tax software prints a return.

| File | Forms | What it leads the app to expect for 2025 |
|---|---|---|
| `rivera-2024-return.pdf` | 1040, Schedule B | W-2s; 1099-INT from First Midwest Credit Union and from Prairie Savings Bank; 1099-DIV from Lakeshore Index Fund (with capital gain distributions) |
| `chen-2024-return.pdf` | 1040, Schedules 1, D, E | 1099-R; SSA-1099; 1099-B; rent records for 88 Bayshore Rd; K-1 from Maple Street Partners LP; estimated tax payment records |
| `okafor-2024-return.pdf` | 1040, Schedules 1, C, Form 8863 | 1099-INT; 1099-NEC/1099-K for Okafor Design Studio; 1098-E; 1098-T |

Import them before the season's documents and every expected item is ticked off, except one. The Riveras' Prairie Savings Bank 1099-INT never arrives, so it is the one to ask the client about (an account closed in 2025?). The Riveras' 1099-G and 1098 show as new this year. `tests/test_prior_year.py` checks this. `make_prior_year.py` builds the three files again from the blank 2024 forms.

## Try them

In the web app (`yoraito-tax web`), use **New return** for each client (pick the filing status and state), upload the client's files on the Documents tab, review each one, and answer the questions on the Tasks tab. The Form 1040 tab then shows the lines above, each with the file it came from.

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

`make_samples.py` fills the blank IRS forms: each value goes into the form field under its box label (or ticks the checkbox after it), only Copy B is kept, and the app's extractor reads each file back. Its docstring lists the blank forms to download.
