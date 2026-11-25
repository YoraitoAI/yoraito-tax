"""What the web app and the MCP server accept from outside: uploads, folders, and text that goes into XML.

Uploads are saved in the app's own data folder (yoraito_core.paths.app_dir("tax")/uploads) under a generated name,
never a name the browser sent; only .pdf and .csv; a PDF must start with %PDF; and there is a size limit
(YORAITO_TAX_MAX_UPLOAD_MB, 25 by default). A folder can be ingested from the web app or the MCP server only when it is
the app's inbox (app_dir("tax")/inbox) or inside a folder listed in YORAITO_TAX_INGEST_DIRS (separated by the
system's path separator). The CLI is the user's own command and is not limited.
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path
from xml.sax.saxutils import escape

from yoraito_core.paths import app_dir

ALLOWED_SUFFIXES = (".pdf", ".csv")


class UploadRefused(ValueError):
    def __init__(self, message: str, status: int):
        super().__init__(message)
        self.status = status


def max_upload_bytes() -> int:
    try:
        return int(float(os.environ.get("YORAITO_TAX_MAX_UPLOAD_MB", "25")) * 1024 * 1024)
    except ValueError:
        return 25 * 1024 * 1024


def upload_dir() -> Path:
    path = app_dir("tax") / "uploads"
    path.mkdir(parents=True, exist_ok=True)
    return path


def save_upload(stream, client_name: str | None) -> Path:
    """The uploaded bytes saved under a generated name in the app's uploads folder. Raises UploadRefused (413 too
    large, 415 not a PDF or CSV)."""
    suffix = Path(client_name or "").suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise UploadRefused(f"Only {' and '.join(ALLOWED_SUFFIXES)} files are accepted.", 415)
    limit = max_upload_bytes()
    data = stream.read(limit + 1)
    if len(data) > limit:
        raise UploadRefused(f"The file is larger than {limit // (1024 * 1024)} MB.", 413)
    if suffix == ".pdf" and not data.startswith(b"%PDF"):
        raise UploadRefused("The file is not a PDF.", 415)
    path = upload_dir() / f"{uuid.uuid4().hex}{suffix}"
    path.write_bytes(data)
    return path


def ingest_roots() -> list[Path]:
    inbox = app_dir("tax") / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    roots = [inbox]
    for entry in os.environ.get("YORAITO_TAX_INGEST_DIRS", "").split(os.pathsep):
        if entry.strip():
            roots.append(Path(entry.strip()))
    return [r.resolve() for r in roots]


def authorised_folder(directory: str) -> Path:
    """The folder, if it is the inbox or inside an authorised folder; else PermissionError."""
    folder = Path(directory).resolve()
    for root in ingest_roots():
        if folder == root or root in folder.parents:
            return folder
    raise PermissionError(f"{directory} is not an authorised folder: use the app's inbox ({ingest_roots()[0]}) or "
                          "add the folder to YORAITO_TAX_INGEST_DIRS.")


def output_path(requested: str, default_name: str) -> Path:
    """Where a file asked for by an AI client may be written: inside the app's exports folder
    (app_dir("tax")/exports) or an authorised folder (YORAITO_TAX_INGEST_DIRS); anything else is written to the exports
    folder under its file name."""
    exports = app_dir("tax") / "exports"
    exports.mkdir(parents=True, exist_ok=True)
    path = Path(requested or default_name)
    if not path.is_absolute():
        path = exports / path
    resolved = path.resolve()
    for root in [exports.resolve()] + ingest_roots():
        if resolved == root or root in resolved.parents:
            resolved.parent.mkdir(parents=True, exist_ok=True)
            return resolved
    return exports / (path.name or default_name)


def xml_text(value) -> str:
    """Text for an XML element or attribute: &, <, > and quotes escaped."""
    return escape(str(value if value is not None else ""), {'"': "&quot;", "'": "&apos;"})
