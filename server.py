# -*- coding: utf-8 -*-
"""Заявки и ТТН — локальное приложение, Python 3.8+."""
import argparse
import getpass
import hashlib
import hmac
import html
import json
import os
import re
import secrets
import shutil
import socket
import threading
import time
import urllib.parse
import zipfile
from datetime import date, datetime
from document_ocr import MAX_OCR, MIMES, FIELDS as OCR_FIELDS, kind, recognize, capabilities
from transport_tools import qr_data_uri, qr_png, xlsx_report, volume
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE = Path(__file__).resolve().parent
DATA = Path(os.environ.get("REQUESTS_DATA_DIR", str(BASE / "Заявки на самосвал"))).resolve()
TTN = DATA / "ТТН"
DB = DATA / "data.json"
USERS = DATA / "users.json"
AUDIT = DATA / "audit.jsonl"
BACKUPS = DATA / "backups"
DEFAULTS = BASE / "defaults.local.json"
MAX_UPLOAD = 100 * 1024 * 1024
MAX_JSON = 128 * 1024
SESSION_SECONDS = 8 * 60 * 60
ITERATIONS = 600_000
ROLES = ("admin", "operator", "viewer")
FIELDS = ("dz", "di", "mat", "vol", "tr", "qty", "inf", "adr", "cp", "ph", "sup", "dp", "cus", "ini", "actual_vol", "actual_date")
SECURE_COOKIE = os.environ.get("SECURE_COOKIE") == "1"
LOCK = threading.RLock()
SESSIONS = {}
ATTEMPTS = {}
DUMMY_SALT = secrets.token_hex(16)

def read_json(path, default):
    if not path.exists():
        return default
    with path.open(encoding="utf-8") as file:
        return json.load(file)

def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
    if os.name != "nt":
        tmp.chmod(0o600)
    os.replace(tmp, path)

def users():
    return read_json(USERS, {})

WIDGETS = ("summary", "deliveries", "overdue", "plan", "recent", "documents", "quick")
COLORS = ("red", "blue", "teal", "amber", "violet", "graphite")

def profile(name):
    with LOCK:
        data = read_json(DATA / "profiles.json", {}).get(name, {})
        result = {"display_name": data.get("display_name", ""), "color": data.get("color", "red"),
                  "widgets": data.get("widgets", list(WIDGETS)), "density": data.get("density", "comfortable")}
        avatar = DATA / "avatars" / (valid_username(name) + ".png")
        result["avatar"] = str(avatar.stat().st_mtime_ns) if avatar.is_file() else ""
        return result

def update_profile(name, patch):
    if not isinstance(patch, dict): raise ValueError("Некорректный профиль.")
    with LOCK:
        all_profiles = read_json(DATA / "profiles.json", {})
        data = all_profiles.get(name, {})
        if "display_name" in patch:
            value = patch["display_name"]
            if not isinstance(value, str) or len(value) > 80: raise ValueError("Имя — до 80 символов.")
            data["display_name"] = value.strip()
        if "color" in patch:
            if patch["color"] not in COLORS: raise ValueError("Некорректный цвет.")
            data["color"] = patch["color"]
        if "widgets" in patch:
            value = patch["widgets"]
            if not isinstance(value,list) or any(x not in WIDGETS for x in value) or len(value) != len(set(value)):
                raise ValueError("Некорректный набор виджетов.")
            data["widgets"] = value
        if "density" in patch:
            if patch["density"] not in ("comfortable","compact"): raise ValueError("Некорректный вид.")
            data["density"] = patch["density"]
        all_profiles[name] = data
        write_json(DATA / "profiles.json", all_profiles)
        return profile(name)

def hash_password(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), ITERATIONS).hex()

def check_password(password, account):
    salt = account["salt"] if account else DUMMY_SALT
    expected = account["hash"] if account else "0" * 64
    return hmac.compare_digest(hash_password(password, salt), expected) and account is not None

def valid_username(name):
    if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9_.-]{3,40}", name):
        raise ValueError("Логин: от 3 до 40 латинских букв, цифр, точек, дефисов или подчёркиваний.")
    return name.lower()

