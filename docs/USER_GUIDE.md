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

### Last year's return: start each client from it

A client's prior-year Form 1040 PDF, as tax software prints it or as a filled IRS form, fills in the client and says which documents to expect this year. Use **Last year's return** on a client's Documents tab, or **Import last year's returns (PDFs or ZIP)** on All clients for the whole book at once. Each client is found by SSN or name, or created with this year's return.

**What is read.** It reads the 2024 and 2025 forms by position, the same way the app reads W-2s:
- from Form 1040: names, SSNs, address, the ticked filing status, the dependents, and the amounts on lines 1a to 38;
- from the schedules: Schedule B payers, Schedule 1 lines, the Schedule C business, Schedule D totals, Schedule E properties and partnerships, and whether Form 8863 is attached.

**What fills in.** Only details still blank on the client are filled in. Dependents are added only when none are on file.

**What to expect this year.** Last year's return becomes a checklist on the Tasks tab, for example:
- a 1099-INT from each interest payer on last year's Schedule B;
- a 1099-R, an SSA-1099 or a 1099-B where last year had pensions, Social Security or sales;
- a K-1 from each partnership;
- a 1098-E or 1098-T where Schedule 1 line 21 or Form 8863 was used;
- records of estimated tax payments.

Each item shows the line it came from ("2024 Schedule B line 1: $120") and turns to "received", with the file, when the document arrives. Documents that arrive without being expected are listed as new this year. All clients shows how many each client is still waiting for, and the first check on the return names them.

SSNs read from the return are stored only on the client, encrypted. The facts kept with the return hold the last four digits.

Command line: `yoraito-tax prior-year import returns-2024/` and `yoraito-tax prior-year checklist RETURN_ID`. AI clients: `tax_prior_year_import` (authorised folders) and `tax_expected_documents`.

### Connected folders: OneDrive and Google Drive

Where clients' documents already land in a shared folder, connect it once and sync instead of uploading. Each sync reads the files that are new or changed since the last one (PDFs, and ZIPs of PDFs, in subfolders too). Each file is sorted to its client the same way as a bulk upload. A file already read is not read again until it changes. A file that matches no client is held, and each sync checks it again against the client list, so documents that arrive before their client is added are sorted once the client is. One you assign by hand is not checked again. The **Connected folders** panel on the All clients page lists each folder, when it was last synced, and how many files were read; **Sync now** shows where each new file went.

There are three ways to connect:

| Kind | What it needs | What leaves the computer |
|---|---|---|
| **Folder on this computer** | Nothing. OneDrive and Google Drive for desktop keep a synced copy of the cloud folder on disk; the app lists the ones it finds. | Nothing |
| **OneDrive (online)**, including SharePoint document libraries the person can open | The firm registers a desktop app in Microsoft Entra ID, then sets `YORAITO_TAX_ONEDRIVE_CLIENT_ID` (and `YORAITO_TAX_ONEDRIVE_TENANT`, `common` by default) | Downloads only; the app reads with `Files.Read` |
| **Google Drive (online)**, My Drive or shared drives | The firm creates a Desktop OAuth client in Google Cloud, then sets `YORAITO_TAX_GOOGLE_CLIENT_ID` and `YORAITO_TAX_GOOGLE_CLIENT_SECRET` | Downloads only; the app reads with `drive.readonly` |

**OneDrive app registration.**
1. In Microsoft Entra ID, register a new application.
2. Under Authentication, add the platform "Mobile and desktop applications" with the redirect URI `http://localhost`. Microsoft accepts any port on localhost.
3. Under API permissions, add Microsoft Graph delegated `Files.Read`.

No client secret is created or needed; the sign-in uses PKCE.

**Google Drive app registration.**
1. In Google Cloud, create an OAuth client of type "Desktop app".
2. Enable the Google Drive API.
3. Add the scope `https://www.googleapis.com/auth/drive.readonly`.

A desktop client's "secret" is not treated as confidential by Google; PKCE protects the sign-in. `drive.readonly` is a restricted scope. An app used only by the firm's own Google Workspace users (an internal app) or listed test users needs no Google verification; an app offered to the public does.

Signing in opens the provider's page in the browser and comes back to the app on this computer. Tokens are kept in the operating system's keychain, never in the database. **Sign out** forgets them.

From the command line: `yoraito-tax drive signin onedrive`, `yoraito-tax drive add onedrive "Clients 2025"`, `yoraito-tax drive add folder "C:\Users\me\OneDrive - Firm\Clients 2025"`, and `yoraito-tax drive sync` (add `--every 15` to keep syncing every 15 minutes). AI clients can list and sync the connected folders (`tax_drive_sources`, `tax_drive_sync`), but cannot connect new ones.

