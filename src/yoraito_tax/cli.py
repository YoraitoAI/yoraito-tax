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
from .workpapers import build_checklist, match_documents_to_checklist, detect_wrong_year_documents, detect_duplicate_documents, auto_build_leadsheet, save_leadsheet, save_workpapers, get_workpapers, get_leadsheet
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

    # review
    rv = sub.add_parser("review", help="Review a document: accept proposals, correct values, mark it reviewed")
    rv.add_argument("doc_id")
    rv.add_argument("--accept", nargs="*", default=None, help="Proposed fields to use (the flag alone: all of them)")
    rv.add_argument("--set", nargs="*", default=[], metavar="FIELD=VALUE", help="Corrected values")

    # ask
    ak = sub.add_parser("ask", help="Ask Yoraito AI about a return (answers worded from its facts, numbers checked)")
    ak.add_argument("return_id")
    ak.add_argument("question")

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

    bulk_template = bulk_sub.add_parser("template", help="Write an Excel client list to fill in")
    bulk_template.add_argument("out", nargs="?", default="yoraito-tax client list.xlsx")
    bulk_import = bulk_sub.add_parser("import-clients", help="Create clients and their returns from a client list "
                                                             "(Excel or CSV)")
    bulk_import.add_argument("file")
    bulk_import.add_argument("--year", type=int, default=2025)
    bulk_upload = bulk_sub.add_parser("upload", help="Sort a season's documents (PDFs, folders or ZIPs) to their "
                                                     "clients by the SSN or name on each, and read them")
    bulk_upload.add_argument("paths", nargs="+")
    bulk_upload.add_argument("--year", type=int, default=2025)
    bulk_clients = bulk_sub.add_parser("clients", help="Every client's return and its stage")
    bulk_clients.add_argument("--year", type=int, default=None)
    bulk_queue = bulk_sub.add_parser("queue", help="Documents still to review, across clients")
    bulk_queue.add_argument("--year", type=int, default=None)
    bulk_status = bulk_sub.add_parser("status", help="Check bulk batch status")
    bulk_status.add_argument("batch_id")

    bulk_export = bulk_sub.add_parser("export", help="Export all returns in a batch as PDFs")
    bulk_export.add_argument("batch_id")
    bulk_export.add_argument("--out-dir", default="bulk_output")
    bulk_export.add_argument("--force", action="store_true",
                             help="Also export returns that are not ready (documents to review, questions open)")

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
    td.add_argument("--update", type=int, nargs="?", const=0, metavar="YEAR",
                    help="Find the IRS revenue procedures for YEAR (default: the newest year published) and build its figures")
    td.add_argument("--write", action="store_true", help="With --update: save data/tax_years/YEAR.json if nothing blocks it")
    td.add_argument("--force", action="store_true", help="With --update: rebuild a year that is already a data file")
    td.add_argument("--inflation-url", help="With --update: the inflation revenue procedure PDF, instead of searching irs.gov")
    td.add_argument("--hsa-url", help="With --update: the HSA revenue procedure PDF, instead of searching irs.gov")
    td.add_argument("--set", action="append", default=[], metavar="KEY=JSON",
                    help="With --update: a figure no source here covers, e.g. social_security_wage_base=192300")
    td.add_argument("--report", metavar="PATH", help="With --update: also write the report as Markdown to PATH")
    td.add_argument("--carry-forms", type=int, metavar="YEAR",
                    help="Carry the IRS form field maps to YEAR's PDFs (put them in data/irs as <form>_YEAR.pdf, "
                         "or in --forms-dir) and write data/irs/field_map_YEAR.json")
    td.add_argument("--forms-dir", metavar="DIR", help="With --carry-forms: where the PDFs are (default data/irs)")
    td.add_argument("--fetch-forms", type=int, metavar="YEAR",
                    help="Download from irs.gov the forms not yet bundled for YEAR and keep those that are YEAR's "
                         "edition and carry cleanly")

    # Sending returns where the firm works
    send = sub.add_parser("send", help="Send returns' IRS forms and tax software files to a folder or Karbon")
    send_sub = send.add_subparsers(dest="action")
    send_folder = send_sub.add_parser("folder", help="Into FOLDER/<Client_Year>/ (e.g. a synced OneDrive folder)")
    send_folder.add_argument("folder")
    send_folder.add_argument("return_ids", nargs="+")
    send_karbon = send_sub.add_parser("karbon", help="Upload to each client's Karbon contact")
    send_karbon.add_argument("return_ids", nargs="+")
    send_sub.add_parser("karbon-setup", help="Save Karbon's API token and access key in the OS keychain")
    send_sub.add_parser("karbon-forget", help="Remove the Karbon token and access key")

    # The firm's tax software
    software = sub.add_parser("software-export", help="Input sheet, source documents and Form 8949 sales for "
                                                      "Lacerte, ProConnect, UltraTax CS, CCH Axcess and Drake")
    software.add_argument("return_ids", nargs="+")
    software.add_argument("--out", default="for-tax-software")

    # Last year's return
    prior = sub.add_parser("prior-year", help="Start this year's returns from last year's (Form 1040 PDFs)")
    prior_sub = prior.add_subparsers(dest="action")
    prior_import = prior_sub.add_parser("import", help="Read last year's returns: clients found or created, details "
                                                       "filled in, this year's document checklist made")
    prior_import.add_argument("paths", nargs="+")
    prior_import.add_argument("--year", type=int, default=2025)
    prior_list = prior_sub.add_parser("checklist", help="Documents expected from last year's return, and received")
    prior_list.add_argument("return_id")

    # OneDrive / Google Drive / synced folders
    drive = sub.add_parser("drive", help="Read documents from OneDrive, Google Drive or a synced folder")
    drive_sub = drive.add_subparsers(dest="action")
    drive_sub.add_parser("list", help="Connected folders, sign-in state, and sync folders found on this computer")
    drive_add = drive_sub.add_parser("add", help="Connect a folder: folder PATH, onedrive PATH, google_drive PATH")
    drive_add.add_argument("kind", choices=["folder", "onedrive", "google_drive"])
    drive_add.add_argument("location")
    drive_add.add_argument("--name", default="")
    drive_add.add_argument("--year", type=int, default=2025)
    drive_rm = drive_sub.add_parser("remove", help="Disconnect a folder")
    drive_rm.add_argument("source_id")
    drive_sync = drive_sub.add_parser("sync", help="Read new and changed files (every connected folder by default)")
    drive_sync.add_argument("source_ids", nargs="*")
    drive_sync.add_argument("--every", type=float, default=0, help="Keep syncing every N minutes")
    drive_in = drive_sub.add_parser("signin", help="Sign in to OneDrive or Google Drive in the browser")
    drive_in.add_argument("kind", choices=["onedrive", "google_drive"])
    drive_out = drive_sub.add_parser("signout", help="Forget the OneDrive or Google Drive sign-in")
    drive_out.add_argument("kind", choices=["onedrive", "google_drive"])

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
        filing_status = args.filing_status or store.conn.execute("SELECT filing_status FROM taxpayers WHERE id = ?", [args.taxpayer_id]).fetchone()[0]  # default from taxpayer
        tax_return = TaxReturn(
            id=gen_id(), taxpayer_id=args.taxpayer_id, tax_year_id=year_id,
            filing_status=filing_status, status="draft", created_at=datetime.now().isoformat(),
        )
        store.save_return(tax_return)
        store.close()
        print(f"Created return: {tax_return.id} for year {args.year} (status: draft)")

    elif args.cmd == "ingest":
        store = TaxStore()
        if not store.conn.execute("SELECT 1 FROM taxpayers WHERE id = ?", [args.taxpayer_id]).fetchone():
            print("Taxpayer not found.")
            store.close()
            return
        from .returns import ingest_document
        done = ingest_document(store, args.file, args.taxpayer_id, args.year, accept_proposals=args.accept_proposals)
        store.close()
        print(f"Ingested document: {done['type']} (id: {done['doc_id']}, to review)")
        for warning in done["warnings"]:
            print(f"  Warning: {warning}")
        for field, found in done["values"].items():
            print(f"  {field} = {found['value']} (page {found['page']}: \"{found['quote']}\")")
        for field, p in done["proposed"].items():
            state = "used" if args.accept_proposals else f"not used: yoraito-tax review {done['doc_id']} --accept {field}"
            print(f"  Proposed {field} = {p['value']} ({p['method']}: \"{p['quote']}\") - {state}")
        if not done["return_id"]:
            print("  No return for this taxpayer and year yet: create it, then ingest the document again.")

    elif args.cmd == "ask":
        store = TaxStore()
        from .assistant import ask
        done = ask(store, args.return_id, args.question)
        store.close()
        print(done["answer"] or done["error"])
        if done["unchecked_numbers"]:
            print("Not found in the return's figures, check: " + ", ".join(done["unchecked_numbers"]))
        for note in done["facts"]["checks"]:
            print(f"  Check: {note}")

    elif args.cmd == "review":
        store = TaxStore()
        from .returns import review_document
        corrections = {}
        for pair in args.set:
            field, _, value = pair.partition("=")
            try:
                corrections[field] = float(value.replace(",", ""))
            except ValueError:
                corrections[field] = value
        accept = True if args.accept == [] else (args.accept or False)
        try:
            done = review_document(store, args.doc_id, accept, corrections)
        except ValueError as error:
            print(error)
            store.close()
            return
        store.close()
        print(f"Reviewed document {done['doc_id']} ({done['type']}): {len(done['items'])} income and payment entries, "
              f"{len(done['deductions'])} deductions")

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

        from .returns import calculate_stored_return
        result = calculate_stored_return(store, args.return_id, args.state)
        from .history import snapshot_return
        version = snapshot_return(store, args.return_id)             # a version of the return on core storage
        print(f"Version: {version['snapshot_id']}" + ("" if version["created"] else " (unchanged)"))
        if result["unreviewed_documents"]:
            print("Documents still to review: " + ", ".join(d["doc_id"] for d in result["unreviewed_documents"]))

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
            info = result["state_info"]
            print(f"  State Tax ({info.get('name', args.state)}, {info.get('status', 'estimate')}): "
                  f"${result['state_tax']:,.2f}")
            if info.get("base_label"):
                print(f"    starts from {info['base_label']}")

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
            from .returns import _year_id, ingest_document
            year_id = _year_id(store, args.year)
            returns = store.conn.execute("SELECT id FROM tax_returns WHERE taxpayer_id = ? AND tax_year_id = ?",
                                         [tp_id, year_id]).fetchone()
            if not returns:
                status_row = store.conn.execute("SELECT filing_status FROM taxpayers WHERE id = ?", [tp_id]).fetchone()
                ret = TaxReturn(id=str(uuid.uuid4())[:8], taxpayer_id=tp_id, tax_year_id=year_id,
                                filing_status=status_row[0] if status_row else "single")   # was always single
                store.save_return(ret)
                return_id = ret.id
            else:
                return_id = returns[0]
            item_id = str(uuid.uuid4())[:8]
            taxpayer = store.conn.execute("SELECT first_name, last_name FROM taxpayers WHERE id = ?", [tp_id]).fetchone()
            tp_name = f"{taxpayer[0]} {taxpayer[1]}" if taxpayer else tp_id
            store.add_bulk_item(item_id, batch_id, return_id, tp_name)
            # The same ingest as every other path: income, payments and deductions, each linked to the document
            ingest_document(store, f, tp_id, args.year)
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
        # Used to print file names without writing anything; now writes each ready return's IRS forms and evidence pack
        from .bulk import bulk_export
        store = TaxStore()
        items = store.get_bulk_items(args.batch_id)
        result = bulk_export(store, [i["return_id"] for i in items], args.out_dir, force=args.force)
        for e in result["exported"]:
            for item in items:
                if item["return_id"] == e["return_id"]:
                    store.update_bulk_item(item["id"], "exported")
        store.close()
        for e in result["exported"]:
            print(f"  {e['name']} -> {', '.join(e['files'])}")
        for s in result["skipped"]:
            print(f"  skipped {s.get('name', s['return_id'])}: {s['reason']}")
        print(f"Exported {len(result['exported'])} return(s) to {result['out_dir']} (summary.csv lists them).")

    elif args.cmd == "bulk" and args.action == "template":
        from .bulk_upload import client_list_template
        Path(args.out).write_bytes(client_list_template())
        print(f"Wrote {args.out}: fill in one row per client, then: yoraito-tax bulk import-clients \"{args.out}\"")

    elif args.cmd == "bulk" and args.action == "import-clients":
        from .bulk_upload import import_clients, read_client_list
        sheet = read_client_list(Path(args.file).read_bytes(), args.file)
        store = TaxStore()
        imported = import_clients(store, sheet["clients"], args.year)
        store.close()
        for i in imported:
            print(f"  row {i['row']}: {i['name']} ({i['filing_status']}, {i['state'] or 'no state'}) -> {i['status']}, "
                  f"return {i['return_id']} for {i['year']}")
        for e in sheet["errors"]:
            print(f"  row {e['row']}: not read: {e['error']}")
        print(f"{len(imported)} client(s) imported, {len(sheet['errors'])} row(s) not read.")

    elif args.cmd == "bulk" and args.action == "upload":
        import zipfile as _zipfile
        from .bulk_upload import expand_zip, upload_documents
        from .safety import save_upload
        import io as _io
        files = []
        for raw in args.paths:
            p = Path(raw)
            if p.is_dir():
                files += [(str(f), f.name) for f in sorted(p.glob("*.pdf"))]
            elif p.suffix.lower() == ".zip" and _zipfile.is_zipfile(p):
                files += [(str(save_upload(_io.BytesIO(c), n)), n) for c, n in expand_zip(p.read_bytes())]
            elif p.suffix.lower() == ".pdf":
                files.append((str(p), p.name))
        store = TaxStore()
        done = upload_documents(store, files, args.year)
        store.close()
        for r in done["results"]:
            if r["status"] == "matched":
                print(f"  {r['file']} -> {r['client']} ({r['type']}; {r['matched_by']})")
            else:
                print(f"  {r['file']} -> not matched: {r.get('reason') or r.get('error')}")
        print(f"{done['matched']} sorted to clients, {done['unmatched']} not matched (batch {done['batch_id']}).")

    elif args.cmd == "bulk" and args.action == "clients":
        from .bulk import client_list
        store = TaxStore()
        clients = client_list(store, args.year)
        store.close()
        for c in clients:
            amount = c.get("refund_or_owed")
            money = "" if amount is None else f"{'refund' if amount >= 0 else 'owes'} {abs(amount):,.0f}"
            print(f"  [{c['stage']}] {c['name']} {c['year']} ({c['return_id']}) {money}")

    elif args.cmd == "bulk" and args.action == "queue":
        from .bulk import review_queue
        store = TaxStore()
        queue = review_queue(store, args.year)
        store.close()
        for d in queue:
            print(f"  {d['doc_id']} {d['type']} for {d['name']} ({d['values']} values, {d['proposals']} proposals) "
                  f"-> yoraito-tax review {d['doc_id']}")
        print(f"{len(queue)} document(s) to review.")

    elif args.cmd == "workpapers":
        store = TaxStore()
        income_items = store.get_income_items(args.return_id)
        docs = store.get_return_documents(args.return_id)   # this return's only
        # Parse extracted_data
        for d in docs:
            if isinstance(d.get("extracted_data"), str):
                try:
                    d["extracted_data"] = json.loads(d["extracted_data"])
                except Exception:
                    pass
        checklist = build_checklist(args.return_id, income_items, docs)
        checklist = match_documents_to_checklist(checklist, docs)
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
        docs = store.get_return_documents(args.return_id)   # this return's only
        ls = auto_build_leadsheet(args.return_id, income_items, deductions, credits, calculations, docs)
        save_leadsheet(store, args.return_id, ls)
        store.close()
        print(f"Leadsheet built: {len(ls)} lines")
        for line in ls:
            print(f"  Line {line['line_number']}: {line['description']} = ${line['amount']:,.2f}")

    elif args.cmd == "intake":
        store = TaxStore()
        docs = store.get_return_documents(args.return_id)   # this return's only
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
        if args.fetch_forms:
            from . import form_carry
            result = form_carry.fetch_forms(args.fetch_forms)
            print(form_carry.report_text(result))
            print("Added: " + (", ".join(result["added"]) or "none"))
            return 0
        if args.carry_forms:
            from . import form_carry
            result = form_carry.carry(args.carry_forms, irs_dir=args.forms_dir, out_dir=form_carry.IRS_DIR)
            print(form_carry.report_text(result))
            return 0
        if args.update is not None:
            from . import rules_update
            overrides = {}
            for pair in args.set:
                key, _, value = pair.partition("=")
                if not key or not value:
                    print(f"Error: --set wants KEY=JSON, got {pair!r}")
                    sys.exit(1)
                overrides[key] = json.loads(value)
            result = rules_update.update(args.update or None, write=args.write, force=args.force,
                                         inflation_url=args.inflation_url, hsa_url=args.hsa_url, overrides=overrides)
            if "markdown" in result:
                print(result["markdown"])
                if args.report:
                    Path(args.report).write_text(result["markdown"], encoding="utf-8")
            print(f"status: {result['status']}" + (f" ({result['message']})" if result.get("message") else "")
                  + (f", written to {result['path']}" if result.get("path") else ""))
            sys.exit(2 if result["status"] == "problems" else 0)
        elif args.check_updates:
            result = check_for_updates()
            print(json.dumps(result, indent=2))
        elif args.validate:
            result = validate_tax_data(args.validate)
            print(json.dumps(result, indent=2))
        elif args.instructions:
            print(get_update_instructions())
        else:
            print(f"Supported years: {list_supported_years()}")

    elif args.cmd == "send":
        from . import destinations
        store = TaxStore()
        try:
            if args.action == "karbon-setup":
                import getpass
                destinations.save_karbon_credentials(getpass.getpass("Karbon bearer token: "),
                                                     getpass.getpass("Karbon access key: "))
                print("Karbon connected (kept in the OS keychain).")
            elif args.action == "karbon-forget":
                destinations.forget_karbon()
                print("Karbon disconnected.")
            else:
                results = destinations.send_to_karbon(store, args.return_ids) if args.action == "karbon" else \
                    destinations.send_to_folder(store, args.return_ids, args.folder)
                for r in results:
                    print(f"  {r['client']}: {r['status']} {r.get('to') or r.get('reason', '')} "
                          f"({len(r.get('files', []))} file(s))")
        except (destinations.DestinationError, ValueError) as error:
            print(f"Error: {error}")
            sys.exit(1)
        finally:
            store.close()

    elif args.cmd == "software-export":
        from . import software_export as sx
        store = TaxStore()
        try:
            for rid in args.return_ids:
                folder = Path(args.out) / sx.file_stem(sx._client(store, rid))
                for path in sx.write_files(store, rid, str(folder)):
                    print(f"  {path}")
        except ValueError as error:
            print(f"Error: {error}")
            sys.exit(1)
        finally:
            store.close()

    elif args.cmd == "prior-year":
        from .prior_year import PriorYearError, checklist, import_prior_year
        store = TaxStore()
        try:
            if args.action == "import":
                files = []
                for raw in args.paths:
                    p = Path(raw)
                    files += sorted(p.glob("*.pdf")) if p.is_dir() else [p]
                for f in files:
                    try:
                        r = import_prior_year(store, str(f), args.year)
                        print(f"  {f.name} -> {r['name']} ({r['client']}, {r['filing_status'].replace('_', ' ')}): "
                              f"{r['expected']} document(s) expected, {r['missing']} not yet received")
                    except PriorYearError as error:
                        print(f"  {f.name}: {error}")
            else:
                c = checklist(store, args.return_id)
                if not c["items"]:
                    print("No prior-year return on file for this return.")
                for i in c["items"]:
                    got = ", ".join(x["file"] or x["doc_id"] for x in i["received"])
                    print(f"  [{i['status']}] {i['what']} ({i['why']}){' <- ' + got if got else ''}")
                for u in c["unexpected"]:
                    print(f"  [new this year] {u['file'] or u['doc_id']} ({u['type']})")
        finally:
            store.close()

    elif args.cmd == "drive":
        from . import drives
        store = TaxStore()
        try:
            if args.action == "add":
                s = drives.add_source(store, args.kind, args.location, args.name, args.year, check_folder=False)
                print(f"Connected {s['name']} ({s['kind']}, {s['location']}) for {s['year']}: id {s['id']}")
            elif args.action == "remove":
                drives.remove_source(store, args.source_id)
                print(f"Disconnected {args.source_id}")
            elif args.action == "signin":
                drives.cli_login(args.kind)
                print(f"Signed in to {drives.PROVIDERS[args.kind]['name']}.")
            elif args.action == "signout":
                drives.sign_out(args.kind)
                print(f"Signed out of {drives.PROVIDERS[args.kind]['name']}.")
            elif args.action == "sync":
                import time as _time
                while True:
                    ids = args.source_ids or [s["id"] for s in drives.sources(store)]
                    for sid in ids:
                        r = drives.sync_source(store, sid)
                        held = f", {r['now_matched']} held earlier now matched" if r.get("now_matched") else ""
                        print(f"{r['source']}: {r['listed']} file(s), {r['new_or_changed']} new or changed{held}, "
                              f"{r['matched']} sorted to clients, {r['unmatched']} not matched")
                        for x in r["results"]:
                            how = f" ({x['matched_by']})" if x.get("matched_by") else ""
                            print(f"  {x['file']} -> {x.get('client') or 'not matched'}{how}")
                    if not args.every:
                        break
                    _time.sleep(args.every * 60)
            else:
                for s in drives.sources(store):
                    print(f"  {s['id']}  {s['kind']:<12} {s['location']}  ({s['year']}; last sync "
                          f"{s['last_sync'] or 'never'}; {s['files_read']} file(s) read)")
                for kind, p in drives.PROVIDERS.items():
                    state = "signed in" if drives.signed_in(kind) else (
                        "not signed in" if drives.configured(kind) else f"set {p['client_id_env']}")
                    print(f"  {p['name']}: {state}")
                for f in drives.sync_folders():
                    print(f"  {f['provider']} folder on this computer: {f['path']}")
        except (drives.DriveError, PermissionError) as error:
            print(f"Error: {error}")
            sys.exit(1)
        finally:
            store.close()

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