def change_user(name, password, role, create=True):
    name = valid_username(name)
    if not isinstance(password, str) or not 12 <= len(password) <= 256:
        raise ValueError("Пароль должен содержать от 12 до 256 символов.")
    if role not in ROLES:
        raise ValueError("Некорректная роль.")
    salt = secrets.token_hex(16)
    account = {"salt": salt, "hash": hash_password(password, salt), "role": role}
    with LOCK:
        data = users()
        if create and name in data:
            raise ValueError("Такой логин уже существует.")
        if not create and name not in data:
            raise ValueError("Пользователь не найден.")
        data[name] = account
        write_json(USERS, data)
        for token, session in list(SESSIONS.items()):
            if session["username"] == name:
                del SESSIONS[token]
    return name

def cookie(token="", duration=0):
    return "vgk_session=" + token + "; Path=/; HttpOnly; SameSite=Strict; Max-Age=" + str(duration) + ("; Secure" if SECURE_COOKIE else "")

def safe_name(s):
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", str(s)).strip(" .")
    return (name[:120] or "file")

def child(root, name):
    if not isinstance(name, str) or Path(name).name != name or name in (".", "..") or "/" in name or "\\" in name:
        raise ValueError("Недопустимый путь.")
    path = (root / name).resolve()
    if path.parent != root.resolve():
        raise ValueError("Недопустимый путь.")
    return path

def normalized_request(raw):
    if not isinstance(raw, dict):
        raise ValueError("Некорректная заявка.")
    r = {}
    for key in FIELDS:
        value = raw.get(key, "")
        if not isinstance(value, (str, int, float)):
            raise ValueError("Некорректное поле.")
        r[key] = str(value).strip()
        if len(r[key]) > 2000:
            raise ValueError("Слишком длинное поле.")
    if not r["mat"]:
        raise ValueError("Укажите груз.")
    try:
        if not 0 < float(r["vol"]) <= 1e9 or not 1 <= int(r["qty"]) <= 100000:
            raise ValueError()
        date.fromisoformat(r["dz"])
        date.fromisoformat(r["di"])
    except (ValueError, OverflowError):
        raise ValueError("Проверьте даты, объём и количество ТС.")
    if r["actual_vol"] and volume(r["actual_vol"]) is None:
        raise ValueError("Фактический объём должен быть от 0 до 1 000 000 000 м³.")
    if r["actual_date"]:
        date.fromisoformat(r["actual_date"])
    return r

def now_text():
    return datetime.now().astimezone().isoformat(timespec="seconds")

def audit(actor, action, request=None, detail=""):
    """Append application activity; do not record credentials/contact values."""
    event = {"at": now_text(), "actor": str(actor), "action": action, "detail": str(detail)}
    if request is not None:
        event["request_id"] = request.get("id")
        event["request_n"] = request.get("n")
    with LOCK:
        DATA.mkdir(parents=True, exist_ok=True)
        with AUDIT.open("a", encoding="utf-8") as file:
            file.write(json.dumps(event, ensure_ascii=False) + "\n")
        if os.name != "nt":
            AUDIT.chmod(0o600)

def audit_entries():
    from collections import deque
    if not AUDIT.exists():
        return []
    with AUDIT.open(encoding="utf-8") as file:
        entries = []
        for line in reversed(deque(file, maxlen=500)):
            try:
                entry = json.loads(line)
                if isinstance(entry, dict):
                    entries.append(entry)
            except ValueError:
                continue
        return entries

def backup_create(actor, automatic=False):
    """Snapshot data under the data lock; backups never include themselves."""
    with LOCK:
        BACKUPS.mkdir(parents=True, exist_ok=True)
        today = date.today().isoformat()
        if automatic and list(BACKUPS.glob("auto-"+today+"-*.zip")):
            return None
        name = ("auto-" if automatic else "manual-") + datetime.now().strftime("%Y-%m-%d-%H%M%S") + "-" + secrets.token_hex(3) + ".zip"
        target = BACKUPS / name
        tmp = target.with_suffix(".tmp")
        try:
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
                for root, dirs, files in os.walk(DATA, followlinks=False):
                    base = Path(root)
                    dirs[:] = [d for d in dirs if not (base/d).is_symlink() and (base/d) != BACKUPS]
                    for file in files:
                        f = base / file
                        if not f.is_symlink() and f.is_file() and not f.name.endswith(".tmp"):
                            z.write(f, "data/" + f.relative_to(DATA).as_posix())
                if DEFAULTS.is_file():
                    z.write(DEFAULTS, "config/defaults.local.json")
                z.writestr("backup-info.json", json.dumps({"created": now_text(), "format": 1, "automatic": automatic}, ensure_ascii=False))
            if os.name != "nt":
                tmp.chmod(0o600)
            os.replace(tmp, target)
        finally:
            tmp.unlink(missing_ok=True)
        audit(actor, "backup_auto" if automatic else "backup", detail=name)
        if automatic:
            for old in sorted(BACKUPS.glob("auto-*.zip"), reverse=True)[14:]:
                old.unlink(missing_ok=True)
        return {"name": name, "size": target.stat().st_size, "created": datetime.fromtimestamp(target.stat().st_mtime).astimezone().isoformat(timespec="seconds")}

