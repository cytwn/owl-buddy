"""貓頭鷹小夥伴桌面版：設定介面（沿用 NightOwl 擴充功能的 popup／options／螢幕保護頁）

架構
----
- ``WebServer``：內建本機 HTTP 伺服器，只綁 127.0.0.1、隨機 port、每次啟動產生隨機權杖。
  靜態檔從 ``web/`` 提供；``/api/*`` 由 ``web/desktop-shim.js`` 呼叫，轉給 ``Bridge``。
- ``Bridge``：主線（owl_ui.py）實作的介面，負責真正的狀態讀寫與動作。本檔只定義介面＋測試用 ``FakeBridge``。
- ``MainThreadCaller``：HTTP 執行緒呼叫 Bridge 時，轉回 Qt 主執行緒同步執行（逾時 5 秒）。
- ``WebHost``：開關視窗。有 QtWebEngine 就用 QWebEngineView，沒有就用 Edge ``--app=`` 模式。

安全
----
- 只接受 Host 標頭剛好是 ``127.0.0.1:<port>`` 的請求（防 DNS rebinding）。
- ``/api/*`` 要帶正確的 ``X-Owl-Token``；有 Origin 標頭時必須是本伺服器；POST 一律 JSON。
- 靜態檔：不列目錄、只給白名單副檔名、解析後的實際路徑必須在 ``web/`` 底下。
- ``/api/open`` 只准 https 網址，交給預設瀏覽器開。

欄位與動作的詳細規格：``web/STATE_CONTRACT.md``。
"""
from __future__ import annotations

import abc
import copy
import hmac
import json
import logging
import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
import uuid
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from socketserver import TCPServer
from typing import Any, Callable, Optional
from urllib.parse import quote, unquote, urlsplit

log = logging.getLogger("owl_web")

APP_DIR = Path(__file__).resolve().parent
WEB_ROOT = (APP_DIR.parent / "web").resolve()

BRIDGE_TIMEOUT_SEC = 5.0
MAX_BODY_BYTES = 64 * 1024
DRAIN_LIMIT_BYTES = 1024 * 1024  # 回錯誤前最多讀掉這麼多，再多就直接關

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".webp": "image/webp",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".svg": "image/svg+xml",
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".mp4": "video/mp4",
    ".webm": "video/webm",
}

# 擴充功能 MV3 的 CSP 精神：只載入自己的檔案。螢幕保護頁有內嵌 <style>，所以 style 要允許 inline。
CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; media-src 'self'; connect-src 'self'; font-src 'self'; "
    "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
)

OPTIONS_SECTIONS = ("sleep", "appearance", "platforms", "break-audio", "privacy")


# ---------------------------------------------------------------------------
# Bridge 介面
# ---------------------------------------------------------------------------
class Bridge(abc.ABC):
    """主線要實作的介面。所有方法都會在 Qt 主執行緒被呼叫（透過 MainThreadCaller）。

    回傳值形狀照擴充功能 service worker 的回應，詳見 web/STATE_CONTRACT.md。
    """

    @abc.abstractmethod
    def get_state(self) -> dict:
        """回傳 ``{ok, settings, usage, runtime, allSitesGranted, nowMs}``。"""

    @abc.abstractmethod
    def update_settings(self, patch: dict) -> dict:
        """合併 patch（巢狀的 ``sleep`` 是整包送來）並存檔，回傳 ``{ok, settings, runtime}``。"""

    @abc.abstractmethod
    def trigger_action(self, action: str, payload: dict) -> dict:
        """執行動作，回傳 ``{ok, ...}``；可帶 settings／usage／runtime 讓頁面立即重畫。"""

    @abc.abstractmethod
    def open_url(self, url: str) -> None:
        """用預設瀏覽器開網址（伺服器已確認是 https）。"""


# ---------------------------------------------------------------------------
# 轉回 Qt 主執行緒
# ---------------------------------------------------------------------------
class _Job:
    __slots__ = ("fn", "args", "kwargs", "result", "exc", "done", "cancelled")

    def __init__(self, fn, args, kwargs):
        self.fn, self.args, self.kwargs = fn, args, kwargs
        self.result = None
        self.exc: Optional[BaseException] = None
        self.done = threading.Event()
        self.cancelled = False


def _make_main_thread_caller_class():
    from PySide6.QtCore import QObject, QThread, Qt, Signal, Slot

    class MainThreadCaller(QObject):
        """在任何執行緒呼叫 ``call(fn, *args)``，fn 會在建立本物件的執行緒（Qt 主執行緒）執行。

        必須在主執行緒建立，且主執行緒要跑著 Qt 事件迴圈。逾時丟 ``TimeoutError``；
        fn 丟出的例外會原樣在呼叫端重新丟出。
        """

        _submit = Signal(object)

        def __init__(self, parent=None):
            super().__init__(parent)
            self._submit.connect(self._run, Qt.ConnectionType.QueuedConnection)

        def call(self, fn: Callable, *args, timeout: float = BRIDGE_TIMEOUT_SEC, **kwargs):
            if QThread.currentThread() is self.thread():
                return fn(*args, **kwargs)
            job = _Job(fn, args, kwargs)
            self._submit.emit(job)
            if not job.done.wait(timeout):
                job.cancelled = True  # 還沒輪到就不要再執行
                raise TimeoutError(f"主執行緒 {timeout:.0f} 秒內沒有回應：{getattr(fn, '__name__', fn)}")
            if job.exc is not None:
                raise job.exc
            return job.result

        @Slot(object)
        def _run(self, job: _Job):
            if job.cancelled:
                return
            try:
                job.result = job.fn(*job.args, **job.kwargs)
            except BaseException as exc:  # noqa: BLE001 — 交回呼叫端處理
                job.exc = exc
            finally:
                job.done.set()

    return MainThreadCaller


