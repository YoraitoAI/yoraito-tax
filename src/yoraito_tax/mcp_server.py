"""MCP server for yoraito-tax, on yoraito-core's MCP scaffold.

The server carries the Yoraito AI boundary as its instructions (yoraito_core.mcp.server_instructions), marks each tool
read-only or writing (MCP annotations: AI clients ask the user before a write), and logs every call to
~/.yoraito/tax/mcp_tool_calls.jsonl (yoraito-core's hash-chained ToolAudit, through audited()). The functions stay
plain for Python callers and tests; the server gets the audited copies.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from collections.abc import Callable

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from yoraito_core.mcp import ToolAudit, audited, server_instructions

from yoraito_tax.storage import TaxStore
from yoraito_tax.models import Taxpayer, FilingStatus, TaxReturn, ReturnStatus, Document, DocumentType, IncomeItem, Deduction, TaxCredit
from yoraito_tax.calculator import calculate_full_return
from yoraito_tax.parser import parse_pdf, detect_document_type
from yoraito_tax.ai import suggest_deductions, check_compliance, explain_concept, check_missing_documents, suggest_filing_status

WORKFLOW = """\
US individual returns (Form 1040), kept on this computer. Create a taxpayer and a return, then tax_ingest_document
for each W-2, 1099, 1098, SSA-1099 or K-1: values come from the IRS box labels with their quotes; values a model
proposed are listed and count only after tax_review_document. tax_calculate gives the return (the same calculation as
the CLI and web app); tax_generate_forms fills the IRS forms; tax_history lists earlier versions of the return.
tax_ask puts a question to Yoraito AI, which answers from the return's figures and names any number it could not
check; relay its answer as it is. Never supply an amount yourself."""

mcp = MCPServer(name="yoraito-tax", instructions=server_instructions("yoraito-tax: US individual tax returns.", WORKFLOW))

# AI clients use these hints to ask the user before a write. ASK tools may send the return's facts to the configured
# model (redacted if it is not local).
READ = ToolAnnotations(read_only_hint=True, open_world_hint=False)
ASK = ToolAnnotations(read_only_hint=True, open_world_hint=True)
WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False)
AUDIT = ToolAudit(Path(__import__("os").devnull))    # main() points it at the real log; nothing written on import
TOOLS: list[tuple[Callable, ToolAnnotations]] = []


def tool(annotations: ToolAnnotations) -> Callable[[Callable], Callable]:
    def add(fn: Callable) -> Callable:
        TOOLS.append((fn, annotations))
        mcp.tool(name=fn.__name__, annotations=annotations)(audited(AUDIT, fn.__name__)(fn))
        return fn
    return add


@tool(WRITE)
def tax_create_taxpayer(first_name: str, last_name: str, filing_status: str = "single", ssn: str = "",
                        address: str = "", city: str = "", state: str = "", zip_code: str = "") -> str:
    """Create a new taxpayer."""
    store = TaxStore()
    taxpayer = Taxpayer(id=str(uuid.uuid4())[:8], first_name=first_name, last_name=last_name,
                        ssn_encrypted=ssn, address=address, city=city, state=state, zip_code=zip_code,
                        filing_status=filing_status)
    store.save_taxpayer(taxpayer)
    store.close()
    return json.dumps({"id": taxpayer.id, "name": f"{first_name} {last_name}", "filing_status": filing_status}, indent=2)


@tool(WRITE)
def tax_create_return(taxpayer_id: str, year: int, filing_status: str = "") -> str:
    """Create a new tax return for a taxpayer and year."""
    store = TaxStore()
    years = store.conn.execute("SELECT id FROM tax_years WHERE year = ?", [year]).fetchone()
    if years:
        year_id = years[0]
    else:
        year_id = str(uuid.uuid4())[:8]
        store.conn.execute("INSERT INTO tax_years (id, year, status, created_at) VALUES (?, ?, ?, ?)",
                           [year_id, year, "draft", __import__("datetime").datetime.now().isoformat()])
    taxpayer = store.conn.execute("SELECT * FROM taxpayers WHERE id = ?", [taxpayer_id]).fetchone()
    if not taxpayer:
        store.close()
        return json.dumps({"error": "Taxpayer not found"})
    fs = filing_status or store.conn.execute("SELECT filing_status FROM taxpayers WHERE id = ?", [taxpayer_id]).fetchone()[0]
    from yoraito_tax.models import TaxReturn, ReturnStatus
    tax_return = TaxReturn(id=str(uuid.uuid4())[:8], taxpayer_id=taxpayer_id, tax_year_id=year_id,
                           filing_status=fs, status="draft")
    store.save_return(tax_return)
    store.close()
    return json.dumps({"id": tax_return.id, "year": year, "filing_status": fs, "status": "draft"}, indent=2)


@tool(WRITE)
def tax_ingest_document(file_path: str, taxpayer_id: str, year: int, accept_proposals: bool = False) -> str:
    """Upload and parse a tax document (W-2, 1099, 1098, SSA-1099, K-1) from a file path. Values found under the IRS
    box labels are used, each with its quote; values a model or a table proposed are returned under "proposed" and
    are used only when accept_proposals is true or after tax_review_document. The document starts "to review"."""
    store = TaxStore()
    from yoraito_tax.returns import ingest_document
    done = ingest_document(store, file_path, taxpayer_id, year, accept_proposals=accept_proposals)
    store.close()
    return json.dumps({**done, "proposals_used": bool(accept_proposals)}, indent=2, default=str)


@tool(WRITE)
def tax_review_document(doc_id: str, accept: list[str] | None = None, corrections: dict | None = None) -> str:
    """Review a document after a person has checked it: accept proposed values (field names) and correct values
    ({field: value}). Its income, payments and deductions are rebuilt and it is marked reviewed."""
    store = TaxStore()
    from yoraito_tax.returns import review_document
    try:
        done = review_document(store, doc_id, accept or False, corrections or {})
    except ValueError as error:
        store.close()
        return json.dumps({"error": str(error)})
    store.close()
    return json.dumps(done, indent=2, default=str)


@tool(READ)
def tax_calculate(return_id: str, state: str = "") -> str:
    """Calculate tax liability for a return (the same calculation as the CLI and web app: documents' deductions
    included, Schedule A when larger). Optionally include state tax. Lists documents still to review."""
    store = TaxStore()
    from yoraito_tax.returns import calculate_stored_return
    try:
        result = calculate_stored_return(store, return_id, state)
    except ValueError as error:
        store.close()
        return json.dumps({"error": str(error)})
    store.close()
    return json.dumps(result, indent=2, default=str)


@tool(READ)
def tax_deductions(return_id: str) -> str:
    """List and manage deductions for a return."""
    store = TaxStore()
    deductions = store.get_deductions(return_id)
    store.close()
    return json.dumps(deductions, indent=2)


@tool(READ)
def tax_credits(return_id: str) -> str:
    """List and manage credits for a return."""
    store = TaxStore()
    credits = store.get_credits(return_id)
    store.close()
    return json.dumps(credits, indent=2)


@tool(ASK)
def tax_suggest_deductions(return_id: str) -> str:
    """AI suggests potential deductions."""
    store = TaxStore()
    income_items = store.get_income_items(return_id)
    deductions = store.get_deductions(return_id)
    store.close()
    suggestions = suggest_deductions(income_items, deductions)
    return json.dumps({"suggestions": suggestions}, indent=2)


@tool(READ)
def tax_check_compliance(return_id: str) -> str:
    """AI flags audit risks and compliance issues."""
    store = TaxStore()
    income_items = store.get_income_items(return_id)
    deductions = store.get_deductions(return_id)
    credits = store.get_credits(return_id)
    store.close()
    data = {"income_items": income_items, "deductions": deductions, "credits": credits}
    issues = check_compliance(data)
    return json.dumps({"issues": issues}, indent=2)


@tool(ASK)
def tax_ask(return_id: str, question: str) -> str:
    """Ask Yoraito AI about a return. The answer is worded from the return's facts (1040 lines with their sources,
    documents and review status, checks); numbers not found in those facts are listed under unchecked_numbers."""
    store = TaxStore()
    from yoraito_tax.assistant import ask
    try:
        done = ask(store, return_id, question)
    except ValueError as error:
        store.close()
        return json.dumps({"error": str(error)})
    store.close()
    return json.dumps(done, indent=2, default=str)


@tool(ASK)
def tax_explain(concept: str) -> str:
    """AI explains a tax concept in plain English."""
    return json.dumps({"explanation": explain_concept(concept)}, indent=2)


@tool(WRITE)
def tax_generate_forms(return_id: str, output_path: str = "return.pdf") -> str:
    """Generate the return as a PDF: the IRS Form 1040 for the tax year when it is bundled (with its lines in whole
    dollars, where each came from, and what is left to complete by hand), else the summary layout."""
    store = TaxStore()
    try:
        from yoraito_tax.forms import available_years
        from yoraito_tax.report import generate_1040_pdf, official_1040
        if (store.return_year(return_id) or 2025) in available_years():
            from yoraito_tax.safety import output_path as safe_output
            done = official_1040(store, return_id, str(safe_output(output_path, "return.pdf")))
            store.close()
            return json.dumps({"status": "generated", "path": done["path"], "form": "IRS Form 1040",
                               "forms": done["forms"], "lines": done["lines"], "schedules": done["schedules"],
                               "to_complete": done["to_complete"]}, indent=2)
        from yoraito_tax.safety import output_path as safe_output
        path = generate_1040_pdf(store, return_id, str(safe_output(output_path, "return.pdf")))
        store.close()
        return json.dumps({"status": "generated", "path": path, "form": "summary"}, indent=2)
    except Exception as e:
        store.close()
        return json.dumps({"status": "error", "error": str(e)}, indent=2)


@tool(WRITE)
def tax_export(return_id: str, output_path: str = "evidence") -> str:
    """Export evidence pack (JSON/ZIP)."""
    store = TaxStore()
    try:
        from yoraito_tax.report import generate_evidence_pack
        from yoraito_tax.safety import output_path as safe_output
        path = generate_evidence_pack(store, return_id, str(safe_output(output_path, "evidence")))
        store.close()
        return json.dumps({"status": "exported", "path": path}, indent=2)
    except Exception as e:
        store.close()
        return json.dumps({"status": "error", "error": str(e)}, indent=2)


@tool(READ)
def tax_lineage(return_id: str) -> str:
    """Query calculation lineage."""
    store = TaxStore()
    calcs = store.get_calculations(return_id)
    store.close()
    return json.dumps(calcs, indent=2)



@tool(WRITE)
def tax_workpapers(return_id: str) -> str:
    """Build document checklist and workpapers for a return."""
    store = TaxStore()
    income_items = store.get_income_items(return_id)
    docs = store.get_return_documents(return_id)   # this return's only
    from yoraito_tax.workpapers import build_checklist, match_documents_to_checklist, detect_wrong_year_documents, detect_duplicate_documents, save_workpapers
    checklist = build_checklist(return_id, income_items, docs)
    checklist = match_documents_to_checklist(checklist, docs)   # match_documents does not exist
    wrong_year = detect_wrong_year_documents(checklist, docs, 2025)
    duplicates = detect_duplicate_documents(docs)
    save_workpapers(store, return_id, checklist)
    store.close()
    return json.dumps({"checklist": checklist, "wrong_year": wrong_year, "duplicates": duplicates}, indent=2)


@tool(WRITE)
def tax_leadsheet(return_id: str) -> str:
    """Auto-build leadsheet from return data."""
    store = TaxStore()
    income_items = store.get_income_items(return_id)
    deductions = store.get_deductions(return_id)
    credits = store.get_credits(return_id)
    calculations = store.get_calculations(return_id)
    docs = store.get_return_documents(return_id)   # this return's only
    from yoraito_tax.workpapers import auto_build_leadsheet, save_leadsheet
    ls = auto_build_leadsheet(return_id, income_items, deductions, credits, calculations, docs)
    save_leadsheet(store, return_id, ls)
    store.close()
    return json.dumps({"leadsheet": ls}, indent=2)


@tool(READ)
def tax_intake(return_id: str) -> str:
    """AI-assisted intake from prior year return."""
    store = TaxStore()
    docs = store.get_return_documents(return_id)   # this return's only
    from yoraito_tax.intake import read_prior_year_return, build_intake_checklist, get_intake_questions
    prior_info = read_prior_year_return(docs)
    checklist = build_intake_checklist(prior_info, docs)
    questions = get_intake_questions(prior_info, docs)
    store.close()
    return json.dumps({"prior_info": prior_info, "checklist": checklist, "questions": questions}, indent=2)



@tool(WRITE)
def tax_ingest_batch(file_paths: list[str], taxpayer_id: str, year: int) -> str:
    """Ingest multiple tax documents at once."""
    from yoraito_tax.batch_ingest import ingest_batch
    results = ingest_batch(file_paths, taxpayer_id, year)
    return json.dumps({"results": results, "count": len(results)}, indent=2)


@tool(WRITE)
def tax_ingest_directory(directory: str, taxpayer_id: str, year: int) -> str:
    """Ingest all PDF/CSV documents from a directory: the app's inbox or a folder listed in YORAITO_TAX_INGEST_DIRS."""
    from yoraito_tax.safety import authorised_folder
    try:
        folder = authorised_folder(directory)
    except PermissionError as error:
        return json.dumps({"error": str(error)})
    from yoraito_tax.batch_ingest import ingest_from_directory
    results = ingest_from_directory(str(folder), taxpayer_id, year)
    return json.dumps({"results": results, "count": len(results)}, indent=2)



