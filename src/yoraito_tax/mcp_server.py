"""MCP server for yoraito-tax."""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

from yoraito_tax.storage import TaxStore
from yoraito_tax.models import Taxpayer, FilingStatus, TaxReturn, ReturnStatus, Document, DocumentType, IncomeItem, Deduction, TaxCredit
from yoraito_tax.calculator import calculate_full_return
from yoraito_tax.parser import parse_pdf, detect_document_type
from yoraito_tax.ai import suggest_deductions, check_compliance, explain_concept, check_missing_documents, suggest_filing_status

mcp = MCPServer("yoraito-tax")


@mcp.tool()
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


@mcp.tool()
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
    fs = filing_status or taxpayer[7]
    from yoraito_tax.models import TaxReturn, ReturnStatus
    tax_return = TaxReturn(id=str(uuid.uuid4())[:8], taxpayer_id=taxpayer_id, tax_year_id=year_id,
                           filing_status=fs, status="draft")
    store.save_return(tax_return)
    store.close()
    return json.dumps({"id": tax_return.id, "year": year, "filing_status": fs, "status": "draft"}, indent=2)


@mcp.tool()
def tax_ingest_document(file_path: str, taxpayer_id: str, year: int, accept_proposals: bool = False) -> str:
    """Upload and parse a tax document (W-2, 1099, etc.) from a PDF or file path. Values found under the IRS box
    labels are used; values a model or a table proposed are returned under "proposed" with their quotes and are used
    only when accept_proposals is true (after a person has checked them)."""
    store = TaxStore()
    taxpayer = store.conn.execute("SELECT first_name, last_name FROM taxpayers WHERE id = ?", [taxpayer_id]).fetchone()
    names = [f"{taxpayer[0]} {taxpayer[1]}", taxpayer[1]] if taxpayer else None
    doc_type, data = parse_pdf(file_path, names=names)
    years = store.conn.execute("SELECT id FROM tax_years WHERE year = ?", [year]).fetchone()
    if years:
        year_id = years[0]
    else:
        year_id = str(uuid.uuid4())[:8]
        store.conn.execute("INSERT INTO tax_years (id, year, status, created_at) VALUES (?, ?, ?, ?)",
                           [year_id, year, "draft", __import__("datetime").datetime.now().isoformat()])
    from yoraito_tax.models import Document
    doc = Document(id=str(uuid.uuid4())[:8], taxpayer_id=taxpayer_id, tax_year_id=year_id,
                   type=doc_type, file_path=file_path, extracted_data=data)
    store.save_document(doc)

    # Create income items from extracted data
    returns = store.conn.execute("SELECT id FROM tax_returns WHERE taxpayer_id = ? AND tax_year_id = ?",
                                 [taxpayer_id, year_id]).fetchone()
    if returns:
        from yoraito_tax.ingest import items_from_document
        for item in items_from_document(data, returns[0], doc.id, accept_proposals=accept_proposals):
            store.save_income_item(item)
        from yoraito_tax.ingest import deductions_from_document
        for deduction in deductions_from_document(data, returns[0], doc.id):
            store.save_deduction(deduction)

    store.close()
    return json.dumps({"doc_id": doc.id, "type": doc.type.value, "extracted": data,
                       "proposed": data.get("_proposed", {}), "proposals_used": bool(accept_proposals)}, indent=2)


@mcp.tool()
def tax_calculate(return_id: str, state: str = "") -> str:
    """Calculate tax liability for a return. Optionally include state tax."""
    store = TaxStore()
    ret = store.conn.execute("SELECT * FROM tax_returns WHERE id = ?", [return_id]).fetchone()
    if not ret:
        store.close()
        return json.dumps({"error": "Return not found"})
    ret_cols = [d[0] for d in store.conn.description]
    ret_data = dict(zip(ret_cols, ret))
    income_items = store.get_income_items(return_id)
    deductions = store.get_deductions(return_id)
    credits = store.get_credits(return_id)
    tax_year = store.return_year(return_id) or 2025
    store.close()

    try:
        result = calculate_full_return(
            filing_status=ret_data["filing_status"],
            income_items=income_items,
            deductions_list=deductions,
            credits_list=credits,
            use_standard=True,
            state=state,
            tax_year=tax_year,
        )
    except ValueError as error:
        return json.dumps({"error": str(error)})
    return json.dumps(result, indent=2)