def backup_list():
    if not BACKUPS.exists():
        return []
    return [{"name": p.name, "size": p.stat().st_size, "created": datetime.fromtimestamp(p.stat().st_mtime).astimezone().isoformat(timespec="seconds")} for p in sorted(BACKUPS.glob("*.zip"), reverse=True) if p.is_file() and not p.is_symlink()]

def backup_worker():
    while True:
        try:
            backup_create("system", automatic=True)
        except Exception as exc:
            print("Ошибка резервного копирования:", type(exc).__name__)
        time.sleep(3600)

def save_doc(r, url):
    DATA.mkdir(parents=True, exist_ok=True)
    file = child(DATA, r["fn"])
    tmp = file.with_suffix(".tmp")
    tmp.write_text(doc_html(r, url), encoding="utf-8")
    os.replace(tmp, file)

def doc_html(r, url="", auto_print=False):
    esc = lambda key: html.escape(str(r.get(key, "")))
    fmt = lambda key: html.escape(".".join(str(r.get(key, "")).split("-")[::-1]) + " г.")
    groups = [
        [("Дата заявки", fmt("dz")), ("Поставщик", esc("sup")), ("Заказчик (плательщик)", esc("cus")), ("Вид транспорта / Количество", esc("tr") + " — " + esc("qty")), ("Поставщик ТС", esc("sup")), ("Телефон диспетчера", esc("dp")), ("Дата исполнения заявки", fmt("di")), ("Дополнительная информация", esc("inf"))],
        [("Заказчик", esc("cus")), ("Пункт назначения (полный адрес)", esc("adr")), ("Телефон", esc("ph")), ("Контактное лицо", esc("cp"))],
        [("Наименование груза", esc("mat")), ("Общий объём", esc("vol") + " м³"), ("ФИО инициатора, должность", esc("ini"))],
    ]
    tables = "".join("<table>" + "".join("<tr><th>" + k + "</th><td>" + v + "</td></tr>" for k, v in group) + "</table>" for group in groups)
    qr = '<div class="qrcode"><img alt="QR-код заявки" src="' + qr_data_uri(url) + '"><div><b>Открыть заявку №' + esc("n") + '</b><br>Требуется вход в EMCO Transport</div></div>' if url else ""
    script = '<script defer src="/print.js"></script>' if auto_print else ""
    return '<!doctype html><html lang="ru"><head><meta charset="utf-8"><title>Заявка</title><style>body{font:13px/1.4 Arial,sans-serif;color:#111;margin:20px}h2{text-align:center;font-size:17px}table{width:100%;border-collapse:collapse;margin-bottom:10px}td,th{border:1px solid #888;padding:5px 7px;text-align:left;vertical-align:top;overflow-wrap:anywhere}th{background:#eee;width:38%}.qrcode{display:flex;align-items:center;gap:12px;break-inside:avoid;font:11px Arial,sans-serif}.qrcode img{width:28mm;height:28mm;image-rendering:pixelated}@page{size:A4;margin:14mm}</style>' + script + '</head><body><h2>ЗАЯВКА НА САМОСВАЛ № ' + esc("n") + "</h2>" + tables + qr + "</body></html>"

def find_request(items, identifier):
    return next((r for r in items if str(r.get("id")) == identifier), None)