@tool(READ)
def tax_prepare_efile(return_id: str) -> str:
    """Prepare an e-file package for a tax return (validation only, no IRS submission)."""
    from yoraito_tax.efile import prepare_efile_package
    return json.dumps(prepare_efile_package(return_id), indent=2)


@tool(READ)
def tax_validate_efile(return_id: str) -> str:
    """Check if a return is eligible for e-file."""
    from yoraito_tax.efile import validate_efile_eligibility
    return json.dumps(validate_efile_eligibility(return_id), indent=2)


@tool(READ)
def tax_generate_efile_xml(return_id: str) -> str:
    """Generate IRS MeF XML for a return (preparation only)."""
    from yoraito_tax.efile import generate_efile_xml
    return generate_efile_xml(return_id)



@tool(READ)
def tax_check_updates() -> str:
    """Check if tax data needs updating for the current year."""
    from yoraito_tax.tax_data import check_for_updates
    return json.dumps(check_for_updates(), indent=2)


@tool(READ)
def tax_update_instructions() -> str:
    """Get instructions for updating tax data for a new year."""
    from yoraito_tax.tax_data import get_update_instructions
    return get_update_instructions()



@tool(READ)
def tax_bulk_status(year: int = 0) -> str:
    """Every client's return and its stage (needs_documents, to_review, questions, ready, exported), and the
    documents still to review across clients."""
    from yoraito_tax.bulk import client_list, review_queue
    store = TaxStore()
    try:
        out = {"clients": client_list(store, year or None), "review_queue": review_queue(store, year or None)}
    finally:
        store.close()
    return json.dumps(out, indent=2, default=str)


