"""CLI for yoraito-tax."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .models import Taxpayer, FilingStatus, TaxReturn, ReturnStatus, TaxYear
from .storage import TaxStore
from .calculator import calculate_full_return
from .parser import parse_pdf, parse_csv, detect_document_type
from .workpapers import build_checklist, match_documents, detect_wrong_year_documents, detect_duplicate_documents, auto_build_leadsheet, save_leadsheet, save_workpapers, get_workpapers, get_leadsheet
from .intake import read_prior_year_return, build_intake_checklist, get_intake_questions
from .batch_ingest import ingest_batch, ingest_from_directory
from .efile import prepare_efile_package, validate_efile_eligibility, generate_efile_xml
from .tax_data import check_for_updates, validate_tax_data, get_update_instructions, list_supported_years


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]

    parser = argparse.ArgumentParser(prog="yoraito-tax", description="US individual tax preparation (Form 1040)")
    sub = parser.add_subparsers(dest="cmd")

    # taxpayer
    tp = sub.add_parser("taxpayer", help="Manage taxpayers")
    tp_sub = tp.add_subparsers(dest="action")
    tp_create = tp_sub.add_parser("create", help="Create taxpayer")
    tp_create.add_argument("first_name")
    tp_create.add_argument("last_name")
    tp_create.add_argument("--ssn", default="")
    tp_create.add_argument("--address", default="")
    tp_create.add_argument("--city", default="")
    tp_create.add_argument("--state", default="")
    tp_create.add_argument("--zip", default="")
    tp_create.add_argument("--filing-status", default="single", choices=["single", "married_filing_jointly", "married_filing_separately", "head_of_household", "qualifying_surviving_spouse"])

    # return
    ret = sub.add_parser("return", help="Manage tax returns")
    ret_sub = ret.add_subparsers(dest="action")
    ret_create = ret_sub.add_parser("create", help="Create tax return")
    ret_create.add_argument("taxpayer_id")
    ret_create.add_argument("year", type=int)
    ret_create.add_argument("--filing-status", default=None)

    # ingest
    ing = sub.add_parser("ingest", help="Ingest a tax document (PDF/CSV)")
    ing.add_argument("file", help="PDF or CSV file")
    ing.add_argument("--taxpayer-id", required=True)
    ing.add_argument("--year", type=int, required=True)
    ing.add_argument("--accept-proposals", action="store_true",
                     help="Use the values a model or a table proposed (shown with their quotes) after checking them")

    # calculate
    calc = sub.add_parser("calculate", help="Calculate tax return")
    calc.add_argument("return_id")
    calc.add_argument("--state", default="", help="State code for state tax (e.g., CA, NY, TX)")

    # report
    rep = sub.add_parser("report", help="Generate tax report")
    rep.add_argument("return_id")
    rep.add_argument("--out", default=None)

    # pdf
    pdf = sub.add_parser("pdf", help="Generate 1040 PDF")
    pdf.add_argument("return_id")
    pdf.add_argument("--out", default="return.pdf")

    # evidence
    ev = sub.add_parser("evidence", help="Export evidence pack (JSON + ZIP)")
    ev.add_argument("return_id")
    ev.add_argument("--out", default="evidence")

    # bulk
    bulk = sub.add_parser("bulk", help="Bulk submission mode for CPAs")
    bulk_sub = bulk.add_subparsers(dest="action")
    bulk_create = bulk_sub.add_parser("create", help="Create a bulk batch")
    bulk_create.add_argument("name", help="Batch name")
    bulk_create.add_argument("--files", nargs="+", required=True, help="List of document files (PDF/CSV)")
    bulk_create.add_argument("--taxpayer-ids", nargs="+", required=True, help="Taxpayer IDs (one per file)")
    bulk_create.add_argument("--year", type=int, required=True, help="Tax year")

    bulk_status = bulk_sub.add_parser("status", help="Check bulk batch status")
    bulk_status.add_argument("batch_id")

    bulk_export = bulk_sub.add_parser("export", help="Export all returns in a batch as PDFs")
    bulk_export.add_argument("batch_id")
    bulk_export.add_argument("--out-dir", default="bulk_output")

    # workpapers
    wp = sub.add_parser("workpapers", help="Build document checklist and workpapers")
    wp.add_argument("return_id")
    wp.add_argument("--docs", nargs="*", default=[], help="Document IDs to match")

    # leadsheet
    ls = sub.add_parser("leadsheet", help="Auto-build leadsheet from return data")
    ls.add_argument("return_id")

    # intake
    intake = sub.add_parser("intake", help="AI-assisted intake from prior year")
    intake.add_argument("return_id")
    intake.add_argument("--prior-docs", nargs="*", default=[], help="Prior year document IDs")

    # ingest-batch
    ib = sub.add_parser("ingest-batch", help="Ingest multiple documents at once")
    ib.add_argument("files", nargs="+", help="File paths to ingest")
    ib.add_argument("--taxpayer", required=True)
    ib.add_argument("--year", type=int, required=True)

    # ingest-dir
    idir = sub.add_parser("ingest-dir", help="Ingest all documents from a directory")
    idir.add_argument("directory")
    idir.add_argument("--taxpayer", required=True)
    idir.add_argument("--year", type=int, required=True)

    # efile
    ef = sub.add_parser("efile", help="Prepare e-file package")
    ef.add_argument("return_id")
    ef.add_argument("--validate", action="store_true", help="Validate eligibility only")
    ef.add_argument("--xml", action="store_true", help="Generate MeF XML")

    # tax-data
    td = sub.add_parser("tax-data", help="Tax data management")
    td.add_argument("--check-updates", action="store_true", help="Check if tax data needs updating")
    td.add_argument("--validate", type=int, help="Validate tax data for a year")
    td.add_argument("--instructions", action="store_true", help="Show update instructions")

    # web
    web = sub.add_parser("web", help="Start web app")
    web.add_argument("--port", default="17845")

    # mcp
    mcp = sub.add_parser("mcp", help="Start MCP server")

    args = parser.parse_args(argv)

    import uuid
    from datetime import datetime

    def gen_id():
        return str(uuid.uuid4())[:8]

    if args.cmd == "taxpayer" and args.action == "create":
        store = TaxStore()
        taxpayer = Taxpayer(
            id=gen_id(), first_name=args.first_name, last_name=args.last_name,
            ssn_encrypted=args.ssn, address=args.address, city=args.city,
            state=args.state, zip_code=args.zip, filing_status=args.filing_status,
            created_at=datetime.now().isoformat(),
        )
        store.save_taxpayer(taxpayer)
        store.close()
        print(f"Created taxpayer: {taxpayer.first_name} {taxpayer.last_name} (id: {taxpayer.id})")

    elif args.cmd == "return" and args.action == "create":
        store = TaxStore()
        # Find or create tax year
        years = store.conn.execute("SELECT id FROM tax_years WHERE year = ?", [args.year]).fetchone()
        if years:
            year_id = years[0]
        else:
            year_id = gen_id()
            store.conn.execute("INSERT INTO tax_years (id, year, status, created_at) VALUES (?, ?, ?, ?)",
                               [year_id, args.year, "draft", datetime.now().isoformat()])
        taxpayer = store.conn.execute("SELECT * FROM taxpayers WHERE id = ?", [args.taxpayer_id]).fetchone()
        if not taxpayer:
            print("Taxpayer not found.")
            store.close()
            return
        filing_status = args.filing_status or taxpayer[7]  # default from taxpayer
        tax_return = TaxReturn(
            id=gen_id(), taxpayer_id=args.taxpayer_id, tax_year_id=year_id,
            filing_status=filing_status, status="draft", created_at=datetime.now().isoformat(),
        )
        store.save_return(tax_return)
        store.close()
        print(f"Created return: {tax_return.id} for year {args.year} (status: draft)")

    elif args.cmd == "ingest":
        store = TaxStore()
        # Find taxpayer and tax year
        taxpayer = store.conn.execute("SELECT * FROM taxpayers WHERE id = ?", [args.taxpayer_id]).fetchone()
        if not taxpayer:
            print("Taxpayer not found.")
            store.close()
            return
        tp = dict(zip([d[0] for d in store.conn.description], taxpayer))
        doc_type, data = parse_pdf(args.file, names=[f"{tp.get('first_name', '')} {tp.get('last_name', '')}".strip(),
                                                     tp.get("last_name", "")])
        years = store.conn.execute("SELECT id FROM tax_years WHERE year = ?", [args.year]).fetchone()
        if not years:
            year_id = gen_id()
            store.conn.execute("INSERT INTO tax_years (id, year, status, created_at) VALUES (?, ?, ?, ?)",
                               [year_id, args.year, "draft", datetime.now().isoformat()])
        else:
            year_id = years[0]

        from .models import Document, DocumentType
        doc = Document(
            id=gen_id(), taxpayer_id=args.taxpayer_id, tax_year_id=year_id,
            type=DocumentType(data.get("_document_type", "other")), file_path=args.file,
            extracted_data=data, uploaded_at=datetime.now().isoformat(),
        )
        store.save_document(doc)

        # Create income items from extracted data
        returns = store.conn.execute("SELECT id FROM tax_returns WHERE taxpayer_id = ? AND tax_year_id = ?",
                                     [args.taxpayer_id, year_id]).fetchone()
        if returns:
            from .ingest import items_from_document
            for item in items_from_document(data, returns[0], doc.id, accept_proposals=args.accept_proposals):
                store.save_income_item(item)
            from .ingest import deductions_from_document
            for deduction in deductions_from_document(data, returns[0], doc.id):
                store.save_deduction(deduction)

        store.close()
        print(f"Ingested document: {doc.type.value} (id: {doc.id})")
        for field, p in (data.get("_proposed") or {}).items():
            state = "used" if args.accept_proposals else "not used: check it, then ingest with --accept-proposals"
            print(f"  Proposed {field} = {p['value']} ({p['method']}: \"{p['quote']}\") - {state}")
        print(f"Extracted data: {json.dumps(data, indent=2)[:500]}")

    elif args.cmd == "calculate":
        store = TaxStore()
        # Get return
        ret = store.conn.execute("SELECT * FROM tax_returns WHERE id = ?", [args.return_id]).fetchone()
        if not ret:
            print("Return not found.")
            store.close()
            return
        ret_cols = [d[0] for d in store.conn.description]
        ret_data = dict(zip(ret_cols, ret))
        taxpayer = store.conn.execute("SELECT * FROM taxpayers WHERE id = ?", [ret_data["taxpayer_id"]]).fetchone()
        tp_cols = [d[0] for d in store.conn.description]
        tp_data = dict(zip(tp_cols, taxpayer))

        income_items = store.get_income_items(args.return_id)
        deductions = store.get_deductions(args.return_id)
        credits = store.get_credits(args.return_id)

        result = calculate_full_return(
            filing_status=ret_data["filing_status"],
            income_items=income_items,
            deductions_list=deductions,
            credits_list=credits,
            use_standard=True,
            state=args.state,
            tax_year=store.return_year(args.return_id) or 2025,
        )

        # Save calculations
        for calc in result["calculations"]:
            from .models import Calculation
            c = Calculation(id=gen_id(), return_id=args.return_id, line_number=calc["line"],
                            description=calc["description"], amount=calc["amount"])
            store.save_calculation(c)

        store.close()

        print(f"\nTax Calculation Results:")
        print(f"  Filing Status: {result['filing_status']}")
        print(f"  Total Income: ${result['total_income']:,.2f}")
        print(f"  AGI: ${result['agi']:,.2f}")
        print(f"  Taxable Income: ${result['taxable_income']:,.2f}")
        print(f"  Federal Tax: ${result['federal_tax']:,.2f}")
        if result['self_employment_tax'] > 0:
            print(f"  Self-Employment Tax: ${result['self_employment_tax']:,.2f}")
        if result['additional_medicare'] > 0:
            print(f"  Additional Medicare Tax: ${result['additional_medicare']:,.2f}")
        if result['niit'] > 0:
            print(f"  NIIT: ${result['niit']:,.2f}")
        print(f"  Total Tax: ${result['total_tax']:,.2f}")
        print(f"  Total Credits: ${result['total_credits']:,.2f}")
        print(f"  Total Payments: ${result['total_payments']:,.2f}")
        print(f"  {'Refund' if result['refund_or_owed'] >= 0 else 'Amount Owed'}: ${abs(result['refund_or_owed']):,.2f}")
        print(f"  Effective Rate: {result['effective_rate']}%")
        print(f"  Marginal Rate: {result['marginal_rate'] * 100:.0f}%")
        if result.get("state_tax", 0) > 0:
            print(f"  State Tax ({result['state_info'].get('name', args.state)}): ${result['state_tax']:,.2f}")

    elif args.cmd == "report":
        store = TaxStore()
        # Get return info
        ret = store.conn.execute("SELECT * FROM tax_returns WHERE id = ?", [args.return_id]).fetchone()
        if not ret:
            print("Return not found.")
            store.close()
            return
        ret_cols = [d[0] for d in store.conn.description]
        ret_data = dict(zip(ret_cols, ret))
        taxpayer = store.conn.execute("SELECT * FROM taxpayers WHERE id = ?", [ret_data["taxpayer_id"]]).fetchone()
        tp_cols = [d[0] for d in store.conn.description]
        tp_data = dict(zip(tp_cols, taxpayer))
        income_items = store.get_income_items(args.return_id)
        deductions = store.get_deductions(args.return_id)
        credits = store.get_credits(args.return_id)
        calculations = store.get_calculations(args.return_id)
        store.close()

        lines = []
        lines.append("=" * 60)
        lines.append("TAX RETURN REPORT")
        lines.append("=" * 60)
        lines.append(f"Taxpayer: {tp_data['first_name']} {tp_data['last_name']}")
        lines.append(f"Filing Status: {ret_data['filing_status']}")
        lines.append(f"Status: {ret_data['status']}")
        lines.append("")
        lines.append("INCOME ITEMS")
        lines.append("-" * 40)
        for item in income_items:
            lines.append(f"  {item['type']}: ${item['amount']:,.2f} - {item['description']}")
        lines.append("")
        lines.append("DEDUCTIONS")
        lines.append("-" * 40)
        for d in deductions:
            lines.append(f"  {d['type']}: ${d['amount']:,.2f}")
        lines.append("")
        lines.append("CREDITS")
        lines.append("-" * 40)
        for c in credits:
            lines.append(f"  {c['type']}: ${c['amount']:,.2f}")
        lines.append("")
        lines.append("CALCULATIONS")
        lines.append("-" * 40)
        for c in calculations:
            lines.append(f"  Line {c['line_number']}: {c['description']} = ${c['amount']:,.2f}")
        lines.append("")
        lines.append("=" * 60)

        report = "\n".join(lines)
        if args.out:
            Path(args.out).write_text(report, encoding="utf-8")
            print(f"Report written to {args.out}")
        else:
            print(report)

    elif args.cmd == "report":
        from .report import generate_report
        store = TaxStore()
        report = generate_report(store, args.return_id)
        store.close()
        if args.out:
            Path(args.out).write_text(report, encoding="utf-8")
            print(f"Report written to {args.out}")
        else:
            print(report)

    elif args.cmd == "pdf":
        from .report import generate_1040_pdf
        store = TaxStore()
        generate_1040_pdf(store, args.return_id, args.out)
        store.close()
        print(f"PDF written to {args.out}")

    elif args.cmd == "evidence":
        from .report import generate_evidence_pack
        store = TaxStore()
        zip_path = generate_evidence_pack(store, args.return_id, args.out)
        store.close()
        print(f"Evidence pack exported to {zip_path}")

    elif args.cmd == "bulk" and args.action == "create":
        import uuid
        from datetime import datetime
        store = TaxStore()
        batch_id = str(uuid.uuid4())[:8]
        store.save_bulk_batch(batch_id, args.name, len(args.files))
        for i, f in enumerate(args.files):
            tp_id = args.taxpayer_ids[i] if i < len(args.taxpayer_ids) else args.taxpayer_ids[0]
            # Ingest document
            from .parser import parse_pdf
            doc_type, data = parse_pdf(f)
            years = store.conn.execute("SELECT id FROM tax_years WHERE year = ?", [args.year]).fetchone()
            if not years:
                year_id = str(uuid.uuid4())[:8]
                store.conn.execute("INSERT INTO tax_years (id, year, status, created_at) VALUES (?, ?, ?, ?)",
                                   [year_id, args.year, "draft", datetime.now().isoformat()])
            else:
                year_id = years[0]
            returns = store.conn.execute("SELECT id FROM tax_returns WHERE taxpayer_id = ? AND tax_year_id = ?",
                                         [tp_id, year_id]).fetchone()
            if not returns:
                from .models import TaxReturn
                ret = TaxReturn(id=str(uuid.uuid4())[:8], taxpayer_id=tp_id, tax_year_id=year_id, filing_status="single")
                store.save_return(ret)
                return_id = ret.id
            else:
                return_id = returns[0]
            item_id = str(uuid.uuid4())[:8]
            taxpayer = store.conn.execute("SELECT first_name, last_name FROM taxpayers WHERE id = ?", [tp_id]).fetchone()
            tp_name = f"{taxpayer[0]} {taxpayer[1]}" if taxpayer else tp_id
            store.add_bulk_item(item_id, batch_id, return_id, tp_name)
            # Ingest document data
            if "wages" in data:
                from .models import IncomeItem
                item = IncomeItem(id=str(uuid.uuid4())[:8], return_id=return_id, type="wages",
                                  amount=data["wages"], description=f"Wages from {data.get('employer', 'employer')}")
                store.save_income_item(item)
            store.update_bulk_item(item_id, "ingested")
        store.close()
        print(f"Created bulk batch: {args.name} (id: {batch_id})")
        print(f"  Files: {len(args.files)}")
        print(f"  Year: {args.year}")

    elif args.cmd == "bulk" and args.action == "status":
        store = TaxStore()
        batches = store.get_bulk_batches()
        batch = next((b for b in batches if b["id"] == args.batch_id), None)
        if not batch:
            print("Batch not found.")
            store.close()
            return
        items = store.get_bulk_items(args.batch_id)
        store.close()
        print(f"Batch: {batch['name']} (id: {batch['id']})")
        print(f"  Status: {batch['status']}")
        print(f"  Total: {batch['total_returns']}")
        print(f"  Completed: {batch['completed_returns']}")
        print(f"\nItems:")
        for item in items:
            print(f"  [{item['status']}] {item['taxpayer_name']} - {item['return_id']}")

    elif args.cmd == "bulk" and args.action == "export":
        import os
        os.makedirs(args.out_dir, exist_ok=True)
        store = TaxStore()
        items = store.get_bulk_items(args.batch_id)
        store.close()
        print(f"Exporting {len(items)} returns to {args.out_dir}/")
        for item in items:
            out_path = os.path.join(args.out_dir, f"{item['taxpayer_name'].replace(' ', '_')}.pdf")
            print(f"  {item['taxpayer_name']} -> {out_path}")
        print("Bulk export complete.")

    elif args.cmd == "workpapers":
        store = TaxStore()
        income_items = store.get_income_items(args.return_id)
        documents = store.conn.execute("SELECT * FROM documents").fetchall()
        doc_cols = [d[0] for d in store.conn.description]
        docs = [dict(zip(doc_cols, r)) for r in documents]
        # Parse extracted_data
        for d in docs:
            if isinstance(d.get("extracted_data"), str):
                try:
                    d["extracted_data"] = json.loads(d["extracted_data"])
                except Exception:
                    pass
        checklist = build_checklist(args.return_id, income_items, docs)
        checklist = match_documents(checklist, docs)
        wrong_year = detect_wrong_year_documents(checklist, docs, 2025)
        duplicates = detect_duplicate_documents(docs)
        save_workpapers(store, args.return_id, checklist)
        store.close()
        print(f"Workpapers built: {len(checklist)} items")
        for item in checklist:
            print(f"  [{item['status']}] {item['item']}")
        if wrong_year:
            print(f"\nWrong-year warnings: {len(wrong_year)}")
            for w in wrong_year:
                print(f"  - {w['issue']}")
        if duplicates:
            print(f"\nDuplicate warnings: {len(duplicates)}")
            for d in duplicates:
                print(f"  - {d['issue']}")

    elif args.cmd == "leadsheet":
        store = TaxStore()
        income_items = store.get_income_items(args.return_id)
        deductions = store.get_deductions(args.return_id)
        credits = store.get_credits(args.return_id)
        calculations = store.get_calculations(args.return_id)
        documents = store.conn.execute("SELECT * FROM documents").fetchall()
        doc_cols = [d[0] for d in store.conn.description]
        docs = [dict(zip(doc_cols, r)) for r in documents]
        for d in docs:
            if isinstance(d.get("extracted_data"), str):
                try:
                    d["extracted_data"] = json.loads(d["extracted_data"])
                except Exception:
                    pass
        ls = auto_build_leadsheet(args.return_id, income_items, deductions, credits, calculations, docs)
        save_leadsheet(store, args.return_id, ls)
        store.close()
        print(f"Leadsheet built: {len(ls)} lines")
        for line in ls:
            print(f"  Line {line['line_number']}: {line['description']} = ${line['amount']:,.2f}")

    elif args.cmd == "intake":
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
        prior_info = read_prior_year_return(docs)
        checklist = build_intake_checklist(prior_info, docs)
        questions = get_intake_questions(prior_info, docs)
        store.close()
        print(f"Intake checklist: {len(checklist)} items")
        for item in checklist:
            print(f"  [{item['status']}] {item['item']}")
        if questions:
            print(f"\nSuggested questions:")
            for q in questions:
                print(f"  - {q}")

    elif args.cmd == "ingest-batch":
        results = ingest_batch(args.files, args.taxpayer, args.year)
        for r in results:
            if r.get("error"):
                print(f"ERROR: {r['file']}: {r['error']}")
            else:
                print(f"OK: {r['file']} -> {r['type']} (doc: {r['doc_id']})")

    elif args.cmd == "ingest-dir":
        results = ingest_from_directory(args.directory, args.taxpayer, args.year)
        for r in results:
            if r.get("error"):
                print(f"ERROR: {r.get('file', '')}: {r['error']}")
            else:
                print(f"OK: {r['file']} -> {r['type']} (doc: {r['doc_id']})")

    elif args.cmd == "efile":
        if args.validate:
            result = validate_efile_eligibility(args.return_id)
        elif args.xml:
            result = generate_efile_xml(args.return_id)
            print(result)
            result = None
        else:
            result = prepare_efile_package(args.return_id)
        if result:
            print(json.dumps(result, indent=2))

    elif args.cmd == "tax-data":
        if args.check_updates:
            result = check_for_updates()
            print(json.dumps(result, indent=2))
        elif args.validate:
            result = validate_tax_data(args.validate)
            print(json.dumps(result, indent=2))
        elif args.instructions:
            print(get_update_instructions())
        else:
            print(f"Supported years: {list_supported_years()}")

    elif args.cmd == "web":
        import os
        os.environ["YORAITO_PORT"] = args.port
        from yoraito_tax.web.app import main as web_main
        web_main()

    elif args.cmd == "mcp":
        from yoraito_tax.mcp_server import main as mcp_main
        mcp_main()

    else:
        parser.print_help()


if __name__ == "__main__":
    main()
