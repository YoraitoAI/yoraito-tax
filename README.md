# PRD: yoraito-tax

> **Using yoraito-tax:** start with the [user guide](docs/USER_GUIDE.md). [`examples/`](examples/README.md) has sample IRS documents for two fictional clients and the returns they should produce.

## Overview

**Product:** yoraito-tax
**Alternative to:** TurboTax, H&R Block, TaxAct, FreeTaxUSA
**Category:** Tax Preparation & Filing
**License:** AGPL-3.0-only (open source)
**Status:** Draft
**Target Release:** v1.0.0

## Product Vision

yoraito-tax is an open-source, local-first tax preparation tool that handles US individual income tax returns (Form 1040). No per-return fees. No data leaving the machine. Every calculation has a receipt. AI proposes deductions and flags risks, but code calculates every number.

## Primary Value Proposition

- **No Per-Return Fees:** Free and open source. TurboTax charges $100-200/year. FreeTaxUSA is free but cloud-based.
- **Full Data Ownership:** Your tax data stays on your machine. No vendor lock-in. No data sharing.
- **AI-Assisted:** AI suggests deductions, flags audit risks, explains tax concepts. AI proposes, code executes.
- **Evidence Trail:** Every number has a source document, calculation, and audit trail.
- **Bulk Submissions:** Prepare and file returns for multiple clients (for CPAs and tax preparers).
- **Local-First:** Works fully offline. No cloud dependency.

## Competitive Landscape

### Direct Competitors (Commercial)

| Product | Type | Price | Local? | AI | Open Source? |
|---------|------|-------|--------|-----|-------------|
| **TurboTax** (Intuit) | Web/SaaS | $100-200/yr | No (Cloud) | Yes (proprietary) | No |
| **H&R Block** | Web/SaaS + in-person | $50-120/yr | No (Cloud) | Yes (proprietary) | No |
| **TaxAct** | Web/SaaS | $50-100/yr | No (Cloud) | Yes (proprietary) | No |
| **FreeTaxUSA** | Web/SaaS | Free federal, $15 state | No (Cloud) | No | No |
| **TaxSlayer** | Web/SaaS | $30-60/yr | No (Cloud) | No | No |
| **SignalsHQ** | Web/SaaS (enterprise) | Enterprise (contact sales) | No (Cloud) | Yes (proprietary) | No |

### Open-Source / Free Competitors

| Product | License | Stars | Language | What it does | Usable? |
|---------|---------|-------|----------|-------------|---------|
| **ustaxes/UsTaxes** | AGPL-3.0 | 1,687 | TypeScript | Tax filing web application | Study only (AGPL) |
| **b-k/py1040** | GPL-2.0 | 338 | Python | US personal income tax calculator | Study only (GPL) |
| **PSLmodels/Tax-Calculator** | CC0-1.0 | 322 | Python | US federal tax microsimulation | Study for tax math (public domain) |
| **selftax/selftax** | Other | 10 | TypeScript | Free AI-powered tax prep (local) | Study only (no license) |
| **chenyuan99/TaxFront** | Apache-2.0 | 7 | TypeScript | Next Gen Tax Filing Software | Study (Apache-2.0) |
| **VishalTheHuman/TaxEase.AI** | MIT | 15 | JavaScript | AI tax assistant (Vertex AI) | Study (MIT) |
| **schwarztim/freetaxusa-mcp** | MIT | 11 | TypeScript | MCP server for FreeTaxUSA automation | Study (MIT) |
| **sslaybac/tax_preparation** | None | 0 | Python | Tkinter GUI, fills IRS 1040 PDF | Study only (no license) |
| **robbalian/claude-tax-filing** | None | 181 | Python | Claude Code tax filing skill | Study only (no license) |
| **karanb192/itr-wala** | MIT | 888 | Python | Indian ITR filing (not US) | Study (MIT, different jurisdiction) |
| **cgt-calc/capital-gains-calculator** | MIT | 273 | Python | UK capital gains tax (not US) | Study (MIT, different jurisdiction) |

### Key Market Gaps

1. **No permissively licensed US 1040 tax filing tool exists** — all open-source options are GPL/AGPL or unlicensed
2. **No local-first tax tool with AI** — SignalsHQ is cloud SaaS, selftax is local but unlicensed
3. **No open-source tool with evidence trail** — all commercial tools lack auditable calculation chains
4. **No MCP-native tax tool** — no tax tool exposes operations as MCP tools for AI agents
5. **No bulk submission tool for CPAs** — no open-source tool handles multi-client preparation

### Our Opportunity

yoraito-tax fills a gap that **every major player has ignored**:
- Commercial tools (TurboTax, H&R Block, TaxAct) are expensive and cloud-based
- SignalsHQ is enterprise-priced and sits on top of existing tax software
- Open-source options are either GPL/AGPL (with copyleft obligations) or abandoned/unlicensed
- No tool combines: free + local + AI-powered + evidence trail + MCP-native + bulk submissions

**We are the only tool that is: free + local + AI-powered + evidence-trail + MCP-native + bulk-capable.**

---

## Architecture

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                         YORAITO-TAX ARCHITECTURE                            │
└─────────────────────────────────────────────────────────────────────────────┘

  ┌───────────────────────┐     ┌───────────────────────┐
  │ Tax Documents         │     │ Prior Year Return     │
  │ (W-2s, 1099s, K-1s)  │     │ (for comparison)      │
  └───────────┬───────────┘     └───────────┬───────────┘
              │                              │
              │ 1. Upload / OCR / Manual entry
              ▼                              ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│               LOCAL RUNTIME (Python FastAPI)                                │
│                                                                             │
│ ┌───────────────────┐    ┌────────────────────┐    ┌─────────────────────┐ │
│ │ Document Parser   │    │ Tax Calculator     │    │ Form Generator      │ │
│ │ (W-2, 1099, K-1)  │    │ (brackets, credits)│    │ (1040, schedules)   │ │
│ └───────────────────┘    └────────────────────┘    └─────────────────────┘ │
│ ┌───────────────────┐    ┌────────────────────┐    ┌─────────────────────┐ │
│ │ AI Assistant      │    │ Compliance Checker │    │ Evidence Exporter   │ │
│ │ (suggest, explain) │    │ (audit risk flags)  │    │ (JSON/ZIP/PDF)      │ │
│ └───────────────────┘    └────────────────────┘    └─────────────────────┘ │
└──────────────────────────────────────┬──────────────────────────────────────┘
                                        │
                                        ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                         LOCAL STORAGE (DuckDB on Parquet)                   │
