"""Report generation for yoraito-tax."""

from __future__ import annotations

import json
import hashlib
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib.colors import HexColor
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle


# Yoraito Labs lockups v2. GOLD_TEXT is the lockup gold darkened to stay readable as text on white (5:1).
INK = HexColor("#10192E")
GOLD_TEXT = HexColor("#91681D")
RULE = HexColor("#E3DED2")
FILL = HexColor("#F3EFE6")
PAPER = HexColor("#FAF8F3")
NAVY = INK
BLUE = HexColor("#4361ee")  # the former accent, kept for anything that imports it
GREY = HexColor("#666666")


def _row(store, sql: str, params: list) -> dict | None:
    row = store.conn.execute(sql, params).fetchone()
    return dict(zip([d[0] for d in store.conn.description], row)) if row else None


def _digits(value) -> str:
    """The nine digits of a stored SSN (decrypted here, for the IRS form only), else ""."""
    from .secure import reveal_ssn
    digits = "".join(ch for ch in reveal_ssn(value) if ch.isdigit())
    return digits if len(digits) == 9 else ""


def official_1040(store, return_id: str, output_path: str, header: dict | None = None, state: str = "") -> dict:
    """The return on the IRS's own Form 1040 for its tax year, filled from the stored return.

    The return is calculated the way `yoraito-tax calculate` does it. The taxpayer's name, address, SSN and dependents
    come from the store; header adds or overrides details the store does not hold (spouse, digital assets answer,
    occupation, phone). Returns the path, the 1040 lines with their sources, and what is left to complete by hand.
    """
    from .forms import fill_1040, form_1040

    ret = _row(store, "SELECT * FROM tax_returns WHERE id = ?", [return_id])
    if not ret:
        raise ValueError("Return not found")
    taxpayer = _row(store, "SELECT * FROM taxpayers WHERE id = ?", [ret["taxpayer_id"]]) or {}
    income_items = store.get_income_items(return_id)
    year = store.return_year(return_id) or 2025
    from .returns import calculate_stored_return
    result = calculate_stored_return(store, return_id, state)          # the same calculation as every surface
    doc_ids = sorted({i["source_doc_id"] for i in income_items if i.get("source_doc_id")})
    document_types = {}
    if doc_ids:
        marks = ", ".join("?" for _ in doc_ids)
        rows = store.conn.execute(f"SELECT id, type FROM documents WHERE id IN ({marks})", doc_ids).fetchall()
        document_types = {row[0]: row[1] for row in rows}
    document_data = {d["id"]: d.get("extracted_data") or {} for d in store.get_return_documents(return_id)}
    form = form_1040(result, income_items, document_types, document_data)

    dependents = store.conn.execute("SELECT first_name, last_name, ssn_encrypted, relationship, months_lived, "
                                    "is_student, is_disabled FROM dependents WHERE taxpayer_id = ?",
                                    [ret["taxpayer_id"]]).fetchall()
    details = {"first_name": taxpayer.get("first_name"), "last_name": taxpayer.get("last_name"),
               "ssn": _digits(taxpayer.get("ssn_encrypted")), "address": taxpayer.get("address"),
               "city": taxpayer.get("city"), "state": taxpayer.get("state"), "zip": taxpayer.get("zip"),
               "spouse_first_name": taxpayer.get("spouse_first_name"), "spouse_last_name": taxpayer.get("spouse_last_name"),
               "spouse_ssn": _digits(taxpayer.get("spouse_ssn_encrypted")),
               "dependents": [{"first_name": d[0], "last_name": d[1], "ssn": _digits(d[2]), "relationship": d[3],
                               "lived_with_you": (d[4] or 0) > 6, "student": bool(d[5]), "disabled": bool(d[6])}
                              for d in dependents]}
    details.update(store.get_answers(return_id))         # questions answered in the web app
    details.update(header or {})
    filled = fill_1040(form, details, output_path)
    from .history import snapshot_return
    snapshot_return(store, return_id)                                   # the version these forms show
    return {"path": filled["path"], "tax_year": year, "forms": filled["forms"], "lines": form["lines"],
            "schedules": {kind: s["lines"] for kind, s in form["schedules"].items()},
            "to_complete": filled["to_complete"]}