class APIError(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message

class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def send(self, code=200, body=b"", content_type="application/json; charset=utf-8", extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        if content_type.startswith("text/html"):
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; img-src 'self' data:; frame-src 'self' about:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def request_url(self, r):
        configured = os.environ.get("PUBLIC_BASE_URL", "").strip().rstrip("/")
        if configured:
            parsed = urllib.parse.urlsplit(configured)
            if parsed.scheme not in ("http", "https") or not parsed.netloc or parsed.query or parsed.fragment or parsed.username or parsed.password or parsed.path not in ("", "/"):
                raise ValueError("PUBLIC_BASE_URL должен быть базовым адресом http(s)://хост:порт.")
            origin = configured
        else:
            host = self.headers.get("Host", "")
            if not re.fullmatch(r"(?:[a-zA-Z0-9.-]+|\[[0-9a-fA-F:]+\])(?::[0-9]{1,5})?", host) or len(host) > 180:
                raise ValueError("Некорректный адрес сервера.")
            origin = ("https://" if SECURE_COOKIE else "http://") + host
        return origin + "/?request=" + urllib.parse.quote(str(r["id"]), safe="")

    def send_file(self, file, content_type, filename):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(file.stat().st_size))
        self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + urllib.parse.quote(filename))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        with file.open("rb") as stream:
            shutil.copyfileobj(stream, self.wfile)

    def json_body(self):
        try:
            return json.loads(self.body(MAX_JSON).decode("utf-8"))
        except (ValueError, UnicodeError):
            raise APIError(400, "Некорректный JSON.")

    def body(self, maximum):
        try:
            n = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            raise APIError(400, "Некорректный размер.")
        if n < 0 or n > maximum:
            raise APIError(413, "Файл или запрос слишком большой.")
        return self.rfile.read(n)

    def session_token(self):
        try:
            return SimpleCookie(self.headers.get("Cookie", "")).get("vgk_session").value
        except (AttributeError, ValueError):
            return ""

    def authenticated(self):
        with LOCK:
            session = SESSIONS.get(self.session_token())
            if not session or session["expires"] < time.time():
                raise APIError(401, "Войдите в систему.")
            account = users().get(session["username"])
            if not account:
                raise APIError(401, "Войдите в систему.")
            return {"username": session["username"], "role": account["role"]}

    def write_guard(self):
        if self.headers.get("X-Requested-With") != "VGK-Transport":
            raise APIError(403, "Недопустимый запрос.")
        # Cross-site browsers cannot set the custom header without a CORS preflight.
        if self.headers.get("Sec-Fetch-Site") == "cross-site":
            raise APIError(403, "Недопустимый источник.")

    def login(self):
        data = self.json_body()
        if not isinstance(data, dict):
            raise APIError(400, "Некорректный запрос.")
        name = str(data.get("username", "")).lower()[:40]
        password = data.get("password", "")
        if not isinstance(password, str) or len(password) > 256:
            raise APIError(401, "Неверный логин или пароль.")
        ip = self.client_address[0]
        now = time.time()
        with LOCK:
            for key, value in list(ATTEMPTS.items()):
                if now - value[0] >= 300:
                    del ATTEMPTS[key]
            if len(ATTEMPTS) >= 5000 and ip not in ATTEMPTS:
                raise APIError(429, "Слишком много попыток. Попробуйте позже.")
            started, count = ATTEMPTS.get(ip, (now, 0))
            if count >= 10:
                raise APIError(429, "Слишком много попыток. Повторите через 5 минут.")
            ATTEMPTS[ip] = (started, count + 1)
            account = users().get(name)
        if not check_password(password, account):
            raise APIError(401, "Неверный логин или пароль.")
        token = secrets.token_urlsafe(32)
        with LOCK:
            if users().get(name) != account:
                raise APIError(401, "Повторите вход.")
            for key, value in list(SESSIONS.items()):
                if value["expires"] <= now:
                    del SESSIONS[key]
            SESSIONS.pop(self.session_token(), None)
            SESSIONS[token] = {"username": name, "expires": now + SESSION_SECONDS}
            ATTEMPTS.pop(ip, None)
            audit(name, "login")
        return self.send(200, {"username": name, "role": account["role"], "profile": profile(name)}, extra={"Set-Cookie": cookie(token, SESSION_SECONDS)})

    def route(self, method):
        parsed = urllib.parse.urlparse(self.path)
        p = [urllib.parse.unquote(x) for x in parsed.path.strip("/").split("/")]
        q = urllib.parse.parse_qs(parsed.query)
        static = {"": ("index.html", "text/html; charset=utf-8"), "app.js": ("app.js", "text/javascript; charset=utf-8"), "style.css": ("style.css", "text/css; charset=utf-8"), "industrial-atlas.webp": ("industrial-atlas.webp", "image/webp"), "print.js": ("print.js", "text/javascript; charset=utf-8")}
        for name, mime in (("extras.js","text/javascript"),("manifest.webmanifest","application/manifest+json"),("sw.js","text/javascript"),("offline.html","text/html"),("icon-192.png","image/png"),("icon-512.png","image/png"),("wall-truck.webp","image/webp"),("wall-ship.webp","image/webp"),("wall-coal.webp","image/webp"),("wall-conveyor.webp","image/webp")):
            static[name] = (name,mime)
        if method == "GET" and len(p) == 1 and p[0] in static:
            name, mime = static[p[0]]
            return self.send(200, (BASE / name).read_bytes(), mime)
        if method != "GET":
            self.write_guard()
        if p == ["api", "login"] and method == "POST":
            return self.login()
        if p == ["api", "logout"] and method == "POST":
            with LOCK:
                session = SESSIONS.pop(self.session_token(), None)
                if session:
                    audit(session["username"], "logout")
            return self.send(200, {"ok": True}, extra={"Set-Cookie": cookie()})
        if p[0] != "api":
            raise APIError(404, "Страница не найдена.")
        actor = self.authenticated()
        if p == ["api", "me"] and method == "GET":
            return self.send(200, {**actor, "profile": profile(actor["username"])})
        if p == ["api", "profile"] and method == "PUT":
            return self.send(200, update_profile(actor["username"], self.json_body()))
        if p == ["api", "profile", "avatar"]:
            avatar = DATA / "avatars" / (valid_username(actor["username"]) + ".png")
            with LOCK:
                if method == "GET":
                    if not avatar.is_file(): raise APIError(404, "Аватар отсутствует.")
                    return self.send(200, avatar.read_bytes(), "image/png")
                if method == "PUT":
                    data = self.body(512 * 1024)
                    if len(data) < 33 or kind(data) != "png" or data[12:16] != b"IHDR" or not all(1 <= int.from_bytes(data[i:i+4],"big") <= 512 for i in (16,20)):
                        raise ValueError("Аватар должен быть PNG до 512×512.")
                    avatar.parent.mkdir(parents=True, exist_ok=True)
                    avatar.write_bytes(data)
                    return self.send(200, profile(actor["username"]))
                if method == "DELETE":
                    avatar.unlink(missing_ok=True)
                    return self.send(200, profile(actor["username"]))
        if p == ["api", "ocr", "status"] and method == "GET":
            return self.send(200, capabilities())
        if p == ["api", "ocr"] and method == "POST":
            if actor["role"] == "viewer": raise APIError(403, "Недостаточно прав.")
            return self.send(200, recognize(self.body(MAX_OCR)))
        if p == ["api", "defaults"] and method == "GET":
            d = {"vol": "200", "tr": "Самосвал", "qty": "1"}
            local = read_json(DEFAULTS, {})
            d.update({k: str(v) for k, v in local.items() if k in FIELDS})
            return self.send(200, d)
        if p == ["api", "password"] and method == "POST":
            d = self.json_body()
            with LOCK:
                account = users().get(actor["username"])
                if not check_password(str(d.get("old", ""))[:256], account):
                    raise APIError(400, "Текущий пароль неверен.")
                change_user(actor["username"], d.get("password"), actor["role"], create=False)
                audit(actor["username"], "password")
            return self.send(200, {"ok": True}, extra={"Set-Cookie": cookie()})
        if p == ["api", "users"]:
            if actor["role"] != "admin":
                raise APIError(403, "Только для администратора.")
            if method == "GET":
                with LOCK:
                    return self.send(200, [{"username": name, "role": u["role"]} for name, u in sorted(users().items())])
            if method == "POST":
                d = self.json_body()
                name = change_user(d.get("username"), d.get("password"), d.get("role"))
                audit(actor["username"], "user_add", detail=name)
                return self.send(201, {"username": name, "role": d["role"]})
        if len(p) == 3 and p[:2] == ["api", "users"] and method == "DELETE":
            if actor["role"] != "admin" or p[2] == actor["username"]:
                raise APIError(403, "Нельзя удалить собственную учётную запись.")
            with LOCK:
                current = users()
                if p[2] not in current:
                    raise APIError(404, "Пользователь не найден.")
                del current[p[2]]
                write_json(USERS, current)
                profiles = read_json(DATA / "profiles.json", {})
                profiles.pop(p[2], None)
                write_json(DATA / "profiles.json", profiles)
                (DATA / "avatars" / (valid_username(p[2]) + ".png")).unlink(missing_ok=True)
                audit(actor["username"], "user_delete", detail=p[2])
                for token, session in list(SESSIONS.items()):
                    if session["username"] == p[2]:
                        del SESSIONS[token]
            return self.send(200, {"ok": True})
        if p == ["api", "export"] and method == "GET":
            start, end = q.get("from", [""])[0], q.get("to", [""])[0]
            with LOCK:
                data = xlsx_report(read_json(DB, []), start, end)
                audit(actor["username"], "export", detail=(start or "все даты") + " — " + (end or "все даты"))
            return self.send(200, data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             {"Content-Disposition": "attachment; filename=EMCO-transport-report.xlsx"})
        if p[:2] in (["api", "audit"], ["api", "backups"]):
            if actor["role"] != "admin":
                raise APIError(403, "Только для администратора.")
            if p == ["api", "audit"] and method == "GET":
                with LOCK:
                    return self.send(200, audit_entries())
            if p == ["api", "backups"]:
                if method == "GET":
                    with LOCK:
                        return self.send(200, backup_list())
                if method == "POST":
                    return self.send(201, backup_create(actor["username"]))
            if len(p) == 3 and p[1] == "backups" and method == "GET":
                with LOCK:
                    if not re.fullmatch(r"(?:auto|manual)-[0-9-]+-[a-f0-9]{6}\.zip", p[2]):
                        raise APIError(404, "Архив не найден.")
                    file = child(BACKUPS, p[2])
                    if not file.is_file():
                        raise APIError(404, "Архив не найден.")
                    audit(actor["username"], "backup_download", detail=p[2])
                    return self.send_file(file, "application/zip", p[2])
            raise APIError(404, "Не найдено.")
        if p[:2] != ["api", "requests"]:
            raise APIError(404, "Не найдено.")
        if method != "GET" and (actor["role"] == "viewer" or (method == "DELETE" and actor["role"] != "admin")):
            raise APIError(403, "Недостаточно прав.")
        if len(p) == 2:
            if method == "GET":
                with LOCK:
                    return self.send(200, read_json(DB, []))
            if method == "POST":
                d = self.json_body()
                r = normalized_request(d.get("r"))
                if "done" in d and not isinstance(d["done"], bool):
                    raise APIError(400, "Некорректный статус.")
                with LOCK:
                    items = read_json(DB, [])
                    idseq = DATA / "id-sequence.json"
                    rid = max(int(time.time() * 1000), int(read_json(idseq, 0)) + 1,
                              max([int(x.get("id", 0)) for x in items if str(x.get("id", "")).isdigit()] + [0]) + 1)
                    write_json(idseq, rid)
                    # Keep monotonic numbers even after deleting the last record.
                    seq = DATA / "sequence.json"
                    number = max([int(x.get("n", 0)) for x in items] + [int(read_json(seq, 0))]) + 1
                    write_json(seq, number)
                    r.update(id=rid, n=number, done=bool(d.get("done", False)), files=[], created_by=actor["username"], created_at=now_text(), rev=1)
                    copied = d.get("copied_from")
                    if copied is not None:
                        source = find_request(items, str(copied))
                        if source is None:
                            raise APIError(409, "Исходная заявка уже удалена.")
                        r["copied_from"] = source["n"]
                    r["fn"] = safe_name("Заявка_%s_%s_%s" % (number, r["di"], r["mat"])) + ".html"
                    save_doc(r, self.request_url(r))
                    items.insert(0, r)
                    write_json(DB, items)
                    audit(actor["username"], "copy" if copied is not None else "create", r, "Из заявки №" + str(r["copied_from"]) if copied is not None else "")
                return self.send(201, r)
        if len(p) == 4 and p[3] == "ttn" and method == "POST":
            data = self.body(MAX_UPLOAD)
            ext = kind(data)
            if ext != "pdf" and len(data) > MAX_OCR: raise APIError(413, "Фото не более 20 МБ.")
            with LOCK:
                items = read_json(DB, [])
                r = find_request(items, p[2])
                if r is None:
                    raise APIError(404, "Заявка не найдена.")
                directory = child(TTN, "Заявка_%s" % int(r["n"]))
                directory.mkdir(parents=True, exist_ok=True)
                name = safe_name(Path(q.get("name", ["ttn.pdf"])[0]).stem) + "." + ext
                base = Path(name).stem
                counter = 1
                while name in r["files"] or child(directory, name).exists():
                    name = base + "_%d." % counter + ext
                    counter += 1
                child(directory, name).write_bytes(data)
                r["files"].append(name)
                write_json(DB, items)
                audit(actor["username"], "ttn_add", r, name)
            return self.send(201, {**r, "uploaded_file":name})
        if len(p) == 6 and p[3] == "ttn" and p[5] == "recognize" and method == "POST":
            with LOCK:
                r = find_request(read_json(DB, []), p[2])
                try:
                    i = int(p[4])
                    if i < 0: raise IndexError()
                    name = r["files"][i]
                    file = child(child(TTN, "Заявка_%s" % int(r["n"])), name)
                    if not file.is_file(): raise IndexError()
                    if file.stat().st_size > MAX_OCR: raise ValueError("Для распознавания — не более 20 МБ.")
                    data = file.read_bytes()
                except (TypeError, IndexError, KeyError): raise APIError(404, "ТТН не найдена.")
            result = recognize(data)
            result["filename"] = name
            return self.send(200,result)
        with LOCK:
            items = read_json(DB, [])
            r = find_request(items, p[2]) if len(p) >= 3 else None
            if r is None:
                raise APIError(404, "Заявка не найдена.")
            if len(p) == 4 and method == "GET":
                if p[3] == "qr.png":
                    return self.send(200, qr_png(self.request_url(r)), "image/png")
                if p[3] == "document":
                    return self.send(200, doc_html(r, self.request_url(r), q.get("print", ["0"])[0] == "1").encode("utf-8"), "text/html; charset=utf-8")
            if len(p) == 3 and method == "PUT":
                d = self.json_body()
                if "r" in d:
                    if d.get("rev") != r.get("rev", 0):
                        raise APIError(409, "Заявка была изменена другим сотрудником. Откройте её заново.")
                    changed = normalized_request(d["r"])
                    status = d.get("done", r.get("done", False))
                    if not isinstance(status, bool):
                        raise APIError(400, "Некорректный статус.")
                    keys = [key for key in FIELDS if str(r.get(key, "")) != changed[key]]
                    if r.get("done") != status:
                        keys.append("done")
                    r.update(changed)
                    r["done"] = status
                    action = "edit"
                    detail = ", ".join(keys) or "Без изменения полей"
                else:
                    if not isinstance(d.get("done"), bool):
                        raise APIError(400, "Некорректный статус.")
                    r["done"] = d["done"]
                    action = "status"
                    detail = "Выполнена" if r["done"] else "В работе"
                r["updated_by"] = actor["username"]
                r["updated_at"] = now_text()
                r["rev"] = int(r.get("rev", 0)) + 1
                save_doc(r, self.request_url(r))
                write_json(DB, items)
                audit(actor["username"], action, r, detail)
                return self.send(200, r)
            if len(p) == 3 and method == "DELETE":
                child(DATA, r["fn"]).unlink(missing_ok=True)
                directory = child(TTN, "Заявка_%s" % int(r["n"]))
                if directory.exists():
                    shutil.rmtree(directory)
                items.remove(r)
                write_json(DB, items)
                audit(actor["username"], "delete", r)
                return self.send(200, {"ok": True})
            if len(p) in (5,6) and p[3] == "ttn":
                try:
                    i = int(p[4])
                    if i < 0:
                        raise IndexError()
                    name = r["files"][i]
                    file = child(child(TTN, "Заявка_%s" % int(r["n"])), name)
                except (ValueError, IndexError, KeyError):
                    raise APIError(404, "ТТН не найдена.")
                if len(p) == 6 and p[5] == "review" and method == "PUT":
                    d = self.json_body()
                    if d.get("filename") != name or not file.is_file(): raise APIError(409, "Документ изменён. Откройте его заново.")
                    raw = d.get("fields")
                    if not isinstance(raw,dict): raise ValueError("Некорректные поля.")
                    fields = {}
                    for key in OCR_FIELDS:
                        v = raw.get(key,"")
                        if not isinstance(v,str) or len(v)>250: raise ValueError("Некорректное поле.")
                        fields[key] = v.strip()
                    if fields["date"]: date.fromisoformat(fields["date"])
                    if fields["volume"] and volume(fields["volume"]) is None: raise ValueError("Некорректный объём.")
                    if fields["unit"] not in ("", "м³", "т"): raise ValueError("Некорректная единица.")
                    r.setdefault("ttn_meta", {})[name] = {"fields": fields, "reviewed_by":actor["username"], "reviewed_at":now_text()}
                    write_json(DB,items)
                    audit(actor["username"],"ttn_review",r,name)
                    return self.send(200,r)
                if len(p) != 5: raise APIError(404,"Не найдено.")
                if method == "GET" and file.exists():
                    return self.send(200, file.read_bytes(), MIMES.get(file.suffix[1:].lower(),"application/pdf"), {"Content-Disposition": "inline; filename*=UTF-8''" + urllib.parse.quote(name)})
                if method == "DELETE":
                    file.unlink(missing_ok=True)
                    r["files"].pop(i)
                    r.get("ttn_meta", {}).pop(name,None)
                    write_json(DB, items)
                    audit(actor["username"], "ttn_delete", r, name)
                    return self.send(200, r)
        raise APIError(404, "Не найдено.")

    def dispatch(self, method):
        try:
            self.route(method)
        except APIError as exc:
            self.send(exc.status, {"error": exc.message})
        except (ValueError, AttributeError, KeyError, TypeError) as exc:
            self.send(400, {"error": str(exc) if isinstance(exc, ValueError) else "Некорректный запрос."})
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception as exc:
            print("Ошибка сервера:", type(exc).__name__)
            self.send(500, {"error": "Ошибка сервера. Проверьте консоль и данные."})

    def do_GET(self): self.dispatch("GET")
    def do_POST(self): self.dispatch("POST")
    def do_PUT(self): self.dispatch("PUT")
    def do_DELETE(self): self.dispatch("DELETE")