@mcp.tool()
def tax_deductions(return_id: str) -> str:
    """List and manage deductions for a return."""
    store = TaxStore()
    deductions = store.get_deductions(return_id)
    store.close()
    return json.dumps(deductions, indent=2)


@mcp.tool()
def tax_credits(return_id: str) -> str:
    """List and manage credits for a return."""
    store = TaxStore()
    credits = store.get_credits(return_id)
    store.close()
    return json.dumps(credits, indent=2)


@mcp.tool()
def tax_suggest_deductions(return_id: str) -> str:
    """AI suggests potential deductions."""
    store = TaxStore()
    income_items = store.get_income_items(return_id)
    deductions = store.get_deductions(return_id)
    store.close()
    suggestions = suggest_deductions(income_items, deductions)
    return json.dumps({"suggestions": suggestions}, indent=2)


@mcp.tool()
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


@mcp.tool()
def tax_explain(concept: str) -> str:
    """AI explains a tax concept in plain English."""
    return json.dumps({"explanation": explain_concept(concept)}, indent=2)


@mcp.tool()
def tax_generate_forms(return_id: str, output_path: str = "return.pdf") -> str:
    """Generate the return as a PDF: the IRS Form 1040 for the tax year when it is bundled (with its lines in whole
    dollars, where each came from, and what is left to complete by hand), else the summary layout."""
    store = TaxStore()
    try:
        from yoraito_tax.forms import available_years
        from yoraito_tax.report import generate_1040_pdf, official_1040
        if (store.return_year(return_id) or 2025) in available_years():
            done = official_1040(store, return_id, output_path)
            store.close()
            return json.dumps({"status": "generated", "path": done["path"], "form": "IRS Form 1040",
                               "forms": done["forms"], "lines": done["lines"], "schedules": done["schedules"],
                               "to_complete": done["to_complete"]}, indent=2)
        path = generate_1040_pdf(store, return_id, output_path)
        store.close()
        return json.dumps({"status": "generated", "path": path, "form": "summary"}, indent=2)
    except Exception as e:
        store.close()
        return json.dumps({"status": "error", "error": str(e)}, indent=2)


@mcp.tool()
def tax_export(return_id: str, output_path: str = "evidence") -> str:
    """Export evidence pack (JSON/ZIP)."""
    store = TaxStore()
    try:
        from yoraito_tax.report import generate_evidence_pack
        path = generate_evidence_pack(store, return_id, output_path)
        store.close()
        return json.dumps({"status": "exported", "path": path}, indent=2)
    except Exception as e:
        store.close()
        return json.dumps({"status": "error", "error": str(e)}, indent=2)


@mcp.tool()
def tax_lineage(return_id: str) -> str:
    """Query calculation lineage."""
    store = TaxStore()
    calcs = store.get_calculations(return_id)
    store.close()
    return json.dumps(calcs, indent=2)



@mcp.tool()
def tax_workpapers(return_id: str) -> str:
    """Build document checklist and workpapers for a return."""
    store = TaxStore()
    income_items = store.get_income_items(return_id)
    documents = store.conn.execute("SELECT * FROM documents").fetchall()
    doc_cols = [d[0] for d in store.conn.description]
    docs = [dict(zip(doc_cols, r)) for r in documents]
    for d in docs:
        if isinstance(d.get("extracted_data"), str):
            try:
                d["extracted_data"] = json.loads(d["extracted_data"])
            except Exception:
                pass
    from yoraito_tax.workpapers import build_checklist, match_documents, detect_wrong_year_documents, detect_duplicate_documents, save_workpapers
    checklist = build_checklist(return_id, income_items, docs)
    checklist = match_documents(checklist, docs)
    wrong_year = detect_wrong_year_documents(checklist, docs, 2025)
    duplicates = detect_duplicate_documents(docs)
    save_workpapers(store, return_id, checklist)
    store.close()
    return json.dumps({"checklist": checklist, "wrong_year": wrong_year, "duplicates": duplicates}, indent=2)


