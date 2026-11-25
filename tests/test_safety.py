"""The web app behind yoraito-core's LocalGuard, safe uploads, authorised folders, escaped XML."""

import io
import json

import pytest
from fastapi.testclient import TestClient

from yoraito_core import installkey
from yoraito_tax import mcp_server
from yoraito_tax.safety import UploadRefused, authorised_folder, save_upload, upload_dir, xml_text
from yoraito_tax.web.app import create_app

PORT = 8765
KEY = "test-install-key"


@pytest.fixture
def guarded():
    return TestClient(create_app(PORT, KEY), base_url=f"http://127.0.0.1:{PORT}")


def test_every_route_needs_the_install_key_or_the_session(guarded):
    assert guarded.get("/api/health").status_code == 200                       # the open probe
    assert guarded.post("/api/calculate", data={"return_id": "x"}).json() == {"error": "install_key_required"}
    assert guarded.get("/", headers={}).status_code == 401
    assert guarded.get("/", headers={installkey.KEY_HEADER: KEY}).status_code == 200
    headers = dict(guarded.get("/api/health").headers)
    assert headers["x-frame-options"] == "DENY" and headers["cache-control"] == "no-store"


def test_other_hosts_and_origins_are_refused(guarded):
    # DNS rebinding: another name resolving to 127.0.0.1
    assert guarded.get("/api/health", headers={"host": "evil.example"}).json() == {"error": "host_not_allowed"}
    # a website posting to the local app
    answer = guarded.post("/api/calculate", data={"return_id": "x"},
                          headers={installkey.KEY_HEADER: KEY, "origin": "https://evil.example"})
    assert answer.status_code == 403 and answer.json() == {"error": "origin_not_allowed"}


def test_the_browser_logs_in_once_and_keeps_a_session(guarded):
    assert guarded.get("/login?key=wrong").status_code == 401
    answer = guarded.get(f"/login?key={KEY}", follow_redirects=False)
    assert answer.status_code == 303 and answer.headers["location"] == "/"
    cookie = answer.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie and KEY not in cookie
    assert guarded.get("/").status_code == 200                                # the cookie is sent from now on


def test_uploads_are_saved_safely():
    path = save_upload(io.BytesIO(b"%PDF-1.4 test"), "../../etc/passwd.pdf")
    assert path.parent == upload_dir() and "passwd" not in path.name and len(path.stem) == 32
    with pytest.raises(UploadRefused) as refused:
        save_upload(io.BytesIO(b"MZ..."), "invoice.exe")
    assert refused.value.status == 415
    with pytest.raises(UploadRefused) as refused:
        save_upload(io.BytesIO(b"<html>"), "fake.pdf")
    assert refused.value.status == 415


def test_uploads_over_the_limit_are_refused(monkeypatch, guarded):
    monkeypatch.setenv("YORAITO_TAX_MAX_UPLOAD_MB", "0.001")                  # about 1 KB
    answer = guarded.post("/api/ingest", headers={installkey.KEY_HEADER: KEY},
                          files={"file": ("big.pdf", io.BytesIO(b"%PDF" + b"0" * 5000), "application/pdf")},
                          data={"taxpayer_id": "t", "year": "2025"})
    assert answer.status_code == 413


def test_folders_only_from_the_inbox_or_authorised_ones(tmp_path, monkeypatch):
    with pytest.raises(PermissionError):
        authorised_folder(str(tmp_path))
    monkeypatch.setenv("YORAITO_TAX_INGEST_DIRS", str(tmp_path))
    inside = tmp_path / "clients" / "2025"
    inside.mkdir(parents=True)
    assert authorised_folder(str(inside)) == inside.resolve()
    with pytest.raises(PermissionError):
        authorised_folder(str(tmp_path / ".." ))                              # no way out with ..
    monkeypatch.delenv("YORAITO_TAX_INGEST_DIRS")
    assert "not an authorised folder" in json.loads(mcp_server.tax_ingest_directory(str(tmp_path), "t", 2025))["error"]


def test_directory_ingest_over_the_web_is_refused_outside_them(guarded, tmp_path):
    answer = guarded.post("/api/ingest/directory", headers={installkey.KEY_HEADER: KEY},
                          data={"directory": str(tmp_path), "taxpayer_id": "t", "year": "2025"})
    assert answer.status_code == 403


def test_xml_values_are_escaped():
    assert xml_text("O'Brien & <Co>") == "O&apos;Brien &amp; &lt;Co&gt;"
    from unittest.mock import patch
    package = {"taxpayer": {"name": "Dana </TaxpayerName><Injected/>"}, "filing_status": "single", "income_count": 1,
               "deduction_count": 0, "credit_count": 0}
    with patch("yoraito_tax.efile.prepare_efile_package", return_value=package):
        from yoraito_tax.efile import generate_efile_xml
        xml = generate_efile_xml("r")
    import xml.etree.ElementTree as ET
    root = ET.fromstring(xml)
    assert root.find(".//{http://www.irs.gov/efile}TaxpayerName").text == "Dana </TaxpayerName><Injected/>"
