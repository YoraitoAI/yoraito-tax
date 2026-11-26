"""Documents straight from OneDrive and Google Drive: a firm points the app at the folder its clients' documents land
in, and each sync reads the new and changed files into the right clients' returns (through bulk_upload, sorted by the
SSN printed on each document).

Three kinds of source:

* ``folder``: a folder on this computer. OneDrive and Google Drive for desktop keep a synced copy of the cloud folder on
  disk, so this needs no sign-in and nothing leaves the computer. The sync folders found here are offered by default.
* ``onedrive``: a OneDrive or SharePoint folder read through Microsoft Graph (delegated ``Files.Read``). The firm
  registers a desktop app in Microsoft Entra ID (no client secret; redirect ``http://localhost``, any port) and sets
  YORAITO_TAX_ONEDRIVE_CLIENT_ID (and YORAITO_TAX_ONEDRIVE_TENANT: ``common`` by default, or the firm's tenant id).
* ``google_drive``: a Google Drive folder (My Drive or a shared drive) through the Drive API (``drive.readonly``). The
  firm creates a Desktop OAuth client in Google Cloud and sets YORAITO_TAX_GOOGLE_CLIENT_ID and
  YORAITO_TAX_GOOGLE_CLIENT_SECRET (a desktop client's secret is not confidential; PKCE protects the login).
  ``drive.readonly`` is a restricted scope: an app used by the firm's own Workspace users (an "internal" app) or its
  test users needs no Google verification; one offered to the public does.

Sign-in is OAuth 2.0 authorization code with PKCE, back to this app's own loopback address, as yoraito-core's
connectors do. Tokens are kept in the OS keychain, never in the database or a file. Only PDFs and ZIPs of PDFs are
read; a file already read is skipped until it changes.
"""

from __future__ import annotations

import io
import json
import os
import time
import uuid
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, urlencode

import httpx

KINDS = ("folder", "onedrive", "google_drive")
WANTED = (".pdf", ".zip")
MAX_DEPTH = 4                                   # client subfolders: Clients 2025/Rivera/W-2s
TOKEN_MARGIN_SECONDS = 120

PROVIDERS = {
    "onedrive": {
        "name": "OneDrive",
        "authorize": "https://login.microsoftonline.com/{tenant}/oauth2/v2.0/authorize",
        "token": "https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token",
        "scope": "offline_access Files.Read",
        "client_id_env": "YORAITO_TAX_ONEDRIVE_CLIENT_ID",
        "host": "localhost",                    # Entra matches http://localhost on any port
    },
    "google_drive": {
        "name": "Google Drive",
        "authorize": "https://accounts.google.com/o/oauth2/v2/auth",
        "token": "https://oauth2.googleapis.com/token",
        "scope": "https://www.googleapis.com/auth/drive.readonly",
        "client_id_env": "YORAITO_TAX_GOOGLE_CLIENT_ID",
        "host": "127.0.0.1",                    # Google's loopback flow
    },
}
GRAPH = "https://graph.microsoft.com/v1.0"
GDRIVE = "https://www.googleapis.com/drive/v3"
GFOLDER = "application/vnd.google-apps.folder"


class DriveError(Exception):
    """A sign-in or sync problem, worded for the person. Never contains a token."""


# ---------------------------------------------------------------------------------------------------------------------
# Sign-in and tokens
# ---------------------------------------------------------------------------------------------------------------------

def client_id(kind: str) -> str:
    return os.environ.get(PROVIDERS[kind]["client_id_env"], "").strip()


def configured(kind: str) -> bool:
    return bool(client_id(kind))


def _tenant() -> str:
    return os.environ.get("YORAITO_TAX_ONEDRIVE_TENANT", "common").strip() or "common"


def redirect_uri(kind: str, port: int) -> str:
    return f"http://{PROVIDERS[kind]['host']}:{port}/oauth/{kind}/callback"


def _secrets():
    from yoraito_core.secretstore import KeyringSecretStore
    return KeyringSecretStore("yoraito-tax")


