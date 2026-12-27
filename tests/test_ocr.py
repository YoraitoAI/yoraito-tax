"""A page whose text cannot be read (fonts with no map back to letters, or a scan) is read by Tesseract OCR when it is
installed. What OCR reads is only proposed: it counts once a person accepts it, or types the right value."""

import shutil
from pathlib import Path

import pytest
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from yoraito_tax import ocr
from yoraito_tax.extract import extract_boxes
from yoraito_tax.models import TaxReturn, Taxpayer
from yoraito_tax.parser import parse_pdf, reading_warnings
from yoraito_tax.returns import ingest_document, review_document, stored_form_1040
from yoraito_tax.storage import TaxStore


def _scan(path, size=(612, 792)):
    """A page with no text layer at all, as a scanner makes it (here, a blank image)."""
    from PIL import Image
    c = canvas.Canvas(str(path), pagesize=size)
    c.drawImage(ImageReader(Image.new("L", (100, 130), 255)), 0, 0, *size)
    c.save()
    return str(path)


def _w(text, x0, top, size=7.0):
    return {"text": text, "x0": x0, "x1": x0 + size * 0.55 * len(text), "top": top, "bottom": top + size,
            "ocr": True, "conf": 90.0}


# What Tesseract gives for the top of an IRS W-2: the label words, the values under them, and box c's letter misread
W2_WORDS = [_w("Form", 40, 30), _w("W-2", 60, 30), _w("Wage", 80, 30), _w("and", 100, 30), _w("Tax", 115, 30),
            _w("Statement", 130, 30), _w("2025", 170, 30),
            _w("b", 40, 60), _w("Employer", 46, 60), _w("identification", 80, 60), _w("number", 125, 60),
            _w("(EIN)", 150, 60), _w("00-0000013", 46, 70, 10),
            _w("\ufffd", 40, 90), _w("Employer's", 46, 89), _w("name,", 85, 89), _w("address,", 106, 89),
            _w("and", 135, 89), _w("ZIP", 150, 89), _w("code", 163, 89), _w("Target", 70, 102, 10),
            _w("Corporation", 105, 102, 10),
            _w("1", 345, 60), _w("Wages,", 352, 60), _w("tips,", 378, 60), _w("other", 396, 60),
            _w("compensation", 416, 60), _w("8,513", 360, 70, 10),
            _w("2", 470, 60), _w("Federal", 477, 60), _w("income", 503, 60), _w("tax", 528, 60),
            _w("withheld", 541, 60), _w("161", 480, 70, 10),
            _w("3", 345, 90), _w("Social", 352, 90), _w("security", 375, 90), _w("wages", 404, 90),
            _w("8,513", 360, 100, 10),
            _w("4", 470, 90), _w("Social", 477, 90), _w("security", 500, 90), _w("tax", 529, 90),
            _w("withheld", 542, 90), _w("928", 480, 100, 10)]                 # really 528: a 5 read as a 9


@pytest.fixture
def scanned_w2(tmp_path, monkeypatch):
    monkeypatch.setattr(ocr, "page_words", lambda path, index: list(W2_WORDS))
    return _scan(tmp_path / "scan.pdf")


def test_an_unreadable_page_is_read_from_its_image(scanned_w2):
    boxes = extract_boxes(scanned_w2, "w2")
    assert {f: b["value"] for f, b in boxes.items()} == {
        "wages": 8513.0, "federal_withheld": 161.0, "ss_wages": 8513.0, "ss_withheld": 928.0,
        "employer_ein": "00-0000013", "employer": "Target Corporation"}         # box c found without its letter
    assert {b["method"] for b in boxes.values()} == {"ocr"}


def test_what_ocr_reads_is_only_proposed_and_its_arithmetic_is_checked(scanned_w2):
    doc_type, data = parse_pdf(scanned_w2)
    assert doc_type == "w2" and "wages" not in data and "employer" not in data
    assert data["_proposed"]["wages"] == {"value": 8513.0, "quote": "1 Wages, tips, other compensation 8,513",
                                          "method": "ocr", "page": 1}
    warnings = data["_warnings"]
    assert warnings[0].startswith("Part of this PDF's text cannot be read") and "OCR" in warnings[0]
    assert any(w.startswith("W-2 box 4 (928.00) is not 6.2% of box 3 (8,513.00, which gives 527.81)") for w in warnings)
    assert not any(w.startswith("No amounts could be read") for w in warnings)