try:
    MainThreadCaller = _make_main_thread_caller_class()
except ImportError:  # 沒有 PySide6 時（純伺服器測試）仍可匯入本檔
    MainThreadCaller = None  # type: ignore[assignment]


# ---------------------------------------------------------------------------
# HTTP 伺服器
# ---------------------------------------------------------------------------
class _JsonError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def server_bind(self):
        # 不呼叫 HTTPServer.server_bind：它會做反向 DNS 查詢（Windows 上可能卡好幾秒）
        TCPServer.server_bind(self)
        self.server_name = "127.0.0.1"
        self.server_port = self.server_address[1]

    def handle_error(self, request, client_address):
        # 預設會把例外印到 stderr（pythonw 沒有 stderr）；用戶端中途斷線之類的雜訊只記 debug
        log.debug("連線 %s 處理時出錯", client_address, exc_info=True)


class _Handler(BaseHTTPRequestHandler):
    server_version = "OwlBuddy"
    sys_version = ""
    protocol_version = "HTTP/1.1"

    @property
    def owl(self) -> "WebServer":
        return self.server.owl  # type: ignore[attr-defined]

    # ---- 共用 ----
    def log_message(self, fmt, *args):  # pythonw 沒有 stderr，預設實作會出錯
        log.debug("%s %s", self.address_string(), fmt % args)

    def _send(self, status: int, body: bytes, ctype: str, extra: Optional[dict] = None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        if status >= 400:
            # 出錯時請求本文可能沒讀完，留著連線會把剩下的位元組當成下一個請求 → 直接斷線
            self.send_header("Connection", "close")
            self.close_connection = True
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _send_json(self, status: int, obj: Any):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    def _host_ok(self) -> bool:
        return self.headers.get("Host", "") == f"127.0.0.1:{self.owl.port}"

    # ---- 路由 ----
    def do_GET(self):
        self._dispatch("GET")

    def do_HEAD(self):
        self._dispatch("HEAD")

    def do_POST(self):
        self._dispatch("POST")

    def do_PUT(self):
        self._send_json(405, {"ok": False, "error": "method_not_allowed"})

    do_DELETE = do_PATCH = do_OPTIONS = do_PUT

    def _drain_body(self):
        """回錯誤前讀掉沒讀的請求內容（最多 DRAIN_LIMIT_BYTES）。"""
        if getattr(self, "_body_read", False):
            return
        self._body_read = True
        try:
            n = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            return
        n = min(n, DRAIN_LIMIT_BYTES)
        try:
            while n > 0:
                chunk = self.rfile.read(min(n, 65536))
                if not chunk:
                    break
                n -= len(chunk)
        except OSError:
            pass

    def _dispatch(self, method: str):
        try:
            if not self._host_ok():
                self._drain_body()
                self._send_json(403, {"ok": False, "error": "bad_host"})
                return
            path = urlsplit(self.path).path
            if path.startswith("/api/") or path == "/api":
                self._handle_api(method, path)
            elif method in ("GET", "HEAD"):
                self._handle_static(path)
            else:
                self._drain_body()
                self._send_json(405, {"ok": False, "error": "method_not_allowed"})
        except _JsonError as err:
            self._drain_body()
            self._send_json(err.status, {"ok": False, "error": err.message})
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        except Exception as exc:  # noqa: BLE001
            log.exception("處理 %s %s 時出錯", method, self.path)
            try:
                self._send_json(500, {"ok": False, "error": f"internal: {exc}"})
            except Exception:  # noqa: BLE001
                pass

    # ---- 靜態檔 ----
    def _handle_static(self, raw_path: str):
        target = self.owl.resolve_static(raw_path)
        if target is None:
            self._send_json(404, {"ok": False, "error": "not_found"})
            return
        body = target.read_bytes()
        headers = {}
        if target.suffix.lower() == ".html":
            headers["Content-Security-Policy"] = CSP
        self._send(200, body, CONTENT_TYPES[target.suffix.lower()], headers)

    # ---- API ----
    def _read_json(self) -> dict:
        ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if ctype != "application/json":
            raise _JsonError(415, "content_type_must_be_json")
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            raise _JsonError(400, "bad_length")
        if length < 0 or length > MAX_BODY_BYTES:
            raise _JsonError(413, "body_too_large")
        raw = self.rfile.read(length) if length else b""
        self._body_read = True
        try:
            data = json.loads(raw.decode("utf-8") or "{}")
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise _JsonError(400, "bad_json")
        if not isinstance(data, dict):
            raise _JsonError(400, "body_must_be_object")
        return data

    def _handle_api(self, method: str, path: str):
        owl = self.owl
        token = self.headers.get("X-Owl-Token", "")
        if not token or not hmac.compare_digest(token.encode("utf-8"), owl.token.encode("utf-8")):
            raise _JsonError(403, "bad_token")
        origin = self.headers.get("Origin")
        if origin is not None and origin != owl.origin:
            raise _JsonError(403, "bad_origin")
        if (self.headers.get("Sec-Fetch-Site") or "same-origin") not in ("same-origin", "none"):
            raise _JsonError(403, "cross_site")

        name = path[len("/api/"):] if path.startswith("/api/") else ""
        if method == "GET" and name == "state":
            self._send_json(200, owl.api_get_state())
            return
        if method != "POST":
            raise _JsonError(405 if name in owl.POST_ENDPOINTS else 404, "not_found")
        if name not in owl.POST_ENDPOINTS:
            raise _JsonError(404, "not_found")
        body = self._read_json()
        status, result = owl.api_post(name, body)
        self._send_json(status, result)


class WebServer:
    """本機設定介面伺服器。

    用法::

        server = WebServer(bridge, caller=MainThreadCaller())   # caller 在主執行緒建立
        server.start()
        server.page_url("popup")   # http://127.0.0.1:<port>/popup/popup.html?token=…
        server.stop()
    """

    POST_ENDPOINTS = ("update_settings", "trigger_action", "open", "log")

    def __init__(self, bridge: Bridge, caller=None, web_root: Path | str = WEB_ROOT,
                 on_client_log: Optional[Callable[[dict], None]] = None):
        self.bridge = bridge
        self.caller = caller
        self.web_root = Path(web_root).resolve()
        self.token = secrets.token_urlsafe(32)
        self.on_client_log = on_client_log
        self.client_logs: deque = deque(maxlen=300)
        self._httpd: Optional[_Server] = None
        self._thread: Optional[threading.Thread] = None

    # ---- 生命週期 ----
    @property
    def port(self) -> int:
        if not self._httpd:
            raise RuntimeError("伺服器還沒啟動")
        return self._httpd.server_port

    @property
    def origin(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self) -> "WebServer":
        if self._httpd:
            return self
        httpd = _Server(("127.0.0.1", 0), _Handler)
        httpd.owl = self  # type: ignore[attr-defined]
        self._httpd = httpd
        self._thread = threading.Thread(target=httpd.serve_forever, name="owl-web", daemon=True)
        self._thread.start()
        log.info("設定介面伺服器啟動：%s", self.origin)
        return self

    def stop(self):
        httpd, self._httpd = self._httpd, None
        if httpd:
            httpd.shutdown()
            httpd.server_close()
        if self._thread:
            self._thread.join(timeout=3)
            self._thread = None

    # ---- 網址 ----
    def page_url(self, page: str, debug: bool = False, **params) -> str:
        """page：popup／options／screensaver。params 會加進 query（例如 scene、display、total、section）。"""
        paths = {
            "popup": "popup/popup.html",
            "options": "options/options.html",
            "screensaver": "screensaver/screensaver.html",
        }
        if page not in paths:
            raise ValueError(f"未知頁面：{page}")
        section = params.pop("section", None)
        query = {"token": self.token}
        query.update({k: v for k, v in params.items() if v is not None})
        if debug:
            query["debug"] = "1"
        qs = "&".join(f"{quote(str(k))}={quote(str(v))}" for k, v in query.items())
        url = f"{self.origin}/{paths[page]}?{qs}"
        if page == "options" and section:
            sec = str(section).removeprefix("section-")
            if sec in OPTIONS_SECTIONS:
                url += f"#section-{sec}"
        return url

    # ---- 靜態檔路徑檢查 ----
    def resolve_static(self, raw_path: str) -> Optional[Path]:
        path = unquote(raw_path)
        if not path.startswith("/") or "\x00" in path or "\\" in path or ":" in path:
            return None
        parts = [p for p in path.split("/") if p]
        if not parts or any(p in (".", "..") or p.endswith((".", " ")) for p in parts):
            return None
        try:
            target = self.web_root.joinpath(*parts).resolve(strict=True)
        except (OSError, RuntimeError):
            return None
        if not target.is_relative_to(self.web_root) or not target.is_file():
            return None
        if target.suffix.lower() not in CONTENT_TYPES:
            return None
        return target

    # ---- 呼叫 Bridge ----
    def _call(self, fn: Callable, *args):
        if self.caller is not None:
            return self.caller.call(fn, *args, timeout=BRIDGE_TIMEOUT_SEC)
        return fn(*args)

    def _safe_call(self, fn: Callable, *args) -> tuple[int, dict]:
        try:
            res = self._call(fn, *args)
        except TimeoutError as exc:
            return 504, {"ok": False, "error": f"timeout: {exc}"}
        except Exception as exc:  # noqa: BLE001
            log.exception("Bridge 呼叫失敗")
            return 500, {"ok": False, "error": f"bridge_error: {exc}"}
        if res is None:
            res = {"ok": True}
        if not isinstance(res, dict):
            return 500, {"ok": False, "error": "bridge_returned_non_dict"}
        res = dict(res)
        res.setdefault("ok", True)
        return 200, res

    def api_get_state(self) -> dict:
        status, res = self._safe_call(self.bridge.get_state)
        if status != 200:
            raise _JsonError(status, res.get("error", "error"))
        res.setdefault("allSitesGranted", True)
        res.setdefault("nowMs", int(time.time() * 1000))
        return res

    def api_post(self, name: str, body: dict) -> tuple[int, dict]:
        if name == "update_settings":
            patch = body.get("patch")
            if not isinstance(patch, dict):
                return 400, {"ok": False, "error": "patch_must_be_object"}
            return self._safe_call(self.bridge.update_settings, patch)
        if name == "trigger_action":
            action = body.get("action")
            payload = body.get("payload") or {}
            if not isinstance(action, str) or not action or len(action) > 64:
                return 400, {"ok": False, "error": "bad_action"}
            if not isinstance(payload, dict):
                return 400, {"ok": False, "error": "payload_must_be_object"}
            return self._safe_call(self.bridge.trigger_action, action, payload)
        if name == "open":
            url = body.get("url")
            if not is_safe_https_url(url):
                return 400, {"ok": False, "error": "only_https_allowed"}
            return self._safe_call(self.bridge.open_url, url)
        if name == "log":
            entry = {
                "level": str(body.get("level", "info"))[:10],
                "page": str(body.get("page", ""))[:200],
                "message": str(body.get("message", ""))[:4000],
                "at": time.time(),
            }
            self.client_logs.append(entry)
            lvl = logging.ERROR if entry["level"] == "error" else (
                logging.WARNING if entry["level"] == "warn" else logging.INFO)
            log.log(lvl, "[頁面 %s] %s", entry["page"], entry["message"])
            if self.on_client_log:
                try:
                    self.on_client_log(entry)
                except Exception:  # noqa: BLE001
                    log.exception("on_client_log 出錯")
            return 200, {"ok": True}
        return 404, {"ok": False, "error": "not_found"}


def is_safe_https_url(url: Any) -> bool:
    """只准 https://<主機>/…，不准帳密、控制字元、空白。"""
    if not isinstance(url, str) or not url or len(url) > 2048:
        return False
    if any(ord(c) < 0x21 or ord(c) == 0x7F for c in url):
        return False
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    if parts.scheme.lower() != "https" or not parts.hostname:
        return False
    if parts.username or parts.password:
        return False
    return True


# ---------------------------------------------------------------------------
# 測試用 Bridge
# ---------------------------------------------------------------------------
def default_settings() -> dict:
    """與擴充功能 createDefaultSettings 相同，再加桌面版欄位。"""
    return {
        "enabled": True, "language": "zh-TW", "dnd": False, "soundEnabled": True, "soundVolume": 0.7,
        "owlSize": 130, "owlPos": None, "edgeAutoHide": True,
        "platformOrder": ["codex", "gemini", "claude"], "generalDisplayMode": "auto",
        "pinnedPlatform": "codex", "hiddenHosts": [], "allSitesEnabled": False, "breakIntervalMin": 60,
        "sleep": {"enabled": True, "bedtime": "23:00", "useWeekendSchedule": False, "weekendBedtime": "00:00",
                  "wakeTime": "05:00", "preRemindMin": 0, "repeatIntervalMin": 30, "snoozeMin": 15,
                  "maxSnoozes": 2},
        "alwaysShow": False, "voiceAutosend": False,
    }


def default_runtime() -> dict:
    return {
        "dayKey": time.strftime("%Y-%m-%d"), "openStartedAt": None, "activeSecToday": 0,
        "awayBreaksToday": 0, "lastActivePlatform": None, "breakAnchorAt": None, "breakNextAt": None,
        "breakSnoozeUntil": None, "idleAwayCounted": True,
        "dailyStats": {"platformSec": {"codex": 0, "gemini": 0, "claude": 0}, "generalSec": 0,
                       "prompts": {"codex": 0, "gemini": 0, "claude": 0}, "timersCompleted": 0,
                       "pomodorosCompleted": 0, "lastHeartbeatAt": None, "isSystemIdle": False},
        "bedtimeState": {"dismissedDayKey": None, "snoozeCount": 0, "snoozeUntil": None,
                         "lastFiredAt": None, "preRemindedDayKey": None},
        "timers": [], "alertedThresholds": {}, "lastFiveResetCheer": {}, "activeEvent": None,
    }


class FakeBridge(Bridge):
    """測試與畫面驗證用：狀態放記憶體，動作只做最基本的模擬，並記錄每次呼叫。"""

    def __init__(self, host: Optional["WebHost"] = None):
        now = int(time.time() * 1000)
        self.lock = threading.Lock()
        self.settings = default_settings()
        self.runtime = default_runtime()
        self.usage = {
            "claude": {"platform": "claude", "accountLabel": None, "quality": "exact_api", "note": None,
                       "fiveHour": {"pctUsed": 32.0, "resetsAt": now + 2 * 3600 * 1000},
                       "sevenDay": {"pctUsed": 46.0, "resetsAt": now + 3 * 86400 * 1000},
                       "updatedAt": now},
            "codex": None,
            "gemini": None,
        }
        self.runtime["lastActivePlatform"] = "claude"
        self.calls: list = []
        self.opened_urls: list = []
        self.host = host
        self.thread_ids: list = []

    def get_state(self) -> dict:
        self.thread_ids.append(threading.get_ident())
        with self.lock:
            return {"ok": True, "settings": copy.deepcopy(self.settings), "usage": copy.deepcopy(self.usage),
                    "runtime": copy.deepcopy(self.runtime), "allSitesGranted": True,
                    "nowMs": int(time.time() * 1000)}

    def update_settings(self, patch: dict) -> dict:
        self.thread_ids.append(threading.get_ident())
        self.calls.append(("update_settings", copy.deepcopy(patch)))
        with self.lock:
            for k, v in patch.items():
                if k == "sleep" and isinstance(v, dict):
                    self.settings["sleep"].update(v)
                else:
                    self.settings[k] = v
            return {"ok": True, "settings": copy.deepcopy(self.settings), "runtime": copy.deepcopy(self.runtime)}

    def trigger_action(self, action: str, payload: dict) -> dict:
        self.thread_ids.append(threading.get_ident())
        self.calls.append(("trigger_action", action, copy.deepcopy(payload)))
        now = int(time.time() * 1000)
        with self.lock:
            if action == "toggle_dnd":
                self.settings["dnd"] = bool(payload.get("dnd", not self.settings["dnd"]))
                return {"ok": True, "settings": copy.deepcopy(self.settings)}
            if action == "add_timer":
                if len(self.runtime["timers"]) >= 3:
                    return {"ok": False, "reason": "max_timers_reached"}
                timer = {"id": uuid.uuid4().hex[:8], "at": int(payload.get("at") or now + 60000),
                         "note": str(payload.get("note") or "")[:40], "isPomodoro": bool(payload.get("isPomodoro"))}
                self.runtime["timers"].append(timer)
                return {"ok": True, "timer": timer, "runtime": copy.deepcopy(self.runtime)}
            if action == "cancel_timer":
                tid = payload.get("timerId") or payload.get("id")
                self.runtime["timers"] = [t for t in self.runtime["timers"] if t["id"] != tid]
                return {"ok": True, "runtime": copy.deepcopy(self.runtime)}
            if action in ("dismiss_event", "bedtime_sleep", "bedtime_snooze"):
                self.runtime["activeEvent"] = None
                return {"ok": True, "runtime": copy.deepcopy(self.runtime)}
            if action == "show_summary":
                summary = {"kind": "summary", "text": "今日 AI 專注 1 小時 20 分 · 2 次休息", "firedAt": now}
                self.runtime["activeEvent"] = summary
                return {"ok": True, "summary": summary, "runtime": copy.deepcopy(self.runtime)}
            if action == "test_bedtime":
                ev = {"kind": "bedtime", "isPreview": True, "bedtimeStr": self.settings["sleep"]["bedtime"],
                      "snoozeMin": 15, "canSnooze": True, "firedAt": now}
                self.runtime["activeEvent"] = ev
                return {"ok": True, "event": ev, "runtime": copy.deepcopy(self.runtime)}
            if action == "reset_all_data":
                self.settings, self.runtime = default_settings(), default_runtime()
                return {"ok": True, "settings": copy.deepcopy(self.settings), "usage": copy.deepcopy(self.usage),
                        "runtime": copy.deepcopy(self.runtime)}
        # 視窗類動作：有掛 WebHost 才真的開關視窗
        if action == "start_screensaver":
            n = self.host.open_screensaver() if self.host else 0
            return {"ok": True, "mode": "multi_window", "count": n}
        if action == "close_screensaver":
            if self.host:
                self.host.close_screensaver()
            return {"ok": True}
        if action == "open_options":
            if self.host:
                self.host.open_options(payload.get("section"))
            return {"ok": True}
        return {"ok": True}

    def open_url(self, url: str) -> None:
        self.thread_ids.append(threading.get_ident())
        self.opened_urls.append(url)


# ---------------------------------------------------------------------------
# 視窗：Edge --app 後備方案
# ---------------------------------------------------------------------------
CREATE_NO_WINDOW = 0x08000000


def find_edge() -> Optional[str]:
    """從登錄檔 App Paths 或 Program Files 找 msedge.exe。"""
    if sys.platform == "win32":
        try:
            import winreg
            for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
                try:
                    with winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe") as k:
                        val, _ = winreg.QueryValueEx(k, None)
                        if val and Path(val).is_file():
                            return str(Path(val))
                except OSError:
                    continue
        except ImportError:
            pass
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
        if base:
            cand = Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
            if cand.is_file():
                return str(cand)
    return shutil.which("msedge")


def default_profile_root() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "claude-owl"


def _profile_in_use(profile_dir: Path) -> bool:
    """Chromium 執行時會獨占 user-data-dir\\lockfile；打不開＝有瀏覽器正在用這個資料夾。"""
    lock = profile_dir / "lockfile"
    if not lock.exists():
        return False
    try:
        fd = os.open(str(lock), os.O_RDWR)
    except OSError:
        return True
    os.close(fd)
    return False


def _edge_pids_using(profile_dir: Path) -> list[int]:
    """找命令列含這個設定檔資料夾的 msedge.exe（用 PowerShell CIM，約 1 秒）。"""
    if sys.platform != "win32":
        return []
    needle = str(profile_dir).lower()
    ps = ("Get-CimInstance Win32_Process -Filter \"Name='msedge.exe'\" | "
          "Select-Object ProcessId,CommandLine | ConvertTo-Json -Compress")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                             capture_output=True, text=True, encoding="utf-8", errors="replace",
                             timeout=15, creationflags=CREATE_NO_WINDOW).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return []
    if not out:
        return []
    try:
        rows = json.loads(out)
    except json.JSONDecodeError:
        return []
    if isinstance(rows, dict):
        rows = [rows]
    pids = []
    for r in rows:
        cmd = (r.get("CommandLine") or "").lower()
        # 用「=資料夾"」或「=資料夾 」比對，避免 edge-profile-ss1 誤中 edge-profile-ss10
        if f"--user-data-dir={needle}\"" in cmd or f"--user-data-dir=\"{needle}\"" in cmd \
                or f"--user-data-dir={needle} " in cmd or cmd.endswith(f"--user-data-dir={needle}"):
            pids.append(int(r["ProcessId"]))
    return pids