_store_override = None


def secret_store():
    """The keychain (tests swap in a memory store with set_secret_store)."""
    return _store_override if _store_override is not None else _secrets()


def set_secret_store(store) -> None:
    global _store_override
    _store_override = store


_PENDING = None


def _pending():
    """Sign-ins started on this app and not yet finished (in memory; single use, ten minutes)."""
    global _PENDING
    if _PENDING is None:
        from yoraito_core.oauth.state import PendingLogins
        _PENDING = PendingLogins()
    return _PENDING


def start_login(kind: str, port: int) -> str:
    """The provider's sign-in address. The browser comes back to /oauth/<kind>/callback on this app."""
    if kind not in PROVIDERS:
        raise DriveError(f"{kind} has no sign-in")
    if not configured(kind):
        raise DriveError(f"{PROVIDERS[kind]['name']} is not set up: set {PROVIDERS[kind]['client_id_env']} to the "
                         "firm's app registration (see the user guide).")
    from yoraito_core.oauth.state import make_state, pkce_pair
    verifier, challenge = pkce_pair()
    nonce = _pending().start(kind, verifier=verifier, redirect=redirect_uri(kind, port))
    params = {"client_id": client_id(kind), "response_type": "code", "redirect_uri": redirect_uri(kind, port),
              "scope": PROVIDERS[kind]["scope"], "state": make_state(nonce, port), "code_challenge": challenge,
              "code_challenge_method": "S256"}
    if kind == "onedrive":
        params["response_mode"] = "query"
    else:
        params.update({"access_type": "offline", "prompt": "consent"})
    return PROVIDERS[kind]["authorize"].format(tenant=_tenant()) + "?" + urlencode(params)


def _token_request(kind: str, data: dict, http: httpx.Client) -> dict:
    data = {**data, "client_id": client_id(kind)}
    if kind == "google_drive" and os.environ.get("YORAITO_TAX_GOOGLE_CLIENT_SECRET"):
        data["client_secret"] = os.environ["YORAITO_TAX_GOOGLE_CLIENT_SECRET"]
    if kind == "onedrive":
        data["scope"] = PROVIDERS[kind]["scope"]
    reply = http.post(PROVIDERS[kind]["token"].format(tenant=_tenant()), data=data)
    body = reply.json() if reply.headers.get("content-type", "").startswith("application/json") else {}
    if reply.status_code != 200 or "access_token" not in body:
        raise DriveError(f"{PROVIDERS[kind]['name']} refused the sign-in: "
                         f"{body.get('error_description') or body.get('error') or reply.status_code}")
    return body


def _save_tokens(kind: str, body: dict, previous: dict | None = None) -> dict:
    tokens = {"access_token": body["access_token"],
              # Microsoft returns a new refresh token each time; Google may not: keep the old one then
              "refresh_token": body.get("refresh_token") or (previous or {}).get("refresh_token", ""),
              "expires_at": time.time() + float(body.get("expires_in", 3600))}
    secret_store().set(f"drive:{kind}", json.dumps(tokens))
    return tokens


def finish_login(kind: str, code: str, state: str, http: httpx.Client | None = None) -> None:
    """Swap the code for tokens and keep them in the keychain. The state must be one this app started."""
    from yoraito_core.oauth.state import parse_state
    try:
        login = _pending().finish(parse_state(state).nonce, kind)
    except (KeyError, ValueError):
        raise DriveError("That sign-in has expired or was not started here. Start it again.") from None
    with (http or httpx.Client(timeout=30)) as client:
        body = _token_request(kind, {"grant_type": "authorization_code", "code": code,
                                     "redirect_uri": login.data["redirect"],
                                     "code_verifier": login.data["verifier"]}, client)
    _save_tokens(kind, body)


def signed_in(kind: str) -> bool:
    try:
        return bool(secret_store().get(f"drive:{kind}"))
    except Exception:
        return False