def test_a_misread_value_is_corrected_at_review_and_the_rest_accepted(scanned_w2):
    store = TaxStore()
    try:
        store.save_taxpayer(Taxpayer(id="t1", first_name="Judy", last_name="Jones", filing_status="single"))
        store.conn.execute("INSERT INTO tax_years (id, year, status, created_at) VALUES ('y1', 2025, 'draft', "
                           "'2026-01-01 00:00:00')")
        store.save_return(TaxReturn(id="r1", taxpayer_id="t1", tax_year_id="y1", filing_status="single"))
        done = ingest_document(store, scanned_w2, "t1", 2025)
        assert stored_form_1040(store, "r1")[1]["lines"].get("1a") is None       # nothing counts yet
        review_document(store, done["doc_id"], accept=["wages", "federal_withheld", "ss_wages", "employer"],
                        corrections={"ss_withheld": 528})
        form = stored_form_1040(store, "r1")[1]
        assert form["lines"]["1a"]["amount"] == 8513 and form["lines"]["25a"]["amount"] == 161
        assert "Target Corporation" in str(form["lines"]["1a"]["from"])
        data = store.get_document(done["doc_id"])["extracted_data"]
        assert data["ss_withheld"] == 528 and data["_corrections"]["ss_withheld"]["by"] == "person"
    finally:
        store.close()


def test_the_box_letter_may_be_lost_only_in_words_read_by_ocr():
    from yoraito_tax.extract import _find_label, _lines
    label = "c Employer's name, address, and ZIP code"
    words = [_w("Employer's", 46, 89), _w("name,", 85, 89), _w("address,", 106, 89), _w("and", 135, 89),
             _w("ZIP", 150, 89), _w("code", 163, 89)]
    assert _find_label(_lines(words), label)["x0"] == 46
    printed = [{**w, "ocr": False} for w in words]
    assert _find_label(_lines(printed), label) is None                        # a text layer keeps the full label


def test_without_tesseract_the_page_stays_unread_with_a_hint(tmp_path):
    assert ocr.tesseract_path() is None                                       # conftest turns OCR off
    garbled = "6RXWKZHVW\x03$LUOLQHV\x03\x15\x1c\x0f\x18\x14\x16 " * 3
    assert reading_warnings(garbled, "w2", {})[0].endswith("Installing Tesseract OCR lets Yoraito read such pages.")
    assert extract_boxes(_scan(tmp_path / "s.pdf"), "w2") == {}


def test_where_tesseract_is_found(tmp_path, monkeypatch):
    exe = tmp_path / "tesseract.exe"
    exe.write_bytes(b"")
    monkeypatch.setenv("YORAITO_TESSERACT", str(exe))
    assert ocr.tesseract_path() == str(exe)
    monkeypatch.setenv("YORAITO_TESSERACT", str(tmp_path / "missing.exe"))
    assert ocr.tesseract_path() is None
    monkeypatch.setenv("YORAITO_TESSERACT", "off")
    assert ocr.tesseract_path() is None and not ocr.available()


def test_the_installer_s_own_tesseract_comes_first_and_reads_its_own_language_data(tmp_path, monkeypatch):
    import os
    import subprocess
    import sys
    bundle = tmp_path / "tesseract"
    exe = bundle / ("tesseract.exe" if os.name == "nt" else "tesseract")
    bundle.mkdir()
    exe.write_bytes(b"")
    monkeypatch.delenv("YORAITO_TESSERACT")
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)      # as in the packaged backend
    monkeypatch.setattr(ocr.shutil, "which", lambda name: r"C:\elsewhere\tesseract.exe")
    assert ocr.tesseract_path() == str(exe)                                    # before one on the PATH
    seen = []
    monkeypatch.setattr(ocr.subprocess, "run", lambda args, **kw: seen.append(args) or
                        subprocess.CompletedProcess(args, 0, stdout="level\tleft\ttop\twidth\theight\tconf\ttext\n"))
    ocr.page_words(_scan(tmp_path / "s.pdf"), 0)
    calls = [list(call) for call in seen if isinstance(call, (list, tuple)) and call
             and str(call[0]).lower().endswith(("tesseract.exe", "tesseract"))]
    assert calls and calls[-1][3:5] == ["--tessdata-dir", str(bundle / "tessdata")]
    monkeypatch.setenv("YORAITO_TESSERACT", "none")                            # the setting still wins
    assert ocr.tesseract_path() is None
    monkeypatch.delenv("YORAITO_TESSERACT")
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path / "nothing"), raising=False)
    assert ocr.tesseract_path() == r"C:\elsewhere\tesseract.exe"             # no copy shipped: as before


