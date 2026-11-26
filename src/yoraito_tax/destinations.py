"""Sending each client's files where the firm works: a folder (a OneDrive, Google Drive or SharePoint folder synced
to this computer, or any folder the firm's document portal or tax software picks files up from), or Karbon.

What is sent for a return: the official IRS forms PDF and the files for the firm's tax software (input sheet, source
documents, Form 8949 sales; see software_export.py).

Karbon (https://developers.karbonhq.com): the firm creates an API application in Karbon (Settings > Connected Apps >
API Applications), which gives a bearer token (a GUID) and an access key (a JWT); both go in the OS keychain (or
YORAITO_TAX_KARBON_TOKEN / YORAITO_TAX_KARBON_ACCESS_KEY). Each file is uploaded with POST /v3/Files linked to the
client's Karbon contact, found by email (from the client list) or else by exact full name. A client with no contact,
or more than one, is skipped with the reason: nothing is sent to a guess.
"""

from __future__ import annotations

import os
from pathlib import Path

import httpx

KARBON = "https://api.karbonhq.com/v3"


class DestinationError(Exception):
    """Worded for the person; never contains a token."""


def return_files(store, return_id: str) -> dict[str, bytes]:
    """file name -> bytes: the IRS forms and the files for the firm's tax software."""
    import tempfile
    from . import software_export as sx
    from .report import official_1040
    stem = sx.file_stem(sx._client(store, return_id))
    files = dict(sx.export_files(store, return_id))
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / f"{stem} IRS forms.pdf"
        official_1040(store, return_id, str(path))
        files[path.name] = path.read_bytes()
    return files


# ---------------------------------------------------------------------------------------------------------------------
# A folder
# ---------------------------------------------------------------------------------------------------------------------

def allowed_folder(path: str) -> Path:
    """From the web app or an AI client: inside a OneDrive / Google Drive sync folder, the app's exports folder or
    inbox, or a folder in YORAITO_TAX_INGEST_DIRS."""
    from yoraito_core.paths import app_dir
    from .drives import sync_folders
    from .safety import ingest_roots
    folder = Path(path).resolve()
    roots = [Path(s["path"]).resolve() for s in sync_folders()] + ingest_roots() + [(app_dir("tax") / "exports").resolve()]
    if any(folder == r or r in folder.parents for r in roots):
        return folder
    raise PermissionError(f"{path} is not inside a OneDrive or Google Drive folder on this computer, the app's "
                          "exports folder or inbox, or a folder in YORAITO_TAX_INGEST_DIRS.")


def send_to_folder(store, return_ids: list[str], folder: str) -> list[dict]:
    """Each client's files into <folder>/<Client_Year>/."""
    from . import software_export as sx
    out = []
    for rid in return_ids:
        stem = sx.file_stem(sx._client(store, rid))
        target = Path(folder) / stem
        target.mkdir(parents=True, exist_ok=True)
        names = []
        for name, data in return_files(store, rid).items():
            (target / name).write_bytes(data)
            names.append(name)
        out.append({"return_id": rid, "client": stem, "status": "sent", "to": str(target), "files": names})
    return out


# ---------------------------------------------------------------------------------------------------------------------
# Karbon
# ---------------------------------------------------------------------------------------------------------------------

def _store():
    from .drives import secret_store
    return secret_store()


def karbon_credentials() -> tuple[str, str] | None:
    token = os.environ.get("YORAITO_TAX_KARBON_TOKEN") or _safe_get("karbon:token")
    key = os.environ.get("YORAITO_TAX_KARBON_ACCESS_KEY") or _safe_get("karbon:access_key")
    return (token, key) if token and key else None


def _safe_get(name: str) -> str | None:
    try:
        return _store().get(name)
    except Exception:
        return None


def save_karbon_credentials(token: str, access_key: str) -> None:
    token, access_key = (token or "").strip(), (access_key or "").strip()
    if len(token) != 36 or not access_key.startswith("eyJ"):
        raise DestinationError("Karbon gives a 36-character bearer token (a GUID) and an access key starting "
                               "\"eyJ\" (a JWT); they are not interchangeable.")
    _store().set("karbon:token", token)
    _store().set("karbon:access_key", access_key)


def forget_karbon() -> None:
    _store().delete("karbon:token")
    _store().delete("karbon:access_key")


def _karbon_headers() -> dict:
    creds = karbon_credentials()
    if not creds:
        raise DestinationError("Karbon is not connected: add the API application's token and access key.")
    return {"Authorization": f"Bearer {creds[0]}", "AccessKey": creds[1], "Accept": "application/json"}


def _odata(value: str) -> str:
    return value.replace("'", "''")


def _contacts(http: httpx.Client, query: str) -> list[dict]:
    reply = http.get(f"{KARBON}/Contacts", params={"$filter": query}, headers=_karbon_headers())
    if reply.status_code == 401:
        raise DestinationError("Karbon refused the token and access key (401). Check both in Karbon's API "
                               "Applications settings.")
    if reply.status_code != 200:
        raise DestinationError(f"Karbon answered {reply.status_code} searching contacts.")
    body = reply.json()
    return body.get("value", []) if isinstance(body, dict) else body


def karbon_contact(http: httpx.Client, name: str, email: str = "") -> tuple[str | None, str]:
    """(ContactKey, how it was found) or (None, why not)."""
    if email:
        found = _contacts(http, f"EmailAddress eq '{_odata(email)}'")
        if len(found) == 1:
            return found[0]["ContactKey"], f"Karbon contact with email {email}"
    found = _contacts(http, f"FullName eq '{_odata(name)}'")
    if len(found) == 1:
        return found[0]["ContactKey"], f"Karbon contact named {name}"
    if not found:
        return None, f"no Karbon contact named {name}" + (f" or with email {email}" if email else "")
    return None, f"{len(found)} Karbon contacts are named {name}: add the client's email to tell them apart"


def send_to_karbon(store, return_ids: list[str], http: httpx.Client | None = None) -> list[dict]:
    """Each client's files uploaded to their Karbon contact."""
    from . import software_export as sx
    client = http or httpx.Client(timeout=120)
    out = []
    try:
        _karbon_headers()
        for rid in return_ids:
            who = sx._client(store, rid)
            email = (store.get_taxpayer_details(who["taxpayer_id"]).get("email") or "").strip()
            key, how = karbon_contact(client, who["name"], email)
            if not key:
                out.append({"return_id": rid, "client": who["name"], "status": "skipped", "reason": how})
                continue
            sent = []
            for name, data in return_files(store, rid).items():
                media = "application/pdf" if name.endswith(".pdf") else "text/csv" if name.endswith(".csv") else \
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                reply = client.post(f"{KARBON}/Files", headers={k: v for k, v in _karbon_headers().items()
                                                                if k != "Accept"},
                                    files={"file": (name, data, media)}, data={"contact_keys": key})
                if reply.status_code not in (200, 201):
                    raise DestinationError(f"Karbon answered {reply.status_code} uploading {name}.")
                sent.append({"file": name, "karbon_id": reply.json().get("Id")})
            out.append({"return_id": rid, "client": who["name"], "status": "sent", "to": how, "files": sent})
    finally:
        if http is None:
            client.close()
    return out
