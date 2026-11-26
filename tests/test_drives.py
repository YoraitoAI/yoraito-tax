"""Documents from OneDrive, Google Drive and synced folders: sign-in (PKCE, single-use state, tokens in the keychain),
listing with paging and subfolders, downloads, refresh, and syncs that read only new or changed files into the right
clients' returns. Microsoft Graph and the Google Drive API are faked with httpx.MockTransport."""

import json
import shutil
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient
from yoraito_core.secretstore import MemorySecretStore

from yoraito_tax import cli, drives, mcp_server
from yoraito_tax.storage import TaxStore
from yoraito_tax.web.app import app

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
DOCS = EXAMPLES / "documents"


@pytest.fixture(autouse=True)
def memory_keychain(monkeypatch):
    drives.set_secret_store(MemorySecretStore())
    monkeypatch.setenv("YORAITO_TAX_ONEDRIVE_CLIENT_ID", "od-client")
    monkeypatch.setenv("YORAITO_TAX_GOOGLE_CLIENT_ID", "g-client")
    monkeypatch.setenv("YORAITO_TAX_GOOGLE_CLIENT_SECRET", "g-desktop-secret")
    yield
    drives.set_secret_store(None)


@pytest.fixture
def client():
    with patch("yoraito_tax.parser.get_llm_call", return_value=None):
        yield TestClient(app)


def _clients(client):
    with open(EXAMPLES / "clients-2025.xlsx", "rb") as fh:
        client.post("/api/bulk/clients/import", files={"file": ("clients-2025.xlsx", fh)}, data={"year": "2025"})


def _per_client_folder(root: Path) -> Path:
    """The way firms keep documents: one subfolder per client, the same file names in each."""
    for pdf in DOCS.glob("*.pdf"):
        who, rest = pdf.name.split("-", 1)
        (root / who.capitalize()).mkdir(parents=True, exist_ok=True)
        shutil.copy(pdf, root / who.capitalize() / rest)                  # Rivera/w2-jordan.pdf, Lee/1099-int.pdf
    shutil.copy(DOCS / "rivera-1099-int.pdf", root / "Rivera" / "1099.pdf")
    shutil.copy(DOCS / "okafor-1099-int.pdf", root / "Okafor" / "1099.pdf")  # same name, two clients
    return root


# ---------------------------------------------------------------------------------------------------------------------
# A folder on this computer (OneDrive / Google Drive for desktop sync folder)
# ---------------------------------------------------------------------------------------------------------------------

def test_a_synced_folder_reads_new_and_changed_files_once(client, tmp_path, monkeypatch):
    root = _per_client_folder(tmp_path / "OneDrive - Firm" / "Clients 2025")
    monkeypatch.setenv("YORAITO_TAX_INGEST_DIRS", str(tmp_path))
    _clients(client)
    source = client.post("/api/drives", json={"kind": "folder", "location": str(root), "year": 2025}).json()
    first = client.post(f"/api/drives/{source['id']}/sync").json()
    assert first["listed"] == 18 and first["new_or_changed"] == 18
    assert first["matched"] == 17 and first["unmatched"] == 1               # Lee is not a client
    by_client = {}
    for r in first["results"]:
        by_client.setdefault(r.get("client"), []).append(r["file"])
    assert by_client["Sam Okafor"].count("1099.pdf") == 1 and by_client["Jordan Rivera"].count("1099.pdf") == 1
    again = client.post(f"/api/drives/{source['id']}/sync").json()
    assert again["new_or_changed"] == 0 and again["unchanged"] == 18 and again["results"] == []
    time.sleep(0.01)
    (root / "Chen" / "1099-r.pdf").write_bytes((DOCS / "chen-1099-r.pdf").read_bytes())   # replaced: read again
    changed = client.post(f"/api/drives/{source['id']}/sync").json()
    assert changed["new_or_changed"] == 1 and changed["results"][0]["client"] == "Margaret Chen"
    listed = client.get("/api/drives").json()["sources"][0]
    assert listed["files_read"] == 18 and listed["unmatched"] == 1 and listed["last_sync"]


def test_a_folder_outside_the_allowed_places_is_refused(client, tmp_path):
    reply = client.post("/api/drives", json={"kind": "folder", "location": str(tmp_path), "year": 2025})
    assert reply.status_code == 403 and "OneDrive or Google Drive folder" in reply.json()["detail"]


