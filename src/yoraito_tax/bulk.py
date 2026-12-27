"""Bulk mode for preparers: every client's return with its stage, one review queue across clients, and a bulk export
of the IRS forms and evidence packs.

A return's stage: "needs_documents" (none yet), "to_review" (documents not reviewed), "questions" (questions on the
forms not answered), "ready", or "exported" (exported since its lines last changed).
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from datetime import datetime
from pathlib import Path


def _answers_needed(store, return_id: str, schedules: list[str], early_distribution: bool = False) -> list[str]:
    from .returns import RETURN_QUESTIONS, question_applies
    answers = store.get_answers(return_id)
    return [key for key, form, _ in RETURN_QUESTIONS
            if question_applies(form, schedules, early_distribution) and answers.get(key) is None]


def return_status(store, return_id: str) -> dict:
    """One return's stage, with what is left."""
    from .returns import stored_form_1040
    result, form = stored_form_1040(store, return_id)
    docs = store.get_return_documents(return_id)
    questions = _answers_needed(store, return_id, list(form["schedules"]), bool(result.get("early_distribution_base")))
    exported = store.get_answers(return_id).get("_exported_lines")
    lines = {k: e["amount"] for k, e in form["lines"].items()}
    if not docs:
        stage = "needs_documents"
    elif result["unreviewed_documents"]:
        stage = "to_review"
    elif questions:
        stage = "questions"
    elif exported == lines:
        stage = "exported"
    else:
        stage = "ready"
    from .prior_year import checklist
    expected = checklist(store, return_id)
    return {"return_id": return_id, "stage": stage, "documents": len(docs), "expected_missing": expected["missing"],
            "expected_from": expected["from_year"],
            "to_review": len(result["unreviewed_documents"]), "open_questions": questions,
            # the form's whole-dollar line 34 (refund) or 37 (owed), as the web page and the PDF show it
            "refund_or_owed": (lines["34"] if "34" in lines else -lines.get("37", 0))
            if docs or store.get_income_items(return_id) else None,          # nothing yet: no refund to show
            "total_tax": round(result["total_tax"], 2)}


def client_list(store, year: int | None = None) -> list[dict]:
    """Every return (or every return for the year) with its taxpayer and stage."""
    sql = ("SELECT r.id, t.first_name, t.last_name, y.year, r.filing_status FROM tax_returns r "
           "JOIN taxpayers t ON t.id = r.taxpayer_id JOIN tax_years y ON y.id = r.tax_year_id")
    rows = store.conn.execute(sql + (" WHERE y.year = ?" if year else "") + " ORDER BY t.last_name, t.first_name",
                              [year] if year else []).fetchall()
    out = []
    for rid, first, last, yr, status in rows:
        try:
            out.append({"name": f"{first} {last}".strip(), "year": yr, "filing_status": status, **return_status(store, rid)})
        except ValueError as error:
            out.append({"name": f"{first} {last}".strip(), "year": yr, "filing_status": status, "return_id": rid,
                        "stage": "error", "error": str(error)})
    return out


def review_queue(store, year: int | None = None) -> list[dict]:
    """Every document still to review, across clients, oldest first."""
    sql = ("SELECT d.id, d.type, d.uploaded_at, r.id, t.first_name, t.last_name, d.extracted_data FROM documents d "
           "JOIN tax_returns r ON r.taxpayer_id = d.taxpayer_id AND r.tax_year_id = d.tax_year_id "
           "JOIN taxpayers t ON t.id = r.taxpayer_id JOIN tax_years y ON y.id = r.tax_year_id "
           "WHERE COALESCE(d.review_status, 'to_review') <> 'reviewed'")
    rows = store.conn.execute(sql + (" AND y.year = ?" if year else "") + " ORDER BY d.uploaded_at",
                              [year] if year else []).fetchall()
    import json
    out = []
    for doc_id, kind, uploaded, rid, first, last, data in rows:
        data = json.loads(data) if isinstance(data, str) else (data or {})
        out.append({"doc_id": doc_id, "type": kind, "uploaded_at": str(uploaded or ""), "return_id": rid,
                    "name": f"{first} {last}".strip(), "values": len(data.get("_sources", {})),
                    "proposals": len(data.get("_proposed", {})), "file": data.get("_source_name")})
    return out


def _file_name(name: str, year, suffix: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_") or "return"
    return f"{safe}_{year}{suffix}"


def bulk_export(store, return_ids: list[str] | None, out_dir: str, include_evidence: bool = True,
                force: bool = False) -> dict:
    """Export the IRS forms (and evidence packs) of the given returns (default: every ready return) into out_dir,
    with summary.csv. Returns that are not ready are skipped with the reason unless force is true."""
    from .report import generate_evidence_pack, official_1040
    folder = Path(out_dir)
    folder.mkdir(parents=True, exist_ok=True)
    clients = {c["return_id"]: c for c in client_list(store)}
    ids = return_ids or [rid for rid, c in clients.items() if c["stage"] == "ready"]
    exported, skipped = [], []
    for rid in ids:
        client = clients.get(rid)
        if client is None:
            skipped.append({"return_id": rid, "reason": "not found"})
            continue
        if client["stage"] not in ("ready", "exported") and not force:
            skipped.append({"return_id": rid, "name": client["name"], "reason": client["stage"]})
            continue
        pdf = folder / _file_name(client["name"], client["year"], ".pdf")
        done = official_1040(store, rid, str(pdf))
        files = [pdf.name]
        if include_evidence:
            pack = generate_evidence_pack(store, rid, str(folder / _file_name(client["name"], client["year"], "_evidence")))
            files.append(Path(pack).name)
        store.set_answer(rid, "_exported_lines", {k: e["amount"] for k, e in done["lines"].items()})
        store.set_answer(rid, "_exported_at", datetime.now().isoformat(timespec="seconds"))
        exported.append({"return_id": rid, "name": client["name"], "year": client["year"],
                         "refund_or_owed": client["refund_or_owed"], "files": files,
                         "to_complete": done["to_complete"]})
    with (folder / "summary.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["name", "year", "return_id", "refund_or_owed", "files", "still_to_complete"])
        for e in exported:
            writer.writerow([e["name"], e["year"], e["return_id"], e["refund_or_owed"], " ".join(e["files"]),
                             " | ".join(e["to_complete"])])
    return {"out_dir": str(folder), "exported": exported, "skipped": skipped}


def bulk_export_zip(store, return_ids: list[str] | None, include_evidence: bool = True, force: bool = False) -> bytes:
    """The bulk export as one ZIP (for the web app)."""
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        result = bulk_export(store, return_ids, tmp, include_evidence, force)
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
            for path in Path(tmp).iterdir():
                z.write(path, path.name)
            import json
            z.writestr("result.json", json.dumps({k: v for k, v in result.items() if k != "out_dir"}, indent=2))
        return buffer.getvalue()
