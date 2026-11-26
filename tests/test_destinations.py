"""Sending returns where the firm works: a folder per client (a synced OneDrive / Google Drive folder, a portal's
folder) or each client's Karbon contact. Karbon's API is faked with httpx.MockTransport, following its developer
guides: Authorization: Bearer <GUID>, AccessKey: <JWT>, GET /v3/Contacts?$filter=..., POST /v3/Files (multipart
"file" + "contact_keys")."""

import json
from pathlib import Path
from unittest.mock import patch
from urllib.parse import unquote

import httpx
import pytest
from fastapi.testclient import TestClient
from yoraito_core.paths import app_dir
from yoraito_core.secretstore import MemorySecretStore

from yoraito_tax import cli, destinations, drives, mcp_server
from yoraito_tax.web.app import app

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
DOCS = EXAMPLES / "documents"
TOKEN, KEY = "0b0c1d2e-3f40-4a5b-8c6d-7e8f90a1b2c3", "eyJhbGciOiJSUzI1NiJ9.e30.sig"


@pytest.fixture(autouse=True)
def memory_keychain():
    drives.set_secret_store(MemorySecretStore())
    yield
    drives.set_secret_store(None)


@pytest.fixture
def client():
    with patch("yoraito_tax.parser.get_llm_call", return_value=None):
        yield TestClient(app)


def _season(client) -> dict:
    with open(EXAMPLES / "clients-2025.xlsx", "rb") as fh:
        client.post("/api/bulk/clients/import", files={"file": ("clients-2025.xlsx", fh)}, data={"year": "2025"})
    client.post("/api/bulk/upload", files=[("files", (p.name, p.read_bytes(), "application/pdf"))
                                           for p in sorted(DOCS.glob("*.pdf")) if not p.name.startswith("lee")],
                data={"year": "2025"})
    for doc in client.get("/api/bulk/queue").json():
        client.post(f"/api/documents/{doc['doc_id']}/review", json={"corrections": {}})
    return {r["name"]: r["id"] for r in client.get("/api/returns").json()}


class FakeKarbon:
    contacts = [{"ContactKey": "K-RIVERA", "FullName": "Jordan Rivera", "EmailAddress": "jordan.rivera@example.com"},
                {"ContactKey": "K-CHEN-1", "FullName": "Margaret Chen", "EmailAddress": ""},
                {"ContactKey": "K-CHEN-2", "FullName": "Margaret Chen", "EmailAddress": ""}]

    def __init__(self):
        self.uploads, self.queries = [], []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.headers.get("authorization") != f"Bearer {TOKEN}" or request.headers.get("accesskey") != KEY:
            return httpx.Response(401, json={"error": "unauthorized"})
        if request.url.path == "/v3/Contacts":
            query = unquote(request.url.params["$filter"])
            self.queries.append(query)
            field, _, value = query.partition(" eq ")
            key = {"EmailAddress": "EmailAddress", "FullName": "FullName"}[field]
            want = value.strip("'").replace("''", "'").lower()
            return httpx.Response(200, json={"value": [c for c in self.contacts if c[key].lower() == want and want]})
        if request.url.path == "/v3/Files" and request.method == "POST":
            body = request.content
            name = body.split(b'filename="')[1].split(b'"')[0].decode()
            contact = body.split(b'name="contact_keys"')[1].split(b"\r\n\r\n")[1].split(b"\r\n")[0].decode()
            self.uploads.append((contact, name, len(body)))
            return httpx.Response(201, json={"Id": f"F{len(self.uploads)}", "Name": name})
        return httpx.Response(404)


@pytest.fixture
def karbon(monkeypatch):
    fake = FakeKarbon()
    real = httpx.Client
    monkeypatch.setattr(destinations.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(fake)))
    return fake


