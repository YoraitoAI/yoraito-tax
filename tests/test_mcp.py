"""Tests for yoraito-tax MCP server."""

import sys
import asyncio
from pathlib import Path

sys.path.insert(0, "src")

from yoraito_tax.mcp_server import mcp


def test_list_tools():
    async def main():
        tools = await mcp.list_tools()
        names = [t.name for t in tools]
        assert "tax_create_taxpayer" in names
        assert "tax_create_return" in names
        assert "tax_ingest_document" in names
        assert "tax_calculate" in names
        assert "tax_deductions" in names
        assert "tax_credits" in names
        assert "tax_suggest_deductions" in names
        assert "tax_check_compliance" in names
        assert "tax_explain" in names
        assert "tax_generate_forms" in names
        assert "tax_export" in names
        assert "tax_lineage" in names
        assert "tax_review_document" in names                 # the review step (one ingest path)
        assert "tax_ask" in names                               # Yoraito AI on a return
        assert "tax_history" in names                           # return versions on core storage
        assert {"tax_bulk_status", "tax_bulk_export"} <= set(names)   # bulk mode
        assert {"tax_bulk_import_clients", "tax_bulk_upload"} <= set(names)   # bulk upload
        assert {"tax_drive_sources", "tax_drive_sync"} <= set(names)   # connected folders
        assert {"tax_prior_year_import", "tax_expected_documents"} <= set(names)   # last year's return
        assert "tax_software_export" in names                       # for the firm's tax software
        assert "tax_send_to_folder" in names                        # sending to a folder
        assert len(names) == 35
    asyncio.run(main())


def test_tax_explain():
    async def main():
        result = await mcp.call_tool("tax_explain", {"concept": "standard deduction"})
        assert result is not None
    asyncio.run(main())