│ path: ~/.yoraito/tax/ (via yoraito-core paths)                             │
└──────────────────────────────────────┬──────────────────────────────────────┘
                                        │
                                        ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                         MCP SERVER (localhost)                              │
│ Exposes tax operations as MCP tools with skills                             │
└──────────────────────────────────────┬──────────────────────────────────────┘
                                        │
                    ┌───────────────────┴───────────────────┐
                    ▼                                       ▼
┌──────────────────────────────────────┐┌─────────────────────────────────────┐
│ Web UI (Browser-based, local)        ││ CLI / MCP Client                    │
│ (React + Tailwind or HTML/JS)        ││ (Claude, Cursor, OpenCode)          │
└──────────────────────────────────────┘└─────────────────────────────────────┘
```

## Shared Repos & Patterns

All Yoraito tools share common infrastructure and patterns. yoraito-tax should reuse these to avoid reinventing the wheel:

**Key insight from SignalsHQ comparison**: SignalsHQ's "Filing Agent" (enters data into existing tax software) is NOT something we should build. Instead, we generate IRS-acceptable PDFs directly. This keeps us independent of proprietary tax software.

### Core Infrastructure (yoraito-core)
- `yoraito_core.paths` — data directory: `~/.yoraito/tax/`
- `yoraito_core.money` — tax amounts as Decimal (never float)
- `yoraito_core.storage.SnapshotStore` — DuckDB on Parquet for auditable storage
- `yoraito_core.secretstore` — OS keychain for SSN encryption (AES-256)
- `yoraito_core.localapi` — API guard (Host allowlist, Origin check, per-install key)
- `yoraito_core.installkey` — per-install key for API authentication
- `yoraito_core.llm` (to be created) — BYOAI LLM client (auto-detect Ollama, OpenAI, Anthropic)
- `yoraito_core.oauth` — OAuth for IRS e-file API (future)
- `yoraito_core.ratelimit` — per-account rate limiting

### Desktop App (yoraito-desktop)
- Electron shell (CSP, sandbox, IPC, single instance lock)
- PyInstaller backend entry point template
- NSIS installer template
- Build scripts
- Copy `desktop/` directory, replace placeholders, build

### Office Add-ins (yoraito-office-addins)
- Excel (Office.js) add-in template (sideloaded, fully local)
- Google Sheets (Apps Script) add-on template (launcher)
- Sideloading guide, AppSource/Marketplace guide

### Patterns to Reuse (from yoraito-model-diff, yoraito-recon, yoraito-captable)
- **FastAPI web app** — single-page HTML/JS, upload → process → results
- **MCP server** — stdio transport, tool registration pattern
- **CLI** — argparse with subcommands, `--port` flag, `web` command
- **AI integration** — `llm.py` + `ai.py` pattern (BYOAI, auto-detect)
- **DuckDB storage** — schema, save/get/query patterns
- **Testing** — pytest with conftest.py (LLM isolation), test patterns
- **Security** — path traversal fix, CORS, TrustedHost, XSS escaping, temp cleanup
- **Evidence export** — JSON + ZIP with integrity hashes

### Reference Implementations
- `yoraito-model-diff` — Most mature. Study web app, MCP server, AI integration, security hardening, desktop app.
- `yoraito-recon` — Study PDF parsing (pdfplumber), column auto-detection, N-way matching.
- `yoraito-captable` — Study DuckDB storage, CLI, web app, MCP, AI integration patterns.
- `yoraito-sync` — Study Windows installer (Inno Setup), CI/CD, GitHub workflow.

---

## Existing Open-Source to Extend (VERIFIED)

| Project | License | Stars | Last Updated | What it does | Usable? |
|---|---|---|---|---|---|
| PSLmodels/Tax-Calculator | CC0-1.0 | 322 | 2026-11 | US federal tax microsimulation (Python) | Study for tax math (public domain) |
| b-k/py1040 | GPL-2.0 | 338 | 2026-04 | US personal income tax calculator (Python) | Study only (GPL) |
| ustaxes/UsTaxes | AGPL-3.0 | 1,687 | 2026-11 | Tax filing web application (TypeScript) | Study only (AGPL) |
| signalshq | Proprietary | N/A | 2026-11 | AI infrastructure for tax firms (cloud SaaS) | Study (commercial, enterprise pricing) |
| Shoobx/pyocf | MIT | 8 | 2026-09 | Python bindings for OCF (Open Cap Format) | Yes - MIT, usable |
| pdfplumber | MIT | 3.5K+ | 2026 | PDF table extraction | Yes - MIT, usable |
| pytesseract | Apache-2.0 | 6K+ | 2026 | OCR for scanned documents | Yes - Apache-2.0, usable |

### Build approach
Build from scratch, but reuse shared Yoraito infrastructure for faster development:

**Shared repos to leverage:**
- `yoraito-core` — paths, money, storage, secretstore, localapi, installkey, llm, oauth, ratelimit
- `yoraito-desktop` — Electron + PyInstaller + NSIS desktop app template (copy `desktop/` directory)
- `yoraito-office-addins` — Excel (Office.js) and Google Sheets (Apps Script) add-in templates
- `yoraito-model-diff` — FastAPI web app pattern, MCP server pattern, CLI structure, test patterns, AI integration
- `yoraito-recon` — PDF parsing (pdfplumber), column auto-detection, DuckDB storage patterns, web UI
- `yoraito-captable` — DuckDB storage, CLI, web app, MCP server, AI integration patterns

**Study (do not copy code):**
- PSLmodels/Tax-Calculator (CC0) — tax calculation logic (brackets, deductions, credits are public domain facts)
- b-k/py1040 (GPL) — 1040 form logic
- ustaxes/UsTaxes (AGPL) — UI/UX patterns
- signalshq.io — AI intake, workpapers, leadsheet, and advisory patterns

**Reuse (MIT/Apache/BSD):**
- pdfplumber (MIT) — W-2/1099 PDF extraction (already in recon)
- pytesseract (Apache-2.0) — OCR for scanned documents (already in recon)
- reportlab (BSD) — PDF form generation (already in model-diff)
- pypdf (BSD) — fills the IRS fillable forms (bundled in src/yoraito_tax/data/irs/)
- Shoobx/pyocf (MIT) — OCF data interchange

### yoraito-core integration
- `yoraito_core.paths` — data directory: `~/.yoraito/tax/`
- `yoraito_core.money` — tax amounts as Decimal (never float)
- `yoraito_core.storage.SnapshotStore` — DuckDB on Parquet for auditable storage
- `yoraito_core.secretstore` — OS keychain for SSN encryption (AES-256)
- `yoraito_core.localapi` — API guard (Host allowlist, Origin check, per-install key)
- `yoraito_core.installkey` — per-install key for API authentication
- `yoraito_core.llm` (to be created) — BYOAI LLM client (auto-detect Ollama, OpenAI, Anthropic)
- `yoraito_core.oauth` — OAuth for IRS e-file API (future)

---

## Entity Relationship Diagram (ERD)

```
┌─────────────────┐       ┌─────────────────┐       ┌─────────────────┐
│    taxpayer     │       │   tax_year      │       │   tax_return    │
├─────────────────┤       ├─────────────────┤       ├─────────────────┤
│ id (PK)         │──┐    │ id (PK)         │──┐    │ id (PK)         │
│ ssn (encrypted) │  │    │ year            │  │    │ taxpayer_id (FK)│
│ first_name      │  │    │ status          │  │    │ tax_year_id (FK)│
│ last_name       │  │    │ created_at      │  │    │ filing_status   │
│ address         │  │    └─────────────────┘  │    │ status          │
│ city            │  │                        │    │ created_at      │
│ state           │  │                        │    │ submitted_at    │
│ zip             │  │                        │    │ irs_ack_number  │
│ filing_status   │  │                        │    │ pdf_path        │
│ dependents      │  │                        │    │ evidence_hash   │
└─────────────────┘  │                        │    └────────┬────────┘
                     │                        │             │
                     └────────────────────────┘             │
                                                           │
