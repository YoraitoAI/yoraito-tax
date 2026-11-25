"""Bulk mode: each client's stage, one review queue across clients, bulk export of ready returns (CLI, web, MCP), and
the MCP server writing files only inside safe folders."""

import csv
import io
import json
import zipfile
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas

from yoraito_tax import cli, mcp_server
from yoraito_tax.bulk import bulk_export, client_list, return_status, review_queue
from yoraito_tax.safety import output_path
from yoraito_tax.storage import TaxStore
from yoraito_tax.web.app import app


def _w2(path, wages="64,000.00"):
    c = canvas.Canvas(str(path), pagesize=(612, 792))
    c.setFont("Helvetica", 7)
    c.drawString(40, 770, "Form W-2 Wage and Tax Statement 2025")
    for n, (label, value) in enumerate([("1 Wages, tips, other compensation", wages),
                                        ("2 Federal income tax withheld", "6,100.00")]):
        c.drawString(40 + 280 * n, 730, label)
        c.drawString(45 + 280 * n, 719, value)
    c.save()
    return str(path)


@pytest.fixture
def client():
    with patch("yoraito_tax.parser.get_llm_call", return_value=None):
        yield TestClient(app)


def _client_return(client, tmp_path, first, last, *, document=True, review=True, answer=True):
    tp = client.post("/api/taxpayer", data={"first_name": first, "last_name": last, "filing_status": "single"}).json()
    ret = client.post("/api/return", data={"taxpayer_id": tp["id"], "year": "2025"}).json()
    doc = None
    if document:
        with open(_w2(tmp_path / f"{first}.pdf"), "rb") as f:
            doc = client.post("/api/ingest", files={"file": ("w2.pdf", f, "application/pdf")},
                              data={"taxpayer_id": tp["id"], "year": "2025"}).json()["doc_id"]
        if review:
            client.post(f"/api/documents/{doc}/review", json={"corrections": {}})
    if answer:
        client.post(f"/api/returns/{ret['id']}/answers", json={"digital_assets": False})
    return ret["id"], doc


def test_each_return_has_its_stage(client, tmp_path):
    empty, _ = _client_return(client, tmp_path, "Ann", "Empty", document=False)
    unreviewed, doc = _client_return(client, tmp_path, "Ben", "Unreviewed", review=False)
    unanswered, _ = _client_return(client, tmp_path, "Cy", "Unanswered", answer=False)
    ready, _ = _client_return(client, tmp_path, "Di", "Ready")
    store = TaxStore()
    try:
        stages = {c["return_id"]: c["stage"] for c in client_list(store)}
        assert stages == {empty: "needs_documents", unreviewed: "to_review", unanswered: "questions", ready: "ready"}
        assert return_status(store, unanswered)["open_questions"] == ["digital_assets"]
        assert [c["name"] for c in client_list(store, 2025)] == ["Ann Empty", "Di Ready", "Cy Unanswered", "Ben Unreviewed"]
        assert client_list(store, 2024) == []
        queue = review_queue(store)
        assert [(d["doc_id"], d["return_id"], d["name"]) for d in queue] == [(doc, unreviewed, "Ben Unreviewed")]
        assert queue[0]["values"] >= 2
    finally:
        store.close()


def test_bulk_export_writes_ready_returns_and_skips_the_rest(client, tmp_path):
    ready, _ = _client_return(client, tmp_path, "Di", "Ready")
    unreviewed, _ = _client_return(client, tmp_path, "Ben", "Unreviewed", review=False)
    out = tmp_path / "out"
    store = TaxStore()
    try:
        result = bulk_export(store, [ready, unreviewed, "nope"], str(out))
        assert [e["return_id"] for e in result["exported"]] == [ready]
        assert {s["return_id"]: s["reason"] for s in result["skipped"]} == {unreviewed: "to_review", "nope": "not found"}
        files = result["exported"][0]["files"]
        assert files[0] == "Di_Ready_2025.pdf" and all((out / f).exists() for f in files)
        rows = list(csv.DictReader((out / "summary.csv").open(encoding="utf-8")))
        assert [(r["name"], r["return_id"]) for r in rows] == [("Di Ready", ready)]
        assert return_status(store, ready)["stage"] == "exported"            # until its lines change
        # Default: every ready return; an exported one is no longer "ready"
        assert bulk_export(store, None, str(tmp_path / "again"))["exported"] == []
    finally:
        store.close()
    # A correction changes the lines: the return is ready to export again
    doc = client.get(f"/api/returns/{ready}").json()["documents"][0]["doc_id"]
    client.post(f"/api/documents/{doc}/review", json={"corrections": {"wages": 70000}})
    store = TaxStore()
    try:
        assert return_status(store, ready)["stage"] == "ready"
    finally:
        store.close()