def sign_out(kind: str) -> None:
    secret_store().delete(f"drive:{kind}")


def access_token(kind: str, http: httpx.Client) -> str:
    raw = secret_store().get(f"drive:{kind}")
    if not raw:
        raise DriveError(f"Sign in to {PROVIDERS[kind]['name']} first.")
    tokens = json.loads(raw)
    if tokens.get("expires_at", 0) - TOKEN_MARGIN_SECONDS > time.time():
        return tokens["access_token"]
    if not tokens.get("refresh_token"):
        raise DriveError(f"The {PROVIDERS[kind]['name']} sign-in has expired. Sign in again.")
    body = _token_request(kind, {"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"]}, http)
    return _save_tokens(kind, body, tokens)["access_token"]


# ---------------------------------------------------------------------------------------------------------------------
# Listing and downloading
# ---------------------------------------------------------------------------------------------------------------------

def _wanted(name: str) -> bool:
    return name.lower().endswith(WANTED) and not name.startswith((".", "~$"))


def list_folder(path: str) -> list[dict]:
    """PDFs and ZIPs under a folder on this computer (subfolders included), each with a version that changes when the
    file does."""
    root = Path(path)
    if not root.is_dir():
        raise DriveError(f"{path} is not a folder on this computer.")
    out = []
    for file in sorted(root.rglob("*")):
        if file.is_file() and _wanted(file.name) and len(file.relative_to(root).parts) <= MAX_DEPTH + 1:
            stat = file.stat()
            out.append({"id": str(file.relative_to(root)), "name": file.name, "version": f"{stat.st_size}:{stat.st_mtime_ns}",
                        "size": stat.st_size, "path": str(file)})
    return out


def list_onedrive(location: str, http: httpx.Client) -> list[dict]:
    """Files under a OneDrive folder, by path from the drive's root ("/Clients 2025")."""
    headers = {"Authorization": f"Bearer {access_token('onedrive', http)}"}
    path = location.strip().strip("/")
    first = f"{GRAPH}/me/drive/root/children" if not path else \
        f"{GRAPH}/me/drive/root:/{quote(path)}:/children"
    out, queue = [], [(first, 0)]
    while queue:
        url, depth = queue.pop(0)
        while url:
            reply = http.get(url, headers=headers)
            if reply.status_code == 404:
                raise DriveError(f"OneDrive has no folder {location!r}.")
            if reply.status_code != 200:
                raise DriveError(f"OneDrive answered {reply.status_code} listing {location!r}.")
            body = reply.json()
            for item in body.get("value", []):
                if "folder" in item and depth < MAX_DEPTH:
                    queue.append((f"{GRAPH}/me/drive/items/{item['id']}/children", depth + 1))
                elif "file" in item and _wanted(item["name"]):
                    out.append({"id": item["id"], "name": item["name"],
                                "version": item.get("cTag") or item.get("eTag") or item.get("lastModifiedDateTime"),
                                "size": item.get("size", 0)})
            url = body.get("@odata.nextLink")
    return out


def download_onedrive(item_id: str, http: httpx.Client) -> bytes:
    """/content answers 302 to a pre-authenticated address, which is fetched without the Authorization header."""
    reply = http.get(f"{GRAPH}/me/drive/items/{item_id}/content",
                     headers={"Authorization": f"Bearer {access_token('onedrive', http)}"}, follow_redirects=False)
    if reply.status_code in (301, 302, 303, 307, 308):
        reply = http.get(reply.headers["location"], follow_redirects=True)
    if reply.status_code != 200:
        raise DriveError(f"OneDrive answered {reply.status_code} downloading a file.")
    return reply.content


def _gq(value: str) -> str:
    return value.replace("\\", "\\\\").replace("'", "\\'")


