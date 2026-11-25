"""yoraito-core adoption: the MCP server on yoraito_core.mcp (AI boundary, read/write hints, audit log), the
evidence pack on yoraito_core.evidence, the return's versions on yoraito_core.storage; documents per return."""

import asyncio
import json
import zipfile
from unittest.mock import patch

import pytest
from reportlab.pdfgen import canvas

from yoraito_core.evidence import EvidencePack
from yoraito_core.mcp import AI_BOUNDARY
from yoraito_tax import mcp_server
from yoraito_tax.history import compare_versions, return_history, snapshot_return
from yoraito_tax.models import IncomeItem, TaxReturn, Taxpayer
from yoraito_tax.returns import ingest_document
from yoraito_tax.storage import TaxStore


def _w2(path, wages="82,000.00"):
    c = canvas.Canvas(str(path), pagesize=(612, 792))
    c.setFont("Helvetica", 7)
    c.drawString(40, 770, "Form W-2 Wage and Tax Statement 2025")
    for n, (label, value) in enumerate([("1 Wages, tips, other compensation", wages),
                                        ("2 Federal income tax withheld", "9,400.00")]):
        c.drawString(40 + 280 * n, 730, label)
        c.drawString(45 + 280 * n, 719, value)
    c.save()
    return str(path)


def _return(store, tid):
    store.save_taxpayer(Taxpayer(id=tid, first_name="Dana", last_name=f"Example{tid}"))
    if not store.conn.execute("SELECT 1 FROM tax_years WHERE id = 'y1'").fetchone():
        store.conn.execute("INSERT INTO tax_years (id, year, status, created_at) VALUES ('y1', 2025, 'draft', now())")
    store.save_return(TaxReturn(id=f"r{tid}", taxpayer_id=tid, tax_year_id="y1", filing_status="single"))
    return f"r{tid}"


@pytest.fixture(autouse=True)
def no_model():
    with patch("yoraito_tax.parser.get_llm_call", return_value=None):
        yield


def test_the_mcp_server_carries_the_ai_boundary_and_read_write_hints():
    assert AI_BOUNDARY.splitlines()[1] in mcp_server.mcp.instructions
    tools = {t.name: t for t in asyncio.run(mcp_server.mcp.list_tools())}
    assert tools["tax_calculate"].annotations.read_only_hint is True
    assert tools["tax_ingest_document"].annotations.read_only_hint is False
    assert tools["tax_ask"].annotations.open_world_hint is True              # may reach the configured model
    assert len(mcp_server.TOOLS) == len(tools)


def test_every_mcp_call_is_in_the_hash_chained_audit_log(tmp_path):
    mcp_server.AUDIT.path = tmp_path / "mcp_tool_calls.jsonl"
    try:
        asyncio.run(mcp_server.mcp.call_tool("tax_check_updates", {}))
        asyncio.run(mcp_server.mcp.call_tool("tax_history", {"return_id": "missing"}))   # fails: logged as an error
    except Exception:
        pass
    status = {e["tool"]: e["status"] for e in mcp_server.AUDIT.entries()}      # newest first
    assert status == {"tax_check_updates": "ok", "tax_history": "error"}
    assert mcp_server.AUDIT.verify()[0] is True


def test_the_evidence_pack_is_core_s_and_verifies(tmp_path):
    store = TaxStore()
    rid = _return(store, "1")
    done = ingest_document(store, _w2(tmp_path / "w2.pdf"), "1", 2025)
    from yoraito_tax.report import generate_evidence_pack
    pack = generate_evidence_pack(store, rid, str(tmp_path / "evidence"))
    store.close()
    check = EvidencePack.verify(pack)
    assert check["ok"] is True and check["chain"] > 3
    with zipfile.ZipFile(pack) as z:
        names = set(z.namelist())
        manifest = json.loads(z.read("manifest.json"))
    assert {f"files/documents/{done['doc_id']}.pdf", "files/form_1040.pdf", "files/evidence.json"} <= names
    kinds = [e.get("kind") for e in manifest["chain"]]
    assert "form_1040_line" in kinds and "link.added" in kinds, sorted(set(kinds))


def test_versions_of_a_return_on_core_storage():
    store = TaxStore()
    rid = _return(store, "2")
    store.save_income_item(IncomeItem(id="i1", return_id=rid, type="wages", amount=60000, description="Wages"))
    first = snapshot_return(store, rid)
    assert first["created"] is True and snapshot_return(store, rid)["created"] is False     # unchanged: no new one
    store.save_income_item(IncomeItem(id="i2", return_id=rid, type="interest", amount=500, description="Interest"))
    second = snapshot_return(store, rid)
    versions = return_history(store, rid)
    changes = compare_versions(store, rid, first["snapshot_id"], second["snapshot_id"])
    store.close()
    assert [v["snapshot_id"] for v in versions] == [first["snapshot_id"], second["snapshot_id"]]
    assert {"form": "1040", "line": "2b", "before": None, "after": 500} in changes
    out = json.loads(mcp_server.tax_history(rid))
    assert len(out["versions"]) == 2


def test_workpapers_only_see_the_return_s_own_documents(tmp_path):
    store = TaxStore()
    r1, r2 = _return(store, "3"), _return(store, "4")
    ingest_document(store, _w2(tmp_path / "a.pdf"), "3", 2025)
    other = ingest_document(store, _w2(tmp_path / "b.pdf", "99,000.00"), "4", 2025)
    store.close()
    out = json.loads(mcp_server.tax_workpapers(r1))               # used to fail: match_documents does not exist
    assert other["doc_id"] not in json.dumps(out)