┌─────────────────┐       ┌─────────────────┐              │
│   document      │       │   income_item   │              │
├─────────────────┤       ├─────────────────┤              │
│ id (PK)         │──┐    │ id (PK)         │              │
│ taxpayer_id (FK)│  │    │ return_id (FK)  │◄─────────────┘
│ tax_year_id (FK)│  │    │ type            │
│ type            │  │    │ source_doc_id   │
│ file_path       │  │    │ amount          │
│ extracted_data  │  │    │ description     │
│ uploaded_at     │  │    │ schedule        │
└─────────────────┘  │    └─────────────────┘
                     │
                     │
┌─────────────────┐  │    ┌─────────────────┐
│  deduction      │  │    │    credit       │
├─────────────────┤  │    ├─────────────────┤
│ id (PK)         │  │    │ id (PK)         │
│ return_id (FK)  │◄─┘    │ return_id (FK)  │
│ type            │       │ type            │
│ amount          │       │ amount          │
│ schedule        │       │ form            │
│ source_doc_id   │       │ source_doc_id   │
└─────────────────┘       └─────────────────┘

┌─────────────────┐       ┌─────────────────┐
│  workpaper      │       │   leadsheet     │
├─────────────────┤       ├─────────────────┤
│ id (PK)         │       │ id (PK)         │
│ return_id (FK)  │       │ return_id (FK)  │
│ doc_id (FK)     │       │ line_number     │
│ checklist_item  │       │ description     │
│ status          │       │ amount          │
│ matched_by      │       │ source_doc_id   │
│ reviewed_at     │       │ reviewed        │
└─────────────────┘       └─────────────────┘

┌─────────────────┐       ┌─────────────────┐
│  calculation    │       │  submission     │
├─────────────────┤       ├─────────────────┤
│ id (PK)         │       │ id (PK)         │
│ return_id (FK)  │       │ return_id (FK)  │
│ line_number     │       │ type            │
│ description     │       │ status          │
│ amount          │       │ submitted_at    │
│ formula         │       │ irs_ack         │
│ source_refs     │       │ confirmation    │
└─────────────────┘       └─────────────────┘

