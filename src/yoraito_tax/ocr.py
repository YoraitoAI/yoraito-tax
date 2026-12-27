"""Reading a PDF page whose text cannot be read, with Tesseract.

Some IRS PDFs draw their text in fonts with no map back to letters: the text layer is control characters, so no box
label is found and nothing is read (extract.UNREADABLE_MIN). A scanned page has no text layer at all. Such a page is
rendered (pypdfium2, which pdfplumber already uses) and read by the Tesseract program, if it is installed. Its words
come back with their positions in PDF points, so the box-label reader in extract.py works on them unchanged.

Tesseract is a program, not a Python package: it is found from YORAITO_TESSERACT (a path, or "none" to turn OCR
off), then the copy the Windows installer ships (desktop/fetch_tesseract.py puts it beside the packaged backend), then
the PATH, then where Tesseract's own installers put it. Without it, nothing changes: the page is reported as
unreadable, as before. Nothing is sent anywhere: the page image stays on this computer.

OCR misreads digits now and then, so parser.parse_pdf makes every value read this way a proposal that counts only
once a person accepts it.
"""

from __future__ import annotations

import csv
import io
import os
import shutil
import subprocess
import sys
import tempfile
from functools import lru_cache
from pathlib import Path

DPI = 350                    # with the black-and-white threshold below: every box of four real IRS W-2s read right
THRESHOLD = 160              # grey level (0-255) under which a pixel is ink; table shading and anti-aliasing go white
MIN_CONFIDENCE = 30          # Tesseract's word confidence (0-100): below this a "word" is usually a rule or a speck
TIMEOUT = 120                # seconds for one page

_INSTALLED = [r"C:\Program Files\Tesseract-OCR\tesseract.exe", r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
              "/opt/homebrew/bin/tesseract", "/usr/local/bin/tesseract", "/usr/bin/tesseract"]


def bundled_path() -> str | None:
    """The Tesseract the Windows installer ships inside the packaged backend (PyInstaller's folder), if any."""
    base = getattr(sys, "_MEIPASS", None)
    exe = Path(base) / "tesseract" / ("tesseract.exe" if os.name == "nt" else "tesseract") if base else None
    return str(exe) if exe and exe.is_file() else None


def tesseract_path() -> str | None:
    """The Tesseract program to use, or None when it is not installed."""
    configured = os.environ.get("YORAITO_TESSERACT", "").strip()
    if configured.lower() in ("none", "off", "0"):
        return None                                          # OCR turned off
    if configured:
        return configured if Path(configured).is_file() else None
    bundled = bundled_path()
    if bundled:
        return bundled
    found = shutil.which("tesseract")
    if found:
        return found
    places = list(_INSTALLED)
    if os.environ.get("LOCALAPPDATA"):
        places.append(str(Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Tesseract-OCR" / "tesseract.exe"))
    return next((p for p in places if Path(p).is_file()), None)


def available() -> bool:
    return tesseract_path() is not None


def _key(path: str) -> tuple[str, float, int]:
    p = Path(path)
    return str(p.resolve()), p.stat().st_mtime, p.stat().st_size


def page_words(path: str, index: int) -> list[dict]:
    """The words Tesseract reads on page ``index`` (0-based), each {text, x0, x1, top, bottom, ocr, conf} in PDF points
    from the page's top left, as pdfplumber gives words. [] when Tesseract is not installed or cannot read the page."""
    exe = tesseract_path()
    if not exe:
        return []
    try:
        return list(_page_words(*_key(path), index, exe))
    except (OSError, subprocess.SubprocessError, ValueError):
        return []


@lru_cache(maxsize=64)
def _page_words(path: str, _mtime: float, _size: int, index: int, exe: str) -> tuple[dict, ...]:
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(path)
    try:
        page = doc[index]
        scale = DPI / 72
        image = page.render(scale=scale).to_pil().convert("L").point(lambda v: 255 if v > THRESHOLD else 0)
    finally:
        doc.close()
    with tempfile.TemporaryDirectory(prefix="yoraito-ocr-") as tmp:
        png = Path(tmp) / "page.png"
        image.save(png)
        # the shipped copy reads its own language data, whatever TESSDATA_PREFIX another install may have set
        own = ["--tessdata-dir", str(Path(exe).parent / "tessdata")] if exe == bundled_path() else []
        run = subprocess.run([exe, str(png), "stdout", *own, "--psm", "3", "tsv"], capture_output=True, text=True,
                             timeout=TIMEOUT, encoding="utf-8", errors="replace",
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if run.returncode != 0:
        return ()
    words = []
    for row in csv.DictReader(io.StringIO(run.stdout), delimiter="\t", quoting=csv.QUOTE_NONE):
        text = (row.get("text") or "").strip()
        if row.get("level") != "5" or not text:
            continue
        conf = float(row.get("conf") or -1)
        if conf < MIN_CONFIDENCE:
            continue
        left, top, width, height = (int(row[k]) / scale for k in ("left", "top", "width", "height"))
        words.append({"text": text, "x0": left, "x1": left + width, "top": top, "bottom": top + height,
                      "ocr": True, "conf": conf})
    return tuple(words)


def page_text(words: list[dict]) -> str:
    """The words as lines of text (for the document type, the form year and a model)."""
    lines: list[list[dict]] = []
    for w in sorted(words, key=lambda w: (round(w["top"]), w["x0"])):
        if lines and abs(lines[-1][0]["top"] - w["top"]) <= max(2.0, 0.5 * (w["bottom"] - w["top"])):
            lines[-1].append(w)
        else:
            lines.append([w])
    return "\n".join(" ".join(w["text"] for w in sorted(line, key=lambda w: w["x0"])) for line in lines)
