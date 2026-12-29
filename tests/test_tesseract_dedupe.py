"""The packaged backend must not carry Tesseract's DLLs twice.

tool.json adds desktop/stage/tesseract as data, and PyInstaller still collects its DLLs' dependencies a second time into
_internal/. Release 0.1.0-alpha.12 shipped all 26 twice (22.5 MB). fetch_tesseract.py --dedupe-backend removes the top
copies, but only exact copies that nothing else in the backend imports.
"""

import importlib.util
from pathlib import Path

DESKTOP = Path(__file__).resolve().parents[1] / "desktop"
spec = importlib.util.spec_from_file_location("fetch_tesseract_under_test", DESKTOP / "fetch_tesseract.py")
ft = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ft)


def _backend(tmp_path, top=None):
    """A packaged backend: every Tesseract DLL in _internal/tesseract/, and (by default) an exact copy at the top."""
    backend = tmp_path / "tax-backend"
    folder = backend / "_internal" / "tesseract"
    folder.mkdir(parents=True)
    (backend / "tax-backend.exe").write_bytes(b"MZ backend")
    (folder / "tesseract.exe").write_bytes(b"MZ tesseract")
    (backend / "_internal" / "python312.dll").write_bytes(b"MZ python")
    for name in ft.DLLS:
        (folder / name).write_bytes(f"MZ {name}".encode())
        if top is None or name in top:
            (backend / "_internal" / name).write_bytes(f"MZ {name}".encode())
    return backend


def test_exact_copies_nothing_imports_are_removed_and_tesseract_is_checked(tmp_path):
    backend = _backend(tmp_path)
    checked = []
    ft.dedupe_backend(backend, imports_of=lambda p: {"kernel32.dll"}, verify=checked.append)
    internal = backend / "_internal"
    assert not [n for n in ft.DLLS if (internal / n).exists()]
    assert all((internal / "tesseract" / n).exists() for n in ft.DLLS)
    assert (internal / "python312.dll").exists()
    assert checked == [internal / "tesseract"]


def test_a_copy_another_file_imports_or_that_differs_is_kept(tmp_path):
    backend = _backend(tmp_path)
    internal = backend / "_internal"
    (internal / "zlib1.dll").write_bytes(b"MZ a different zlib")
    imports = {"python312.dll": {"libiconv-2.dll"}}
    ft.dedupe_backend(backend, imports_of=lambda p: imports.get(p.name, set()), verify=lambda f: None)
    left = sorted(n for n in ft.DLLS if (internal / n).exists())
    assert left == ["libiconv-2.dll", "zlib1.dll"]


def test_an_unreadable_file_keeps_every_copy(tmp_path):
    backend = _backend(tmp_path)

    def imports_of(path):
        if path.name == "python312.dll":
            raise ValueError("not a PE file")
        return set()

    ft.dedupe_backend(backend, imports_of=imports_of, verify=lambda f: None)
    assert all((backend / "_internal" / n).exists() for n in ft.DLLS)


def test_tool_json_runs_it_after_the_backend_build():
    import json

    tool = json.loads((DESKTOP / "tool.json").read_text(encoding="utf-8"))
    assert ["python", "desktop/fetch_tesseract.py", "--dedupe-backend"] in tool["build"]["afterBackend"]