def _gfiles(query: str, http: httpx.Client, headers: dict) -> list[dict]:
    out, token = [], None
    while True:
        params = {"q": query, "pageSize": 1000, "supportsAllDrives": "true", "includeItemsFromAllDrives": "true",
                  "fields": "nextPageToken,files(id,name,mimeType,md5Checksum,modifiedTime,size)"}
        if token:
            params["pageToken"] = token
        reply = http.get(f"{GDRIVE}/files", params=params, headers=headers)
        if reply.status_code != 200:
            raise DriveError(f"Google Drive answered {reply.status_code} listing files.")
        body = reply.json()
        out += body.get("files", [])
        token = body.get("nextPageToken")
        if not token:
            return out


def list_google_drive(location: str, http: httpx.Client) -> list[dict]:
    """Files under a Google Drive folder, given as a path from My Drive ("Clients 2025/Intake") or a folder id."""
    headers = {"Authorization": f"Bearer {access_token('google_drive', http)}"}
    folder = "root"
    location = location.strip().strip("/")
    if location.startswith("id:"):
        folder = location[3:]
    elif location:
        for part in location.split("/"):
            found = _gfiles(f"name = '{_gq(part)}' and '{_gq(folder)}' in parents and mimeType = '{GFOLDER}' "
                            "and trashed = false", http, headers)
            if not found:
                raise DriveError(f"Google Drive has no folder {location!r}.")
            folder = found[0]["id"]
    out, queue = [], [(folder, 0)]
    while queue:
        parent, depth = queue.pop(0)
        for f in _gfiles(f"'{_gq(parent)}' in parents and trashed = false", http, headers):
            if f.get("mimeType") == GFOLDER:
                if depth < MAX_DEPTH:
                    queue.append((f["id"], depth + 1))
            elif _wanted(f["name"]):
                out.append({"id": f["id"], "name": f["name"], "version": f.get("md5Checksum") or f.get("modifiedTime"),
                            "size": int(f.get("size") or 0)})
    return out


def download_google_drive(file_id: str, http: httpx.Client) -> bytes:
    reply = http.get(f"{GDRIVE}/files/{quote(file_id)}", params={"alt": "media", "supportsAllDrives": "true"},
                     headers={"Authorization": f"Bearer {access_token('google_drive', http)}"}, follow_redirects=True)
    if reply.status_code != 200:
        raise DriveError(f"Google Drive answered {reply.status_code} downloading a file.")
    return reply.content


# ---------------------------------------------------------------------------------------------------------------------
# Sources and syncing
# ---------------------------------------------------------------------------------------------------------------------

def sync_folders() -> list[dict]:
    """OneDrive and Google Drive for desktop folders on this computer (where they keep their synced copy)."""
    found, seen = [], set()
    candidates = [("OneDrive", os.environ.get("OneDriveCommercial")), ("OneDrive", os.environ.get("OneDriveConsumer")),
                  ("OneDrive", os.environ.get("OneDrive"))]
    home = Path.home()
    candidates += [("OneDrive", str(p)) for p in sorted(home.glob("OneDrive*"))]
    candidates += [("Google Drive", str(home / "Google Drive")), ("Google Drive", str(home / "My Drive"))]
    candidates += [("Google Drive", f"{d}:\\My Drive") for d in "GHIJ"] if os.name == "nt" else []
    for label, path in candidates:
        if path and Path(path).is_dir() and str(Path(path).resolve()).lower() not in seen:
            seen.add(str(Path(path).resolve()).lower())
            found.append({"provider": label, "path": str(Path(path))})
    return found


def _allowed_folder(path: str) -> Path:
    """A folder source must be inside a OneDrive / Google Drive sync folder, the app's inbox, or a folder the firm
    allowed in YORAITO_TAX_INGEST_DIRS."""
    from .safety import ingest_roots
    folder = Path(path).resolve()
    roots = [Path(s["path"]).resolve() for s in sync_folders()] + ingest_roots()
    if any(folder == r or r in folder.parents for r in roots):
        return folder
    raise PermissionError(f"{path} is not inside a OneDrive or Google Drive folder on this computer, the app's inbox, "
                          "or a folder in YORAITO_TAX_INGEST_DIRS.")