@mcp.tool()
def tax_leadsheet(return_id: str) -> str:
    """Auto-build leadsheet from return data."""
    store = TaxStore()
    income_items = store.get_income_items(return_id)
    deductions = store.get_deductions(return_id)
    credits = store.get_credits(return_id)
    calculations = store.get_calculations(return_id)
    documents = store.conn.execute("SELECT * FROM documents").fetchall()
    doc_cols = [d[0] for d in store.conn.description]
    docs = [dict(zip(doc_cols, r)) for r in documents]
    for d in docs:
        if isinstance(d.get("extracted_data"), str):
            try:
                d["extracted_data"] = json.loads(d["extracted_data"])
            except Exception:
                pass
    from yoraito_tax.workpapers import auto_build_leadsheet, save_leadsheet
    ls = auto_build_leadsheet(return_id, income_items, deductions, credits, calculations, docs)
    save_leadsheet(store, return_id, ls)
    store.close()
    return json.dumps({"leadsheet": ls}, indent=2)


@mcp.tool()
def tax_intake(return_id: str) -> str:
    """AI-assisted intake from prior year return."""
    store = TaxStore()
    documents = store.conn.execute("SELECT * FROM documents").fetchall()
    doc_cols = [d[0] for d in store.conn.description]
    docs = [dict(zip(doc_cols, r)) for r in documents]
    for d in docs:
        if isinstance(d.get("extracted_data"), str):
            try:
                d["extracted_data"] = json.loads(d["extracted_data"])
            except Exception:
                pass
    from yoraito_tax.intake import read_prior_year_return, build_intake_checklist, get_intake_questions
    prior_info = read_prior_year_return(docs)
    checklist = build_intake_checklist(prior_info, docs)
    questions = get_intake_questions(prior_info, docs)
    store.close()
    return json.dumps({"prior_info": prior_info, "checklist": checklist, "questions": questions}, indent=2)



@mcp.tool()
def tax_ingest_batch(file_paths: list[str], taxpayer_id: str, year: int) -> str:
    """Ingest multiple tax documents at once."""
    from yoraito_tax.batch_ingest import ingest_batch
    results = ingest_batch(file_paths, taxpayer_id, year)
    return json.dumps({"results": results, "count": len(results)}, indent=2)


@mcp.tool()
def tax_ingest_directory(directory: str, taxpayer_id: str, year: int) -> str:
    """Ingest all PDF/CSV documents from a directory."""
    from yoraito_tax.batch_ingest import ingest_from_directory
    results = ingest_from_directory(directory, taxpayer_id, year)
    return json.dumps({"results": results, "count": len(results)}, indent=2)



@mcp.tool()
def tax_prepare_efile(return_id: str) -> str:
    """Prepare an e-file package for a tax return (validation only, no IRS submission)."""
    from yoraito_tax.efile import prepare_efile_package
    return json.dumps(prepare_efile_package(return_id), indent=2)


@mcp.tool()
def tax_validate_efile(return_id: str) -> str:
    """Check if a return is eligible for e-file."""
    from yoraito_tax.efile import validate_efile_eligibility
    return json.dumps(validate_efile_eligibility(return_id), indent=2)


@mcp.tool()
def tax_generate_efile_xml(return_id: str) -> str:
    """Generate IRS MeF XML for a return (preparation only)."""
    from yoraito_tax.efile import generate_efile_xml
    return generate_efile_xml(return_id)



@mcp.tool()
def tax_check_updates() -> str:
    """Check if tax data needs updating for the current year."""
    from yoraito_tax.tax_data import check_for_updates
    return json.dumps(check_for_updates(), indent=2)


@mcp.tool()
def tax_update_instructions() -> str:
    """Get instructions for updating tax data for a new year."""
    from yoraito_tax.tax_data import get_update_instructions
    return get_update_instructions()



def main():
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
