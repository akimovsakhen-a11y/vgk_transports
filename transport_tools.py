"""Small standard-library document helpers for EMCO Transport."""
import base64
import io
import math
import struct
import zlib
import zipfile
from collections import defaultdict
from datetime import date
from xml.sax.saxutils import escape
from qrencoder import QRCode, QRErrorCorrectLevel

def qr_png(text):
    """Render a standard QR matrix as a black-and-white PNG, no PIL needed."""
    qr = QRCode(None, QRErrorCorrectLevel.M)
    qr.addData(text)
    qr.make()
    count = qr.getModuleCount()
    scale, quiet = 5, 4
    size = (count + 2 * quiet) * scale
    raw = bytearray()
    for y in range(size):
        raw.append(0)
        row = y // scale - quiet
        for x in range(size):
            col = x // scale - quiet
            dark = 0 <= row < count and 0 <= col < count and qr.isDark(row, col)
            raw.append(0 if dark else 255)
    def chunk(name, data):
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data) & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 0, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b"")

def qr_data_uri(text):
    return "data:image/png;base64," + base64.b64encode(qr_png(text)).decode("ascii")

def volume(value):
    try:
        v = float(value)
        return v if math.isfinite(v) and 0 <= v <= 1e9 else None
    except (ValueError, TypeError, OverflowError):
        return None

def is_overdue(r, today=None):
    today = today or date.today().isoformat()
    try:
        due = date.fromisoformat(str(r.get("di", ""))).isoformat()
    except ValueError:
        return False
    return not r.get("done") and due < today

def filter_period(items, start="", end=""):
    if start:
        start = date.fromisoformat(start).isoformat()
    if end:
        end = date.fromisoformat(end).isoformat()
    if start and end and start > end:
        raise ValueError("Начало периода не может быть позже окончания.")
    return [r for r in items if (not start or str(r.get("di", "")) >= start) and (not end or str(r.get("di", "")) <= end)]

def stats(items):
    result = {"count": len(items), "plan": 0.0, "actual": 0.0, "known": 0, "done": 0, "overdue": 0}
    for r in items:
        result["plan"] += volume(r.get("vol")) or 0
        actual = volume(r.get("actual_vol"))
        if actual is not None:
            result["actual"] += actual
            result["known"] += 1
        result["done"] += bool(r.get("done"))
        result["overdue"] += is_overdue(r)
    result["variance"] = result["actual"] - result["plan"] if items and result["known"] == len(items) else None
    return result

def xlsx_report(items, start="", end=""):
    """Build a real .xlsx workbook with numbers, plain-text strings and summary."""
    items = filter_period(items, start, end)
    summary = stats(items)
    by_mat = defaultdict(list)
    for r in items:
        by_mat[str(r.get("mat") or "Без наименования")].append(r)
    head = ["№ заявки", "Дата заявки", "Плановая дата", "Материал", "План, м³", "Факт, м³", "Отклонение, м³",
            "Дата факта", "Статус", "Количество ТС", "Транспорт", "Адрес", "Поставщик", "Заказчик", "ТТН", "Создал", "Обновил"]
    rows = [head]
    for r in items:
        plan, actual = volume(r.get("vol")), volume(r.get("actual_vol"))
        status = "Выполнена" if r.get("done") else "Просрочена" if is_overdue(r) else "В работе"
        rows.append([int(r["n"]), r.get("dz"), r.get("di"), r.get("mat"), plan, actual,
                     actual-plan if actual is not None and plan is not None else None, r.get("actual_date"), status,
                     volume(r.get("qty")), r.get("tr"), r.get("adr"), r.get("sup"), r.get("cus"),
                     len(r.get("files", [])), r.get("created_by"), r.get("updated_by")])
    summary_rows = [
        ["Показатель", "Значение"],
        ["Период (по плановой дате)", (start or "с начала") + " — " + (end or "по всем датам")],
        ["Заявок", summary["count"]], ["План, м³", summary["plan"]],
        ["Факт внесён, м³", summary["actual"] if summary["known"] else None],
        ["Факт внесён по заявкам", summary["known"]], ["Без факта", summary["count"]-summary["known"]],
        ["Отклонение, м³ (только при полном факте)", summary["variance"]],
        ["Выполнено", summary["done"]], ["Просрочено", summary["overdue"]],
        [], ["Материал", "Заявок", "План, м³", "Внесённый факт, м³", "С фактом", "Отклонение, м³"],
    ]
    for mat, recs in sorted(by_mat.items(), key=lambda p:p[0].lower()):
        s = stats(recs)
        summary_rows.append([mat, s["count"], s["plan"], s["actual"] if s["known"] else None, s["known"], s["variance"]])
    def col(num):
        s = ""
        while num:
            num, rem = divmod(num-1, 26)
            s = chr(65+rem) + s
        return s
    def clean(s):
        return escape("".join(c for c in str(s) if c in "\t\n\r" or 32 <= ord(c) <= 0xD7FF or 0xE000 <= ord(c) <= 0xFFFD or 0x10000 <= ord(c) <= 0x10FFFF))
    def worksheet(data, widths, second_header=None, auto_filter=False):
        result = []
        for i, row in enumerate(data, 1):
            cells = []
            for j, v in enumerate(row, 1):
                if v is None:
                    continue
                addr = col(j) + str(i)
                style = ' s="1"' if i in (1, second_header) else ' s="2"' if isinstance(v, (int,float)) and not isinstance(v,bool) else ""
                if isinstance(v, (int,float)) and not isinstance(v,bool) and math.isfinite(v):
                    cells.append('<c r="%s"%s><v>%s</v></c>' % (addr, style, v))
                else:
                    cells.append('<c r="%s" t="inlineStr"%s><is><t xml:space="preserve">%s</t></is></c>' % (addr, style, clean(v)))
            result.append('<row r="%d">%s</row>' % (i, "".join(cells)))
        columns = "".join('<col min="%d" max="%d" width="%d" customWidth="1"/>' % (j,j,w) for j,w in enumerate(widths,1))
        filt = '<autoFilter ref="A1:%s%d"/>' % (col(len(data[0])), len(data)) if auto_filter else ""
        return '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols>'+columns+'</cols><sheetData>'+''.join(result)+'</sheetData>'+filt+'</worksheet>'
    types = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/><Override PartName="/xl/worksheets/sheet2.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>'
    rels = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>'
    workbook = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Реестр" sheetId="1" r:id="rId1"/><sheet name="План и факт" sheetId="2" r:id="rId2"/></sheets></workbook>'
    wrels = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/><Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>'
    styles = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><color rgb="FFFFFFFF"/><sz val="11"/><name val="Calibri"/></font></fonts><fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FFC52723"/><bgColor indexed="64"/></patternFill></fill></fills><borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/><xf numFmtId="2" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>'
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, body in {"[Content_Types].xml": types, "_rels/.rels": rels, "xl/workbook.xml": workbook, "xl/_rels/workbook.xml.rels": wrels, "xl/styles.xml": styles,
                           "xl/worksheets/sheet1.xml": worksheet(rows, [12,16,16,28,16,16,19,16,18,16,20,36,26,26,10,20,20], auto_filter=True),
                           "xl/worksheets/sheet2.xml": worksheet(summary_rows, [42,32,17,24,16,22], second_header=12)}.items():
            z.writestr(name, body)
    return out.getvalue()