def generate_1040_pdf(store, return_id: str, output_path: str) -> str:
    """The return as a PDF: the IRS's own Form 1040 when the tax year's form is bundled (see forms.FORM_FILES), else
    the summary layout. Use official_1040 for the lines and what is left to complete."""
    from .forms import available_years
    year = store.return_year(return_id) or 2025
    if year in available_years():
        return official_1040(store, return_id, output_path)["path"]
    return generate_summary_pdf(store, return_id, output_path)


def generate_summary_pdf(store, return_id: str, output_path: str) -> str:
    """A one-page summary of the return's items and calculations, laid out by 1040 line. It is not the IRS form."""
    ret = store.conn.execute("SELECT * FROM tax_returns WHERE id = ?", [return_id]).fetchone()
    if not ret:
        raise ValueError("Return not found")
    ret_cols = [d[0] for d in store.conn.description]
    ret_data = dict(zip(ret_cols, ret))

    taxpayer = store.conn.execute("SELECT * FROM taxpayers WHERE id = ?", [ret_data["taxpayer_id"]]).fetchone()
    tp_cols = [d[0] for d in store.conn.description]
    tp_data = dict(zip(tp_cols, taxpayer))

    income_items = store.get_income_items(return_id)
    deductions = store.get_deductions(return_id)
    credits = store.get_credits(return_id)
    calculations = store.get_calculations(return_id)

    # Get tax year
    tax_year = store.conn.execute("SELECT year FROM tax_years WHERE id = ?", [ret_data["tax_year_id"]]).fetchone()
    year = tax_year[0] if tax_year else 2025

    doc = SimpleDocTemplate(output_path, pagesize=letter, rightMargin=0.5*inch, leftMargin=0.5*inch,
                            topMargin=0.4*inch, bottomMargin=0.4*inch)
    styles = getSampleStyleSheet()
    story = []

    title_style = ParagraphStyle('Title', parent=styles['Title'], fontSize=14, spaceAfter=2, textColor=NAVY, fontName='Helvetica-Bold')
    section_style = ParagraphStyle('Section', parent=styles['Heading2'], fontSize=11, spaceBefore=8, spaceAfter=3, textColor=GOLD_TEXT, fontName='Helvetica-Bold')
    normal = ParagraphStyle('Normal', parent=styles['Normal'], fontSize=8.5, leading=11)
    small = ParagraphStyle('Small', parent=normal, fontSize=7.5, textColor=GREY)

    # Header
    story.append(Paragraph(f"Form 1040 summary ({year}): not the IRS form", title_style))
    story.append(Paragraph("Department of the Treasury — Internal Revenue Service", small))
    story.append(Spacer(1, 6))

    # Taxpayer info
    story.append(Paragraph("Taxpayer Information", section_style))
    info_data = [
        ["Name:", f"{tp_data['first_name']} {tp_data['last_name']}", "Filing Status:", ret_data['filing_status'].replace('_', ' ').title()],
        ["Address:", tp_data.get('address', ''), "City/State/ZIP:", f"{tp_data.get('city', '')}, {tp_data.get('state', '')} {tp_data.get('zip', '')}"],
    ]
    t = Table(info_data, colWidths=[0.8*inch, 2.2*inch, 1.2*inch, 2.3*inch])
    t.setStyle(TableStyle([
        ('FONTSIZE', (0, 0), (-1, -1), 8.5),
        ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
        ('FONTNAME', (2, 0), (2, -1), 'Helvetica-Bold'),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
        ('LINEBELOW', (0, 0), (-1, -1), 0.3, RULE),
    ]))
    story.append(t)
    story.append(Spacer(1, 8))

    # Income section
    story.append(Paragraph("Income", section_style))
    income_data = [["Line", "Description", "Amount"]]
    for item in income_items:
        line_num = {"wages": "1", "interest": "2b", "dividends": "3b", "capital_gains": "7",
                    "self_employment": "8", "rental": "5", "unemployment": "7", "social_security": "6b",
                    "retirement": "5a", "other": "9"}.get(item.get("type", ""), "")
        income_data.append([line_num, item.get("description", item.get("type", "")), f"${item['amount']:,.2f}"])
    total_income = sum(item.get("amount", 0) for item in income_items)
    income_data.append(["9", "Total income", f"${total_income:,.2f}"])
    t = Table(income_data, colWidths=[0.6*inch, 3.9*inch, 1.5*inch])
    t.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), INK),
        ('TEXTCOLOR', (0, 0), (-1, 0), PAPER),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 8.5),
        ('GRID', (0, 0), (-1, -1), 0.3, RULE),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
        ('BACKGROUND', (0, -1), (-1, -1), FILL),
    ]))
    story.append(t)
    story.append(Spacer(1, 6))

    # Adjustments
    adj_items = [d for d in deductions if d.get("type", "").startswith("adjustment_") or d.get("type", "") in ("student_loan", "educator", "hsa", "ira", "se_tax", "se_health")]
    if adj_items:
        story.append(Paragraph("Adjustments to Income (Schedule 1, Part II)", section_style))
        adj_data = [["Line", "Description", "Amount"]]
        for d in adj_items:
            adj_data.append([d.get("type", ""), d.get("type", "").replace("_", " ").title(), f"${d['amount']:,.2f}"])
        total_adj = sum(d.get("amount", 0) for d in adj_items)
        adj_data.append(["10", "Total adjustments", f"${total_adj:,.2f}"])
        t = Table(adj_data, colWidths=[0.6*inch, 3.9*inch, 1.5*inch])
        t.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), FILL),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 8.5),
            ('GRID', (0, 0), (-1, -1), 0.3, RULE),
            ('TOPPADDING', (0, 0), (-1, -1), 2),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
        ]))
        story.append(t)
        story.append(Spacer(1, 6))

    # AGI
    agi = total_income - sum(d.get("amount", 0) for d in adj_items)
    story.append(Paragraph("Adjusted Gross Income", section_style))
    agi_data = [["11", "Adjusted Gross Income (AGI)", f"${agi:,.2f}"]]
    t = Table(agi_data, colWidths=[0.6*inch, 3.9*inch, 1.5*inch])
    t.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), FILL),
        ('FONTNAME', (0, 0), (-1, -1), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('GRID', (0, 0), (-1, -1), 0.5, RULE),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
    ]))
    story.append(t)
    story.append(Spacer(1, 6))

    # Deductions
    std_deductions = [d for d in deductions if d.get("type") == "standard"]
    itemized = [d for d in deductions if d.get("type") != "standard"]
    deduction_amount = sum(d.get("amount", 0) for d in deductions)
    story.append(Paragraph("Deductions", section_style))
    ded_data = [["12", "Standard or itemized deduction", f"${deduction_amount:,.2f}"]]
    t = Table(ded_data, colWidths=[0.6*inch, 3.9*inch, 1.5*inch])
    t.setStyle(TableStyle([
        ('FONTSIZE', (0, 0), (-1, -1), 8.5),
        ('GRID', (0, 0), (-1, -1), 0.3, RULE),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
    ]))
    story.append(t)

    # Taxable income
    taxable_income = max(0, agi - deduction_amount)
    story.append(Paragraph("Taxable Income", section_style))
    ti_data = [["15", "Taxable income", f"${taxable_income:,.2f}"]]
    t = Table(ti_data, colWidths=[0.6*inch, 3.9*inch, 1.5*inch])
    t.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), FILL),
        ('FONTNAME', (0, 0), (-1, -1), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('GRID', (0, 0), (-1, -1), 0.5, RULE),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
    ]))
    story.append(t)
    story.append(Spacer(1, 6))

    # Tax
    story.append(Paragraph("Tax and Credits", section_style))
    tax_data = [["16", "Tax", ""]]
    for c in calculations:
        if c.get("line_number") in ("16", "19", "24"):
            tax_data.append([c.get("line_number", ""), c.get("description", ""), f"${c['amount']:,.2f}"])
    total_tax = sum(c.get("amount", 0) for c in calculations if c.get("line_number") == "24")
    if total_tax == 0:
        total_tax = sum(c.get("amount", 0) for c in calculations if "tax" in c.get("description", "").lower())
    tax_data.append(["24", "Total tax", f"${total_tax:,.2f}"])
    t = Table(tax_data, colWidths=[0.6*inch, 3.9*inch, 1.5*inch])
    t.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), INK),
        ('TEXTCOLOR', (0, 0), (-1, 0), PAPER),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 8.5),
        ('GRID', (0, 0), (-1, -1), 0.3, RULE),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
        ('BACKGROUND', (0, -1), (-1, -1), FILL),
    ]))
    story.append(t)
    story.append(Spacer(1, 6))

    # Credits
    if credits:
        story.append(Paragraph("Credits", section_style))
        cred_data = [["Line", "Description", "Amount"]]
        for c in credits:
            cred_data.append([c.get("type", ""), c.get("type", "").replace("_", " ").title(), f"${c['amount']:,.2f}"])
        t = Table(cred_data, colWidths=[0.6*inch, 3.9*inch, 1.5*inch])
        t.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), FILL),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 8.5),
            ('GRID', (0, 0), (-1, -1), 0.3, RULE),
            ('TOPPADDING', (0, 0), (-1, -1), 2),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
        ]))
        story.append(t)
        story.append(Spacer(1, 6))

    # Payments
    story.append(Paragraph("Payments", section_style))
    payments = [c for c in calculations if c.get("line_number") == "33"]
    pay_data = [["33", "Total payments", f"${sum(p.get('amount', 0) for p in payments):,.2f}"]]
    t = Table(pay_data, colWidths=[0.6*inch, 3.9*inch, 1.5*inch])
    t.setStyle(TableStyle([
        ('FONTSIZE', (0, 0), (-1, -1), 8.5),
        ('GRID', (0, 0), (-1, -1), 0.3, RULE),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
    ]))
    story.append(t)
    story.append(Spacer(1, 6))

    # Refund or owed
    total_payments = sum(p.get("amount", 0) for p in payments)
    refund_or_owed = total_payments - total_tax
    story.append(Paragraph("Refund or Amount Owed", section_style))
    ro_data = [["34", "Refund" if refund_or_owed >= 0 else "Amount owed", f"${abs(refund_or_owed):,.2f}"]]
    t = Table(ro_data, colWidths=[0.6*inch, 3.9*inch, 1.5*inch])
    t.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), FILL),
        ('FONTNAME', (0, 0), (-1, -1), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('GRID', (0, 0), (-1, -1), 0.5, RULE),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
    ]))
    story.append(t)
    story.append(Spacer(1, 12))

    story.append(Paragraph("Generated by yoraito-tax. This is not a tax filing. Consult a tax professional.", 
                           ParagraphStyle('Disclaimer', parent=normal, fontSize=8, textColor=GREY, fontName='Helvetica-Oblique')))

    doc.build(story)
    return output_path


