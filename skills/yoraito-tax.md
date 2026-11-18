---
name: yoraito-tax
description: US individual tax preparation (Form 1040). Parse W-2s, 1099s, calculate tax liability, suggest deductions, check compliance. Use when preparing tax returns, calculating taxes, or managing tax documents.
---

# yoraito-tax Skill

## When to Use

- User wants to prepare a US tax return (Form 1040)
- User has W-2s, 1099s, or other tax documents to process
- User needs to calculate tax liability
- User wants deduction suggestions or compliance checks
- User needs to generate IRS-acceptable PDF forms

## Available MCP Tools

### tax_create_taxpayer
Create a new taxpayer.

### tax_create_return
Create a new tax return for a taxpayer and year.

### tax_ingest_document
Upload and parse a tax document (W-2, 1099, etc.).

### tax_calculate
Calculate tax liability for a return.

### tax_deductions
List and manage deductions.

### tax_credits
List and manage credits.

### tax_suggest_deductions
AI suggests potential deductions.

### tax_check_compliance
AI flags audit risks and compliance issues.

### tax_explain
AI explains a tax concept in plain English.

### tax_generate_forms
Generate 1040 PDF + schedules.

### tax_export
Export evidence pack (JSON/ZIP).

### tax_lineage
Query calculation lineage.

## Workflow

1. **Create taxpayer**: `tax_create_taxpayer(first_name, last_name, filing_status)`
2. **Create return**: `tax_create_return(taxpayer_id, year)`
3. **Ingest documents**: `tax_ingest_document(file_path, taxpayer_id, year)`
4. **Calculate**: `tax_calculate(return_id)`
5. **Review deductions**: `tax_deductions(return_id)`
6. **AI suggestions**: `tax_suggest_deductions(return_id)`
7. **Compliance check**: `tax_check_compliance(return_id)`
8. **Generate forms**: `tax_generate_forms(return_id)`
9. **Export**: `tax_export(return_id)`

## AI Boundary

- AI proposes, code executes. AI never calculates tax.
- No AI-generated numbers. Every number comes from code.
- Human approval for writes.
- Evidence trail for every action.

## Disclaimer

This tool assists with tax preparation. It is not a tax preparer. Consult a tax professional for advice.
