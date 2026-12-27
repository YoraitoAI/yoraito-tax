"""FastAPI web application for yoraito-tax."""

from __future__ import annotations

import json
import os
from pathlib import Path

from fastapi import Body, FastAPI, Form, HTTPException, UploadFile, File
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

from yoraito_tax import __version__
from yoraito_tax.storage import TaxStore
from yoraito_tax.safety import xml_text
from yoraito_tax.models import Taxpayer, FilingStatus, TaxReturn, ReturnStatus
from yoraito_tax.calculator import calculate_full_return
from yoraito_tax.forms import season_year
from yoraito_tax.parser import parse_pdf, detect_document_type
from yoraito_tax.ai import suggest_deductions, check_compliance, explain_concept
from yoraito_tax.ai import suggest_deductions, check_compliance, explain_concept

DEFAULT_PORT = 17845

app = FastAPI(title="yoraito-tax", description="US individual tax preparation (Form 1040)", version=__version__)

static_dir = Path(__file__).parent / "static"
if static_dir.exists():
    from fastapi.staticfiles import StaticFiles
    app.mount("/static", StaticFiles(directory=str(static_dir), html=True), name="static")


@app.get("/", response_class=HTMLResponse)
def index():
    index_path = static_dir / "index.html"
    if index_path.exists():
        return HTMLResponse(content=index_path.read_text(encoding="utf-8"))
    return HTMLResponse(content="<h1>yoraito-tax</h1><p>Frontend not found.</p>")


@app.get("/classic", response_class=HTMLResponse)
def classic():
    """The earlier single page (taxpayer, return, upload, calculate, export forms)."""
    return HTMLResponse(content=(static_dir / "classic.html").read_text(encoding="utf-8"))


from yoraito_tax.returns import RETURN_QUESTIONS as QUESTIONS, question_applies  # noqa: E402  (the questions no document answers)


@app.get("/api/returns")
def list_returns():
    """Every return with its taxpayer, year, status, the result and how many documents are still to review."""
    from yoraito_tax.returns import stored_form_1040
    store = TaxStore()
    try:
        rows = store.conn.execute(
            "SELECT r.id, r.filing_status, r.status, y.year, t.first_name, t.last_name FROM tax_returns r "
            "JOIN taxpayers t ON t.id = r.taxpayer_id JOIN tax_years y ON y.id = r.tax_year_id "
            "ORDER BY t.last_name, t.first_name, y.year DESC").fetchall()
        out = []
        for rid, status_f, status, year, first, last in rows:
            try:
                result, form = stored_form_1040(store, rid)
                lines = {k: e["amount"] for k, e in form["lines"].items()}
                refund = lines["34"] if "34" in lines else -lines.get("37", 0)   # the form's whole-dollar line
                if not store.get_return_documents(rid) and not store.get_income_items(rid):
                    refund = None                                                # nothing on the return yet
                to_review = len(result["unreviewed_documents"])
            except ValueError:
                refund, to_review = None, 0
            out.append({"id": rid, "name": f"{first} {last}".strip(), "year": year, "filing_status": status_f,
                        "status": status, "refund_or_owed": refund, "to_review": to_review})
    finally:
        store.close()
    return JSONResponse(content=out)


@app.get("/api/returns/{return_id}")
def get_return(return_id: str):
    """One return for the web journey: totals, every 1040 line with where it came from, the schedules, the documents
    and their review, the checks, and the questions with their answers."""
    from yoraito_tax.assistant import return_facts
    store = TaxStore()
    try:
        facts = return_facts(store, return_id)
        answers = store.get_answers(return_id)
        row = store.conn.execute("SELECT t.id, t.first_name, t.last_name FROM tax_returns r JOIN taxpayers t "
                                 "ON t.id = r.taxpayer_id WHERE r.id = ?", [return_id]).fetchone()
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from None
    finally:
        store.close()
    questions = [{"key": k, "form": form, "text": text, "answer": answers.get(k)}
                 for k, form, text in QUESTIONS if question_applies(form, facts["schedules"], any(
                     "1" in str(d.get("distribution_code") or "") for d in facts["documents"]))]
    facts["to_complete"] = [n for n in facts["to_complete"]
                            if not any(answers.get(k) is not None and k_word in n for k, k_word in (
                                ("digital_assets", "Digital assets"), ("foreign_accounts", "Schedule B Part III"),
                                ("qof_disposal", "opportunity fund")))]
    return JSONResponse(content=__import__("json").loads(__import__("json").dumps(
        {"id": return_id, "taxpayer_id": row[0], "name": f"{row[1]} {row[2]}".strip(), **facts,
         "questions": questions}, default=str)))


@app.post("/api/returns/{return_id}/answers")
def answer_questions(return_id: str, payload: dict = Body(default={})):
    """Answers to the return's questions: {"digital_assets": false, ...}. Only the known questions are kept."""
    known = {k for k, _, _ in QUESTIONS}
    store = TaxStore()
    try:
        for key, value in payload.items():
            if key in known and (value is None or isinstance(value, bool)):
                store.set_answer(return_id, key, value)
        answers = store.get_answers(return_id)
    finally:
        store.close()
    return JSONResponse(content=answers)