def test_karbon_credentials_are_checked_and_kept_in_the_keychain(client):
    assert client.get("/api/destinations").json()["karbon"]["connected"] is False
    bad = client.post("/api/destinations/karbon", json={"token": KEY, "access_key": TOKEN})
    assert bad.status_code == 400 and "not interchangeable" in bad.json()["detail"]
    assert client.post("/api/destinations/karbon", json={"token": TOKEN, "access_key": KEY}).json()["connected"]
    assert drives.secret_store().get("karbon:token") == TOKEN
    assert TOKEN not in json.dumps(client.get("/api/destinations").json())
    client.post("/api/destinations/karbon", json={})
    assert destinations.karbon_credentials() is None


def test_returns_go_to_each_clients_karbon_contact(client, karbon):
    ids = _season(client)
    client.post("/api/destinations/karbon", json={"token": TOKEN, "access_key": KEY})
    results = {r["client"]: r for r in client.post("/api/bulk/send", json={
        "return_ids": list(ids.values()), "to": "karbon"}).json()["results"]}
    assert results["Jordan Rivera"]["status"] == "sent"
    assert results["Jordan Rivera"]["to"] == "Karbon contact with email jordan.rivera@example.com"
    assert sorted(f["file"] for f in results["Jordan Rivera"]["files"]) == [
        "Jordan_Rivera_2025 IRS forms.pdf", "Jordan_Rivera_2025 input sheet.xlsx",
        "Jordan_Rivera_2025 source documents.pdf"]
    assert {c for c, _, _ in karbon.uploads} == {"K-RIVERA"}                  # nothing sent anywhere else
    assert results["Margaret Chen"]["status"] == "skipped" and "2 Karbon contacts are named Margaret Chen" in \
        results["Margaret Chen"]["reason"]
    assert results["Sam Okafor"]["reason"].startswith("no Karbon contact named Sam Okafor")
    assert "EmailAddress eq 'jordan.rivera@example.com'" in karbon.queries


def test_karbon_refusals(client, karbon):
    ids = _season(client)
    reply = client.post("/api/bulk/send", json={"return_ids": [ids["Jordan Rivera"]], "to": "karbon"})
    assert reply.status_code == 400 and "not connected" in reply.json()["detail"]
    drives.secret_store().set("karbon:token", TOKEN)
    drives.secret_store().set("karbon:access_key", "eyJwrong")
    reply = client.post("/api/bulk/send", json={"return_ids": [ids["Jordan Rivera"]], "to": "karbon"})
    assert reply.status_code == 400 and "401" in reply.json()["detail"] and karbon.uploads == []


def test_returns_go_to_a_folder(client, tmp_path, monkeypatch, capsys):
    ids = _season(client)
    refused = client.post("/api/bulk/send", json={"return_ids": [ids["Sam Okafor"]], "to": "folder",
                                                  "folder": str(tmp_path)})
    assert refused.status_code == 403
    monkeypatch.setenv("YORAITO_TAX_INGEST_DIRS", str(tmp_path))
    done = client.post("/api/bulk/send", json={"return_ids": [ids["Sam Okafor"], ids["Margaret Chen"]], "to": "folder",
                                               "folder": str(tmp_path / "Clients 2025")}).json()["results"]
    assert [r["status"] for r in done] == ["sent", "sent"]
    assert sorted(p.name for p in (tmp_path / "Clients 2025" / "Margaret_Chen_2025").iterdir()) == [
        "Margaret_Chen_2025 Form 8949 sales.csv", "Margaret_Chen_2025 Form 8949 sales.xlsx",
        "Margaret_Chen_2025 IRS forms.pdf", "Margaret_Chen_2025 input sheet.xlsx",
        "Margaret_Chen_2025 source documents.pdf"]
    cli.main(["send", "folder", str(tmp_path / "cli"), ids["Jordan Rivera"]])
    assert "Jordan_Rivera_2025: sent" in capsys.readouterr().out
    exports = app_dir("tax") / "exports" / "for portal"
    written = json.loads(mcp_server.tax_send_to_folder([ids["Sam Okafor"]], str(exports)))
    assert written[0]["status"] == "sent" and (exports / "Sam_Okafor_2025").is_dir()
    with pytest.raises(PermissionError):
        mcp_server.tax_send_to_folder([ids["Sam Okafor"]], str(Path.home() / "elsewhere"))