def add_source(store, kind: str, location: str, name: str = "", year: int = 2025, check_folder: bool = True) -> dict:
    if kind not in KINDS:
        raise DriveError(f"Unknown source {kind!r}: use one of {', '.join(KINDS)}.")
    if kind == "folder":
        location = str(_allowed_folder(location) if check_folder else Path(location).resolve())
    source = {"id": uuid.uuid4().hex[:8], "kind": kind, "location": location.strip(),
              "name": name or (Path(location).name if kind == "folder" else f"{PROVIDERS[kind]['name']}: {location}"),
              "year": int(year)}
    store.conn.execute("INSERT INTO drive_sources (id, kind, location, name, year, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                       [source["id"], kind, source["location"], source["name"], source["year"], datetime.now()])
    return source


def sources(store) -> list[dict]:
    rows = store.conn.execute(
        "SELECT s.id, s.kind, s.location, s.name, s.year, s.last_sync, "
        "(SELECT count(*) FROM drive_files f WHERE f.source_id = s.id), "
        "(SELECT count(*) FROM drive_files f WHERE f.source_id = s.id AND f.status LIKE '%unmatched') "
        "FROM drive_sources s ORDER BY s.created_at").fetchall()
    out = []
    for sid, kind, location, name, year, last, files, unmatched in rows:
        out.append({"id": sid, "kind": kind, "location": location, "name": name, "year": year,
                    "last_sync": str(last) if last else None, "files_read": files, "unmatched": unmatched,
                    "signed_in": kind == "folder" or signed_in(kind)})
    return out


def remove_source(store, source_id: str) -> None:
    store.conn.execute("DELETE FROM drive_files WHERE source_id = ?", [source_id])
    store.conn.execute("DELETE FROM drive_sources WHERE id = ?", [source_id])


def sync_source(store, source_id: str, http: httpx.Client | None = None) -> dict:
    """Read the files that are new or changed since the last sync into their clients' returns."""
    from .bulk_upload import _clients_for_matching, expand_zip, match_document, upload_documents
    from .safety import UploadRefused, max_upload_bytes, save_upload, upload_dir
    row = store.conn.execute("SELECT kind, location, year, name FROM drive_sources WHERE id = ?", [source_id]).fetchone()
    if not row:
        raise DriveError("No such source.")
    kind, location, year, name = row
    client = http or httpx.Client(timeout=60)
    try:
        if kind == "folder":
            listed = list_folder(location)
        elif kind == "onedrive":
            listed = list_onedrive(location, client)
        else:
            listed = list_google_drive(location, client)
        rows = store.conn.execute("SELECT remote_id, version, status, token FROM drive_files WHERE source_id = ?",
                                  [source_id]).fetchall()
        known = {r[0]: r[1] for r in rows}
        # A file that matched no client is kept in the uploads folder. Each sync matches that copy again (no download,
        # no model), so a client added after the folder was connected gets their documents.
        held = {r[0]: upload_dir() / Path(r[3]).name for r in rows if r[2] == "unmatched" and r[3]}
        held = {k: v for k, v in held.items() if v.exists()}
        unmatched = {r[0] for r in rows if r[2] == "unmatched"}
        todo = [f for f in listed if known.get(f["id"]) != f["version"]
                or (f["id"] in unmatched and f["id"] not in held)]        # no copy left: fetch it again
        saved, origin, skipped = [], [], []        # origin[i]: the source file saved[i] came from
        retried = []
        if held:
            clients = _clients_for_matching(store, int(year))
            for f in listed:
                if f not in todo and f["id"] in held and match_document(str(held[f["id"]]), clients)["taxpayer_id"]:
                    retried.append(f)
                    saved.append((str(held[f["id"]]), f["name"]))
                    origin.append(f)
        for f in todo:
            limit = max_upload_bytes() * (20 if f["name"].lower().endswith(".zip") else 1)
            if f.get("size", 0) > limit:
                skipped.append({"file": f["name"], "id": f["id"], "reason": "larger than the upload limit"})
                continue
            try:
                if kind == "folder":
                    data = Path(f["path"]).read_bytes()
                elif kind == "onedrive":
                    data = download_onedrive(f["id"], client)
                else:
                    data = download_google_drive(f["id"], client)
                parts = expand_zip(data) if f["name"].lower().endswith(".zip") else [(data, f["name"])]
                for content, part_name in parts:
                    path = str(save_upload(io.BytesIO(content), part_name))
                    saved.append((path, part_name))
                    origin.append(f)
            except (UploadRefused, DriveError) as error:
                skipped.append({"file": f["name"], "id": f["id"], "reason": str(error)})
        done = upload_documents(store, saved, int(year)) if saved else {"results": [], "matched": 0, "unmatched": 0,
                                                                         "batch_id": None}
        status, tokens = {}, {}
        for source_file, r in zip(origin, done["results"]):          # one result per file, in order
            status.setdefault(source_file["id"], set()).add(r["status"])
            if r.get("token"):
                tokens[source_file["id"]] = r["token"]
        for f in todo + retried:
            if f["id"] in status or any(s.get("id") == f["id"] for s in skipped):
                st = status.get(f["id"], {"error"})
                if st == {"unmatched"}:
                    value = "unmatched"                              # retried next time
                elif "unmatched" in st:
                    value = "partly unmatched"                       # a ZIP: its matched parts are not read twice
                else:
                    value = "error" if "error" in st else "read"
                store.conn.execute("DELETE FROM drive_files WHERE source_id = ? AND remote_id = ?", [source_id, f["id"]])
                store.conn.execute("INSERT INTO drive_files (source_id, remote_id, name, version, status, synced_at, "
                                   "token) VALUES (?, ?, ?, ?, ?, ?, ?)",
                                   [source_id, f["id"], f["name"], f["version"], value, datetime.now(),
                                    tokens.get(f["id"]) if value == "unmatched" else None])
        store.conn.execute("UPDATE drive_sources SET last_sync = ? WHERE id = ?", [datetime.now(), source_id])
    finally:
        if http is None:
            client.close()
    return {"source": name, "listed": len(listed), "new_or_changed": len(todo), "unchanged": len(listed) - len(todo),
            "now_matched": len(retried), "skipped": skipped, **done}


def cli_login(kind: str, timeout: float = 300, open_browser=None) -> None:
    """Sign in from the command line: a one-shot listener on a free loopback port takes the browser's return."""
    import socket
    import webbrowser
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from urllib.parse import parse_qs, urlparse
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    outcome: dict = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):                                          # noqa: N802 (http.server's name)
            url = urlparse(self.path)
            if url.path != f"/oauth/{kind}/callback":
                self.send_response(404)
                self.end_headers()
                return
            query = {k: v[0] for k, v in parse_qs(url.query).items()}
            try:
                if query.get("error") or not query.get("code"):
                    raise DriveError("Sign-in was not completed: "
                                     f"{query.get('error_description') or query.get('error')}")
                finish_login(kind, query["code"], query.get("state", ""))
                outcome["ok"] = True
                text = "Signed in. You can close this tab and go back to the terminal."
            except DriveError as error:
                outcome["error"] = str(error)
                text = str(error)
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(text.encode("utf-8"))

        def log_message(self, *args):                              # no request log: it would hold the code
            pass

    server = HTTPServer(("127.0.0.1", port), Handler)
    server.timeout = 5
    url = start_login(kind, port)
    print(f"Opening the {PROVIDERS[kind]['name']} sign-in in your browser. If it does not open, go to:\n  {url}")
    (open_browser or webbrowser.open)(url)
    deadline = time.time() + timeout
    try:
        while not outcome and time.time() < deadline:
            server.handle_request()
    finally:
        server.server_close()
    if not outcome.get("ok"):
        raise DriveError(outcome.get("error") or "The sign-in timed out.")
