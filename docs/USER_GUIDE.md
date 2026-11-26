# yoraito-tax user guide

yoraito-tax prepares US individual returns (Form 1040 and its schedules) on your own computer. You give it the client's tax documents; it reads each box, shows you where every number came from, works out the federal return and the state tax, and fills the official IRS forms. Nothing is filed: you review the forms and file them yourself (e-file needs an EFIN, a Software ID and IRS testing, which this project does not have).

The sample documents in `examples/` are a good first run: two fictional clients with the figures their returns should show.

## Contents

1. Install and start
2. A return in the web app
3. Many clients: bulk mode
4. The command line
5. AI clients (MCP)
6. Yoraito AI and models
7. States
8. Where your data lives
9. What is not covered

## 1. Install and start

You need Python 3.12 and [uv](https://docs.astral.sh/uv/).

```
uv sync
uv run yoraito-tax web
```

The app opens in your browser at `http://127.0.0.1:17845`. The first time, it creates a key for this computer (kept in the operating system's keychain) and the address it opens includes it, so you are signed in. Another program, or another computer on your network, cannot use the app without that key. To use another port: `uv run yoraito-tax web --port 18000`.

## 2. A return in the web app

**New return.** Enter the client's name, filing status, state of residence and tax year. The return appears in the list on the left with what is left to do.

**Documents.** Drag the client's PDFs onto the Documents tab. W-2, 1099-INT, 1099-DIV, 1099-NEC, 1099-MISC, 1099-G, 1099-R, 1099-B, 1098, 1098-E, 1098-T, SSA-1099 and Schedule K-1 are recognised. For each box the app records the value, the words it was found under, and the page:

- values read from the form's fields or printed text count straight away;
- if a model is set up (section 6), it may propose values the reader could not find. A proposal shows the quote it came from and does not count until you accept it.

**Review.** Open each document, check the values against the PDF, correct any that are wrong, and mark it reviewed. A correction is kept with the document and the return is recalculated.

**Form 1040.** Every line shows its amount and where it came from, for example "Wages from payer (document 3f2a91c0)". Click a line to see the document behind it. The schedules the return needs are attached on their own (Schedules 1, 2, 3, A, B, C, D, E, SE, 1-A and Forms 8812, 8863, 8880, 8949, 8959, 8960, 8962, 6251, 8995).

**Tasks.** The checks the app worked out (documents not reviewed, tax owed with no estimated payments, income with no source document) and the questions the IRS forms ask that no document answers: digital assets on every return, foreign accounts and trusts with Schedule B, qualified opportunity funds with Schedule D. Answer them here; the answers go on the forms.

**Ask Yoraito AI.** Ask about the return ("why do they owe?"). The answer is worded from the return's own figures, and any number in it that is not one of those figures is flagged.

**Export.** Download the official IRS forms as one PDF (Form 1040 with every schedule and form the return uses, filled in, with what is left to complete by hand listed), or the evidence pack: a ZIP with each document, its extracted values and quotes, the calculation and the lineage of every line.

## 3. Many clients: bulk mode

### Bulk upload: the client list, then the season's documents

For a firm with many clients, two uploads replace the one-at-a-time entry. Both are on the **All clients** page.

1. **Import client list (Excel or CSV).** One row per client: first and last name, SSN, date of birth, filing status (Single, MFJ, MFS, HOH or QSS), the spouse's name, SSN and date of birth for a joint return, address, state, ZIP and email. **Download the client list template** gives the headings with an example row; other common headings ("Surname", "DOB", "Social Security Number", "Status") are recognised too, and extra columns are ignored. Each row creates the client and their return for the year. A client already on file (same SSN, or same name) keeps their details and only has blanks filled in. A row that can't be read is listed with its row number and the reason; the others still go in. The New return dialog links here too.
2. **Bulk upload documents (PDFs or ZIP).** Select a season's documents for all clients at once, or a ZIP of them. Each document is sorted to its client by the SSN printed on it: the taxpayer's or, for a joint return, the spouse's. A copy that shows only the last four digits matches when the client's last name is on it as well. Failing that, the client's full name. The results list each file, the client it went to and how it was matched ("the spouse's SSN ending 3402 on the document"). A document that matches no one, or more than one client, is not guessed: it is listed with a menu to assign it by hand.

Every document is read the same way as a single upload and waits in the review queue. SSNs are compared on this computer at upload and stored only encrypted.

The dates of birth also decide the 65-or-older rules: the additional standard deduction and the Schedule 1-A deduction for seniors.

### The clients and their stages

**All clients** lists every return with its stage:

| Stage | Meaning |
|---|---|
| needs documents | no documents yet |
| to review | documents not yet reviewed |
| questions open | a question on the forms is unanswered |
| ready | can be exported |
| exported | exported, and nothing has changed since |

Below the list is the review queue: every document still to review, across all clients, oldest first. Tick the ready returns and choose **Export selected** to download one ZIP with each return's IRS forms and evidence pack, and `summary.csv` listing them. A return that changes after export goes back to "ready".

## 4. The command line

Everything in the web app can be done from a terminal. `uv run yoraito-tax --help` lists the commands; the common ones:

```
yoraito-tax taxpayer create Jordan Rivera --filing-status married_filing_jointly --state IL
yoraito-tax return create TAXPAYER_ID 2025
yoraito-tax ingest rivera-w2-jordan.pdf --taxpayer-id TAXPAYER_ID --year 2025
yoraito-tax ingest-dir ./client-folder --taxpayer TAXPAYER_ID --year 2025
yoraito-tax review DOC_ID                          # show the values and quotes
yoraito-tax review DOC_ID --set wages=82400        # correct a value and mark reviewed
yoraito-tax review DOC_ID --accept interest         # accept a model's proposal
yoraito-tax calculate RETURN_ID                     # federal and state, with the state's status
yoraito-tax pdf RETURN_ID --out return.pdf          # the official IRS forms
yoraito-tax evidence RETURN_ID
yoraito-tax ask RETURN_ID "Why is the refund lower than last year?"
yoraito-tax bulk template clients.xlsx            # an Excel client list to fill in
yoraito-tax bulk import-clients clients.xlsx       # create the clients and their returns
yoraito-tax bulk upload ./season-2025              # sort a folder (or PDFs, or ZIPs) to the clients
yoraito-tax bulk clients --year 2025
yoraito-tax bulk queue
yoraito-tax bulk export BATCH_ID --out-dir ./out   # add --force to include returns that are not ready
```

## 5. AI clients (MCP)

`yoraito-tax mcp` starts an MCP server, so Claude Desktop, Claude Code or another MCP client can work on returns with you. Add it to the client's MCP settings with the command `uv run yoraito-tax mcp` (run in this folder).

The server has 29 tools: create taxpayers and returns, ingest and review documents, calculate, ask, explain, generate the forms and evidence pack, workpapers and leadsheet, bulk status and export, client list import and bulk upload, and a return's history. Each tool is marked read, ask or write, and every call is recorded in an audit log. Files an AI client asks for are written inside the app's exports folder (or a folder you allowed with `YORAITO_TAX_INGEST_DIRS`), never anywhere else. Folders it can ingest are limited the same way.

## 6. Yoraito AI and models

The app works without any model: documents are read from their fields and text, and every figure is calculated by code. A model helps in two places: proposing values the reader could not find, and wording answers in Ask Yoraito AI. In both, the model never sets a number by itself.

| Setting | Meaning |
|---|---|
| `YORAITO_AI_PROVIDER` | `auto` (default), `ollama`, `openai`, `anthropic` or `none` |
| `YORAITO_AI_BASE_URL` | a local server (Ollama, LM Studio) or an OpenAI-compatible endpoint |
| `YORAITO_AI_MODEL` | the model name |
| `YORAITO_AI_API_KEY` | your own key for a cloud model |
| `YORAITO_AI_REDACT` | `always` to redact for local models too |

With no key and no URL the app looks for a local Ollama. Anything that is not on this computer counts as a cloud model: before document text is sent, SSNs, EINs and the client's names are replaced with placeholders.

## 7. States

State tax is worked out for the client's state of residence from the state's own starting point: federal adjusted gross income for most states, federal taxable income for Colorado, Iowa, Montana, North Dakota and South Carolina. Each state then applies its own standard deduction or itemized deductions, exemptions, rate schedule and surtaxes.

Each state's result says how far to trust it:

- **verified**: the 2025 figures were checked against the state's own 2025 instructions. This covers California, Colorado, Georgia, Illinois, Massachusetts, Michigan, New Jersey, New York, North Carolina, Ohio, Pennsylvania and Virginia, plus the nine states with no tax on wages.
- **estimate**: the figures come from the Tax Foundation's 2025 table, and the app lists what is known to differ (for example, Maryland county tax is not computed). The return gets a task to review the state tax before filing the state return.

Every state also lists what is not modelled, such as New York City tax or state-specific subtractions. The app shows the state tax; it does not fill state forms.

## 8. Where your data lives

Everything stays on this computer, in `~/.yoraito/tax/` (set `YORAITO_HOME` to move it):

- `data.duckdb`: taxpayers, returns, documents, values, reviews and answers;
- `uploads/`: copies of uploaded files, under generated names;
- `inbox/`: a folder the app may ingest from;
- `exports/`: files written for AI clients and bulk exports.

SSNs are encrypted in the database with a key kept in the operating system's keychain. Set `YORAITO_DATA_KEY` (base64 of 32 bytes) on a machine without a keychain. A version of the return is saved each time its forms are generated or it is calculated from the command line, so its history (the `tax_history` tool) shows what changed and when.

## 9. What is not covered

- **E-file:** not available. The app fills the official forms for you to review and file.
- **State forms:** state tax is calculated, but state returns are not filled; part-year and non-resident returns are not handled.
- **Tax years:** 2025 is complete. 2026 uses the federal 2026 tables, and state figures carry over from 2025, marked estimate.
- **Not handled:** business returns (1065, 1120, 1120-S), amended returns, the foreign tax credit, and depreciation schedules (Form 4562).