@tool(WRITE)
def tax_bulk_import_clients(path: str, year: int = 2025) -> str:
    """Create clients and their returns from a client list (Excel .xlsx or CSV) in an authorised folder: first and
    last name, SSN, date of birth, filing status, spouse, address, state. Existing clients get their blanks filled."""
    from yoraito_tax.bulk_upload import import_clients, read_client_list
    from yoraito_tax.safety import authorised_folder
    file = Path(path)
    authorised_folder(str(file.parent))
    sheet = read_client_list(file.read_bytes(), file.name)
    store = TaxStore()
    try:
        imported = import_clients(store, sheet["clients"], year)
    finally:
        store.close()
    return json.dumps({"imported": imported, "errors": sheet["errors"]}, indent=2, default=str)


@tool(WRITE)
def tax_bulk_upload(directory: str, year: int = 2025) -> str:
    """Sort every PDF in an authorised folder to its client (by the SSN or name on it) and read it. Files that match
    no client are listed, not guessed."""
    from yoraito_tax.bulk_upload import upload_documents
    from yoraito_tax.safety import authorised_folder
    folder = authorised_folder(directory)
    store = TaxStore()
    try:
        done = upload_documents(store, [(str(f), f.name) for f in sorted(folder.glob("*.pdf"))], year)
    finally:
        store.close()
    return json.dumps(done, indent=2, default=str)


