"""Put Tesseract OCR in desktop/stage/tesseract/, for the Windows installer to ship (tool.json build.addData).

    python desktop/fetch_tesseract.py                      (downloads the pinned build; needs 7-Zip)
    python desktop/fetch_tesseract.py --from-dir "C:\\Program Files\\Tesseract-OCR"
                                                           (copies from an install of the same version)
    python desktop/fetch_tesseract.py --strip PATH\\TO\\strip.exe   (the GNU strip to use; --no-strip ships as built)

The build is UB Mannheim's Windows build of Tesseract (the one tesseract-ocr.github.io points Windows users to),
pinned by version and SHA-256. Its installer is never run: 7-Zip unpacks it. Only what reading a page needs is kept:
tesseract.exe, the DLLs it loads (found by walking its imports for this version), English language data and the
output configs (yoraito_tax.ocr asks for "tsv"). The training tools, other languages and the GUI pieces stay out.
The licences of every shipped component travel with it (desktop/packaging/tesseract/).

The build carries DWARF debug sections it never uses at run time (about 97 MB of libtesseract-5.dll's 101 MB).
They are removed with GNU strip --strip-debug, which needs a strip that knows 64-bit Windows files (pe-x86-64):
MinGW-w64's, MSYS2's or Strawberry Perl's. Every other section of every stripped file must still be byte-for-byte
what UB Mannheim built, or the script stops: the program is the same, only the debug data is gone.

The result is checked before the build uses it: the copy must report the pinned version and read a test image.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

DESKTOP = Path(__file__).resolve().parent
STAGE = DESKTOP / "stage"
OUT = STAGE / "tesseract"
NOTICES = DESKTOP / "packaging" / "tesseract"

VERSION = "5.4.0.20240606"
URL = ("https://github.com/UB-Mannheim/tesseract/releases/download/"
       f"v{VERSION}/tesseract-ocr-w64-setup-{VERSION}.exe")
SHA256 = "c885fff6998e0608ba4bb8ab51436e1c6775c2bafc2559a19b423e18678b60c9"   # same as winget's manifest

# tesseract.exe's imports, followed through the DLLs of this build (26 of its 51). A new VERSION needs this list
# made again; the check below fails if one is missing, as tesseract.exe then does not start.
DLLS = [
    "libarchive-13.dll", "libb2-1.dll", "libbz2-1.dll", "libcrypto-3-x64.dll", "libdeflate.dll", "libexpat-1.dll",
    "libgcc_s_seh-1.dll", "libgif-7.dll", "libiconv-2.dll", "libjbig-0.dll", "libjpeg-8.dll", "libLerc.dll",
    "libleptonica-6.dll", "liblz4.dll", "liblzma-5.dll", "libopenjp2-7.dll", "libpng16-16.dll", "libsharpyuv-0.dll",
    "libstdc++-6.dll", "libtesseract-5.dll", "libtiff-6.dll", "libwebp-7.dll", "libwebpmux-3.dll",
    "libwinpthread-1.dll", "libzstd.dll", "zlib1.dll",
]
FILES = ["tesseract.exe", *DLLS, "tessdata/eng.traineddata"]
DIRS = ["tessdata/configs", "tessdata/tessconfigs"]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def seven_zip() -> str:
    for candidate in (shutil.which("7z"), r"C:\Program Files\7-Zip\7z.exe", r"C:\Program Files (x86)\7-Zip\7z.exe"):
        if candidate and Path(candidate).is_file():
            return candidate
    sys.exit("7-Zip is needed to unpack the Tesseract installer (it is never run). Install 7-Zip, or pass "
             "--from-dir with an install of Tesseract " + VERSION + ".")


def download_and_unpack(work: Path) -> Path:
    setup = work / f"tesseract-ocr-w64-setup-{VERSION}.exe"
    if not setup.is_file() or sha256(setup) != SHA256:
        print(f"Downloading {URL}", flush=True)
        with urllib.request.urlopen(URL, timeout=300) as response, setup.open("wb") as fh:
            shutil.copyfileobj(response, fh)
    got = sha256(setup)
    if got != SHA256:
        setup.unlink(missing_ok=True)
        sys.exit(f"The Tesseract installer's SHA-256 is {got}, not the pinned {SHA256}. Nothing was unpacked.")
    unpacked = work / "unpacked"
    shutil.rmtree(unpacked, ignore_errors=True)
    subprocess.run([seven_zip(), "x", "-y", f"-o{unpacked}", str(setup)], check=True, stdout=subprocess.DEVNULL)
    return unpacked


def program_folder(tree: Path) -> Path:
    """The folder that holds tesseract.exe (7-Zip keeps the installer's layout under its output folder)."""
    for exe in sorted(tree.rglob("tesseract.exe"), key=lambda p: len(p.parts)):
        if "$PLUGINSDIR" not in exe.parts and (exe.parent / "tessdata").is_dir():
            return exe.parent
    sys.exit(f"No tesseract.exe with a tessdata folder beside it under {tree}.")


def copy_program(source: Path) -> None:
    shutil.rmtree(OUT, ignore_errors=True)
    names = {p.name.lower(): p.name for p in source.iterdir()}          # file names differ in case between builds
    for rel in FILES:
        found = source / rel if "/" in rel else source / names.get(rel.lower(), rel)
        if not found.is_file():
            sys.exit(f"{found} is missing from the Tesseract {VERSION} files.")
        (OUT / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(found, OUT / rel)
    for rel in DIRS:
        shutil.copytree(source / rel, OUT / rel)
    shutil.copytree(NOTICES / "licenses", OUT / "licenses")
    shutil.copy2(NOTICES / "NOTICE.txt", OUT / "NOTICE.txt")


def strip_tool(given: str | None) -> str:
    """A GNU strip that can write 64-bit Windows files."""
    candidates = [given] if given else [
        shutil.which("x86_64-w64-mingw32-strip"), shutil.which("strip"), r"C:\mingw64\bin\strip.exe",
        r"C:\msys64\mingw64\bin\strip.exe", r"C:\msys64\ucrt64\bin\strip.exe", r"C:\Strawberry\c\bin\strip.exe"]
    for candidate in candidates:
        if not candidate or not Path(candidate).is_file():
            continue
        info = subprocess.run([candidate, "--info"], capture_output=True, text=True, timeout=60)
        if info.returncode == 0 and "pe-x86-64" in info.stdout:
            return candidate
        if given:
            sys.exit(f"{given} cannot write 64-bit Windows files (pe-x86-64 is not in its --info).")
    sys.exit("No GNU strip for 64-bit Windows files was found (MinGW-w64, MSYS2 or Strawberry Perl have one). "
             "Pass --strip PATH, or --no-strip to ship the files with their debug sections (about 100 MB more).")


def sections(path: Path) -> dict[tuple[str, int], bytes]:
    """A PE file's sections, by name and address, with their bytes (DWARF sections have long names: /n)."""
    data = path.read_bytes()
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    if data[pe:pe + 4] != b"PE\0\0":
        sys.exit(f"{path} is not a PE file.")
    count, = struct.unpack_from("<H", data, pe + 6)
    symbols, nsymbols = struct.unpack_from("<II", data, pe + 12)
    optional, = struct.unpack_from("<H", data, pe + 20)
    out = {}
    for i in range(count):
        at = pe + 24 + optional + 40 * i
        raw_name = data[at:at + 8].rstrip(b"\0").decode("ascii", "replace")
        if raw_name.startswith("/"):                              # a long name, kept in the COFF string table
            table = symbols + 18 * nsymbols + int(raw_name[1:])
            raw_name = data[table:data.index(b"\0", table)].decode("ascii", "replace")
        vsize, vaddr, rsize, rptr = struct.unpack_from("<IIII", data, at + 8)
        out[(raw_name, vaddr)] = data[rptr:rptr + min(vsize, rsize)]
    return out


def program_sections(path: Path) -> dict[tuple[str, int], bytes]:
    return {k: v for k, v in sections(path).items() if not k[0].startswith(".debug")}


def strip_debug(folder: Path, tool: str) -> None:
    """Remove the debug sections; every other section must come out unchanged."""
    before = sum(p.stat().st_size for p in folder.rglob("*") if p.is_file())
    for path in sorted(folder.glob("*.exe")) + sorted(folder.glob("*.dll")):
        kept = program_sections(path)
        subprocess.run([tool, "--strip-debug", str(path)], check=True, timeout=300)
        after = program_sections(path)
        if after != kept:
            changed = sorted({k[0] for k in kept.keys() ^ after.keys()} |
                             {k[0] for k in kept.keys() & after.keys() if kept[k] != after[k]})
            sys.exit(f"strip changed more than the debug sections of {path.name}: {', '.join(changed)}")
    after_size = sum(p.stat().st_size for p in folder.rglob("*") if p.is_file())
    print(f"Removed the debug sections with {tool}: {before / 1e6:.0f} MB -> {after_size / 1e6:.0f} MB; "
          "code and data sections unchanged.")


def check(folder: Path) -> None:
    """The copy starts on its own (every DLL is there), is the pinned version and reads a test image."""
    from PIL import Image, ImageDraw, ImageFont
    exe = folder / "tesseract.exe"
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    # Windows only: with PATH cut to the system folders, a DLL left out cannot be picked up from another install
    system = os.environ.get("SystemRoot", r"C:\Windows")
    env = {**os.environ, "PATH": os.pathsep.join([str(Path(system) / "System32"), system])}
    env.pop("TESSDATA_PREFIX", None)
    version = subprocess.run([str(exe), "--version"], capture_output=True, text=True, timeout=60, creationflags=flags,
                             env=env)
    first = (version.stdout or version.stderr).splitlines()[:1]
    if version.returncode != 0 or not first or VERSION not in first[0]:
        sys.exit(f"The copied tesseract.exe did not report version {VERSION} (a DLL may be missing): "
                 f"{(version.stdout + version.stderr)[:500]}")
    with tempfile.TemporaryDirectory(prefix="yoraito-tess-") as tmp:
        png = Path(tmp) / "check.png"
        image = Image.new("L", (1400, 200), 255)
        ImageDraw.Draw(image).text((40, 60), "2 Federal income tax withheld 4,581.00", fill=0,
                                   font=ImageFont.load_default(size=56))
        image.save(png)
        read = subprocess.run([str(exe), str(png), "stdout", "--tessdata-dir", str(folder / "tessdata"),
                               "--psm", "6", "tsv"], capture_output=True, text=True, timeout=120, cwd=tmp,
                              creationflags=flags, env=env, encoding="utf-8", errors="replace")
    if read.returncode != 0 or "4,581.00" not in read.stdout or "withheld" not in read.stdout:
        sys.exit(f"The copied Tesseract did not read the test image: {(read.stdout + read.stderr)[:800]}")
    size = sum(p.stat().st_size for p in folder.rglob("*") if p.is_file())
    print(f"Tesseract {VERSION} ready in {folder} ({size / 1e6:.0f} MB); it read the test image.")


def main() -> None:
    ap = argparse.ArgumentParser(description="Put Tesseract OCR in desktop/stage/tesseract/ for the installer.")
    ap.add_argument("--from-dir", type=Path, help=f"copy from an existing Tesseract {VERSION} install instead")
    ap.add_argument("--strip", help="the GNU strip to remove debug sections with (default: look on PATH and in "
                                    "the usual MinGW-w64, MSYS2 and Strawberry Perl folders)")
    ap.add_argument("--no-strip", action="store_true", help="ship the files with their debug sections")
    args = ap.parse_args()
    if sys.platform != "win32":
        sys.exit("The bundled Tesseract is the Windows build; run this on Windows.")
    tool = None if args.no_strip else strip_tool(args.strip)      # before any copying: a missing tool stops early
    STAGE.mkdir(exist_ok=True)
    if args.from_dir:
        source = program_folder(args.from_dir)
    else:
        work = STAGE / "_tesseract"
        work.mkdir(exist_ok=True)
        source = program_folder(download_and_unpack(work))
    copy_program(source)
    if tool:
        strip_debug(OUT, tool)
    check(OUT)


if __name__ == "__main__":
    main()