@app.get("/api/bulk/clients")
def bulk_clients(year: int | None = None):
    """Every client's return with its stage: needs_documents, to_review, questions, ready, exported."""
    from yoraito_tax.bulk import client_list
    store = TaxStore()
    try:
        return JSONResponse(content=client_list(store, year))
    finally:
        store.close()


@app.get("/api/bulk/queue")
def bulk_queue(year: int | None = None):
    """Documents still to review, across clients."""
    from yoraito_tax.bulk import review_queue
    store = TaxStore()
    try:
        return JSONResponse(content=review_queue(store, year))
    finally:
        store.close()


def _saved_pdfs(files):
    """Uploaded PDFs (and the PDFs inside uploaded ZIPs), saved under generated names: [(path, original name)]."""
    import io
    from yoraito_tax.bulk_upload import expand_zip
    from yoraito_tax.safety import max_upload_bytes, save_upload
    saved = []
    for f in files:
        if (f.filename or "").lower().endswith(".zip"):
            data = f.file.read(max_upload_bytes() * 20 + 1)
            for content, name in expand_zip(data):
                saved.append((str(save_upload(io.BytesIO(content), name)), name))
        else:
            saved.append((str(save_upload(f.file, f.filename)), Path(f.filename or "").name))
    return saved


@app.post("/api/bulk/prior-year")
def bulk_prior_year(files: list[UploadFile] = File(...), year: int = Form(0)):
    """Last year's returns (PDFs or a ZIP): each client found or created with this year's return, their details
    filled in, and this year's document checklist made from what last year's return shows."""
    year = year or season_year()
    from yoraito_tax.prior_year import PriorYearError, import_prior_year
    from yoraito_tax.safety import UploadRefused
    try:
        saved = _saved_pdfs(files)
    except UploadRefused as refused:
        raise HTTPException(status_code=refused.status, detail=str(refused)) from None
    store = TaxStore()
    results = []
    try:
        for path, name in saved:
            try:
                results.append({"status": "read", **import_prior_year(store, path, year, source_name=name)})
            except PriorYearError as error:
                results.append({"status": "not read", "file": name, "error": str(error)})
    finally:
        store.close()
    return JSONResponse(content={"results": results})


@app.post("/api/returns/{return_id}/prior-year")
def return_prior_year(return_id: str, file: UploadFile = File(...)):
    """Last year's return for this client: details filled in and this year's checklist made."""
    from yoraito_tax.prior_year import PriorYearError, import_prior_year
    from yoraito_tax.safety import UploadRefused, save_upload
    try:
        path = save_upload(file.file, file.filename)
    except UploadRefused as refused:
        raise HTTPException(status_code=refused.status, detail=str(refused)) from None
    store = TaxStore()
    try:
        row = store.conn.execute("SELECT r.taxpayer_id, y.year FROM tax_returns r JOIN tax_years y ON y.id = "
                                 "r.tax_year_id WHERE r.id = ?", [return_id]).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Return not found")
        done = import_prior_year(store, str(path), row[1], taxpayer_id=row[0], source_name=file.filename)
    except PriorYearError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    finally:
        store.close()
    return JSONResponse(content=done)