def test_sync_folders_found_on_this_computer(tmp_path, monkeypatch):
    (tmp_path / "OneDrive - Contoso CPA").mkdir()
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setenv("OneDriveCommercial", str(tmp_path / "OneDrive - Contoso CPA"))
    found = drives.sync_folders()
    assert {"provider": "OneDrive", "path": str(tmp_path / "OneDrive - Contoso CPA")} in found
    assert len([f for f in found if "Contoso" in f["path"]]) == 1          # the env var and the folder: one entry


# ---------------------------------------------------------------------------------------------------------------------
# OneDrive (Microsoft Graph) and Google Drive, faked
# ---------------------------------------------------------------------------------------------------------------------

class FakeClouds:
    """Token endpoints for both providers, Microsoft Graph and the Drive API, serving the sample documents."""

    def __init__(self):
        self.calls, self.token_requests = [], []
        self.files = {f"id-{p.stem}": p for p in DOCS.glob("*.pdf")}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url, host = request.url, request.url.host
        self.calls.append((str(url), request.headers.get("authorization")))
        if url.path.endswith("/oauth2/v2.0/token") or host == "oauth2.googleapis.com":
            form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
            self.token_requests.append(form)
            if form.get("code") == "bad":
                return httpx.Response(400, json={"error": "invalid_grant", "error_description": "code expired"})
            body = {"access_token": f"access-{len(self.token_requests)}", "expires_in": 3600}
            if form["grant_type"] == "authorization_code" or host != "oauth2.googleapis.com":
                body["refresh_token"] = f"refresh-{len(self.token_requests)}"      # Microsoft rotates
            return httpx.Response(200, json=body)
        if host == "graph.microsoft.com":
            return self.graph(request)
        if host == "www.googleapis.com":
            return self.google(request)
        if host == "download.example.net":                               # the pre-authenticated download address
            assert request.headers.get("authorization") is None
            return httpx.Response(200, content=self.files[url.params["id"]].read_bytes())
        return httpx.Response(404)

    def graph(self, request):
        path = request.url.path
        if path == "/v1.0/me/drive/root:/Clients 2025:/children":
            names = [f for f in self.files if not f.startswith("id-lee")]
            first = names[:8]
            return httpx.Response(200, json={"value": [{"id": f, "name": self.files[f].name, "cTag": "c1", "size": 9,
                                                        "file": {}} for f in first]
                                             + [{"id": "sub", "name": "More", "folder": {"childCount": 1}}],
                                             "@odata.nextLink": "https://graph.microsoft.com/v1.0/next-page"})
        if path == "/v1.0/next-page":
            return httpx.Response(200, json={"value": [{"id": f, "name": self.files[f].name, "cTag": "c1", "size": 9,
                                                        "file": {}} for f in [f for f in self.files
                                                                              if not f.startswith("id-lee")][8:]]})
        if path == "/v1.0/me/drive/items/sub/children":
            return httpx.Response(200, json={"value": [{"id": "id-lee-1099-int", "name": "lee-1099-int.pdf",
                                                        "cTag": "c1", "size": 9, "file": {}},
                                                       {"id": "x", "name": "notes.docx", "file": {}}]})
        if path.startswith("/v1.0/me/drive/items/") and path.endswith("/content"):
            item = path.split("/")[-2]
            return httpx.Response(302, headers={"location": f"https://download.example.net/f?id={item}"})
        if path.startswith("/v1.0/me/drive/root:/"):
            return httpx.Response(404, json={"error": {"code": "itemNotFound"}})
        return httpx.Response(404)

    def google(self, request):
        q = request.url.params.get("q", "")
        if request.url.params.get("alt") == "media":
            return httpx.Response(200, content=self.files[request.url.path.split("/")[-1]].read_bytes())
        if q.startswith("name = 'Clients 2025' and 'root' in parents"):
            return httpx.Response(200, json={"files": [{"id": "folder-1", "name": "Clients 2025",
                                                        "mimeType": "application/vnd.google-apps.folder"}]})
        if q.startswith("name = "):
            return httpx.Response(200, json={"files": []})
        if q == "'folder-1' in parents and trashed = false":
            files = [{"id": f, "name": p.name, "mimeType": "application/pdf", "md5Checksum": "m" + f}
                     for f, p in self.files.items()]
            if request.url.params.get("pageToken") != "2":
                return httpx.Response(200, json={"files": files[:10], "nextPageToken": "2"})
            return httpx.Response(200, json={"files": files[10:] + [{"id": "doc", "name": "Engagement letter",
                                                                    "mimeType": "application/vnd.google-apps.document"}]})
        return httpx.Response(404)


