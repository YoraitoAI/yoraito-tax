"""E-file integration stub for yoraito-tax.

NOTE: Actual IRS e-file submission requires:
1. IRS MeF (Modernized e-File) approval as a transmitter
2. EFIN (Electronic Filing Identification Number) from IRS
3. Software ID from IRS
4. Signed Form 8633 (Application to Participate in IRS e-file Program)
5. Annual re-certification

This module provides the structure and validation for e-file preparation.
Actual submission is not possible without IRS approval.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from yoraito_tax.storage import TaxStore


def prepare_efile_package(return_id: str) -> dict:
    """Prepare an e-file package for a tax return.

    Validates that all required data is present and creates a submission package.
    Does NOT submit to IRS (requires EFIN and IRS approval).
    """
    store = TaxStore()
    ret = store.conn.execute("SELECT * FROM tax_returns WHERE id = ?", [return_id]).fetchone()
    if not ret:
        store.close()
        return {"error": "Return not found"}

    ret_cols = [d[0] for d in store.conn.description]
    ret_data = dict(zip(ret_cols, ret))

    taxpayer = store.conn.execute("SELECT * FROM taxpayers WHERE id = ?", [ret_data["taxpayer_id"]]).fetchone()
    tp_cols = [d[0] for d in store.conn.description]
    tp_data = dict(zip(tp_cols, taxpayer))

    income_items = store.get_income_items(return_id)
    deductions = store.get_deductions(return_id)
    credits = store.get_credits(return_id)
    calculations = store.get_calculations(return_id)
    # This taxpayer's documents for the year (not every taxpayer's)
    documents = store.conn.execute("SELECT * FROM documents WHERE tax_year_id = ? AND taxpayer_id = ?",
                                   [ret_data["tax_year_id"], ret_data["taxpayer_id"]]).fetchall()
    doc_cols = [d[0] for d in store.conn.description]
    docs = [dict(zip(doc_cols, r)) for r in documents]

    store.close()

    # Validate required data
    errors = []
    warnings = []

    if not tp_data.get("first_name") or not tp_data.get("last_name"):
        errors.append("Taxpayer name is required")
    from .secure import mask_ssn
    # The taxpayer row holds the SSN encrypted in ssn_encrypted (there is no "ssn" column, so this check always failed)
    masked_ssn = mask_ssn(tp_data.get("ssn_encrypted"))
    if not masked_ssn:
        errors.append("SSN is required for e-file")
    if not tp_data.get("address"):
        errors.append("Address is required")
    if not income_items:
        warnings.append("No income items found")
    if not documents:
        warnings.append("No supporting documents uploaded")

    # Check for signed forms
    signed_forms = [d for d in docs if d.get("type") == "signed_8879"]
    if not signed_forms:
        warnings.append("Form 8879 (e-file authorization) not found — taxpayer must sign before submission")

    # Build package
    package = {
        "return_id": return_id,
        "taxpayer": {
            "name": f"{tp_data.get('first_name', '')} {tp_data.get('last_name', '')}",
            "ssn": masked_ssn or None,
            "address": tp_data.get("address", ""),
        },
        "filing_status": ret_data.get("filing_status", ""),
        "income_count": len(income_items),
        "deduction_count": len(deductions),
        "credit_count": len(credits),
        "document_count": len(docs),
        "calculation_count": len(calculations),
        "errors": errors,
        "warnings": warnings,
        "ready_for_efile": len(errors) == 0,
        "prepared_at": datetime.now().isoformat(),
        "note": "E-file submission requires IRS EFIN and MeF approval. This package is for preparation only.",
    }

    return package


def validate_efile_eligibility(return_id: str) -> dict:
    """Check if a return is eligible for e-file."""
    package = prepare_efile_package(return_id)
    if "error" in package:
        return package

    eligible = package["ready_for_efile"]
    reasons = []
    if not eligible:
        reasons.extend(package["errors"])
    if package["warnings"]:
        reasons.extend(package["warnings"])

    return {
        "eligible": eligible,
        "reasons": reasons,
        "note": "Actual e-file requires IRS EFIN and MeF transmitter approval.",
    }


def generate_efile_xml(return_id: str) -> str:
    """Generate IRS MeF XML for a return (preparation only, not submission)."""
    package = prepare_efile_package(return_id)
    if "error" in package:
        return json.dumps(package)

    # Generate a simplified XML structure. Every value is escaped: a name such as "O'Brien & <Co>" stays text.
    from .safety import xml_text
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Return xmlns="http://www.irs.gov/efile" returnVersion="2025v5.0">
  <ReturnHeader>
    <Taxpayer>
      <TaxpayerName>{xml_text(package['taxpayer']['name'])}</TaxpayerName>
    </Taxpayer>
    <FilingStatus>{xml_text(package['filing_status'])}</FilingStatus>
  </ReturnHeader>
  <ReturnData>
    <Form1040>
      <!-- Income items: {package['income_count']} -->
      <!-- Deductions: {package['deduction_count']} -->
      <!-- Credits: {package['credit_count']} -->
    </Form1040>
  </ReturnData>
</Return>"""
    return xml