_SOFTWARE_KINDS = {
    "input-sheet": ("input sheet.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    "source-documents": ("source documents.pdf", "application/pdf"),
    "sales": ("Form 8949 sales.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    "sales-csv": ("Form 8949 sales.csv", "text/csv"),
}


@app.get("/api/returns/{return_id}/software/{kind}")
def software_file(return_id: str, kind: str):
    """One return's data for the firm's tax software: input-sheet, source-documents, sales, sales-csv, or all (ZIP)."""
    from fastapi.responses import Response
    from yoraito_tax import software_export as sx
    store = TaxStore()
    try:
        try:
            stem = sx.file_stem(sx._client(store, return_id))
        except ValueError:
            raise HTTPException(status_code=404, detail="Return not found") from None
        if kind == "all":
            data, name, media = sx.export_zip(store, [return_id]), f"{stem} for tax software.zip", "application/zip"
        elif kind in _SOFTWARE_KINDS:
            files = sx.export_files(store, return_id)
            name, media = f"{stem} {_SOFTWARE_KINDS[kind][0]}", _SOFTWARE_KINDS[kind][1]
            if name not in files:
                raise HTTPException(status_code=404, detail="This return has nothing for that file.")
            data = files[name]
        else:
            raise HTTPException(status_code=404, detail="Unknown export")
    finally:
        store.close()
    return Response(content=data, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.get("/api/destinations")
def destinations_status():
    """Where returns can be sent: a folder (sync folders found here are suggested) and Karbon (connected or not)."""
    from yoraito_tax import destinations, drives
    return JSONResponse(content={"karbon": {"connected": destinations.karbon_credentials() is not None},
                                 "folders": drives.sync_folders()})


@app.post("/api/destinations/karbon")
def destinations_karbon(payload: dict = Body(default={})):
    """{"token", "access_key"} from Karbon's API Applications settings, kept in the OS keychain; {} disconnects."""
    from yoraito_tax import destinations
    if not payload.get("token") and not payload.get("access_key"):
        destinations.forget_karbon()
        return JSONResponse(content={"connected": False})
    try:
        destinations.save_karbon_credentials(str(payload.get("token", "")), str(payload.get("access_key", "")))
    except destinations.DestinationError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None
    return JSONResponse(content={"connected": True})


@app.post("/api/bulk/send")
def bulk_send(payload: dict = Body(default={})):
    """{"return_ids", "to": "folder" | "karbon", "folder"}: each client's IRS forms and files for the tax software."""
    from yoraito_tax import destinations
    ids = [str(i) for i in payload.get("return_ids") or []]
    if not ids:
        raise HTTPException(status_code=400, detail="Choose the returns to send.")
    store = TaxStore()
    try:
        if payload.get("to") == "karbon":
            results = destinations.send_to_karbon(store, ids)
        elif payload.get("to") == "folder":
            folder = destinations.allowed_folder(str(payload.get("folder") or ""))
            results = destinations.send_to_folder(store, ids, str(folder))
        else:
            raise HTTPException(status_code=400, detail="Send to \"folder\" or \"karbon\".")
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from None
    except destinations.DestinationError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None
    finally:
        store.close()
    return JSONResponse(content={"results": results})


@app.post("/api/bulk/software-export")
def bulk_software_export(payload: dict = Body(default={})):
    """{"return_ids": [...]}: a ZIP with a folder per client of the files for the firm's tax software."""
    from fastapi.responses import Response
    from yoraito_tax import software_export as sx
    ids = [str(i) for i in payload.get("return_ids") or []]
    if not ids:
        raise HTTPException(status_code=400, detail="Choose the returns to export.")
    store = TaxStore()
    try:
        data = sx.export_zip(store, ids)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from None
    finally:
        store.close()
    return Response(content=data, media_type="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="yoraito-tax for tax software.zip"'})


@app.get("/api/bulk/template")
def bulk_template():
    """An Excel client list to fill in (headings, an example row, and notes)."""
    from fastapi.responses import Response
    from yoraito_tax.bulk_upload import client_list_template
    return Response(content=client_list_template(),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="yoraito-tax client list.xlsx"'})


@app.post("/api/bulk/clients/import")
def bulk_import_clients(file: UploadFile = File(...), year: int = Form(0)):
    """A client list (Excel or CSV): each row's client created, or its blank details filled in, with a return for the
    year. Rows that cannot be read are listed with the reason; the others still go in."""
    year = year or season_year()
    from yoraito_tax.bulk_upload import import_clients, read_client_list
    from yoraito_tax.safety import max_upload_bytes
    data = file.file.read(max_upload_bytes() + 1)
    if len(data) > max_upload_bytes():
        raise HTTPException(status_code=413, detail="The client list is larger than the upload limit.")
    try:
        sheet = read_client_list(data, file.filename or "")
    except ValueError as error:
        raise HTTPException(status_code=415, detail=str(error)) from None
    except Exception:
        raise HTTPException(status_code=415, detail="The file could not be read as a spreadsheet.") from None
    store = TaxStore()
    try:
        imported = import_clients(store, sheet["clients"], year)
    finally:
        store.close()
    return JSONResponse(content={"imported": imported, "errors": sheet["errors"], "columns": sheet["columns"],
                                 "ignored": sheet["ignored"]})


@app.post("/api/bulk/upload")
def bulk_upload(files: list[UploadFile] = File(...), year: int = Form(0)):
    """A season's documents at once (PDFs, or ZIPs of PDFs), each sorted to its client by the SSN or name on it and
    read; the ones that match no client are listed to assign."""
    year = year or season_year()
    import io
    from yoraito_tax.bulk_upload import expand_zip, upload_documents
    from yoraito_tax.safety import UploadRefused, max_upload_bytes, save_upload
    saved = []
    try:
        for f in files:
            if (f.filename or "").lower().endswith(".zip"):
                data = f.file.read(max_upload_bytes() * 20 + 1)
                if len(data) > max_upload_bytes() * 20:
                    raise UploadRefused(f"{f.filename} is larger than the ZIP limit.", 413)
                for content, name in expand_zip(data):
                    saved.append((str(save_upload(io.BytesIO(content), name)), name))
            else:
                saved.append((str(save_upload(f.file, f.filename)), Path(f.filename or "").name))
    except UploadRefused as refused:
        raise HTTPException(status_code=refused.status, detail=str(refused)) from None
    store = TaxStore()
    try:
        done = upload_documents(store, saved, year)
    finally:
        store.close()
    return JSONResponse(content=done)


@app.post("/api/bulk/assign")
def bulk_assign(payload: dict = Body(default={})):
    """{"token", "taxpayer_id", "year", "file"}: an unmatched upload given to a client."""
    from yoraito_tax.bulk_upload import assign_document
    store = TaxStore()
    try:
        done = assign_document(store, str(payload.get("token", "")), str(payload.get("taxpayer_id", "")),
                               int(payload.get("year") or season_year()), str(payload.get("file", "")))
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from None
    finally:
        store.close()
    return JSONResponse(content=done)


@app.get("/api/taxpayers")
def list_taxpayers():
    """Every client's id and name (for assigning a document)."""
    store = TaxStore()
    try:
        rows = store.conn.execute("SELECT id, first_name, last_name FROM taxpayers ORDER BY last_name, first_name"
                                  ).fetchall()
    finally:
        store.close()
    return JSONResponse(content=[{"id": r[0], "name": f"{r[1]} {r[2]}".strip()} for r in rows])


@app.get("/api/drives")
def drives_list():
    """Connected folders (OneDrive, Google Drive, synced folders on this computer), sign-in state, and the OneDrive /
    Google Drive for desktop folders found here."""
    from yoraito_tax import drives
    store = TaxStore()
    try:
        found = drives.sources(store)
    finally:
        store.close()
    return JSONResponse(content={
        "sources": found, "sync_folders": drives.sync_folders(),
        "providers": {k: {"name": v["name"], "configured": drives.configured(k), "signed_in": drives.signed_in(k),
                          "setting": v["client_id_env"]} for k, v in drives.PROVIDERS.items()}})


@app.post("/api/drives")
def drives_add(payload: dict = Body(default={})):
    """{"kind": "folder" | "onedrive" | "google_drive", "location", "name", "year"}"""
    from yoraito_tax import drives
    store = TaxStore()
    try:
        source = drives.add_source(store, str(payload.get("kind", "")), str(payload.get("location", "")),
                                   str(payload.get("name", "")), int(payload.get("year") or season_year()))
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from None
    except drives.DriveError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None
    finally:
        store.close()
    return JSONResponse(content=source)


@app.post("/api/drives/{source_id}/sync")
def drives_sync(source_id: str):
    """Read the new and changed files into their clients' returns."""
    from yoraito_tax import drives
    store = TaxStore()
    try:
        done = drives.sync_source(store, source_id)
    except drives.DriveError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None
    finally:
        store.close()
    return JSONResponse(content=done)


@app.delete("/api/drives/{source_id}")
def drives_remove(source_id: str):
    from yoraito_tax import drives
    store = TaxStore()
    try:
        drives.remove_source(store, source_id)
    finally:
        store.close()
    return JSONResponse(content={"removed": source_id})


@app.get("/api/drives/signin/{kind}")
def drives_signin(kind: str):
    """The OneDrive or Google Drive sign-in address; it comes back to /oauth/<kind>/callback here."""
    from yoraito_tax import drives
    try:
        return JSONResponse(content={"url": drives.start_login(kind, getattr(app.state, "port", DEFAULT_PORT))})
    except drives.DriveError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None


@app.post("/api/drives/signout/{kind}")
def drives_signout(kind: str):
    from yoraito_tax import drives
    if kind not in drives.PROVIDERS:
        raise HTTPException(status_code=404, detail="Unknown provider")
    drives.sign_out(kind)
    return JSONResponse(content={"signed_out": kind})


@app.get("/oauth/{kind}/callback")
def drives_callback(kind: str, code: str = "", state: str = "", error: str = "", error_description: str = ""):
    """Where Microsoft or Google sends the browser after sign-in. Open without the session (a cross-site redirect
    carries no SameSite=Strict cookie); the single-use state this app issued is what is checked."""
    from fastapi.responses import RedirectResponse
    from yoraito_tax import drives
    home = f"http://127.0.0.1:{getattr(app.state, 'port', DEFAULT_PORT)}/"
    if kind not in drives.PROVIDERS:
        raise HTTPException(status_code=404, detail="Unknown provider")
    if error or not code:
        message = error_description or error or "no code"
        return HTMLResponse(f"<p>Sign-in was not completed: {xml_text(message)}. <a href='{home}'>Back</a></p>", 400)
    try:
        drives.finish_login(kind, code, state)
    except drives.DriveError as failure:
        return HTMLResponse(f"<p>{xml_text(str(failure))} <a href='{home}'>Back</a></p>", 400)
    return RedirectResponse(home + f"?connected={kind}", status_code=303)


@app.post("/api/bulk/export")
def bulk_export_endpoint(payload: dict = Body(default={})):
    """{"return_ids": [...] (default: every ready return), "include_evidence": true}: a ZIP of the IRS forms,
    evidence packs, summary.csv and result.json."""
    from fastapi.responses import Response
    from yoraito_tax.bulk import bulk_export_zip
    store = TaxStore()
    try:
        data = bulk_export_zip(store, payload.get("return_ids") or None, bool(payload.get("include_evidence", True)))
    finally:
        store.close()
    return Response(content=data, media_type="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="yoraito-tax-export.zip"'})


def _clean_ssn(value: str, who: str = "SSN") -> str:
    """###-##-#### from what was typed, "" when nothing was; a 400 when it is not nine digits."""
    digits = "".join(ch for ch in (value or "") if ch.isdigit())
    if not (value or "").strip():
        return ""
    if len(digits) != 9:
        raise HTTPException(status_code=400, detail=f"{who} must be nine digits")
    return f"{digits[:3]}-{digits[3:5]}-{digits[5:]}"


def _clean_zip(value: str) -> str:
    z = (value or "").strip()
    if z and not __import__("re").fullmatch(r"\d{5}(-\d{4})?", z):
        raise HTTPException(status_code=400, detail="ZIP code must be 5 digits (or ZIP+4)")
    return z


@app.post("/api/taxpayer")
def create_taxpayer(first_name: str = Form(...), last_name: str = Form(...),
                    filing_status: str = Form("single"), ssn: str = Form(""),
                    address: str = Form(""), city: str = Form(""), state: str = Form(""), zip_code: str = Form(""),
                    spouse_first_name: str = Form(""), spouse_last_name: str = Form(""), spouse_ssn: str = Form("")):
    import uuid
    from datetime import datetime
    ssn, spouse_ssn, zip_code = _clean_ssn(ssn), _clean_ssn(spouse_ssn, "Spouse's SSN"), _clean_zip(zip_code)
    store = TaxStore()
    try:
        taxpayer = Taxpayer(id=str(uuid.uuid4())[:8], first_name=first_name, last_name=last_name,
                            ssn_encrypted=ssn, address=address.strip(), city=city.strip(), state=state, zip_code=zip_code,
                            filing_status=filing_status, created_at=datetime.now().isoformat())
        store.save_taxpayer(taxpayer)
        store.set_taxpayer_details(taxpayer.id, {"spouse_first_name": spouse_first_name.strip(),
                                                 "spouse_last_name": spouse_last_name.strip(), "spouse_ssn": spouse_ssn})
    finally:
        store.close()
    return JSONResponse(content={"id": taxpayer.id, "name": f"{first_name} {last_name}"})


_DETAIL_COLUMNS = ("first_name", "last_name", "address", "city", "state", "zip", "spouse_first_name", "spouse_last_name")


@app.get("/api/taxpayers/{taxpayer_id}")
def get_taxpayer(taxpayer_id: str):
    """The client's details for the edit dialog. SSNs only masked: the clear value never goes back to the page."""
    from yoraito_tax.secure import mask_ssn
    store = TaxStore()
    try:
        row = store.conn.execute(f"SELECT {', '.join(_DETAIL_COLUMNS)}, ssn_encrypted, spouse_ssn_encrypted FROM taxpayers WHERE id = ?",
                                 [taxpayer_id]).fetchone()
    finally:
        store.close()
    if not row:
        raise HTTPException(status_code=404, detail="Taxpayer not found")
    out = {k: (v or "") for k, v in zip(_DETAIL_COLUMNS, row)}
    return JSONResponse(content={**out, "ssn_masked": mask_ssn(row[-2]), "spouse_ssn_masked": mask_ssn(row[-1])})


@app.post("/api/taxpayers/{taxpayer_id}")
def update_taxpayer(taxpayer_id: str, first_name: str = Form(...), last_name: str = Form(...), ssn: str = Form(""),
                    address: str = Form(""), city: str = Form(""), state: str = Form(""), zip_code: str = Form(""),
                    spouse_first_name: str = Form(""), spouse_last_name: str = Form(""), spouse_ssn: str = Form("")):
    """Name, address and spouse as typed (a blank address field clears it). A blank SSN keeps the stored one, since the
    page only ever sees it masked."""
    from yoraito_tax.secure import protect_ssn
    if not first_name.strip() or not last_name.strip():
        raise HTTPException(status_code=400, detail="First and last name are needed")
    ssn, spouse_ssn, zip_code = _clean_ssn(ssn), _clean_ssn(spouse_ssn, "Spouse's SSN"), _clean_zip(zip_code)
    store = TaxStore()
    try:
        if not store.conn.execute("SELECT 1 FROM taxpayers WHERE id = ?", [taxpayer_id]).fetchone():
            raise HTTPException(status_code=404, detail="Taxpayer not found")
        values = {"first_name": first_name.strip(), "last_name": last_name.strip(), "address": address.strip(), "city": city.strip(),
                  "state": state.strip().upper(), "zip": zip_code, "spouse_first_name": spouse_first_name.strip(),
                  "spouse_last_name": spouse_last_name.strip()}
        if ssn:
            values["ssn_encrypted"] = protect_ssn(ssn)
        if spouse_ssn:
            values["spouse_ssn_encrypted"] = protect_ssn(spouse_ssn)
        store.conn.execute(f"UPDATE taxpayers SET {', '.join(f'{k} = ?' for k in values)} WHERE id = ?", [*values.values(), taxpayer_id])
    finally:
        store.close()
    return get_taxpayer(taxpayer_id)


@app.post("/api/return")
def create_return(taxpayer_id: str = Form(...), year: int = Form(...), filing_status: str = Form("")):
    import uuid
    from datetime import datetime
    store = TaxStore()
    years = store.conn.execute("SELECT id FROM tax_years WHERE year = ?", [year]).fetchone()
    if years:
        year_id = years[0]
    else:
        year_id = str(uuid.uuid4())[:8]
        store.conn.execute("INSERT INTO tax_years (id, year, status, created_at) VALUES (?, ?, ?, ?)",
                           [year_id, year, "draft", datetime.now().isoformat()])
    taxpayer = store.conn.execute("SELECT * FROM taxpayers WHERE id = ?", [taxpayer_id]).fetchone()
    if not taxpayer:
        store.close()
        raise HTTPException(status_code=404, detail="Taxpayer not found")
    fs = filing_status or store.conn.execute("SELECT filing_status FROM taxpayers WHERE id = ?", [taxpayer_id]).fetchone()[0]
    from yoraito_tax.models import TaxReturn
    tax_return = TaxReturn(id=str(uuid.uuid4())[:8], taxpayer_id=taxpayer_id, tax_year_id=year_id, filing_status=fs)
    store.save_return(tax_return)
    store.close()
    return JSONResponse(content={"id": tax_return.id, "year": year, "filing_status": fs, "status": "draft"})


@app.post("/api/ingest")
def ingest_document(file: UploadFile = File(...), taxpayer_id: str = Form(...), year: int = Form(...),
                    accept_proposals: bool = Form(False)):
    from yoraito_tax.safety import UploadRefused, save_upload
    try:
        path = save_upload(file.file, file.filename)
    except UploadRefused as refused:
        raise HTTPException(status_code=refused.status, detail=str(refused)) from None
    from yoraito_tax.returns import ingest_document as ingest
    store = TaxStore()
    try:
        done = ingest(store, str(path), taxpayer_id, year, accept_proposals=accept_proposals,
                      source_name=file.filename)
    finally:
        store.close()
    return JSONResponse(content={**done, "extracted": done["values"]})


@app.get("/api/documents/{doc_id}")
def get_document(doc_id: str):
    """A document with each value, its quote and page, the proposals and the review status, for the review screen."""
    store = TaxStore()
    doc = store.get_document(doc_id)
    store.close()
    if doc is None:
        raise HTTPException(status_code=404, detail="Document not found")
    data = doc.get("extracted_data") or {}
    from yoraito_tax.extract import BOX_LABELS, TEXT_LABELS
    # Every box this form has, so a person can enter one the reader missed (or that a scan does not show)
    boxes = [[field, label] for labels in (BOX_LABELS.get(doc["type"], {}), TEXT_LABELS.get(doc["type"], {}))
             for field, label in labels.items()]
    return JSONResponse(content={"doc_id": doc_id, "type": doc["type"], "review_status": doc.get("review_status"),
                                 "boxes": boxes,
                                 "file": data.get("_source_name"),
                                 "values": data.get("_sources", {}), "proposed": data.get("_proposed", {}),
                                 "accepted": data.get("_accepted", []), "corrections": data.get("_corrections", {}),
                                 "warnings": data.get("_warnings", [])})


@app.post("/api/documents/{doc_id}/review")
def review_document_endpoint(doc_id: str, payload: dict = Body(default={})):
    """The review step: {"accept": [field, ...] or true, "corrections": {field: value}, "unaccept": [field, ...]}."""
    from yoraito_tax.returns import review_document
    store = TaxStore()
    try:
        done = review_document(store, doc_id, payload.get("accept") or False, payload.get("corrections") or {},
                               payload.get("unaccept") or [])
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from None
    finally:
        store.close()
    return JSONResponse(content=done)


@app.post("/api/ingest/batch")
def ingest_batch_endpoint(files: list[UploadFile] = File(...), taxpayer_id: str = Form(...), year: int = Form(...)):
    from yoraito_tax.safety import UploadRefused, save_upload
    paths, names = [], []
    for f in files:
        try:
            paths.append(str(save_upload(f.file, f.filename)))
            names.append(Path(f.filename or "").name)
        except UploadRefused as refused:
            raise HTTPException(status_code=refused.status, detail=f"{f.filename}: {refused}") from None
    from yoraito_tax.batch_ingest import ingest_batch
    results = ingest_batch(paths, taxpayer_id, year, names)
    return JSONResponse(content={"results": results, "count": len(results)})


@app.post("/api/ingest/directory")
def ingest_directory_endpoint(directory: str = Form(...), taxpayer_id: str = Form(...), year: int = Form(...)):
    from yoraito_tax.safety import authorised_folder
    try:
        folder = authorised_folder(directory)
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from None
    from yoraito_tax.batch_ingest import ingest_from_directory
    results = ingest_from_directory(str(folder), taxpayer_id, year)
    return JSONResponse(content={"results": results, "count": len(results)})


@app.post("/api/calculate")
def calculate(return_id: str = Form(...), state: str = Form("")):
    from yoraito_tax.returns import calculate_stored_return
    store = TaxStore()
    try:
        result = calculate_stored_return(store, return_id, state)
    except ValueError as error:
        status = 404 if "not found" in str(error).lower() else 400
        raise HTTPException(status_code=status, detail=str(error)) from None
    finally:
        store.close()
    return JSONResponse(content=result)


@app.post("/api/suggest-deductions")
def api_suggest_deductions(return_id: str = Form(...)):
    store = TaxStore()
    income_items = store.get_income_items(return_id)
    deductions = store.get_deductions(return_id)
    store.close()
    suggestions = suggest_deductions(income_items, deductions)
    return JSONResponse(content={"suggestions": suggestions})


@app.post("/api/check-compliance")
def api_check_compliance(return_id: str = Form(...)):
    store = TaxStore()
    income_items = store.get_income_items(return_id)
    deductions = store.get_deductions(return_id)
    credits = store.get_credits(return_id)
    store.close()
    data = {"income_items": income_items, "deductions": deductions, "credits": credits}
    issues = check_compliance(data)
    return JSONResponse(content={"issues": issues})


@app.get("/api/ai/status")
def ai_status():
    """Is an AI provider configured? Reads saved AI settings / environment; never returns the key."""
    from yoraito_tax import ai_config
    return JSONResponse(content=ai_config.public_status())


@app.get("/api/ai/settings")
def ai_settings_get():
    from yoraito_tax import ai_config
    return JSONResponse(content=ai_config.public_status())


class AiSettingsBody(BaseModel):
    provider: str = "auto"
    model: str = ""
    base_url: str = ""
    api_key: str = ""
    clear_api_key: bool = False


@app.post("/api/ai/settings")
def ai_settings_save(body: AiSettingsBody):
    """Save the AI provider chosen in the app; it takes effect immediately and is stored locally."""
    from yoraito_tax import ai_config
    try:
        status = ai_config.save_settings(body.provider, body.model, body.base_url, body.api_key, body.clear_api_key)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None
    return JSONResponse(content={**status, "saved": True})


@app.post("/api/ask")
def api_ask(return_id: str = Form(...), question: str = Form(...)):
    from yoraito_tax.assistant import ask
    store = TaxStore()
    try:
        done = ask(store, return_id, question)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from None
    finally:
        store.close()
    return JSONResponse(content=__import__("json").loads(__import__("json").dumps(done, default=str)))


@app.post("/api/explain")
def api_explain(concept: str = Form(...)):
    explanation = explain_concept(concept)
    return JSONResponse(content={"explanation": explanation})


@app.post("/api/bulk/create")
def api_bulk_create(name: str = Form(...), year: int = Form(...)):
    import uuid
    from datetime import datetime
    store = TaxStore()
    batch_id = str(uuid.uuid4())[:8]
    store.save_bulk_batch(batch_id, name, 0)
    store.close()
    return JSONResponse(content={"batch_id": batch_id, "name": name})


@app.get("/api/bulk/batches")
def api_bulk_batches():
    store = TaxStore()
    batches = store.get_bulk_batches()
    store.close()
    return JSONResponse(content=batches)


@app.get("/api/bulk/items/{batch_id}")
def api_bulk_items(batch_id: str):
    store = TaxStore()
    items = store.get_bulk_items(batch_id)
    store.close()
    return JSONResponse(content=items)


@app.post("/api/export-pdf")
def api_export_pdf(return_id: str = Form(...)):
    store = TaxStore()
    from yoraito_tax.report import generate_1040_pdf
    import tempfile, os
    tmp = tempfile.mkdtemp()
    path = os.path.join(tmp, "return.pdf")
    try:
        generate_1040_pdf(store, return_id, path)
        store.close()
        from fastapi.responses import FileResponse
        return FileResponse(path, media_type="application/pdf", filename="tax_return.pdf",
                           background=__import__("starlette.background", fromlist=["BackgroundTask"]).BackgroundTask(__import__("shutil").rmtree, tmp, ignore_errors=True))
    except Exception as e:
        store.close()
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/export-evidence")
def api_export_evidence(return_id: str = Form(...)):
    store = TaxStore()
    from yoraito_tax.report import generate_evidence_pack
    import tempfile, os
    tmp = tempfile.mkdtemp()
    path = os.path.join(tmp, "evidence")
    try:
        zip_path = generate_evidence_pack(store, return_id, path)
        store.close()
        from fastapi.responses import FileResponse
        return FileResponse(zip_path, media_type="application/zip", filename="evidence.zip",
                           background=__import__("starlette.background", fromlist=["BackgroundTask"]).BackgroundTask(__import__("shutil").rmtree, tmp, ignore_errors=True))
    except Exception as e:
        store.close()
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/report")
def api_report(return_id: str = Form(...)):
    store = TaxStore()
    from yoraito_tax.report import generate_report
    report = generate_report(store, return_id)
    store.close()
    return JSONResponse(content={"report": report})


@app.post("/api/workpapers")
def api_workpapers(return_id: str = Form(...)):
    store = TaxStore()
    income_items = store.get_income_items(return_id)
    docs = store.get_return_documents(return_id)   # this return's only
    from yoraito_tax.workpapers import build_checklist, match_documents, detect_wrong_year_documents, detect_duplicate_documents, save_workpapers
    checklist = build_checklist(return_id, income_items, docs)
    checklist = match_documents(checklist, docs)
    wrong_year = detect_wrong_year_documents(checklist, docs, store.return_year(return_id) or season_year())
    duplicates = detect_duplicate_documents(docs)
    save_workpapers(store, return_id, checklist)
    store.close()
    return JSONResponse(content={"checklist": checklist, "wrong_year": wrong_year, "duplicates": duplicates})


@app.post("/api/leadsheet")
def api_leadsheet(return_id: str = Form(...)):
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
    return JSONResponse(content={"leadsheet": ls})


@app.post("/api/intake")
def api_intake(return_id: str = Form(...)):
    store = TaxStore()
    docs = store.get_return_documents(return_id)   # this return's only
    from yoraito_tax.intake import read_prior_year_return, build_intake_checklist, get_intake_questions
    prior_info = read_prior_year_return(docs)
    checklist = build_intake_checklist(prior_info, docs)
    questions = get_intake_questions(prior_info, docs)
    store.close()
    return JSONResponse(content={"prior_info": prior_info, "checklist": checklist, "questions": questions})



@app.post("/api/efile/prepare")
def api_prepare_efile(return_id: str = Form(...)):
    from yoraito_tax.efile import prepare_efile_package
    return JSONResponse(content=prepare_efile_package(return_id))


@app.post("/api/efile/validate")
def api_validate_efile(return_id: str = Form(...)):
    from yoraito_tax.efile import validate_efile_eligibility
    return JSONResponse(content=validate_efile_eligibility(return_id))


@app.get("/api/health")
def health():
    return {"status": "ok", "port": int(os.environ.get("YORAITO_PORT", DEFAULT_PORT)), "season_year": season_year()}


INSTALL_KEY_APP = "yoraito-tax"


@app.get("/login")
def login(key: str = ""):
    """The browser's way in: the install key once (in the address the CLI opens), then a session cookie derived from
    it (HttpOnly, SameSite=Strict) and a redirect, so the key leaves the address bar."""
    from fastapi.responses import RedirectResponse
    from yoraito_core import installkey
    expected = getattr(app.state, "install_key", None)
    if not expected or not installkey.matches(expected, key):
        raise HTTPException(status_code=401, detail="Open the address that `yoraito-tax web` printed.")
    response = RedirectResponse("/", status_code=303)
    response.set_cookie(installkey.SESSION_COOKIE, installkey.browser_session_token(expected), httponly=True,
                        samesite="strict", path="/")
    return response


def _install_key_path():
    from yoraito_core.paths import app_dir
    return app_dir("tax") / "install-key"


def install_key() -> str:
    """The per-install key: YORAITO_TAX_INSTALL_KEY, else the key file, else the OS keychain (created on first use).

    The key file lets the desktop shell load the app's login page without asking the keychain from a second
    process. It lives beside the tax data, is written once, and is readable only by this user where the OS
    supports POSIX modes.
    """
    if os.environ.get("YORAITO_TAX_INSTALL_KEY"):
        return os.environ["YORAITO_TAX_INSTALL_KEY"]
    path = _install_key_path()
    if path.is_file():
        saved = path.read_text(encoding="utf-8").strip()
        if saved:
            return saved
    from yoraito_core import installkey
    from yoraito_core.secretstore import KeyringSecretStore
    key = installkey.load_or_create(KeyringSecretStore(), INSTALL_KEY_APP)
    path.write_text(key + "\n", encoding="utf-8")
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return key


def desktop_app():
    """The ASGI app the desktop shell starts: local guard on, key file written before health is ready."""
    port = int(os.environ.get("YORAITO_PORT", DEFAULT_PORT))
    return create_app(port, install_key())


def create_app(port: int, key: str | None = None):
    """The web app behind yoraito-core's LocalGuard: only this machine's loopback Host, only its own Origin, and the
    install key (header) or the browser session cookie on every route except /api/health and /login."""
    from yoraito_core.localapi import LocalGuard
    key = key or install_key()
    app.state.install_key = key
    app.state.port = port                       # for the OneDrive / Google Drive sign-in return address
    return LocalGuard(app, port=port, install_key=lambda: key, open_paths=("/api/health", "/login"))


def main():
    import uvicorn
    import webbrowser
    port = int(os.environ.get("YORAITO_PORT", DEFAULT_PORT))
    key = install_key()
    address = f"http://127.0.0.1:{port}/login?key={key}"
    print(f"Starting yoraito-tax web app. Open: {address}")
    try:
        webbrowser.open(address)
    except Exception:
        pass
    uvicorn.run(create_app(port, key), host="127.0.0.1", port=port)


if __name__ == "__main__":
    main()