def lan_ip():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        try:
            sock.connect(("10.255.255.255", 1))
            return sock.getsockname()[0]
        except OSError:
            return "127.0.0.1"

def main():
    parser = argparse.ArgumentParser(description="Сервер заявок и ТТН")
    parser.add_argument("port", type=int, nargs="?", default=8080)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--reset-password", metavar="LOGIN")
    args = parser.parse_args()
    TTN.mkdir(parents=True, exist_ok=True)
    if args.reset_password:
        name = valid_username(args.reset_password)
        account = users().get(name)
        if not account:
            parser.error("Пользователь не найден.")
        pwd = getpass.getpass("Новый пароль: ")
        if pwd != getpass.getpass("Повторите пароль: "):
            parser.error("Пароли не совпадают.")
        change_user(name, pwd, account["role"], create=False)
        print("Пароль изменён. Запускайте сервер.")
        return
    if not users():
        print("Первый запуск: создайте администратора (пароль не отображается).")
        while True:
            try:
                name = input("Логин [admin]: ").strip() or "admin"
                pwd = getpass.getpass("Пароль (не менее 12 символов): ")
                if pwd != getpass.getpass("Повторите пароль: "):
                    raise ValueError("Пароли не совпадают.")
                change_user(name, pwd, "admin")
                break
            except ValueError as exc:
                print(exc)
            except (EOFError, KeyboardInterrupt):
                print("\nСоздание пользователя отменено.")
                return
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    threading.Thread(target=backup_worker, daemon=True).start()
    print("Сервер запущен: http://localhost:%d" % args.port)
    if args.host == "0.0.0.0":
        print("В локальной сети: http://%s:%d" % (lan_ip(), args.port))
        print("HTTP без шифрования — используйте только доверенную сеть или настройте HTTPS.")
    print("Папка данных:", DATA)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()

if __name__ == "__main__":
    main()
