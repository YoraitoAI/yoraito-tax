# yoraito-tax

Local-first US individual tax preparation. It reads the client's documents, prepares Form 1040 and the
schedules the return needs, shows where every figure came from, and builds the official IRS forms for
review. Nothing is filed and nothing is sent to a cloud service.

**Status: alpha.** Use it to prepare and check a return, not to file one. Every figure must be
reviewed against the source documents and the IRS instructions before it is used.

## What it does

- **Documents:** W-2, 1099-INT, 1099-DIV, 1099-NEC, 1099-MISC, 1099-G, 1099-R, 1099-B, 1098,
  1098-E, 1098-T, SSA-1099 and Schedule K-1. Each box is read with the words it was found under and
  the page. A correction is kept with the document and the return is recalculated.
- **Scans and unreadable PDFs:** a page whose text cannot be read is read from its image with Tesseract
  OCR, on this computer. The Windows installer ships Tesseract; from source, install it yourself (or set
  `YORAITO_TESSERACT` to its path, or `none` to turn OCR off). A value read this way is a proposal and counts
  only once a person accepts it.
- **Form 1040 and schedules:** Schedules 1, 2, 3, A, B, C, D, E, SE and 1-A, plus Forms 8812, 8863,
  8880, 8949, 8959, 8960, 8962, 6251 and 8995.
- **Evidence:** every Form 1040 line links to its source document or calculation. The evidence pack
  is a ZIP with the documents, the extracted values and quotes, the calculation and the lineage.
- **Bulk work:** import a client list, upload a season of documents, sort them by SSN or name, and
  track each client's stage. Prior-year returns become a document checklist.
- **Connected folders:** read new PDFs from a local OneDrive or Google Drive folder, or from the
  provider's API with a firm-owned app registration.
- **States:** state tax is calculated. State returns are not filled.
- **AI, optional:** an AI can suggest deductions, flag risks and explain a line. Code calculates
  every number. A proposal is shown with its quote and does not count until a person accepts it.
- **MCP:** tax tools for Claude, Cursor and other MCP clients.

## What it does not do

- **No e-file.** Filing needs an EFIN, a Software ID and IRS testing. The app fills the forms; you
  review and file them yourself.
- **No state forms.** State tax is calculated, but part-year and non-resident returns are not
  handled.
- **Tax years:** 2025 is complete. 2026 uses the federal 2026 tables; state figures carry over from
  2025 and are marked as estimates. 2027 federal figures (Rev. Proc. 2026-35) are in for planning;
  IRS forms are filled for 2025 only.
- **New tax years:** `yoraito-tax tax-data --update --write` reads the next year's figures from the IRS
  revenue procedures and writes them with a report of where each came from; a weekly workflow opens a
  pull request when the IRS publishes. See `src/yoraito_tax/rules_update.py`.
- **New IRS forms:** `yoraito-tax tax-data --carry-forms YEAR` carries each form's field map to the new
  year's PDFs by printed line number and refuses any form whose wording changed (see
  `src/yoraito_tax/form_carry.py`); `--fetch-forms YEAR` first downloads the ones not yet bundled, and the
  weekly workflow runs it and opens a pull request when a form carries. 2026: Form 1040, Schedules 1, 1-A, 2,
  3, 8812, B, C, D, E, SE and Forms 6251, 8863, 8880, 8959, 8960, 8962 are bundled (renumbered forms mapped by
  hand). Schedule A and Forms 8949 and 8995 are still only IRS drafts, so a 2026 return that needs one gets
  the summary PDF until the final forms appear.
- **State tax:** 2025 and 2026 figures for every state and DC; each result says whether its figures were
  checked against the state's own publication ("verified") or are an estimate.
- **Not handled:** business returns (1065, 1120, 1120-S), amended returns, the foreign tax credit and
  depreciation schedules (Form 4562).

## Install and run

### Windows desktop app

Download the installer from the release page. It installs for the current user, needs no
administrator rights, and keeps data under `%USERPROFILE%\.yoraito\tax`. The installer is unsigned,
so Windows may show a one-time SmartScreen warning: **More info**, then **Run anyway**.

### Building the installer

`desktop/fetch_tesseract.py` puts Tesseract OCR in `desktop/stage/tesseract/` first (it downloads the pinned
UB Mannheim build, checks its SHA-256 and unpacks it with 7-Zip, or copies from `--from-dir` an install of the
same version). It then removes the build's debug sections with GNU strip (about 100 MB that Tesseract never
uses at run time); this needs a 64-bit Windows strip from MinGW-w64, MSYS2 or Strawberry Perl, found on `PATH`
or in their usual folders, or given with `--strip`. Then `desktop/build_desktop.py` builds the installer. The
release workflow runs both. The licences of everything shipped with Tesseract are in
`desktop/packaging/tesseract/`.

### From source

You need Python 3.12 and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run yoraito-tax web
```

The app opens at `http://127.0.0.1:17845`. The first time, it creates a key for this computer in the
operating system's keychain and signs you in. Another program, or another computer on the network,
cannot use the app without that key. To use another port:

```bash
uv run yoraito-tax web --port 18000
```

The sample clients in [`examples/`](examples/README.md) are a good first run: two fictional clients
with the documents and the returns they should produce.

## Where the data lives

Tax data stays under `%USERPROFILE%\.yoraito\tax` (or `~/.yoraito/tax`), apart from the installed
app. SSNs are encrypted at rest; the key is in the operating system's keychain. Tokens for connected
folders are in the keychain, never in the database. The app has no telemetry and no cloud
dependency; an AI is used only when you configure one.

## Tests

```bash
uv sync --group dev
uv run pytest -q
```

Every test runs with its own data folder and with no AI model. A test that needs a model replaces the
model call itself, so results do not depend on what is running on the machine.

## Documentation

- [User guide](docs/USER_GUIDE.md): a return, bulk work, prior-year import, connected folders, MCP,
  states and what is not covered.
- [Examples](examples/README.md): sample documents and the returns they should produce.

## MCP server in the desktop install

The Windows installer also ships `yoraito-tax-mcp.exe` at
`%LOCALAPPDATA%\Programs\Yoraito Tax\resources\mcp\yoraito-tax-mcp.exe`. The release page carries the same
binary and its SHA-256. Add it as a local stdio MCP server.

It reads and writes the same `~/.yoraito/tax` data as the app. The Claude suite serves the
same tools through `yoraito-mcp`; this standalone binary is for YoraitoWork, Cursor and other
MCP clients.

## License

AGPL-3.0-only. See [LICENSE](LICENSE).

## Disclaimer

This tool assists with tax preparation. It is not a tax preparer, it does not provide tax advice,
and it does not file a return. You are responsible for every figure and for filing the return.