From the web app, a folder on this computer must be inside a OneDrive or Google Drive sync folder, the app's inbox, or a folder listed in `YORAITO_TAX_INGEST_DIRS`.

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

### Data for your tax software

A firm that files from Lacerte, ProConnect Tax, UltraTax CS, CCH Axcess Tax or Drake Tax can take each reviewed return into it. None of these products documents a file import for W-2 or 1099 box values. They read source documents from PDFs (Lacerte Tax Import, ProConnect's Intuit Link and SmartReturn, SurePrep 1040SCAN for UltraTax and CCH Axcess, CCH Axcess Scan, Drake's GruntWorx) or have them keyed in. Their documented file imports are Form 8949 transactions. So the app writes, per return:

| File | What it is | Where it goes |
|---|---|---|
| **Input sheet (Excel)** | Every document's box values with its payer and file; one sheet per form, headed with the screen it is entered on in Lacerte, ProConnect Tax, Drake Tax and UltraTax CS; the Form 1040 lines and state tax to tie out to after entry; documents still expected; unreviewed documents named | Kept beside the software while entering, or a sheet's rows imported into a CCH Axcess worksheet grid |
| **Source documents (PDF)** | The client's documents in form order, one bookmark each ("1099-INT: First Midwest Credit Union (rivera-1099-int.pdf)") | The software's PDF import (see above) |
| **Form 8949 sales (Excel and CSV)** | One row per 1099-B sale: description, dates, proceeds, basis, gain, term, box | Lacerte Schedule D Import, ProConnect spreadsheet import, an UltraTax CS statement import; each maps the columns on import |

Screen references are only those found in each vendor's own help pages, which the input sheet lists. Where none was found the cell says so; nothing is guessed. No Drake 8949 file is written: Drake's import is positional, in the column order of a template Drake publishes only as a download.

In the web app the files are on a return's Export tab, under **For your tax software**. **Export for tax software** on All clients makes one ZIP with a folder per ticked client. Command line: `yoraito-tax software-export RETURN_ID ... --out FOLDER`. AI clients: `tax_software_export`.

SSNs appear as their last four digits, as on the app's IRS forms.

### Sending returns where the firm works

**Send to** on All clients sends each ticked client's IRS forms, input sheet, source documents and Form 8949 sales to one of two places.

**A folder.** Each client's files go into `<folder>/<Client_Year>/`. Use a OneDrive, Google Drive or SharePoint folder synced to this computer, or any folder the firm's document portal or tax software picks files up from. From the web app or an AI client the folder must be inside a sync folder, the app's exports folder or inbox, or a folder in `YORAITO_TAX_INGEST_DIRS`.

**Karbon.** In Karbon, create an API application (Settings > Connected Apps > API Applications). It gives a bearer token (a GUID) and an access key (a JWT, starting `eyJ`); use **Connect Karbon** to keep both in the operating system's keychain. Each client's files are uploaded to their Karbon contact, found by the email on the client list, or else by exact full name. A client with no matching contact, or more than one, is skipped with the reason; nothing is sent to a guess.

The IRS forms carry the client's SSN when one is on file, as a return sent to a portal does.

Command line: `yoraito-tax send folder FOLDER RETURN_ID ...`, `yoraito-tax send karbon RETURN_ID ...`, `yoraito-tax send karbon-setup`. AI clients can write to a folder (`tax_send_to_folder`); sending to Karbon is left to the person.

Other portals were checked but not built. SmartVault's API signs in with an RSA key pair and a user authorization, and its upload steps were not fully documented on the pages read. Canopy publishes no developer documentation. SurePrep's API is enabled per firm by SurePrep, and CCH Axcess Document needs a Wolters Kluwer Open Integration licence. For these, sending to the folder the portal syncs works today.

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

The server has 35 tools: create taxpayers and returns, ingest and review documents, calculate, ask, explain, generate the forms and evidence pack, workpapers and leadsheet, bulk status and export, client list import and bulk upload, last year's return, exports for tax software, sending to a folder, connected folders, and a return's history. Each tool is marked read, ask or write, and every call is recorded in an audit log. Files an AI client asks for are written inside the app's exports folder (or a folder you allowed with `YORAITO_TAX_INGEST_DIRS`), never anywhere else. Folders it can ingest are limited the same way.

## 6. Yoraito AI and models

The app works without any model: documents are read from their fields and text, and every figure is calculated by code. A model helps in two places: proposing values the reader could not find, and wording answers in Ask Yoraito AI. In both, the model never sets a number by itself.

| Setting | Meaning |
|---|---|
In the web or desktop app, open **AI settings** in the sidebar to choose a provider (Auto, Ollama, OpenAI/OpenAI-compatible or Anthropic) with a model and API key. Settings are saved only on this computer and the API key is never shown again. The environment variables below also work for CLI/MCP use.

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