┌─────────────────┐
│  audit_log      │
├─────────────────┤
│ id (PK)         │
│ return_id (FK)  │
│ action          │
│ actor           │
│ timestamp       │
│ details         │
│ hash            │
└─────────────────┘
```

### Key Entities

| Entity | Description |
|--------|-------------|
| **taxpayer** | Individual taxpayer (SSN encrypted, address, filing status, dependents) |
| **tax_year** | Tax year being filed (2025, 2026, etc.) |
| **tax_return** | A specific return for a taxpayer + year (status: draft, review, filed, accepted) |
| **document** | Uploaded tax document (W-2, 1099, K-1, etc.) with extracted data |
| **income_item** | Individual income line item (wages, interest, dividends, etc.) |
| **deduction** | Deduction (standard or itemized: mortgage, SALT, charitable, etc.) |
| **credit** | Tax credit (EITC, CTC, education, etc.) |
| **calculation** | Individual line calculation on Form 1040 with formula and source refs |
| **submission** | Filing submission record (type: paper, e-file; status, IRN ack) |
| **workpaper** | Uploaded document matched to checklist item (status, review state) |
| **leadsheet** | Auto-built leadsheet line (drills down to source document) |
| **audit_log** | Hash-chained audit log of every action |

---

## Core Functional Requirements

### 1. Document Ingestion
- Upload W-2, 1099-INT, 1099-DIV, 1099-NEC, 1099-MISC, K-1, 1098, 1098-E
- PDF parsing with pdfplumber (table extraction)
- OCR for scanned documents (pytesseract) — handles faxed, crooked, handwritten scans
- Auto-detect document type from content
- Extract fields: employer EIN, wages, federal/state tax withheld, etc.
- Manual entry fallback for documents that can't be parsed
- Support for multiple documents of the same type
- **AI Intake (from SignalsHQ):** Read prior year return, build document checklist, ask only relevant questions
- **Workpapers (from SignalsHQ):** Split multi-document scans, match files to checklist by content, flag wrong-year and duplicate forms
- **Extraction accuracy:** Handle K-1s with K-3 footnotes and per-state detail, 40-page consolidated 1099s, Schedule C from uploaded P&L

### 2. Income Calculation
- Wages, salaries, tips (W-2 Box 1)
- Taxable interest (1099-INT)
- Ordinary dividends (1099-DIV Box 1a)
- Qualified dividends (1099-DIV Box 1b)
- Capital gains (Schedule D)
- Self-employment income (Schedule C)
- Rental income (Schedule E)
- Unemployment compensation (1099-G)
- Social Security benefits
- Retirement distributions (1099-R)
- Other income

### 3. Deductions
- Standard deduction (auto-calculated based on filing status, age, blindness)
- Itemized deductions (Schedule A):
  - Medical and dental expenses (>7.5% of AGI)
  - State and local taxes (SALT, capped at $10K)
  - Home mortgage interest
  - Charitable contributions
  - Casualty and theft losses
- Above-the-line deductions:
  - Student loan interest
  - Educator expenses
  - HSA contributions
  - IRA contributions
  - Self-employment tax deduction
  - Self-employed health insurance

### 4. Tax Credits
- Earned Income Tax Credit (EITC)
- Child Tax Credit (CTC) / Additional Child Tax Credit (ACTC)
- Credit for Other Dependents
- Education credits (AOTC, LLC)
- Premium Tax Credit (Form 8962)
- Foreign Tax Credit
- Retirement Savings Contributions Credit (Saver's Credit)
- Residential Energy Credit

### 5. Tax Calculation
- Federal income tax (progressive brackets by filing status)
- Self-employment tax (Schedule SE)
- Alternative Minimum Tax (AMT) — Form 6251
- Net Investment Income Tax (NIIT) — Form 8960
- Additional Medicare Tax — Form 8959
- State tax calculation (state-specific, Phase 2)

### 6. Form Generation
- **Leadsheet auto-build (from SignalsHQ):** Build leadsheet from first upload, recalculate as documents arrive on different days. Every figure drills down to its source document.
- Form 1040 (main form)
- Schedule 1 (Additional Income and Adjustments)
- Schedule 2 (Additional Taxes)
- Schedule 3 (Additional Credits and Payments)
- Schedule A (Itemized Deductions)
- Schedule B (Interest and Dividends)
- Schedule C (Profit or Loss from Business)
- Schedule D (Capital Gains and Losses)
- Schedule E (Supplemental Income and Loss)
- Schedule SE (Self-Employment Tax)
- Form 8949 (Sales and Dispositions)
- Form 8959 (Additional Medicare Tax)
- Form 8960 (NIIT)
- Form 8962 (Premium Tax Credit)
- Output: PDF (IRS-acceptable format), JSON, CSV
- Done: Form 1040 for 2025 on the IRS's own fillable PDF (`forms.py`). Every line is in whole dollars with the
  documents or form it came from; the form's own sums are worked from its rounded lines; and a list says what is
  left to complete by hand (digital assets answer, missing SSNs, signature). A year whose IRS form is not bundled
  yet gets the summary layout (`report.generate_summary_pdf`). Schedules 1, 2 and 3 are filled on their IRS PDFs and
  put behind the 1040 in one file; the 1040's lines 8, 10, 17, 20, 23 and 31 are their totals. Schedules 1-A, A, B, C, D, E, SE and
  8812 and Forms 8949, 6251, 8863, 8880, 8959, 8960, 8962 and 8995 follow when the return needs them, worked line by line on the forms. The other schedules
  and forms come next.

### 7. Bulk Submissions (For CPAs / Tax Preparers)
- Prepare returns for multiple clients
- Batch document ingestion (upload multiple W-2s/1099s)
- Per-client tax calculation
- Bulk PDF generation
- Submission tracking dashboard
- Per-client evidence packs
- Multi-client management (client list, status tracking)

### 8. Evidence & Audit Trail
- Every calculation has: source document, formula, result, timestamp
- Hash of every record for integrity verification
- Exportable evidence pack (JSON/ZIP) for audit
- IRS audit defense documentation
- Comparison to prior year (variance analysis)

### 9. AI Integration
- **AI proposes, code executes.** AI never calculates tax.
- AI can suggest deductions ("You may qualify for the home office deduction")
- AI can flag audit risks ("This deduction is unusually large relative to income")
- AI can explain tax concepts ("What is the difference between marginal and effective tax rate?")
- AI can check for missing documents ("You reported rental income but no 1099-MISC was uploaded")
- AI can suggest filing status ("Based on your situation, Married Filing Jointly may save $X")
- AI cannot calculate tax liability (code does that)
- AI cannot approve or submit returns (human does that)

---

## User Journeys

### Journey 1: Simple W-2 Return (Single Filer)
1. User opens yoraito-tax
2. Creates new return for tax year 2025
3. Uploads W-2 from employer
4. System extracts: wages $75,000, federal tax withheld $12,000
5. System asks: "Do you have any other income?" → User says no
6. System asks: "Standard deduction ($14,600) or itemized?" → User selects standard
7. System calculates: Taxable income $60,400, Tax $8,500, Refund $3,500
8. System shows: "Your estimated refund is $3,500"
9. User reviews the 1040 form (all lines populated)
10. User exports PDF for filing
11. User marks return as "filed"

### Journey 2: Itemized Deductions
1. User uploads W-2 and 1099-INT
2. System detects: mortgage interest, property tax, charitable donations
3. User uploads 1098 (mortgage interest $8,000), receipts for charitable donations ($3,000)
4. System calculates Schedule A: SALT $10,000 (capped), mortgage $8,000, charity $3,000 = $21,000
5. System compares: standard deduction $14,600 vs itemized $21,000 → itemized is better
6. System shows savings: "Itemizing saves you $1,200 in taxes"
7. User reviews and exports

### Journey 3: Self-Employment Income
1. User uploads 1099-NEC ($50,000 from client)
2. System asks: "Do you have business expenses?"
3. User enters: home office $2,000, supplies $1,500, mileage $3,000
4. System calculates Schedule C: Net profit $43,500
5. System calculates Schedule SE: Self-employment tax $6,140
6. System shows: "You owe $6,140 in self-employment tax. Consider quarterly estimated payments."
7. User reviews and exports

### Journey 4: Bulk Preparation (CPA)
1. CPA opens yoraito-tax in "bulk mode"
2. Uploads folder with 50 client documents (W-2s, 1099s, etc.)
3. System auto-detects client names from documents
4. System creates 50 separate returns
5. CPA reviews each return (or batches review)
6. System flags: "3 returns have potential issues"
7. CPA resolves issues
8. System generates 50 PDFs for filing
9. CPA exports summary report

### Journey 5: AI-Assisted Intake (from SignalsHQ)
1. User uploads prior year return (PDF)
2. AI reads the return and builds a document checklist
3. AI asks only relevant questions (not a 30-page organizer)
4. User answers questions, uploads documents as prompted
5. AI matches each uploaded file to its checklist requirement
6. AI flags wrong-year and duplicate forms
7. System builds leadsheet from first upload, recalculates as documents arrive
8. Every figure drills down to its source document

### Journey 6: AI-Assisted Deduction Discovery
1. User uploads W-2 and bank statement
2. AI scans transactions: "I found $2,400 in charitable donations to 501(c)(3) organizations"
3. AI suggests: "You may qualify for the home office deduction (you work from home)"
4. User confirms: "Yes, I use 200 sq ft of my 2000 sq ft home for work"
5. System calculates: home office deduction = $1,200
6. AI flags: "Your medical expenses ($3,000) are below the 7.5% AGI threshold. Not deductible."
7. User reviews final deductions

---

## Technical Architecture Specifications

### Technology Stack

- **Base:** Build from scratch — Python + FastAPI + DuckDB
- **Shared Core:** yoraito-core (paths, money, storage, secretstore, localapi, installkey, llm, oauth, ratelimit)
- **Shared Desktop:** yoraito-desktop template (Electron + PyInstaller + NSIS)
- **Shared Add-ins:** yoraito-office-addins template (Excel Office.js + Google Sheets Apps Script)
- **Shared Patterns:** yoraito-model-diff (FastAPI web app, MCP server, CLI, AI integration)
- **Shared Patterns:** yoraito-recon (PDF parsing, column auto-detection, DuckDB storage)
- **Shared Core:** yoraito-core (paths, money, storage, secretstore, installkey, localapi, oauth, ratelimit)
- **Database:** DuckDB (local, on Parquet files) — no Postgres needed (via yoraito-core storage patterns)
- **Money:** yoraito-core.money (Decimal, never float) — SCALE = DECIMAL(18,4)
- **Paths:** yoraito-core.paths (yoraito_home, app_dir, storage_root) — shared ~/.yoraito/tax/
- **Secrets:** yoraito-core.secretstore (OS keychain for SSN encryption (AES-256), API keys)
- **API Guard:** yoraito-core.localapi (Host allowlist, Origin check, no CORS, per-install key)
- **PDF Generation:** reportlab (IRS-acceptable form layout)
- **PDF Parsing:** pdfplumber (W-2, 1099 extraction) + pytesseract (OCR for scanned)
- **Frontend:** React + Tailwind (or single-page HTML/JS for MVP)
- **MCP Server:** Python (mcp library)
- **Desktop Wrapper (Optional):** yoraito-desktop template (Electron + PyInstaller + NSIS)
- **Excel Add-in:** yoraito-office-addins template (Office.js, sideloaded, fully local)
- **Google Sheets Add-on:** yoraito-office-addins template (Apps Script launcher)
- **AI:** OpenAI-compatible endpoints (BYOAI) via yoraito-core.llm (to be created)

### Data Schema

```sql
CREATE TABLE taxpayers (
    id TEXT PRIMARY KEY,
    ssn_encrypted TEXT NOT NULL,
    first_name TEXT NOT NULL,
    last_name TEXT NOT NULL,
    address TEXT,
    city TEXT,
    state VARCHAR(2),
    zip VARCHAR(10),
    filing_status TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE tax_years (
    id TEXT PRIMARY KEY,
    year INTEGER NOT NULL,
    status TEXT DEFAULT 'draft',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE tax_returns (
    id TEXT PRIMARY KEY,
    taxpayer_id TEXT REFERENCES taxpayers(id),
    tax_year_id TEXT REFERENCES tax_years(id),
    filing_status TEXT NOT NULL,
    status TEXT DEFAULT 'draft',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    submitted_at TIMESTAMP,
    irs_ack_number TEXT,
    pdf_path TEXT,
    evidence_hash TEXT
);

CREATE TABLE documents (
    id TEXT PRIMARY KEY,
    taxpayer_id TEXT REFERENCES taxpayers(id),
    tax_year_id TEXT REFERENCES tax_years(id),
    type TEXT NOT NULL,
    file_path TEXT,
    extracted_data JSON,
    uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE income_items (
    id TEXT PRIMARY KEY,
    return_id TEXT REFERENCES tax_returns(id),
    type TEXT NOT NULL,
    source_doc_id TEXT REFERENCES documents(id),
    amount DECIMAL(18,2) NOT NULL,
    description TEXT,
    schedule TEXT
);

CREATE TABLE deductions (
    id TEXT PRIMARY KEY,
    return_id TEXT REFERENCES tax_returns(id),
    type TEXT NOT NULL,
    amount DECIMAL(18,2) NOT NULL,
    schedule TEXT,
    source_doc_id TEXT REFERENCES documents(id)
);

CREATE TABLE credits (
    id TEXT PRIMARY KEY,
    return_id TEXT REFERENCES tax_returns(id),
    type TEXT NOT NULL,
    amount DECIMAL(18,2) NOT NULL,
    form TEXT,
    source_doc_id TEXT REFERENCES documents(id)
);

CREATE TABLE calculations (
    id TEXT PRIMARY KEY,
    return_id TEXT REFERENCES tax_returns(id),
    line_number TEXT NOT NULL,
    description TEXT NOT NULL,
    amount DECIMAL(18,2) NOT NULL,
    formula TEXT,
    source_refs JSON
);

CREATE TABLE submissions (
    id TEXT PRIMARY KEY,
    return_id TEXT REFERENCES tax_returns(id),
    type TEXT NOT NULL,
    status TEXT DEFAULT 'pending',
    submitted_at TIMESTAMP,
    irs_ack TEXT,
    confirmation TEXT
);

CREATE TABLE workpapers (
    id TEXT PRIMARY KEY,
    return_id TEXT REFERENCES tax_returns(id),
    doc_id TEXT REFERENCES documents(id),
    checklist_item TEXT NOT NULL,
    status TEXT DEFAULT 'pending',
    matched_by TEXT,
    reviewed_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE leadsheet (
    id TEXT PRIMARY KEY,
    return_id TEXT REFERENCES tax_returns(id),
    line_number TEXT NOT NULL,
    description TEXT NOT NULL,
    amount DECIMAL(18,2) NOT NULL,
    source_doc_id TEXT REFERENCES documents(id),
    reviewed BOOLEAN DEFAULT false,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE audit_log (
    id TEXT PRIMARY KEY,
    return_id TEXT REFERENCES tax_returns(id),
    action TEXT NOT NULL,
    actor TEXT,
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    details JSON,
    hash TEXT NOT NULL
);
```

### Data Flow

```
[ Tax Documents (W-2, 1099, K-1, etc.) ]
       │
       │ 1. Upload / OCR / Manual entry
       ▼
[ Document Parser ]
       │
       │ 2. Extract fields, validate, store in Parquet
       ▼
[ Tax Calculator ]
       │
       │ 3. Calculate income, deductions, credits, tax liability
       ▼
[ Compliance Checker ]
       │
       │ 4. Flag audit risks, missing documents, 409A issues
       ▼
[ DuckDB on Parquet Storage ]
       │
       │ 5. Store return + audit trail
       ▼
[ MCP Server ]
       │
       │ 6. Expose as MCP tools for AI agents
       ▼
[ Form Generator ]
       │
       │ 7. Generate 1040 PDF + schedules
       ▼
[ Evidence Export ]
       │
       │ 8. JSON/ZIP with source docs + calculations + audit trail
```

## Security & Data Compliance

- **Local-First:** Tax data stays on your machine. No cloud upload.
- **Zero Telemetry:** No usage data collected or transmitted.
- **No Cloud Dependency:** Works fully offline.
- **Data Ownership:** Parquet files are the single source of truth.
- **SSN Encryption:** SSN stored encrypted (AES-256) via yoraito-core secretstore.
- **AI Boundary:** AI suggests deductions and flags risks. Code calculates tax. No AI-generated numbers.
- **Disclaimer:** "This tool assists with tax preparation. It is not a tax preparer. Consult a tax professional for advice."

## MCP Tools

- `tax.create_return` — create a new tax return for a taxpayer + year
- `tax.ingest_document` — upload and parse a tax document (W-2, 1099, etc.)
- `tax.calculate` — calculate tax liability
- `tax.deductions` — list and manage deductions
- `tax.credits` — list and manage credits
- `tax.suggest_deductions` — AI suggests potential deductions
- `tax.check_compliance` — AI flags audit risks
- `tax.explain` — AI explains tax concepts
- `tax.generate_forms` — generate 1040 PDF + schedules
- `tax.export` — export evidence pack (JSON/ZIP)
- `tax.lineage` — query calculation lineage
- `tax.intake` — AI builds document checklist from prior year return
- `tax.workpapers` — match uploaded files to checklist, flag wrong-year/duplicates
- `tax.leadsheet` — auto-build leadsheet from uploaded documents
- `tax.elan` — AI answers tax questions citing IRS regulations and court rulings

## Skills

- `yoraito-tax.md` — teaches AI agent the tax workflow: ingest documents → calculate → review deductions → check compliance → generate forms → export
- `yoraito-tax-intake.md` — teaches AI agent the intake workflow: read prior year → build checklist → ask questions → match documents

## Development Roadmap

### Phase 1: Core (Slices 0-3)
- [ ] Data model + DuckDB schema
- [ ] Document ingestion (W-2, 1099-INT, 1099-DIV)
- [ ] Income calculation (wages, interest, dividends)
- [ ] Standard deduction
- [ ] Basic 1040 calculation (single filer, W-2 only)
- [ ] PDF generation (Form 1040)
- [ ] AI Intake (read prior year return, build document checklist)

### Phase 1.5: Workpapers & Leadsheet (Slices 3.5-4)
- [ ] Workpapers (split multi-document scans, match files to checklist by content)
- [ ] Flag wrong-year and duplicate forms
- [ ] Leadsheet auto-build (from first upload, recalculate as documents arrive)
- [ ] Source document traceability (every figure drills down to source)

### Phase 2: Deductions & Credits (Slices 4-6)
- [ ] Itemized deductions (Schedule A)
- [ ] Above-the-line deductions (Schedule 1)
- [ ] Tax credits (CTC, EITC, education)
- [ ] Self-employment tax (Schedule C, SE)
- [ ] Capital gains (Schedule D, Form 8949)

### Phase 3: Advanced (Slices 7-9)
- [ ] Rental income (Schedule E)
- [ ] Retirement distributions (1099-R)
- [ ] Premium Tax Credit (Form 8962)
- [ ] AMT (Form 6251)
- [ ] NIIT (Form 8960)
- [ ] Prior year comparison

### Phase 4: Bulk & Polish (Slices 10-12)
- [ ] Bulk submission mode (multi-client)
- [ ] Batch document ingestion
- [ ] Submission tracking dashboard
- [ ] Evidence export (JSON/ZIP)
- [ ] MCP server + skills
- [ ] Web UI
- [ ] README + documentation
- [ ] Demo video
- [ ] Publish to GitHub

### Phase 5: State & E-File (Slices 13-15)
- [ ] State tax calculation (top 10 states)
- [ ] E-file integration (IRS MeF) — requires approval
- [ ] AI-assisted deduction discovery
- [ ] AI audit risk flagging

## Success Metrics
- 500 GitHub stars in first month
- 50 active users (taxpayers or preparers)
- 5 blog posts / demo videos / community mentions

## Competitive Comparison: SignalsHQ

SignalsHQ (signalshq.io) is the closest commercial competitor in the AI tax preparation space. Here's how yoraito-tax compares:

| Feature | SignalsHQ | yoraito-tax |
|---------|-----------|-------------|
| **License** | Proprietary SaaS | AGPL-3.0-only (open source) |
| **Price** | Enterprise (contact sales) | Free |
| **Deployment** | Cloud SaaS | 100% local |
| **Data privacy** | Cloud (SOC 2, §7216 compliant) | Data never leaves machine |
| **AI Intake** | ✅ Reads last year's return, builds checklist | 🔄 Planned (Phase 3) |
| **Document extraction** | ✅ 95%+ accuracy, handles K-1s/K-3s | ✅ PDF parsing (pdfplumber + OCR) |
| **Leadsheet** | ✅ Auto-builds, recalculates | 🔄 Planned (Phase 2) |
| **Filing agent** | ✅ Enters data into Lacerte/UltraTax/etc. | ❌ Not planned (we generate PDFs) |
| **Advisory** | ✅ Scans client book for opportunities | ❌ Not planned |
| **Elan (AI chat)** | ✅ Reads binder, cites IRS regs | 🔄 AI suggests deductions, flags risks |
| **Bulk submissions** | ✅ Multi-client | ✅ Planned (Phase 4) |
| **MCP server** | ✅ (MCP & API mentioned) | ✅ 11 MCP tools |
| **Open source** | ❌ No | ✅ Yes |
| **Local-first** | ❌ Cloud SaaS | ✅ 100% local |
| **BYOAI** | ❌ Proprietary AI | ✅ Any model (Ollama, OpenAI, Anthropic) |
| **Evidence trail** | ✅ Audit history | ✅ Hash-chained audit log |
| **IRS e-file** | ✅ (via existing tax software) | 🔄 Phase 5 (requires IRS approval) |

### Key Differentiators

**SignalsHQ strengths:**
- Full workflow automation (intake → workpapers → extraction → leadsheet → filing → advisory)
- Integration with existing tax software (Lacerte, UltraTax, CCH, ProConnect, ProSeries, Drake)
- AI intake that reads prior year returns and builds custom checklists
- Advisory module that scans entire client book for planning opportunities
- SOC 2 Type II certified, §7216 compliant

**yoraito-tax strengths:**
- Free and open source (AGPL-3.0-only) — no per-return fees, no subscription
- 100% local — tax data never leaves the machine (SignalsHQ is cloud SaaS)
- BYOAI — works with any AI model (local or cloud), no vendor lock-in
- No dependency on existing tax software — generates IRS-acceptable PDFs directly
- Evidence trail with hash-chained audit log
- MCP-native — AI agents can query and manage tax data
- Bulk submission support for CPAs

### What yoraito-tax Should Learn from SignalsHQ
1. **AI Intake** — Read prior year return, build document checklist, ask only relevant questions
2. **Extraction accuracy** — Handle K-1s with K-3 footnotes, 40-page consolidated 1099s, handwritten scans
3. **Leadsheet auto-build** — Build leadsheet from first upload, recalculate as documents arrive
4. **Source document traceability** — Every figure drills down to its source document
5. **Advisory scanning** — Scan client book for planning opportunities (future phase)

### What yoraito-tax Does Differently
1. **Local-first** — SignalsHQ is cloud SaaS. yoraito-tax runs on the user's machine.
2. **Open source** — SignalsHQ is proprietary. yoraito-tax is AGPL-3.0-only.
3. **No existing software dependency** — SignalsHQ sits in front of Lacerte/UltraTax. yoraito-tax generates PDFs directly.
4. **BYOAI** — SignalsHQ uses proprietary AI. yoraito-tax works with any model.
5. **No per-return fees** — SignalsHQ is enterprise-priced. yoraito-tax is free.

---

## What We're NOT Building
- No tax advice (disclaimer required — "consult a tax professional")
- No e-file initially (PDF generation first, e-file requires IRS approval)
- No state taxes initially (federal 1040 only, state in v2)
- No 409A valuation service (use existing providers)
- No legal document generation (use existing tools)
- No payment processing
- No ERP integration (that's yoraito-erp's job)
- No AI that calculates tax (AI suggests, code executes)
- No real-time collaboration (single-user first)
- No mobile app (responsive web first)
- No e-signing (use existing e-sign tools)
- No tax filing service (we provide the tool, user files themselves)
- No filing agent for existing tax software (we generate PDFs directly; SignalsHQ does this but it requires integration with proprietary software)
- No advisory scanning initially (Phase 2 feature)

## Distribution Strategy

### For Non-Technical Users (Taxpayers)
1. **Desktop app** (yoraito-desktop template: Electron + PyInstaller + NSIS) — primary
2. **Web app** (upload documents, see results, export PDF) — fallback
3. **Shell installer** (macOS/Linux) and **batch installer** (Windows) — from yoraito-model-diff pattern

### For Technical Users
1. **pip install**: `pip install yoraito-tax[all]`
2. **From source**: `git clone` + `pip install -e ".[all]"`
3. **MCP server**: `yoraito-tax-mcp` for AI agents

### For Tax Preparers (Bulk Mode)
1. **Bulk upload** (folder with multiple clients' documents)
2. **Batch processing** (prepare all returns at once)
3. **Dashboard** (track status across all clients)
4. **Bulk PDF export** (generate all returns)

### For Excel Users
1. **Excel add-in** (yoraito-office-addins template, sideloaded, fully local)
2. **Google Sheets add-on** (yoraito-office-addins template, launcher)

### Port Configuration
- Default: 17845 (non-standard, unlikely to conflict)
- Configurable via `YORAITO_PORT` environment variable

---

## Open-Source Dependencies (Verified on GitHub)

| Project | License | Stars | Language | What it does | Usable? |
|---|---|---|---|---|---|
| PSLmodels/Tax-Calculator | CC0-1.0 | 322 | Python | US federal tax microsimulation | Study for tax math (public domain) |
| b-k/py1040 | GPL-2.0 | 338 | Python | US personal income tax calculator | Study only (GPL) |
| ustaxes/UsTaxes | AGPL-3.0 | 1,687 | TypeScript | Tax filing web application | Study only (AGPL) |
| Shoobx/pyocf | MIT | 8 | Python | Python bindings for OCF | Yes - MIT, usable |
| pdfplumber | MIT | 3.5K+ | Python | PDF table extraction | Yes - MIT, usable |
| pytesseract | Apache-2.0 | 6K+ | Python | OCR for scanned documents | Yes - Apache-2.0, usable |
| reportlab | BSD | 1K+ | Python | PDF generation | Yes - BSD, usable |

### Build approach
Build from scratch, but reuse shared Yoraito infrastructure for faster development:

**Shared repos to leverage:**
- `yoraito-core` — paths, money, storage, secretstore, localapi, installkey, llm, oauth, ratelimit
- `yoraito-desktop` — Electron + PyInstaller + NSIS desktop app template (copy `desktop/` directory)
- `yoraito-office-addins` — Excel (Office.js) and Google Sheets (Apps Script) add-in templates
- `yoraito-model-diff` — FastAPI web app pattern, MCP server pattern, CLI structure, test patterns, AI integration
- `yoraito-recon` — PDF parsing (pdfplumber), column auto-detection, DuckDB storage patterns, web UI
- `yoraito-captable` — DuckDB storage, CLI, web app, MCP server, AI integration patterns

**Study (do not copy code):**
- PSLmodels/Tax-Calculator (CC0) — tax calculation logic (brackets, deductions, credits are public domain facts)
- b-k/py1040 (GPL) — 1040 form logic
- ustaxes/UsTaxes (AGPL) — UI/UX patterns

**Reuse (MIT/Apache/BSD):**
- pdfplumber (MIT) — W-2/1099 PDF extraction (already in recon)
- pytesseract (Apache-2.0) — OCR for scanned documents (already in recon)
- reportlab (BSD) — PDF form generation (already in model-diff)
- Shoobx/pyocf (MIT) — OCF data interchange

### yoraito-core integration
- `yoraito_core.paths` — data directory: `~/.yoraito/tax/`
- `yoraito_core.money` — tax amounts as Decimal (never float)
- `yoraito_core.storage.SnapshotStore` — DuckDB on Parquet for auditable storage
- `yoraito_core.secretstore` — OS keychain for SSN encryption (AES-256)
- `yoraito_core.localapi` — API guard (Host allowlist, Origin check, per-install key)
- `yoraito_core.installkey` — per-install key for API authentication
- `yoraito_core.llm` (to be created) — BYOAI LLM client (auto-detect Ollama, OpenAI, Anthropic)
- `yoraito_core.oauth` — OAuth for IRS e-file API (future)

---

## AI Integration (Embedded AI Agent)

### Model Flexibility

The AI agent works with **whatever model the user has configured**:
- **Local models:** Ollama, MLX (Apple Silicon), vLLM, llama.cpp
- **Cloud models:** OpenAI, Anthropic, Google, OpenRouter, or any OpenAI-compatible endpoint
- **No model lock-in:** The user chooses. AI adapts to the model's capabilities.

### AI Boundary (Non-Negotiable)

- **AI proposes, code executes.** The AI agent never calculates tax.
- **No AI-generated numbers.** Every number comes from code/SQL, not the LLM.
- **Human approval for writes.** AI can propose writes but a human must approve.
- **Evidence trail.** Every AI action is logged with input, proposed action, approval status, execution result.
- **Fallback:** If no model is configured, AI features are disabled but the app works normally.

### AI Capabilities

The AI agent can:
- Suggest deductions ("You may qualify for the home office deduction")
- Flag audit risks ("This deduction is unusually large relative to income")
- Explain tax concepts ("What is the difference between marginal and effective tax rate?")
- Check for missing documents ("You reported rental income but no 1099-MISC was uploaded")
- Suggest filing status ("Based on your situation, Married Filing Jointly may save $X")
- **AI Intake (from SignalsHQ):** Read prior year return, build document checklist, ask only relevant questions
- **AI Workpapers (from SignalsHQ):** Match uploaded files to checklist by content, flag wrong-year and duplicate forms
- **Elan (from SignalsHQ):** Read the client's binder, cite IRS regulations and court rulings, flag what's blocking filing
- **Advisory (from SignalsHQ):** Scan client book for planning opportunities, rank by estimated value
- Invoke MCP tools on behalf of the user

The AI agent cannot:
- Calculate tax liability (code does that)
- Approve or submit returns (human does that)
- Modify data without approval (trust rail enforces this)
- Access data outside the app's scope

---

## Security & Data Compliance

- **Local-First:** Tax data stays on your machine. No cloud upload.
- **Zero Telemetry:** No usage data collected or transmitted.
- **No Cloud Dependency:** Works fully offline.
- **Data Ownership:** Parquet files are the single source of truth.
- **SSN Encryption:** SSN stored encrypted (AES-256) via yoraito-core secretstore.
- **AI Boundary:** AI suggests deductions and flags risks. Code calculates tax. No AI-generated numbers.
- **Disclaimer:** "This tool assists with tax preparation. It is not a tax preparer. Consult a tax professional for advice."

## MCP Tools

- `tax.create_return` — create a new tax return for a taxpayer + year
- `tax.ingest_document` — upload and parse a tax document (W-2, 1099, etc.)
- `tax.calculate` — calculate tax liability
- `tax.deductions` — list and manage deductions
- `tax.credits` — list and manage credits
- `tax.suggest_deductions` — AI suggests potential deductions
- `tax.check_compliance` — AI flags audit risks
- `tax.explain` — AI explains tax concepts
- `tax.generate_forms` — generate 1040 PDF + schedules
- `tax.export` — export evidence pack (JSON/ZIP)
- `tax.lineage` — query calculation lineage
- `tax.intake` — AI builds document checklist from prior year return
- `tax.workpapers` — match uploaded files to checklist, flag wrong-year/duplicates
- `tax.leadsheet` — auto-build leadsheet from uploaded documents
- `tax.elan` — AI answers tax questions citing IRS regulations and court rulings

## Skills

- `yoraito-tax.md` — teaches AI agent the tax workflow: ingest documents → calculate → review deductions → check compliance → generate forms → export
- `yoraito-tax-intake.md` — teaches AI agent the intake workflow: read prior year → build checklist → ask questions → match documents

---

## Cloud Code / Model Access

### OpenWork Cloud
OpenWork Cloud provides LLM provider management and cloud automations, but does NOT offer code generation or model access as a subscription service. The available capabilities are:
- LLM provider catalog (list available providers)
- LLM provider management (add, remove, configure providers)
- Cloud automations (scheduled tasks with AI agents)
- Inference gateway (list available models from configured providers)

**Conclusion**: OpenWork Cloud is about managing LLM providers and running cloud automations, not about providing code generation or model access as a service. Users still need to bring their own AI (Ollama, OpenAI, Anthropic, etc.).

### Claude Code (Anthropic)
Claude Code is an AI coding assistant that runs in the terminal. It is NOT a runtime dependency or a service that yoraito-tax calls. It is a development tool used to build yoraito-tax. The yoraito-tax app itself does not depend on Claude Code.

### yoraito-core LLM Module
The `yoraito_core.llm` module (to be created) will provide:
- Auto-detection of available LLMs (Ollama, LM Studio, vLLM, OpenAI, Anthropic)
- Unified interface for all Yoraito tools
- BYOAI support (users bring their own model)
- No dependency on cloud subscriptions or Claude Code
- Works offline with local models (Ollama, LM Studio)

---

## Success Metrics
- 500 GitHub stars in first month
- 50 active users (taxpayers or preparers)
- 5 blog posts / demo videos / community mentions

---

**Yoraito — Open-source finance stack with an AI agent on top.**

## Yoraito Core

Pin `7f1ef75`. Move `storage.py` to `yoraito_core.storage`, `mcp_server.py` to `yoraito_core.mcp`, and tax-year arithmetic to `yoraito_core.period` where it fits. Keep the tax forms and calculations. See `yoraito-core/docs/ADOPTION.md` and `docs/GENERICITY.md`.

## Development

yoraito-core is a private GitHub repository, pinned by commit in `pyproject.toml` and `uv.lock`. Give git access to it,
then:

```bash
uv sync --frozen
uv run pytest -q
```

Every test runs with its own data folder and with no AI model (`tests/conftest.py`). A test that needs a model replaces
`get_llm_call` itself, so results do not depend on what is running on the machine.

## Tax years

The calculators read every figure from `src/yoraito_tax/tax_data.py`, by the return's tax year. Supported: 2025 (as
amended by P.L. 119-21 of 4 July 2025) and 2026. Each value names its source: Rev. Proc. 2024-40, Rev. Proc. 2025-32,
P.L. 119-21, the Internal Revenue Code or the SSA. `yoraito-tax tax-data --validate 2026` checks that the tax at the top
of each bracket matches the figure the revenue procedure prints. A year that is not in the table is refused rather than
calculated with another year's figures. `get_update_instructions()` says how to add a year.
