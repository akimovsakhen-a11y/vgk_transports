#!/usr/bin/env python3
"""Windows installer for EMCO Transport OCR; no PowerShell or policy changes."""
import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent
LANG_DIR = BASE / "ocr-tessdata"
LANG_RELEASE = "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/4.1.0"
REQUIRED_LANGS = {"rus", "eng"}
MAX_MODEL_BYTES = 30 * 1024 * 1024


def find_tesseract():
    paths = [os.environ.get("TESSERACT_CMD"), shutil.which("tesseract.exe"), shutil.which("tesseract")]
    try:
        config = json.loads((BASE / "ocr.local.json").read_text(encoding="utf-8-sig"))
        paths.insert(0, config.get("tesseract_cmd"))
    except (OSError, ValueError, AttributeError):
        pass
    for name in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        if os.environ.get(name):
            base = Path(os.environ[name])
            paths.extend([base / "Tesseract-OCR" / "tesseract.exe",
                          base / "Programs" / "Tesseract-OCR" / "tesseract.exe"])
    if os.name == "nt":
        try:
            import winreg
            locations = (r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
                         r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall")
            for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                for location in locations:
                    try:
                        with winreg.OpenKey(hive, location) as key:
                            for i in range(winreg.QueryInfoKey(key)[0]):
                                try:
                                    with winreg.OpenKey(key, winreg.EnumKey(key, i)) as sub:
                                        name = winreg.QueryValueEx(sub, "DisplayName")[0]
                                        if isinstance(name, str) and "tesseract" in name.lower():
                                            folder = winreg.QueryValueEx(sub, "InstallLocation")[0]
                                            if folder:
                                                paths.append(Path(folder.strip('"')) / "tesseract.exe")
                                except (OSError, AttributeError, TypeError):
                                    continue
                    except OSError:
                        continue
        except ImportError:
            pass
    for value in paths:
        if value:
            path = Path(value)
            if path.is_file():
                return str(path.resolve())
    return None


def install_tesseract():
    path = find_tesseract()
    if path:
        print("Tesseract found:", path)
        return path
    if os.name != "nt":
        raise RuntimeError("Install Tesseract using the package manager for your OS and rerun.")
    winget = shutil.which("winget.exe") or shutil.which("winget")
    if not winget:
        winapps = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WindowsApps" / "winget.exe"
        if winapps.is_file():
            winget = str(winapps)
    if not winget:
        raise RuntimeError("Winget is unavailable. Ask your IT administrator to install Tesseract, then run this installer again: https://tesseract-ocr.github.io/tessdoc/Installation.html")
    print("Installing Tesseract through Windows Package Manager. Approve the installation if Windows requests permission.")
    result = subprocess.run([winget, "install", "--id", "UB-Mannheim.TesseractOCR", "--exact",
                             "--source", "winget", "--accept-package-agreements", "--accept-source-agreements"])
    path = find_tesseract()
    if not path:
        raise RuntimeError("Tesseract not found after winget (exit %s). Complete authorized installation and run again." % result.returncode)
    return path


def model(lang, force=False):
    if lang not in REQUIRED_LANGS:
        raise ValueError("Unsupported language.")
    LANG_DIR.mkdir(parents=True, exist_ok=True)
    target = LANG_DIR / (lang + ".traineddata")
    if not force and target.is_file() and target.stat().st_size >= 100000:
        print("Language already downloaded:", lang)
        return
    temp = target.with_suffix(".download")
    try:
        print("Downloading:", lang)
        request = urllib.request.Request(LANG_RELEASE + "/" + target.name, headers={"User-Agent": "EMCO-Transport-OCR-Setup/1.1"})
        with urllib.request.urlopen(request, timeout=90) as response, temp.open("wb") as file:
            size = 0
            while True:
                data = response.read(64 * 1024)
                if not data:
                    break
                size += len(data)
                if size > MAX_MODEL_BYTES:
                    raise RuntimeError("Unexpected language model size: " + lang)
                file.write(data)
        if size < 100000:
            raise RuntimeError("Incomplete language model: " + lang)
        os.replace(temp, target)
    finally:
        temp.unlink(missing_ok=True)


def check_app():
    from document_ocr import capabilities
    cap = capabilities()
    print("OCR capability:", cap)
    if not cap["pdf"] or not cap["ocr"] or not REQUIRED_LANGS.issubset(cap["languages"]):
        raise RuntimeError("EMCO cannot detect both languages and PDF support.")
    import fitz
    from document_ocr import recognize
    with fitz.open() as doc:
        page = doc.new_page(width=600, height=250)
        page.insert_text((35, 60), "Waybill 1234", fontsize=28)
        png = page.get_pixmap(matrix=fitz.Matrix(2, 2)).tobytes("png")
        r = recognize(png)
    if not r["text"].strip():
        raise RuntimeError("OCR test returned no text.")
    print("OCR image test: OK")


def main():
    parser = argparse.ArgumentParser(description="Local OCR setup (no PowerShell).")
    parser.add_argument("--check", action="store_true", help="Check existing setup without installing anything.")
    parser.add_argument("--redownload", action="store_true", help="Download fresh language data.")
    args = parser.parse_args()
    if args.check:
        check_app()
        print("SUCCESS")
        return
    if not (BASE / "server.py").is_file() or not (BASE / "document_ocr.py").is_file():
        raise RuntimeError("Extract the setup next to server.py and start.bat first.")
    print("[1/4] Tesseract OCR")
    cmd = install_tesseract()
    subprocess.run([cmd, "--version"], check=True, timeout=30)
    print("[2/4] Russian and English language models")
    for lang in ("rus", "eng"):
        model(lang, force=args.redownload)
    result = subprocess.run([cmd, "--list-langs", "--tessdata-dir", str(LANG_DIR)], check=True,
                            capture_output=True, text=True, timeout=30)
    print(result.stdout)
    if not REQUIRED_LANGS.issubset(result.stdout.splitlines()):
        raise RuntimeError("Russian or English model was not detected.")
    print("[3/4] PDF support")
    if importlib.util.find_spec("fitz") is None:
        subprocess.run([sys.executable, "-m", "pip", "install", "PyMuPDF"], check=True)
    config = BASE / "ocr.local.json"
    temp = config.with_suffix(".tmp")
    temp.write_text(json.dumps({"tesseract_cmd": cmd}, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temp, config)
    print("[4/4] EMCO integration test")
    check_app()
    print("SUCCESS: Russian + English OCR and PDF support are enabled. Restart start.bat.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("INSTALLATION FAILED:", exc, file=sys.stderr)
        print("Requests, documents and user accounts have not been changed. Contact IT if installation is restricted.", file=sys.stderr)
        sys.exit(1)