def _taskkill(pid: int, force: bool):
    args = ["taskkill", "/PID", str(pid), "/T"] + (["/F"] if force else [])
    try:
        subprocess.run(args, capture_output=True, timeout=10, creationflags=CREATE_NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        pass


class _EdgeWindow:
    def __init__(self, role: str, profile_dir: Path, proc: subprocess.Popen):
        self.role = role
        self.profile_dir = profile_dir
        self.proc = proc

    def alive(self) -> bool:
        return self.proc.poll() is None or _profile_in_use(self.profile_dir)


class _EdgeBackend:
    # Edge app 視窗外框（標題列＋邊框）在 DIP 下的大小；2026-12-05 筆電實測（DPR 1.25）：
    # 外框 396×619 → 頁面內部 382×582，所以外框＝14×37。其他 DPR／Windows 主題可能差 1～2px。
    FRAME_W = 14
    FRAME_H = 37

    def __init__(self, edge_path: str, profile_root: Path):
        self.edge = edge_path
        self.profile_root = Path(profile_root)
        self.windows: dict[str, _EdgeWindow] = {}

    def profile_for(self, role: str) -> Path:
        return self.profile_root / f"edge-profile-{role}"

    def launch(self, role: str, url: str, pos: tuple[int, int], size: tuple[int, int], fullscreen: bool = False):
        self.close(role)
        prof = self.profile_for(role)
        if _profile_in_use(prof):  # 上次沒關乾淨，新視窗會被交給舊行程而無法追蹤 → 先清掉
            self._kill_profile(prof)
        prof.mkdir(parents=True, exist_ok=True)
        args = [
            self.edge,
            f"--user-data-dir={prof}",
            f"--app={url}",
            "--new-window",
            f"--window-position={int(pos[0])},{int(pos[1])}",
            f"--window-size={int(size[0])},{int(size[1])}",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-sync",
            "--disable-background-mode",
            "--hide-crash-restore-bubble",
            "--disable-features=msImplicitSignin,msEdgeSidebarV2,msUndersideButton",
            "--autoplay-policy=no-user-gesture-required",
        ]
        if fullscreen:
            args.append("--start-fullscreen")
        proc = subprocess.Popen(args, close_fds=True, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.windows[role] = _EdgeWindow(role, prof, proc)
        log.info("Edge 視窗 %s 啟動（pid %s）", role, proc.pid)

    def is_open(self, role: str) -> bool:
        w = self.windows.get(role)
        return bool(w and w.alive())

    def close(self, role: str):
        self.close_many([role], block=True)

    def close_many(self, roles, block: bool = True, graceful_wait: float = 2.5):
        """同時關多個視窗。block=False 時在背景執行緒等它們結束，不卡住 Qt 主執行緒。"""
        wins = [w for w in (self.windows.pop(r, None) for r in roles) if w]
        if not wins:
            return

        def work():
            # 1) 先全部送 WM_CLOSE（不加 /F），讓 Edge 正常結束，下次不會跳「還原頁面」
            for w in wins:
                if w.proc.poll() is None:
                    _taskkill(w.proc.pid, force=False)
            deadline = time.time() + graceful_wait
            for w in wins:
                try:
                    w.proc.wait(timeout=max(0.05, deadline - time.time()))
                except subprocess.TimeoutExpired:
                    _taskkill(w.proc.pid, force=True)
            # 2) 等瀏覽器放開 lockfile；還占著就依命令列裡的資料夾找出殘留行程強制關
            deadline = time.time() + 2.0
            while any(_profile_in_use(w.profile_dir) for w in wins) and time.time() < deadline:
                time.sleep(0.1)
            for w in wins:
                if _profile_in_use(w.profile_dir):
                    self._kill_profile(w.profile_dir)

        if block:
            work()
        else:
            threading.Thread(target=work, name="owl-edge-close", daemon=True).start()

    def _kill_profile(self, prof: Path):
        for pid in _edge_pids_using(prof):
            _taskkill(pid, force=True)
        deadline = time.time() + 3.0
        while _profile_in_use(prof) and time.time() < deadline:
            time.sleep(0.1)

    def roles(self) -> list[str]:
        return list(self.windows)


# ---------------------------------------------------------------------------
# 視窗：QtWebEngine（有裝 PySide6-Addons 才會用）
# ---------------------------------------------------------------------------
class _WebEngineBackend:
    def __init__(self):
        from PySide6.QtWebEngineWidgets import QWebEngineView  # noqa: F401
        self.views: dict = {}

    def launch(self, role: str, url: str, pos, size, fullscreen: bool = False, screen=None):
        from PySide6.QtCore import QUrl, Qt
        from PySide6.QtWebEngineWidgets import QWebEngineView
        self.close(role)
        view = QWebEngineView()
        view.setWindowTitle("NightOwl")
        if role == "popup":
            view.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                                | Qt.WindowType.WindowStaysOnTopHint)
        elif fullscreen:
            view.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        view.page().windowCloseRequested.connect(lambda r=role: self.close(r))
        view.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        view.destroyed.connect(lambda *_a, r=role: self.views.pop(r, None))
        view.load(QUrl(url))
        if fullscreen and screen is not None:
            view.setGeometry(screen.geometry())
            view.showFullScreen()
        else:
            view.move(int(pos[0]), int(pos[1]))
            view.resize(int(size[0]), int(size[1]))
            view.show()
        view.raise_()
        view.activateWindow()
        self.views[role] = view

    def is_open(self, role: str) -> bool:
        return role in self.views

    def close(self, role: str):
        view = self.views.pop(role, None)
        if view is not None:
            view.close()

    def close_many(self, roles, block: bool = True):
        for r in roles:
            self.close(r)

    def roles(self) -> list[str]:
        return list(self.views)


# ---------------------------------------------------------------------------
# WebHost
# ---------------------------------------------------------------------------
class WebHost:
    """開關設定介面視窗（必須在 Qt 主執行緒建立與呼叫，且已有 QApplication）。

    - ``open_popup(anchor_x, anchor_y)``：工具列彈窗大小（380×580），貼在貓頭鷹旁邊；已開著就換位置重開。
    - ``open_options(section=None)``：完整設定頁；section＝sleep／appearance／platforms／break-audio／privacy。
    - ``open_screensaver()``：每台螢幕一個全螢幕視窗，回傳開了幾個；任一台關掉會全部一起關。
    - ``close_screensaver()``／``close_popup()``／``close_options()``／``close_all()``。
    """

    POPUP_SIZE = (380, 580)
    OPTIONS_SIZE = (1180, 860)

    def __init__(self, server: WebServer, profile_root: Path | str | None = None,
                 edge_path: Optional[str] = None, use_webengine: Optional[bool] = None, debug: bool = False):
        self.server = server
        self.debug = debug
        self.on_screensaver_closed: Optional[Callable[[], None]] = None  # 使用者自己關掉螢幕保護時通知主線
        self._ss_roles: list[str] = []
        if use_webengine is None:
            use_webengine = _webengine_available()
        if use_webengine:
            self.backend = _WebEngineBackend()
            self.kind = "webengine"
        else:
            edge = edge_path or find_edge()
            if not edge:
                raise RuntimeError("找不到 Microsoft Edge（msedge.exe），也沒有 QtWebEngine，無法開啟設定介面")
            self.backend = _EdgeBackend(edge, Path(profile_root) if profile_root else default_profile_root())
            self.kind = "edge"
        self._watch = None
        self._start_watch()

    # ---- 共用 ----
    def _start_watch(self):
        try:
            from PySide6.QtCore import QTimer
        except ImportError:
            return
        self._watch = QTimer()
        self._watch.setInterval(700)
        self._watch.timeout.connect(self._check_screensaver)
        self._watch.start()

    def _check_screensaver(self):
        if not self._ss_roles:
            return
        if all(self.backend.is_open(r) for r in self._ss_roles):
            return
        # 有一台被關掉（Alt+F4、按 Esc 後 window.close…）→ 全部一起關，和擴充功能一樣
        self.close_screensaver()
        if self.on_screensaver_closed:
            try:
                self.on_screensaver_closed()
            except Exception:  # noqa: BLE001
                log.exception("on_screensaver_closed 出錯")

    @staticmethod
    def _screens():
        from PySide6.QtGui import QGuiApplication
        screens = list(QGuiApplication.screens())
        primary = QGuiApplication.primaryScreen()
        screens.sort(key=lambda s: (s is not primary, s.geometry().x(), s.geometry().y()))
        return screens

    @staticmethod
    def _screen_at(x: int, y: int):
        from PySide6.QtCore import QPoint
        from PySide6.QtGui import QGuiApplication
        return QGuiApplication.screenAt(QPoint(int(x), int(y))) or QGuiApplication.primaryScreen()

    def _launch(self, role: str, url: str, pos, size, **kw):
        """開視窗。網頁引擎（PySide6-Addons）開不起來時，自動改用 Edge 的 App 模式再開一次。"""
        try:
            self.backend.launch(role, url, pos, size, **kw)
            return
        except Exception:      # noqa: BLE001
            if self.kind != "webengine":
                raise
            log.exception("網頁引擎開不起來，改用 Edge")
        edge = find_edge()
        if not edge:
            raise RuntimeError("網頁引擎開不起來，也找不到 Microsoft Edge")
        try:
            self.backend.close_many(list(self.backend.roles()))
        except Exception:      # noqa: BLE001
            pass
        self.backend = _EdgeBackend(edge, default_profile_root())
        self.kind = "edge"
        kw.pop("screen", None)
        self.backend.launch(role, url, pos, size, **kw)

    def _outer(self, inner: tuple[int, int]) -> tuple[int, int]:
        if self.kind == "edge":
            return inner[0] + _EdgeBackend.FRAME_W, inner[1] + _EdgeBackend.FRAME_H
        return inner

    # ---- popup ----
    def popup_geometry(self, anchor_x: int, anchor_y: int) -> tuple[int, int, int, int]:
        """回傳 (x, y, 外框寬, 外框高)：優先放在貓頭鷹左上方，放不下就往下，並夾在該螢幕可用範圍內。"""
        w, h = self._outer(self.POPUP_SIZE)
        avail = self._screen_at(anchor_x, anchor_y).availableGeometry()
        gap = 12
        x = anchor_x - w + 40
        y = anchor_y - h - gap
        if y < avail.top():
            y = anchor_y + gap
        x = max(avail.left(), min(x, avail.right() + 1 - w))
        y = max(avail.top(), min(y, avail.bottom() + 1 - h))
        return int(x), int(y), int(w), int(h)

    def open_popup(self, anchor_x: int, anchor_y: int):
        x, y, w, h = self.popup_geometry(anchor_x, anchor_y)
        url = self.server.page_url("popup", debug=self.debug, autoclose=1)
        self._launch("popup", url, (x, y), (w, h))

    def is_popup_open(self) -> bool:
        return self.backend.is_open("popup")

    def close_popup(self):
        self.backend.close("popup")

    # ---- options ----
    def open_options(self, section: Optional[str] = None):
        scr = self._screens()[0]
        avail = scr.availableGeometry()
        w, h = self._outer(self.OPTIONS_SIZE)
        w, h = min(w, avail.width()), min(h, avail.height())
        x = avail.left() + (avail.width() - w) // 2
        y = avail.top() + (avail.height() - h) // 2
        url = self.server.page_url("options", debug=self.debug, section=section)
        self._launch("options", url, (x, y), (w, h))

    def close_options(self):
        self.backend.close("options")

    # ---- screensaver ----
    def open_screensaver(self) -> int:
        self.close_screensaver(block=True)
        screens = self._screens()
        total = len(screens)
        roles = []
        for i, scr in enumerate(screens):
            geo = scr.geometry()
            role = f"ss{i + 1}"
            url = self.server.page_url("screensaver", debug=self.debug, scene=i % 4, display=i + 1, total=total)
            # 視窗先放在該螢幕中央（半大小），--start-fullscreen 會在「視窗所在的螢幕」全螢幕
            pos = (geo.x() + geo.width() // 4, geo.y() + geo.height() // 4)
            size = (max(480, geo.width() // 2), max(360, geo.height() // 2))
            if self.kind == "webengine":
                self._launch(role, url, pos, size, fullscreen=True, screen=scr)
            else:
                self._launch(role, url, pos, size, fullscreen=True)
            roles.append(role)
        self._ss_roles = roles
        return len(roles)

    def is_screensaver_open(self) -> bool:
        return any(self.backend.is_open(r) for r in self._ss_roles)

    def close_screensaver(self, block: bool = False):
        """關掉全部螢幕保護視窗。預設不等行程結束（在背景收尾），主執行緒立刻返回。"""
        roles, self._ss_roles = self._ss_roles, []
        # 也把上次殘留的 ss* 一起收掉
        targets = sorted(set(roles) | {r for r in self.backend.roles() if r.startswith("ss")})
        self.backend.close_many(targets, block=block)

    def close_all(self, block: bool = True):
        """結束貓頭鷹前呼叫：關掉所有設定介面視窗。"""
        self._ss_roles = []
        self.backend.close_many(list(self.backend.roles()), block=block)


def _webengine_available() -> bool:
    try:
        import PySide6.QtWebEngineWidgets  # noqa: F401
        return True
    except ImportError:
        return False