@pytest.fixture
def clouds(monkeypatch):
    fake = FakeClouds()
    real = httpx.Client
    monkeypatch.setattr(drives.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(fake)))
    return fake


def _sign_in(client, kind, fake):
    url = client.get(f"/api/drives/signin/{kind}").json()["url"]
    q = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
    assert q["code_challenge_method"] == "S256" and q["code_challenge"] and q["client_id"]
    back = client.get(urlparse(q["redirect_uri"]).path, params={"code": "good", "state": q["state"]},
                      follow_redirects=False)
    assert back.status_code == 303 and back.headers["location"].endswith(f"?connected={kind}")
    return url, q, fake.token_requests[-1]


def test_onedrive_sign_in_and_sync(client, clouds):
    url, q, exchange = _sign_in(client, "onedrive", clouds)
    assert url.startswith("https://login.microsoftonline.com/common/oauth2/v2.0/authorize")
    assert q["redirect_uri"].startswith("http://localhost:") and q["scope"] == "offline_access Files.Read"
    assert exchange["code_verifier"] and "client_secret" not in exchange          # a public client: no secret
    assert json.loads(drives.secret_store().get("drive:onedrive"))["refresh_token"] == "refresh-1"
    _clients(client)
    source = client.post("/api/drives", json={"kind": "onedrive", "location": "/Clients 2025"}).json()
    done = client.post(f"/api/drives/{source['id']}/sync").json()
    assert done["listed"] == 16 and done["matched"] == 15 and done["unmatched"] == 1   # paging and the subfolder
    downloads = [c for c in clouds.calls if "download.example.net" in c[0]]
    assert len(downloads) == 16 and all(auth is None for _, auth in downloads)
    assert client.post(f"/api/drives/{source['id']}/sync").json()["new_or_changed"] == 0
    missing = client.post("/api/drives", json={"kind": "onedrive", "location": "Nope"}).json()
    assert "no folder 'Nope'" in client.post(f"/api/drives/{missing['id']}/sync").json()["detail"]


def test_google_drive_sign_in_and_sync(client, clouds):
    url, q, exchange = _sign_in(client, "google_drive", clouds)
    assert url.startswith("https://accounts.google.com/o/oauth2/v2/auth") and q["access_type"] == "offline"
    assert q["redirect_uri"].startswith("http://127.0.0.1:") and q["scope"].endswith("/auth/drive.readonly")
    assert exchange["client_secret"] == "g-desktop-secret" and exchange["code_verifier"]
    _clients(client)
    source = client.post("/api/drives", json={"kind": "google_drive", "location": "Clients 2025"}).json()
    done = client.post(f"/api/drives/{source['id']}/sync").json()
    assert done["listed"] == 16 and done["matched"] == 15                    # two pages; the Google Doc skipped
    assert {r["client"] for r in done["results"] if r["status"] == "matched"} == \
        {"Jordan Rivera", "Sam Okafor", "Margaret Chen"}


def test_tokens_refresh_and_microsoft_rotates_them(clouds):
    store = drives.secret_store()
    store.set("drive:onedrive", json.dumps({"access_token": "old", "refresh_token": "r0", "expires_at": 0}))
    store.set("drive:google_drive", json.dumps({"access_token": "old", "refresh_token": "g0", "expires_at": 0}))
    with httpx.Client(transport=httpx.MockTransport(clouds)) as http:
        assert drives.access_token("onedrive", http).startswith("access-")
        assert json.loads(store.get("drive:onedrive"))["refresh_token"].startswith("refresh-")   # rotated
        drives.access_token("google_drive", http)
        assert json.loads(store.get("drive:google_drive"))["refresh_token"] == "g0"              # kept
        assert drives.access_token("onedrive", http) == json.loads(store.get("drive:onedrive"))["access_token"]