@tool(WRITE)
def tax_send_to_folder(return_ids: list[str], folder: str) -> str:
    """Write each return's IRS forms and tax software files into <folder>/<Client_Year>/; the folder must be inside a
    OneDrive or Google Drive sync folder, the exports folder or an authorised folder. (Sending to Karbon is for the
    person, from the app or the command line.)"""
    from yoraito_tax import destinations
    target = destinations.allowed_folder(folder)
    store = TaxStore()
    try:
        return json.dumps(destinations.send_to_folder(store, return_ids, str(target)), indent=2)
    finally:
        store.close()


@tool(WRITE)
def tax_software_export(return_id: str) -> str:
    """Write a return's data for the firm's tax software into the app's exports folder: the input sheet (every box,
    with the screen it goes on in Lacerte, ProConnect, Drake and UltraTax CS), the source documents PDF, and the
    Form 8949 sales file."""
    from datetime import datetime
    from yoraito_core.paths import app_dir
    from yoraito_tax import software_export as sx
    store = TaxStore()
    try:
        stem = sx.file_stem(sx._client(store, return_id))
        folder = app_dir("tax") / "exports" / f"{stem} for tax software {datetime.now():%Y%m%d-%H%M%S}"
        return json.dumps({"folder": str(folder), "files": sx.write_files(store, return_id, str(folder))}, indent=2)
    finally:
        store.close()


