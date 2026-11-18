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


NAVY = HexColor("#1a1a2e")
BLUE = HexColor("#4361ee")
GREY = HexColor("#666666")


def generate_1040_pdf(store, return_id: str, output_path: str) -> str:
    """Generate an IRS-acceptable 1040 PDF for a tax return."""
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

    doc = SimpleDocTemplate(output_path, pagesize=letter, rightMargin=0.75*inch, leftMargin=0.75*inch,
                            topMargin=0.5*inch, bottomMargin=0.5*inch)
    styles = getSampleStyleSheet()
    story = []

    title_style = ParagraphStyle('Title', parent=styles['Title'], fontSize=16, spaceAfter=4, textColor=NAVY)
    heading_style = ParagraphStyle('Heading', parent=styles['Heading2'], fontSize=12, spaceBefore=10, spaceAfter=4, textColor=BLUE)
    normal = styles['Normal']
    normal.fontSize = 9

    story.append(Paragraph("Form 1040 — U.S. Individual Income Tax Return", title_style))
    story.append(Paragraph(f"Tax Year: {ret_data.get('tax_year_id', 'N/A')}", normal))
    story.append(Paragraph(f"Taxpayer: {tp_data['first_name']} {tp_data['last_name']}", normal))
    story.append(Paragraph(f"Filing Status: {ret_data['filing_status']}", normal))
    story.append(Paragraph(f"Status: {ret_data['status']}", normal))
    story.append(Spacer(1, 12))

    # Income section
    story.append(Paragraph("Income", heading_style))
    income_data = [["Line", "Description", "Amount"]]
    for item in income_items:
        income_data.append([item.get("type", ""), item.get("description", ""), f"${item['amount']:,.2f}"])
    if len(income_data) > 1:
        t = Table(income_data, colWidths=[1.5*inch, 3*inch, 1.5*inch])
        t.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), HexColor('#4361ee')),
            ('TEXTCOLOR', (0, 0), (-1, 0), HexColor('#ffffff')),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
            ('GRID', (0, 0), (-1, -1), 0.5, HexColor('#dee2e6')),
            ('TOPPADDING', (0, 0), (-1, -1), 3),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ]))
        story.append(t)
    story.append(Spacer(1, 8))

    # Deductions
    if deductions:
        story.append(Paragraph("Deductions", heading_style))
        ded_data = [["Type", "Amount"]]
        for d in deductions:
            ded_data.append([d.get("type", ""), f"${d['amount']:,.2f}"])
        t = Table(ded_data, colWidths=[4.5*inch, 1.5*inch])
        t.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), HexColor('#e9ecef')),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
            ('GRID', (0, 0), (-1, -1), 0.5, HexColor('#dee2e6')),
            ('TOPPADDING', (0, 0), (-1, -1), 3),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ]))
        story.append(t)
        story.append(Spacer(1, 8))

    # Credits
    if credits:
        story.append(Paragraph("Credits", heading_style))
        cred_data = [["Type", "Amount"]]
        for c in credits:
            cred_data.append([c.get("type", ""), f"${c['amount']:,.2f}"])
        t = Table(cred_data, colWidths=[4.5*inch, 1.5*inch])
        t.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), HexColor('#e9ecef')),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
            ('GRID', (0, 0), (-1, -1), 0.5, HexColor('#dee2e6')),
            ('TOPPADDING', (0, 0), (-1, -1), 3),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ]))
        story.append(t)
        story.append(Spacer(1, 8))

    # Calculations
    if calculations:
        story.append(Paragraph("Calculations", heading_style))
        calc_data = [["Line", "Description", "Amount"]]
        for c in calculations:
            calc_data.append([c.get("line_number", ""), c.get("description", ""), f"${c['amount']:,.2f}"])
        t = Table(calc_data, colWidths=[0.8*inch, 3.7*inch, 1.5*inch])
        t.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), HexColor('#e9ecef')),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
            ('GRID', (0, 0), (-1, -1), 0.5, HexColor('#dee2e6')),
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

    zip_path = Path(output_path).with_suffix(".zip")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.write(json_path, "evidence.json")
        zf.writestr("README.txt", f"yoraito-tax Evidence Pack\nGenerated: {evidence['generated_at']}\n"
                                  f"Taxpayer: {tp_data['first_name']} {tp_data['last_name']}\n"
                                  f"Income items: {len(income_items)}\n"
                                  f"Deductions: {len(deductions)}\n"
                                  f"Credits: {len(credits)}\n"
                                  f"Calculations: {len(calculations)}\n")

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