def generate_evidence_pack(store, return_id: str, output_path: str) -> str:
    """Generate an evidence pack (JSON + ZIP) for audit."""
    ret = store.conn.execute("SELECT * FROM tax_returns WHERE id = ?", [return_id]).fetchone()
    if not ret:
        raise ValueError("Return not found")
    ret_cols = [d[0] for d in store.conn.description]
    ret_data = dict(zip(ret_cols, ret))

    taxpayer = store.conn.execute("SELECT * FROM taxpayers WHERE id = ?", [ret_data["taxpayer_id"]]).fetchone()
    tp_cols = [d[0] for d in store.conn.description]
    tp_data = dict(zip(tp_cols, taxpayer))

    income_items = store.get_income_items(return_id)
    deductions = store.get_deductions(return_id)
    credits = store.get_credits(return_id)
    calculations = store.get_calculations(return_id)

    evidence = {
        "generated_at": datetime.now().isoformat(),
        "taxpayer": {"first_name": tp_data["first_name"], "last_name": tp_data["last_name"]},
        "return": {"id": return_id, "filing_status": ret_data["filing_status"], "status": ret_data["status"]},
        "income_items": income_items,
        "deductions": deductions,
        "credits": credits,
        "calculations": calculations,
        "integrity": {
            "income_count": len(income_items),
            "deduction_count": len(deductions),
            "credit_count": len(credits),
            "calculation_count": len(calculations),
            "hash": hashlib.sha256(json.dumps({"income": income_items, "deductions": deductions}, sort_keys=True, default=str).encode()).hexdigest(),
        },
    }

    json_path = Path(output_path).with_suffix(".json")
    json_path.write_text(json.dumps(evidence, indent=2, default=str), encoding="utf-8")

    # The pack is yoraito-core's EvidencePack: files with their hashes, a hash-chained record of the return's lines and
    # where each came from, and verify.py to check it offline (python verify.py pack.zip).
    from yoraito_core.evidence import EvidencePack
    from . import __version__
    pack = EvidencePack("yoraito-tax", version=__version__, meta={"return_id": return_id})
    pack.add_bytes("evidence.json", json.dumps(evidence, indent=2, default=str).encode("utf-8"))
    for doc in store.get_return_documents(return_id):
        source = Path(doc.get("file_path") or "")
        name = f"documents/{doc['id']}{source.suffix.lower() or '.pdf'}"
        if source.is_file():
            pack.add_file(source, name)
        pack.record("document", doc["id"], {"type": doc.get("type"), "review": doc.get("review_status"),
                                             "file": name if source.is_file() else None})
    for item in income_items:
        pack.record("income_item", item["id"], {"type": item.get("type"), "amount": item.get("amount")})
        if item.get("source_doc_id"):
            pack.link(f"income_item:{item['id']}", f"document:{item['source_doc_id']}", "comes_from")
    try:
        from .forms import available_years
        if (store.return_year(return_id) or 2025) in available_years():
            import tempfile
            with tempfile.TemporaryDirectory() as folder:
                done = official_1040(store, return_id, str(Path(folder) / "form_1040.pdf"))
                pack.add_file(done["path"], "form_1040.pdf")
            for line, entry in done["lines"].items():
                pack.record("form_1040_line", line, {"amount": entry["amount"], "from": entry["from"]})
    except Exception as error:                              # the pack still carries the items and documents
        pack.record("note", "form_1040", {"error": str(error)})
    zip_path = Path(output_path).with_suffix(".zip")
    pack.write(zip_path)
    return str(zip_path)


def generate_report(store, return_id: str) -> str:
    """Generate a text tax report."""
    ret = store.conn.execute("SELECT * FROM tax_returns WHERE id = ?", [return_id]).fetchone()
    if not ret:
        raise ValueError("Return not found")
    ret_cols = [d[0] for d in store.conn.description]
    ret_data = dict(zip(ret_cols, ret))
    taxpayer = store.conn.execute("SELECT * FROM taxpayers WHERE id = ?", [ret_data["taxpayer_id"]]).fetchone()
    tp_cols = [d[0] for d in store.conn.description]
    tp_data = dict(zip(tp_cols, taxpayer))
    income_items = store.get_income_items(return_id)
    deductions = store.get_deductions(return_id)
    credits = store.get_credits(return_id)
    calculations = store.get_calculations(return_id)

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
    lines.append("END OF REPORT")
    lines.append("=" * 60)

    return "\n".join(lines)