@tool(WRITE)
def tax_prior_year_import(path: str, year: int = 2025) -> str:
    """Read a client's prior-year Form 1040 PDF (in an authorised folder): the client found or created with this
    year's return, blank details filled in, and this year's document checklist made from it."""
    from yoraito_tax.prior_year import import_prior_year
    from yoraito_tax.safety import authorised_folder
    file = Path(path)
    authorised_folder(str(file.parent))
    store = TaxStore()
    try:
        return json.dumps(import_prior_year(store, str(file), year), indent=2, default=str)
    finally:
        store.close()


@tool(READ)
def tax_expected_documents(return_id: str) -> str:
    """The documents last year's return says to expect this year, each received (with the file) or still expected,
    and documents that arrived but were not expected."""
    from yoraito_tax.prior_year import checklist
    store = TaxStore()
    try:
        return json.dumps(checklist(store, return_id), indent=2, default=str)
    finally:
        store.close()


@tool(READ)
def tax_drive_sources() -> str:
    """The OneDrive, Google Drive and synced folders the firm connected, when each was last synced, and how many files
    were read."""
    from yoraito_tax import drives
    store = TaxStore()
    try:
        return json.dumps(drives.sources(store), indent=2, default=str)
    finally:
        store.close()


@tool(WRITE)
def tax_drive_sync(source_id: str = "") -> str:
    """Sync a connected folder (all of them if none is given): new and changed documents are read into their clients'
    returns. Only folders the firm connected in the app or the command line can be synced."""
    from yoraito_tax import drives
    store = TaxStore()
    try:
        ids = [source_id] if source_id else [s["id"] for s in drives.sources(store)]
        return json.dumps([drives.sync_source(store, sid) for sid in ids], indent=2, default=str)
    finally:
        store.close()


@tool(WRITE)
def tax_bulk_export(return_ids: list[str] | None = None, include_evidence: bool = True) -> str:
    """Export the IRS forms (and evidence packs) of ready returns (default: all of them) into a new folder under the
    app's exports folder, with summary.csv. Returns that are not ready are listed as skipped."""
    from datetime import datetime
    from yoraito_core.paths import app_dir
    from yoraito_tax.bulk import bulk_export
    folder = app_dir("tax") / "exports" / datetime.now().strftime("%Y%m%d-%H%M%S")
    store = TaxStore()
    try:
        out = bulk_export(store, return_ids or None, str(folder), include_evidence)
    finally:
        store.close()
    return json.dumps(out, indent=2, default=str)


@tool(READ)
def tax_history(return_id: str, compare_from: str = "", compare_to: str = "") -> str:
    """Earlier versions of a return (snapshots on yoraito-core storage). Give two snapshot ids to see the lines that
    changed between them."""
    store = TaxStore()
    from yoraito_tax.history import compare_versions, return_history
    try:
        if compare_from and compare_to:
            out = {"changes": compare_versions(store, return_id, compare_from, compare_to)}
        else:
            out = {"versions": return_history(store, return_id)}
    finally:
        store.close()
    return json.dumps(out, indent=2, default=str)


def register(target, context) -> None:
    """yoraito-mcp pack: the same tax tools on the shared server, audited there; the workflow as a skill."""
    from importlib import resources
    for fn, annotations in TOOLS:
        target.tool(name=fn.__name__, annotations=annotations)(fn)
    skill = Path(__file__).resolve().parents[2] / "skills" / "yoraito-tax.md"
    target.skill(skill if skill.is_file() else resources.files("yoraito_tax") / "skills" / "yoraito-tax.md")


def main():
    from yoraito_core.mcp import serve_stdio
    from yoraito_core.paths import app_dir
    AUDIT.path = app_dir("tax") / "mcp_tool_calls.jsonl"
    serve_stdio(mcp)


if __name__ == "__main__":
    main()
