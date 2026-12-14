"""The desktop shell (desktop/main.js) must keep tool.json's "startup", or the window never signs in.

loadTool() builds the shell's config field by field. It dropped "startup", so startupUrl() opened "/" without the install
key and the installed app showed {"error":"install_key_required"} on every launch (Windows, 0.1.0-alpha.2).
main.js needs Electron to run, so this reads it as text.
"""

import json
import re
from pathlib import Path

import pytest

DESKTOP = Path(__file__).resolve().parents[1] / "desktop"


def test_load_tool_keeps_the_startup_sign_in():
    tool = json.loads((DESKTOP / "tool.json").read_text(encoding="utf-8"))
    assert tool.get("startup", {}).get("path") == "/login"
    main = (DESKTOP / "main.js").read_text(encoding="utf-8")
    body = re.search(r"function loadTool\(\) \{(.*?)\n\}", main, re.S)
    assert body, "loadTool() not found in desktop/main.js"
    assert re.search(r"\bstartup:\s*raw\.startup\b", body.group(1)), "loadTool() must return tool.json's startup"
    assert "tool.startup" in main  # what startupUrl() reads


@pytest.mark.parametrize("page,script", [("/", "/static/app.js"), ("/classic", "/static/classic.js")])
def test_pages_run_under_the_desktop_csp(page, script):
    """The desktop shell serves every page with script-src 'self' (main.js lockDownSession): inline code never runs there.

    Both pages kept their whole UI in one inline <script> (classic.html also used onclick="..." attributes), so in the
    installed window nothing loaded and no button worked, though the static text showed.
    """
    from fastapi.testclient import TestClient
    from yoraito_core import installkey
    from yoraito_tax.web.app import create_app

    client = TestClient(create_app(8765, "k"), base_url="http://127.0.0.1:8765")
    html = client.get(page, headers={installkey.KEY_HEADER: "k"}).text
    assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", html), "inline <script> is blocked by the desktop CSP"
    assert not re.search(r"\son[a-z]+\s*=", html), "inline on...= handlers are blocked by the desktop CSP"
    assert f'<script src="{script}"></script>' in html
    assert client.get(script, headers={installkey.KEY_HEADER: "k"}).status_code == 200
