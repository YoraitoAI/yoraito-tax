"""A return's history on yoraito-core storage: each version of its lines is a core snapshot.

The working records (taxpayers, documents, income items) stay in the app's DuckDB file under core's app_dir. The
lines of the return as calculated (the 1040 and every schedule, with where each came from) are written to
yoraito_core.storage.SnapshotStore with a product schema, `tax_return_lines`, registered in core's dataset table: one
partition per return, a new snapshot only when something changed. Any earlier version can be read back and compared.
"""

from __future__ import annotations

import json

import pyarrow as pa
from yoraito_core import ledger
from yoraito_core.paths import app_dir
from yoraito_core.storage import SnapshotStore

DATASET = "tax_return_lines"
RETURN_LINES = pa.schema([
    pa.field("return_id", pa.string(), nullable=False),
    pa.field("tax_year", pa.int32()),
    pa.field("form", pa.string(), nullable=False),          # "1040", "schedule_1", "form_8962", ...
    pa.field("line", pa.string(), nullable=False),
    pa.field("amount", pa.int64()),
    pa.field("sources", pa.string()),                       # JSON list: the documents or forms the line came from
])
ledger.DATASETS.setdefault(DATASET, RETURN_LINES)            # the product schema


def _store() -> SnapshotStore:
    root = app_dir("tax") / "history"
    root.mkdir(parents=True, exist_ok=True)
    return SnapshotStore(root)


def _tenant(store, return_id: str) -> str:
    row = store.conn.execute("SELECT taxpayer_id FROM tax_returns WHERE id = ?", [return_id]).fetchone()
    if not row:
        raise ValueError("Return not found")
    return f"taxpayer-{row[0]}"


def snapshot_return(store, return_id: str) -> dict:
    """Write the return's current lines as a snapshot (none if nothing changed since the last one)."""
    from .forms import form_1040
    from .returns import calculate_stored_return
    result = calculate_stored_return(store, return_id)
    form = form_1040(result, store.get_income_items(return_id))
    rows = [("1040", line, e) for line, e in form["lines"].items()]
    rows += [(kind, line, e) for kind, s in form["schedules"].items() for line, e in s["lines"].items()]
    table = pa.table({
        "return_id": [return_id] * len(rows), "tax_year": [result.get("tax_year")] * len(rows),
        "form": [r[0] for r in rows], "line": [r[1] for r in rows], "amount": [r[2]["amount"] for r in rows],
        "sources": [json.dumps(r[2]["from"]) for r in rows],
    }, schema=RETURN_LINES)
    info, created = _store().write(_tenant(store, return_id), DATASET, table, params={"return_id": return_id},
                                   partition=return_id)
    return {**info.to_dict(), "created": created}


def return_history(store, return_id: str) -> list[dict]:
    """The return's snapshots, oldest first."""
    infos = _store().snapshots(_tenant(store, return_id), DATASET)
    return [i.to_dict() for i in infos if i.partition == return_id]


def compare_versions(store, return_id: str, before: str, after: str) -> list[dict]:
    """The lines that differ between two snapshots of the return: [{form, line, before, after}]."""
    tenant = _tenant(store, return_id)
    old = {(r["form"], r["line"]): r["amount"] for r in _store().read(tenant, DATASET, before)[1].to_pylist()}
    new = {(r["form"], r["line"]): r["amount"] for r in _store().read(tenant, DATASET, after)[1].to_pylist()}
    return [{"form": k[0], "line": k[1], "before": old.get(k), "after": new.get(k)}
            for k in sorted(set(old) | set(new)) if old.get(k) != new.get(k)]