def test_the_arithmetic_check_on_a_w2():
    from yoraito_tax.parser import _w2_arithmetic
    assert _w2_arithmetic({"ss_wages": 29513, "ss_withheld": 1830, "medicare_wages": 29513, "medicare_withheld": 428}) == []
    assert _w2_arithmetic({"medicare_wages": 250000, "medicare_withheld": 4075}) == []   # 1.45% + 0.9% over $200,000
    assert len(_w2_arithmetic({"medicare_wages": 31232, "medicare_withheld": 4530})) == 1
    assert _w2_arithmetic({"ss_withheld": 1830}) == []                                    # nothing to compare with


# -- the real program ------------------------------------------------------------------------------------------------

def _installed() -> str | None:
    found = shutil.which("tesseract")
    return found or next((p for p in ocr._INSTALLED if Path(p).is_file()), None)


@pytest.mark.skipif(_installed() is None, reason="Tesseract OCR is not installed")
def test_tesseract_reads_a_scanned_w2(tmp_path, monkeypatch):
    from PIL import Image, ImageDraw, ImageFont
    monkeypatch.setenv("YORAITO_TESSERACT", _installed())
    scale = 350 / 72                                       # draw at the resolution OCR renders at
    img = Image.new("L", (int(612 * scale), int(792 * scale)), 255)
    draw = ImageDraw.Draw(img)
    small, big = ImageFont.load_default(size=int(9 * scale)), ImageFont.load_default(size=int(11 * scale))
    for x, y, text, font in ((40, 40, "Form W-2 Wage and Tax Statement 2025", small),
                             (320, 80, "1 Wages, tips, other compensation", small), (330, 94, "36,014.00", big),
                             (460, 80, "2 Federal income tax withheld", small), (470, 94, "4,581.00", big)):
        draw.text((x * scale, y * scale), text, fill=0, font=font)
    path = tmp_path / "scan.pdf"
    c = canvas.Canvas(str(path), pagesize=(612, 792))
    c.drawImage(ImageReader(img), 0, 0, 612, 792)
    c.save()
    doc_type, data = parse_pdf(str(path))
    assert doc_type == "w2"
    assert {f: p["value"] for f, p in data["_proposed"].items() if p["method"] == "ocr"} == {
        "wages": 36014.0, "federal_withheld": 4581.0}


def test_a_reopened_review_shows_what_counts_and_an_acceptance_can_be_taken_back(scanned_w2):
    from fastapi.testclient import TestClient
    from yoraito_tax.web.app import app
    store = TaxStore()
    try:
        store.save_taxpayer(Taxpayer(id="t1", first_name="Judy", last_name="Jones", filing_status="single"))
        store.conn.execute("INSERT INTO tax_years (id, year, status, created_at) VALUES ('y1', 2025, 'draft', "
                           "'2026-01-01 00:00:00')")
        store.save_return(TaxReturn(id="r1", taxpayer_id="t1", tax_year_id="y1", filing_status="single"))
        doc_id = ingest_document(store, scanned_w2, "t1", 2025)["doc_id"]
        review_document(store, doc_id, accept=["wages", "federal_withheld"], corrections={"ss_withheld": 528})
    finally:
        store.close()
    client = TestClient(app)
    shown = client.get(f"/api/documents/{doc_id}").json()
    assert shown["accepted"] == ["federal_withheld", "wages"]                  # the screen can tick them again
    assert shown["corrections"]["ss_withheld"]["value"] == 528
    # untick wages and the corrected box: neither counts any more; federal withholding still does
    assert client.post(f"/api/documents/{doc_id}/review", json={"unaccept": ["wages", "ss_withheld"]}).status_code == 200
    store = TaxStore()
    try:
        lines = stored_form_1040(store, "r1")[1]["lines"]
        assert lines.get("1a") is None and lines["25a"]["amount"] == 161
        data = store.get_document(doc_id)["extracted_data"]
        assert data["_accepted"] == ["federal_withheld"]
        assert "ss_withheld" not in data and "ss_withheld" not in data["_corrections"]
    finally:
        store.close()