def test_sign_in_problems_are_refused(client, clouds, monkeypatch):
    assert client.get("/oauth/onedrive/callback", params={"code": "x", "state": "v1.forged.17845"}).status_code == 400
    assert client.get("/oauth/onedrive/callback", params={"error": "access_denied"}).status_code == 400
    url = client.get("/api/drives/signin/onedrive").json()["url"]
    state = parse_qs(urlparse(url).query)["state"][0]
    bad = client.get("/oauth/onedrive/callback", params={"code": "bad", "state": state})
    assert bad.status_code == 400 and "code expired" in bad.text
    again = client.get("/oauth/onedrive/callback", params={"code": "good", "state": state})
    assert again.status_code == 400                                         # the state works once
    monkeypatch.delenv("YORAITO_TAX_GOOGLE_CLIENT_ID")
    assert "YORAITO_TAX_GOOGLE_CLIENT_ID" in client.get("/api/drives/signin/google_drive").json()["detail"]
    with pytest.raises(drives.DriveError, match="Sign in to OneDrive first"):
        with httpx.Client() as http:
            drives.list_onedrive("x", http)
    assert "access-" not in json.dumps(client.get("/api/drives").json())    # tokens never leave the keychain


def test_cli_and_mcp(client, clouds, tmp_path, capsys, monkeypatch):
    root = _per_client_folder(tmp_path / "share")
    _clients(client)
    cli.main(["drive", "add", "folder", str(root)])                       # the person's own command: any folder
    cli.main(["drive", "sync"])
    out = capsys.readouterr().out
    assert "18 file(s), 18 new or changed, 17 sorted to clients, 1 not matched" in out
    assert "1099.pdf -> Sam Okafor" in out and "1099.pdf -> Jordan Rivera" in out

    def browser(url):                                                    # the person signing in, in their browser
        q = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
        redirect = q["redirect_uri"].replace("localhost", "127.0.0.1")
        threading.Thread(target=lambda: httpx.get(redirect, params={"code": "good", "state": q["state"]})).start()

    drives.cli_login("onedrive", timeout=20, open_browser=browser)
    assert drives.signed_in("onedrive")
    cli.main(["drive", "list"])
    assert "OneDrive: signed in" in capsys.readouterr().out
    listed = json.loads(mcp_server.tax_drive_sources())
    assert listed[0]["files_read"] == 18
    assert json.loads(mcp_server.tax_drive_sync())[0]["new_or_changed"] == 0


def test_files_synced_before_their_client_exists_are_read_once_the_client_is_added(client, tmp_path, monkeypatch):
    # Connecting the folder before importing the client list used to mark every file "not matched" for good
    root = _per_client_folder(tmp_path / "share")
    monkeypatch.setenv("YORAITO_TAX_INGEST_DIRS", str(tmp_path))
    source = client.post("/api/drives", json={"kind": "folder", "location": str(root), "year": 2025}).json()
    first = client.post(f"/api/drives/{source['id']}/sync").json()
    assert first["matched"] == 0 and first["unmatched"] == 18
    _clients(client)
    second = client.post(f"/api/drives/{source['id']}/sync").json()          # the held copies, matched again
    assert second["new_or_changed"] == 0 and second["now_matched"] == 17 and second["matched"] == 17
    assert {r["client"] for r in second["results"]} == {"Jordan Rivera", "Margaret Chen", "Sam Okafor"}
    assert client.post(f"/api/drives/{source['id']}/sync").json()["results"] == []   # read once
    store = TaxStore()
    held = store.conn.execute("SELECT name, token FROM drive_files WHERE status = 'unmatched'").fetchall()
    store.close()
    assert len(held) == 1 and held[0][0] == "1099-int.pdf"                   # Daniel Lee, not a client
    people = {p["name"]: p["id"] for p in client.get("/api/taxpayers").json()}
    assigned = client.post("/api/bulk/assign", json={"token": held[0][1], "taxpayer_id": people["Sam Okafor"],
                                                     "file": held[0][0]})
    assert assigned.status_code == 200
    third = client.post(f"/api/drives/{source['id']}/sync").json()
    assert third["new_or_changed"] == 0                                    # nothing read twice
    assert client.get("/api/drives").json()["sources"][0]["unmatched"] == 0
