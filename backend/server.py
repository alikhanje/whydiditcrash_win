import json
import secrets
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from backend import assistant, gemini, key_store, recorder
from backend.dashboard import build_dashboard, sample_to_json, scan_log
from backend.db import save_dumps
from backend.dumps import AccessDenied, read_dumps
from backend.metrics import load_samples

APP_NAME = "WhyDidItCrash"
HOST, PORT = "127.0.0.1", 47615
WEB_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / "web"
PAGES = {
    "/": ("index.html", "text/html"),
    "/app.js": ("app.js", "text/javascript"),
    "/charts.js": ("charts.js", "text/javascript"),
    "/api.js": ("api.js", "text/javascript"),
    "/assistant.js": ("assistant.js", "text/javascript"),
    "/style.css": ("style.css", "text/css"),
    "/icon.svg": ("icon.svg", "image/svg+xml"),
}
SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "no-store",
}

MAX_DAYS = 3650
MAX_BODY = 10_000
MAX_KEY = 500
LIVE_PERIOD = timedelta(hours=1)
HEARTBEAT_SECONDS = 3
FIRST_PAGE_TIMEOUT, CLOSED_PAGE_TIMEOUT = 60, 10


class ApiError(Exception):
    pass


class DashboardServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, port=PORT):
        super().__init__((HOST, port), Handler)
        self.token = secrets.token_urlsafe(32)
        self.work_lock = threading.Lock()
        self.assistant_lock = threading.Lock()
        self._pages = 0
        self._pages_lock = threading.Lock()
        self._exit_at = time.monotonic() + FIRST_PAGE_TIMEOUT

    @property
    def address(self):
        return f"{HOST}:{self.server_port}"

    @property
    def url(self):
        return f"http://{self.address}/"

    def page_opened(self):
        with self._pages_lock:
            self._pages += 1

    def page_closed(self):
        with self._pages_lock:
            self._pages -= 1
            self._exit_at = time.monotonic() + CLOSED_PAGE_TIMEOUT

    def is_abandoned(self):
        with self._pages_lock:
            is_busy = self.work_lock.locked() or self.assistant_lock.locked()
            return self._pages == 0 and time.monotonic() > self._exit_at and not is_busy

    def stop_when_abandoned(self):
        while not self.is_abandoned():
            time.sleep(1)
        self.shutdown()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 60

    def log_message(self, *args):
        pass

    def do_GET(self):
        self.handle_request({
            "/api/ping": lambda query: {"app": APP_NAME},
            "/api/report": self.get_report,
            "/api/live": self.get_live,
            "/api/assistant": self.get_assistant,
        })

    def do_POST(self):
        self.handle_request({
            "/api/scan": self.post_scan,
            "/api/dumps": self.post_dumps,
            "/api/recording": self.post_recording,
            "/api/assistant": self.post_assistant,
            "/api/assistant/forget": self.post_assistant_forget,
            "/api/key": self.post_key,
            "/api/key/forget": self.post_key_forget,
        })

    def handle_request(self, routes):
        self.body = self.read_body()
        url = urlsplit(self.path)
        query = {key: values[0] for key, values in parse_qs(url.query).items()}
        if self.headers.get("Host") != self.server.address:
            self.send_json(403, {"error": "Неверный адрес."})
        elif self.command == "GET" and url.path in PAGES:
            self.send_page(*PAGES[url.path])
        elif self.command == "GET" and url.path == "/api/alive" and self.is_trusted(query.get("token")):
            self.keep_alive()
        elif url.path not in routes:
            self.send_json(404, {"error": "Страница не найдена."})
        elif url.path != "/api/ping" and not self.is_trusted(self.headers.get("X-Token")):
            self.send_json(403, {"error": "Обновите страницу: программа была перезапущена."})
        else:
            self.run(routes[url.path], query)

    def is_trusted(self, token):
        return secrets.compare_digest((token or "").encode(), self.server.token.encode())

    def run(self, action, query):
        try:
            self.send_json(200, action(query))
        except ApiError as error:
            self.send_json(400, {"error": str(error)})
        except AccessDenied as error:
            self.send_json(403, {"error": str(error)})
        except (RuntimeError, OSError, sqlite3.Error, ValueError) as error:
            self.send_json(500, {"error": str(error)})

    def get_report(self, query):
        return {**build_dashboard(read_days(query)), "recording": recorder.is_enabled()}

    def get_live(self, query):
        now = datetime.now(timezone.utc)
        return {"recording": recorder.is_enabled(),
                "samples": [sample_to_json(s) for s in load_samples(now - LIVE_PERIOD, now)]}

    def post_scan(self, query):
        days = read_days(query)
        with self.server.work_lock:
            scan_log(days)
        return self.get_report(query)

    def post_dumps(self, query):
        with self.server.work_lock:
            dumps, errors = read_dumps()
            save_dumps(dumps)
        return {"count": len(dumps), "errors": errors}

    def post_recording(self, query):
        if query.get("enabled") not in ("0", "1"):
            raise ApiError("Неверное значение.")
        if query["enabled"] == "1":
            recorder.enable()
        else:
            recorder.disable()
        return {"recording": recorder.is_enabled()}

    def get_assistant(self, query):
        return assistant.open_chat(read_days(query), read_id(query))

    def post_assistant(self, query):
        days, number, question = read_days(query), read_id(query), self.read_field("question")
        with self.server.assistant_lock:
            return assistant.ask(days, number, question)

    def post_assistant_forget(self, query):
        with self.server.assistant_lock:
            assistant.forget(read_id(query))
        return {}

    def post_key(self, query):
        key = self.read_field("key").strip()
        if not key or len(key) > MAX_KEY or not key.isascii() or not key.isprintable() or " " in key:
            raise ApiError("Это не похоже на ключ Gemini. Скопируйте его целиком, без пробелов.")
        gemini.check_key(key)
        key_store.save_key(key)
        return {}

    def post_key_forget(self, query):
        key_store.delete_key()
        return {}

    def read_field(self, name):
        try:
            value = json.loads(self.body)[name]
        except (ValueError, LookupError, TypeError):
            value = None
        if not isinstance(value, str):
            raise ApiError("Неверный запрос.")
        return value

    def keep_alive(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        self.server.page_opened()
        try:
            while True:
                self.wfile.write(b": ping\n\n")
                time.sleep(HEARTBEAT_SECONDS)
        except OSError:
            pass
        finally:
            self.server.page_closed()

    def send_page(self, name, content_type):
        content = (WEB_DIR / name).read_bytes()
        if name == "index.html":
            content = content.replace(b"{{token}}", self.server.token.encode())
        self.send_content(200, f"{content_type}; charset=utf-8", content)

    def send_json(self, status, data):
        self.send_content(status, "application/json; charset=utf-8", json.dumps(data, ensure_ascii=False).encode())

    def send_content(self, status, content_type, content):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        for name, value in SECURITY_HEADERS.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(content)

    def read_body(self):
        length = self.headers.get("Content-Length") or "0"
        if not length.isdecimal() or int(length) > MAX_BODY:
            self.close_connection = True
            return b""
        return self.rfile.read(int(length))


def read_days(query):
    days = query.get("days", "")
    if not days.isdecimal() or not 1 <= int(days) <= MAX_DAYS:
        raise ApiError("Неверный период.")
    return int(days)


def read_id(query):
    number = query.get("id", "")
    if not number.isdecimal() or len(number) > 12:
        raise ApiError("Неверный номер сбоя.")
    return int(number)


def is_already_open():
    try:
        with urllib.request.urlopen(f"http://{HOST}:{PORT}/api/ping", timeout=2) as response:
            return json.load(response).get("app") == APP_NAME
    except (urllib.error.URLError, OSError, ValueError, AttributeError):
        return False


def run_dashboard(open_page=webbrowser.open):
    try:
        server = DashboardServer()
    except OSError:
        if is_already_open():
            open_page(f"http://{HOST}:{PORT}/")
            return
        server = DashboardServer(port=0)
    threading.Thread(target=server.stop_when_abandoned, daemon=True).start()
    open_page(server.url)
    server.serve_forever()
    server.server_close()