def test_cli_bulk_export_really_writes_files(client, tmp_path, capsys):
    ready, _ = _client_return(client, tmp_path, "Di", "Ready")
    store = TaxStore()
    store.save_bulk_batch("b1", "Batch", 1)
    store.add_bulk_item("i1", "b1", ready, "Di Ready")
    store.close()
    out = tmp_path / "cli-out"
    cli.main(["bulk", "export", "b1", "--out-dir", str(out)])
    assert (out / "Di_Ready_2025.pdf").exists() and (out / "summary.csv").exists()
    assert "Exported 1 return(s)" in capsys.readouterr().out
    store = TaxStore()
    assert store.get_bulk_items("b1")[0]["status"] == "exported"
    store.close()
    cli.main(["bulk", "clients", "--year", "2025"])
    cli.main(["bulk", "queue"])
    printed = capsys.readouterr().out
    assert "[exported] Di Ready 2025" in printed and "0 document(s) to review." in printed


def test_cli_bulk_export_force_includes_returns_not_ready(client, tmp_path, capsys):
    open_doc, _ = _client_return(client, tmp_path, "Ben", "Unreviewed", review=False)
    store = TaxStore()
    store.save_bulk_batch("b2", "Batch", 1)
    store.add_bulk_item("i2", "b2", open_doc, "Ben Unreviewed")
    store.close()
    cli.main(["bulk", "export", "b2", "--out-dir", str(tmp_path / "a")])
    assert "skipped Ben Unreviewed: to_review" in capsys.readouterr().out
    cli.main(["bulk", "export", "b2", "--out-dir", str(tmp_path / "b"), "--force"])
    assert (tmp_path / "b" / "Ben_Unreviewed_2025.pdf").exists()


def test_web_bulk_endpoints(client, tmp_path):
    ready, _ = _client_return(client, tmp_path, "Di", "Ready")
    _client_return(client, tmp_path, "Ben", "Unreviewed", review=False)
    stages = {c["name"]: c["stage"] for c in client.get("/api/bulk/clients").json()}
    assert stages == {"Di Ready": "ready", "Ben Unreviewed": "to_review"}
    assert [d["name"] for d in client.get("/api/bulk/queue").json()] == ["Ben Unreviewed"]
    response = client.post("/api/bulk/export", json={"return_ids": [ready]})
    assert response.headers["content-type"] == "application/zip"
    names = zipfile.ZipFile(io.BytesIO(response.content)).namelist()
    assert {"Di_Ready_2025.pdf", "summary.csv", "result.json"} <= set(names)
    assert 'id="all-clients"' in client.get("/").text


def test_mcp_bulk_tools(client, tmp_path):
    ready, _ = _client_return(client, tmp_path, "Di", "Ready")
    status = json.loads(mcp_server.tax_bulk_status(2025))
    assert status["clients"][0]["stage"] == "ready" and status["review_queue"] == []
    done = json.loads(mcp_server.tax_bulk_export())
    from yoraito_core.paths import app_dir
    folder = Path(done["out_dir"])
    assert (app_dir("tax") / "exports").resolve() in folder.resolve().parents
    assert (folder / "Di_Ready_2025.pdf").exists() and [e["return_id"] for e in done["exported"]] == [ready]


def test_mcp_writes_only_inside_safe_folders(tmp_path, monkeypatch):
    from yoraito_core.paths import app_dir
    exports = (app_dir("tax") / "exports").resolve()
    assert output_path("r.pdf", "return.pdf") == exports / "r.pdf"
    assert output_path("", "return.pdf") == exports / "return.pdf"
    outside = tmp_path / "elsewhere" / "r.pdf"
    assert output_path(str(outside), "return.pdf") == exports / "r.pdf"            # not where it asked
    assert output_path(str(exports / ".." / ".." / "x.pdf"), "return.pdf").parent == exports
    monkeypatch.setenv("YORAITO_TAX_INGEST_DIRS", str(tmp_path))
    assert output_path(str(outside), "return.pdf") == outside.resolve()            # an authorised folder
