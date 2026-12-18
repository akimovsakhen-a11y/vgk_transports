"""Local document recognition. No document is transmitted to an external API."""
import os
import json
import re
import shutil
import subprocess
import tempfile
import threading
from datetime import datetime
from pathlib import Path

MAX_OCR = 20 * 1024 * 1024
MAX_PAGES = 4
SLOT = threading.BoundedSemaphore(1)
MIMES = {"pdf":"application/pdf","jpg":"image/jpeg","png":"image/png","webp":"image/webp"}
FIELDS = ("number", "date", "material", "volume", "unit", "vehicle", "supplier")

def kind(data):
    if data.startswith(b"%PDF-"): return "pdf"
    if data.startswith(b"\xff\xd8\xff"): return "jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"): return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP": return "webp"
    raise ValueError("Поддерживаются PDF, JPEG, PNG и WebP.")

def engine():
    configured = os.environ.get("TESSERACT_CMD")
    if configured:
        return configured
    try:
        local = json.loads((Path(__file__).resolve().parent / "ocr.local.json").read_text(encoding="utf-8-sig"))
        candidate = local.get("tesseract_cmd")
        if isinstance(candidate, str) and Path(candidate).is_file():
            return candidate
    except (OSError, ValueError, AttributeError):
        pass
    return shutil.which("tesseract") or next((str(p) for p in (Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Tesseract-OCR" / "tesseract.exe",) if p.is_file()), None)

def tessdata_args():
    configured = os.environ.get("OCR_TESSDATA_DIR")
    if configured:
        return ["--tessdata-dir", configured]
    local = Path(__file__).resolve().parent / "ocr-tessdata"
    if all((local / (lang + ".traineddata")).is_file() for lang in ("rus", "eng")):
        return ["--tessdata-dir", str(local)]
    return []

def capabilities():
    import importlib.util
    cmd = engine()
    langs = []
    if cmd:
        try:
            p = subprocess.run([cmd, "--list-langs", *tessdata_args()], capture_output=True, timeout=5, check=True)
            langs = p.stdout.decode("utf-8", "replace").splitlines()[1:]
        except (OSError, subprocess.SubprocessError): pass
    return {"pdf": bool(importlib.util.find_spec("fitz") or shutil.which("pdftotext")), "ocr": bool(langs), "russian": "rus" in langs, "languages": langs, "max_pages": MAX_PAGES}

def normalize_date(s):
    for fmt in ("%d.%m.%Y", "%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d"):
        try: return datetime.strptime(s, fmt).date().isoformat()
        except ValueError: pass
    return ""

def extract_fields(text):
    def match(pattern):
        m = re.search(pattern, text, re.I | re.M)
        return m.group(1).strip(" \t:;")[:250] if m else ""
    fields = {k:"" for k in FIELDS}
    fields["number"] = match(r"(?:ТТН|накладная|накладной|waybill|invoice)\s*(?:№|N[оo]?\.?|#|номер)?\s*[:\-]?\s*([A-ZА-Я0-9][A-ZА-Я0-9/\-]*\d[A-ZА-Я0-9/\-]*|\d+)")
    if not fields["number"]: fields["number"] = match(r"(?:№|номер|number)\s*[:\-]?\s*([A-ZА-Я0-9/\-]+)")
    fields["date"] = normalize_date(match(r"(?:дата|от|date)\s*[:\-]?\s*(\d{1,2}[./-]\d{1,2}[./-]\d{4}|\d{4}-\d{2}-\d{2})"))
    fields["material"] = match(r"^[ \t]*(?:груз|материал|наименование груза|cargo|material)\s*[:\-]\s*([^\n]+)")
    fields["supplier"] = match(r"^[ \t]*(?:грузоотправитель|поставщик|supplier|shipper)\s*[:\-]\s*([^\n]+)")
    fields["vehicle"] = match(r"(?:гос\.?\s*(?:номер|рег\.?\s*знак)|автомобиль|vehicle|plate)\s*[:\-]?\s*([А-ЯA-Z]\s*\d{3}\s*[А-ЯA-Z]{2}\s*\d{2,3})")
    m = re.search(r"(?:объ[её]м|масса|количество|volume|weight)\s*[:\-]?\s*(\d+(?:[.,]\d+)?)\s*(м[³3]|m[³3]|тонн[аы]?|т\b|tons?\b|t\b)", text, re.I)
    if m:
        fields["volume"] = m.group(1).replace(",", ".")
        fields["unit"] = "м³" if m.group(2).lower().startswith(("м","m")) else "т"
    return fields

def recognize(data):
    ext = kind(data)
    if len(data) > MAX_OCR: raise ValueError("Для распознавания — не более 20 МБ.")
    if not SLOT.acquire(False): raise ValueError("Распознаётся другой документ. Повторите немного позже.")
    try:
        cap = capabilities()
        warnings = ["Проверьте все поля по оригиналу. Пустые поля не были распознаны."]
        if not cap["russian"]: warnings.append("Русский языковой пакет Tesseract не найден; качество сканов на русском может быть низким.")
        with tempfile.TemporaryDirectory(prefix="emco-ocr-") as path:
            src = Path(path) / ("source." + ext)
            src.write_bytes(data)
            parts = []
            def image_text(p):
                if not cap["ocr"]: raise ValueError("Для фото и сканов установите локальный Tesseract с языками rus и eng.")
                lang = "+".join(x for x in ("rus","eng") if x in cap["languages"]) or cap["languages"][0]
                try:
                    result = subprocess.run([engine(), str(p), "stdout", *tessdata_args(), "-l", lang, "--psm", "6"], capture_output=True, timeout=25, check=True)
                    return result.stdout.decode("utf-8", "replace")
                except (OSError, subprocess.SubprocessError): raise ValueError("Не удалось распознать изображение. Проверьте качество и формат.")
            if ext != "pdf":
                parts.append(image_text(src))
            else:
                try: import fitz
                except ImportError: fitz = None
                if fitz:
                    try:
                        with fitz.open(str(src)) as doc:
                            if doc.is_encrypted: raise ValueError("PDF защищён паролем.")
                            if len(doc) > MAX_PAGES: warnings.append("Обработаны только первые 4 страницы.")
                            for i in range(min(len(doc), MAX_PAGES)):
                                page = doc[i]
                                t = page.get_text()
                                if len(t.strip()) < 25:
                                    p = Path(path) / ("page%d.png" % i)
                                    scale = min(2.5, 2500 / max(page.rect.width, page.rect.height, 1))
                                    page.get_pixmap(matrix=fitz.Matrix(scale,scale), alpha=False).save(str(p))
                                    t = image_text(p)
                                parts.append(t)
                    except (RuntimeError, OSError): raise ValueError("Не удалось открыть PDF.")
                elif shutil.which("pdftotext"):
                    try:
                        result = subprocess.run(["pdftotext","-f","1","-l",str(MAX_PAGES),"-layout",str(src),"-"], capture_output=True, timeout=20, check=True)
                        parts.append(result.stdout.decode("utf-8","replace"))
                    except (OSError,subprocess.SubprocessError): raise ValueError("Не удалось открыть PDF.")
                    warnings.append("Проверены первые 4 страницы; для сканов PDF установите PyMuPDF.")
                else: raise ValueError("Для работы с PDF установите PyMuPDF.")
        text = "\n".join(parts)[:20000]
        if not text.strip(): warnings.append("Текст не найден. Заполните поля вручную.")
        return {"fields": extract_fields(text), "text": text, "warnings": warnings}
    finally: SLOT.release()
