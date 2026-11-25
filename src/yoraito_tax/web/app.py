"""FastAPI web application for yoraito-tax."""

from __future__ import annotations

import json
import os
from pathlib import Path

from fastapi import Body, FastAPI, Form, HTTPException, UploadFile, File
from fastapi.responses import HTMLResponse, JSONResponse

from yoraito_tax.storage import TaxStore
from yoraito_tax.models import Taxpayer, FilingStatus, TaxReturn, ReturnStatus
from yoraito_tax.calculator import calculate_full_return
from yoraito_tax.parser import parse_pdf, detect_document_type
from yoraito_tax.ai import suggest_deductions, check_compliance, explain_concept
from yoraito_tax.ai import suggest_deductions, check_compliance, explain_concept

DEFAULT_PORT = 17845

app = FastAPI(title="yoraito-tax", description="US individual tax preparation (Form 1040)", version="0.1.0")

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


@app.post("/api/taxpayer")
def create_taxpayer(first_name: str = Form(...), last_name: str = Form(...),
                    filing_status: str = Form("single"), ssn: str = Form(""),
                    address: str = Form(""), city: str = Form(""), state: str = Form(""), zip_code: str = Form("")):
    import uuid
    from datetime import datetime
    store = TaxStore()
    taxpayer = Taxpayer(id=str(uuid.uuid4())[:8], first_name=first_name, last_name=last_name,
                        ssn_encrypted=ssn, address=address, city=city, state=state, zip_code=zip_code,
                        filing_status=filing_status, created_at=datetime.now().isoformat())
    store.save_taxpayer(taxpayer)
    store.close()
    return JSONResponse(content={"id": taxpayer.id, "name": f"{first_name} {last_name}"})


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
    fs = filing_status or taxpayer[7]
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
        done = ingest(store, str(path), taxpayer_id, year, accept_proposals=accept_proposals)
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
    return JSONResponse(content={"doc_id": doc_id, "type": doc["type"], "review_status": doc.get("review_status"),
                                 "values": data.get("_sources", {}), "proposed": data.get("_proposed", {}),
                                 "corrections": data.get("_corrections", {})})


@app.post("/api/documents/{doc_id}/review")
def review_document_endpoint(doc_id: str, payload: dict = Body(default={})):
    """The review step: {"accept": [field, ...] or true, "corrections": {field: value}}."""
    from yoraito_tax.returns import review_document
    store = TaxStore()
    try:
        done = review_document(store, doc_id, payload.get("accept") or False, payload.get("corrections") or {})
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from None
    finally:
        store.close()
    return JSONResponse(content=done)


@app.post("/api/ingest/batch")
def ingest_batch_endpoint(files: list[UploadFile] = File(...), taxpayer_id: str = Form(...), year: int = Form(...)):
    from yoraito_tax.safety import UploadRefused, save_upload
    paths = []
    for f in files:
        try:
            paths.append(str(save_upload(f.file, f.filename)))
        except UploadRefused as refused:
            raise HTTPException(status_code=refused.status, detail=f"{f.filename}: {refused}") from None
    from yoraito_tax.batch_ingest import ingest_batch
    results = ingest_batch(paths, taxpayer_id, year)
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
    return JSONResponse(content={"checklist": checklist, "wrong_year": wrong_year, "duplicates": duplicates})


@app.post("/api/leadsheet")
def api_leadsheet(return_id: str = Form(...)):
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
    return JSONResponse(content={"leadsheet": ls})


@app.post("/api/intake")
def api_intake(return_id: str = Form(...)):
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
    return {"status": "ok", "port": int(os.environ.get("YORAITO_PORT", DEFAULT_PORT))}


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


def install_key() -> str:
    """The per-install key: YORAITO_TAX_INSTALL_KEY, else the OS keychain (created on first use)."""
    if os.environ.get("YORAITO_TAX_INSTALL_KEY"):
        return os.environ["YORAITO_TAX_INSTALL_KEY"]
    from yoraito_core import installkey
    from yoraito_core.secretstore import KeyringSecretStore
    return installkey.load_or_create(KeyringSecretStore(), INSTALL_KEY_APP)


def create_app(port: int, key: str | None = None):
    """The web app behind yoraito-core's LocalGuard: only this machine's loopback Host, only its own Origin, and the
    install key (header) or the browser session cookie on every route except /api/health and /login."""
    from yoraito_core.localapi import LocalGuard
    key = key or install_key()
    app.state.install_key = key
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
