"""設定介面伺服器（owl_web）的自動測試：python -I tests/test_web.py（全部通過會印「全部通過」）。

用 FakeBridge 啟動伺服器，測：權杖、Host 標頭、Origin、路徑穿越、目錄列表、
GET_STATE／UPDATE_SETTINGS／TRIGGER_ACTION 往返、/api/open 只准 https、/api/log、MainThreadCaller。
"""
import http.client
import json
import logging
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import owl_web  # noqa: E402

# 測試會刻意觸發 Bridge 例外與頁面錯誤回報，關掉預期中的錯誤訊息，避免看起來像失敗
logging.getLogger("owl_web").setLevel(logging.CRITICAL)

PASS = []


def check(name, cond):
    if not cond:
        raise AssertionError(name)
    PASS.append(name)


class Client:
    def __init__(self, server):
        self.server = server

    def req(self, method, path, body=None, token=True, host=None, headers=None, raw_body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=10)
        h = {"Host": host if host is not None else f"127.0.0.1:{self.server.port}"}
        if token:
            h["X-Owl-Token"] = self.server.token if token is True else token
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            h["Content-Type"] = "application/json"
        if raw_body is not None:
            data = raw_body
        h.update(headers or {})
        conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        for k, v in h.items():
            conn.putheader(k, v)
        if data is not None:
            conn.putheader("Content-Length", str(len(data)))
        conn.endheaders(data)
        res = conn.getresponse()
        payload = res.read()
        ctype = res.getheader("Content-Type") or ""
        conn.close()
        parsed = None
        if ctype.startswith("application/json"):
            parsed = json.loads(payload.decode("utf-8"))
        return res.status, parsed, payload, res


def test_server():
    bridge = owl_web.FakeBridge()
    server = owl_web.WebServer(bridge).start()
    c = Client(server)
    try:
        # ---- 基本 ----
        check("綁在 127.0.0.1", server._httpd.server_address[0] == "127.0.0.1")
        check("權杖夠長且每次不同", len(server.token) >= 40
              and server.token != owl_web.WebServer(bridge).token)

        # ---- 權杖 ----
        st, js, _, _ = c.req("GET", "/api/state", token=False)
        check("沒帶權杖 → 403", st == 403 and js["error"] == "bad_token")
        st, js, _, _ = c.req("GET", "/api/state", token="wrong-token")
        check("錯的權杖 → 403", st == 403)
        st, js, _, _ = c.req("GET", f"/api/state?token={server.token}", token=False)
        check("權杖放網址不算數（只認標頭）", st == 403)
        st, js, _, _ = c.req("POST", "/api/update_settings", body={"patch": {"dnd": True}}, token=False)
        check("POST 沒權杖 → 403，設定沒被改", st == 403 and bridge.settings["dnd"] is False)

        # ---- Host（DNS rebinding）----
        for bad in ("evil.example.com", f"localhost:{server.port}", "127.0.0.1", f"127.0.0.1:{server.port + 1}",
                    f"evil.example.com:{server.port}", ""):
            st, js, _, _ = c.req("GET", "/api/state", host=bad)
            check(f"Host={bad!r} 的 API → 403", st == 403 and js["error"] == "bad_host")
        st, _, _, _ = c.req("GET", "/popup/popup.html", host="attacker.test", token=False)
        check("Host 不對連靜態檔也擋", st == 403)

        # ---- Origin／跨站 ----
        st, js, _, _ = c.req("POST", "/api/trigger_action", body={"action": "toggle_dnd"},
                             headers={"Origin": "https://evil.example.com"})
        check("別的 Origin → 403", st == 403 and js["error"] == "bad_origin")
        st, js, _, _ = c.req("GET", "/api/state", headers={"Sec-Fetch-Site": "cross-site"})
        check("Sec-Fetch-Site=cross-site → 403", st == 403)
        st, js, _, _ = c.req("POST", "/api/update_settings", raw_body=b'{"patch":{"dnd":true}}',
                             headers={"Content-Type": "text/plain"})
        check("POST 不是 JSON → 415（擋掉不需預檢的跨站表單）", st == 415 and bridge.settings["dnd"] is False)

        # ---- 靜態檔與路徑穿越 ----
        st, _, body, res = c.req("GET", "/popup/popup.html", token=False)
        check("靜態檔不需權杖", st == 200 and b"desktop-shim.js" in body)
        check("HTML 帶 CSP", "script-src 'self'" in (res.getheader("Content-Security-Policy") or ""))
        check("不快取", res.getheader("Cache-Control") == "no-store")
        st, _, body, res = c.req("GET", "/assets/owl/navy/01_idle.webp", token=False)
        check("素材 webp", st == 200 and res.getheader("Content-Type") == "image/webp" and len(body) > 1000)
        traversal = [
            "/../app/owl_web.py", "/popup/../../app/owl_web.py", "/%2e%2e/app/owl_web.py",
            "/popup/%2e%2e%2f%2e%2e%2fapp%2fowl_web.py", "/..%5capp%5cowl_web.py", "/popup/..\\..\\app\\owl_web.py",
            "/C:/Windows/win.ini", "/%43:%5cWindows%5cwin.ini", "//etc/passwd", "/popup/popup.html%00.png",
            "/popup/popup.html::$DATA", "/popup/popup.html.", "/STATE_CONTRACT.md",
        ]
        for p in traversal:
            st, _, body, _ = c.req("GET", p, token=False)
            check(f"路徑 {p} 擋下", st in (403, 404) and b"import" not in body and b"[fonts]" not in body)
        for p in ("/", "/popup/", "/assets", "/assets/owl/"):
            st, _, body, _ = c.req("GET", p, token=False)
            check(f"目錄 {p} 不列出內容", st == 404 and b"popup.js" not in body and b"navy" not in body)
        check("resolve_static 擋 web 外的檔", server.resolve_static("/../app/owl_web.py") is None)

        # ---- GET_STATE ----
        st, js, _, _ = c.req("GET", "/api/state")
        check("GET_STATE 形狀", st == 200 and js["ok"] is True and isinstance(js["settings"], dict)
              and "usage" in js and "runtime" in js and js["allSitesGranted"] is True
              and isinstance(js["nowMs"], int))
        check("GET_STATE 有桌面欄位", "alwaysShow" in js["settings"] and "voiceAutosend" in js["settings"])

        # ---- UPDATE_SETTINGS ----
        st, js, _, _ = c.req("POST", "/api/update_settings",
                             body={"patch": {"alwaysShow": True, "voiceAutosend": True, "owlSize": 176}})
        check("UPDATE_SETTINGS 回傳新設定", st == 200 and js["ok"] and js["settings"]["alwaysShow"] is True
              and js["settings"]["owlSize"] == 176)
        st, js, _, _ = c.req("GET", "/api/state")
        check("UPDATE_SETTINGS 存進去了", js["settings"]["voiceAutosend"] is True)
        check("Bridge 收到原樣 patch", ("update_settings", {"alwaysShow": True, "voiceAutosend": True, "owlSize": 176})
              in bridge.calls)
        st, js, _, _ = c.req("POST", "/api/update_settings", body={"patch": "nope"})
        check("patch 不是物件 → 400", st == 400)
        st, js, _, _ = c.req("POST", "/api/update_settings", raw_body=b"{bad json", headers={"Content-Type": "application/json"})
        check("壞 JSON → 400", st == 400)
        big = b'{"patch":{"x":"' + b"a" * (70 * 1024) + b'"}}'
        st, js, _, _ = c.req("POST", "/api/update_settings", raw_body=big, headers={"Content-Type": "application/json"})
        check("太大的 body → 413", st == 413)

        # ---- TRIGGER_ACTION ----
        st, js, _, _ = c.req("POST", "/api/trigger_action", body={"action": "toggle_dnd", "payload": {}})
        check("TRIGGER_ACTION toggle_dnd", st == 200 and js["ok"] and js["settings"]["dnd"] is True)
        at = int(time.time() * 1000) + 5 * 60 * 1000
        st, js, _, _ = c.req("POST", "/api/trigger_action",
                             body={"action": "add_timer", "payload": {"at": at, "note": "測試", "isPomodoro": False}})
        check("TRIGGER_ACTION add_timer", st == 200 and js["ok"] and js["runtime"]["timers"][0]["note"] == "測試")
        tid = js["timer"]["id"]
        st, js, _, _ = c.req("POST", "/api/trigger_action", body={"action": "cancel_timer", "payload": {"timerId": tid}})
        check("TRIGGER_ACTION cancel_timer", st == 200 and js["runtime"]["timers"] == [])
        st, js, _, _ = c.req("POST", "/api/trigger_action", body={"action": "", "payload": {}})
        check("空 action → 400", st == 400)
        st, js, _, _ = c.req("POST", "/api/trigger_action", body={"action": "x", "payload": [1]})
        check("payload 不是物件 → 400", st == 400)

        # ---- /api/open ----
        st, js, _, _ = c.req("POST", "/api/open", body={"url": "https://claude.ai/"})
        check("https 可以開", st == 200 and bridge.opened_urls == ["https://claude.ai/"])
        for bad in ("http://claude.ai/", "file:///C:/Windows/win.ini", "javascript:alert(1)", "ms-settings:",
                    "https://", "https://user:pw@claude.ai/", "https://claude.ai/\nx", " https://claude.ai/",
                    "HTTPS:claude.ai", 123, None, "https://a b.com/"):
            st, js, _, _ = c.req("POST", "/api/open", body={"url": bad})
            check(f"/api/open 擋下 {bad!r}", st == 400 and js["error"] == "only_https_allowed")
        check("被擋的網址都沒交給 Bridge", bridge.opened_urls == ["https://claude.ai/"])

        # ---- /api/log ----
        st, js, _, _ = c.req("POST", "/api/log", body={"level": "error", "page": "/popup/popup.html", "message": "boom"})
        check("/api/log 收到", st == 200 and server.client_logs[-1]["message"] == "boom")

        # ---- 其他 ----
        st, js, _, _ = c.req("GET", "/api/nope")
        check("未知 API → 404", st == 404)
        st, js, _, _ = c.req("PUT", "/api/state")
        check("PUT → 405", st == 405)

        # ---- Bridge 出錯／逾時 ----
        class Boom(owl_web.FakeBridge):
            def trigger_action(self, action, payload):
                raise RuntimeError("壞掉了")
        server.bridge = Boom()
        st, js, _, _ = c.req("POST", "/api/trigger_action", body={"action": "x"})
        check("Bridge 例外 → 500 JSON", st == 500 and js["ok"] is False and "壞掉了" in js["error"])
        server.bridge = bridge
    finally:
        server.stop()


def test_page_url():
    server = owl_web.WebServer(owl_web.FakeBridge()).start()
    try:
        u = server.page_url("options", section="sleep")
        check("options 網址帶 token 與錨點", u.startswith(server.origin + "/options/options.html?token=")
              and u.endswith("#section-sleep"))
        u = server.page_url("options", section="../../x")
        check("不明 section 不加錨點", "#" not in u)
        u = server.page_url("screensaver", scene=1, display=2, total=3)
        check("screensaver 參數", "scene=1" in u and "display=2" in u and "total=3" in u)
    finally:
        server.stop()


def test_main_thread_caller():
    if owl_web.MainThreadCaller is None:
        raise AssertionError("沒有 PySide6，無法測 MainThreadCaller")
    from PySide6.QtCore import QCoreApplication
    app = QCoreApplication.instance() or QCoreApplication([])
    caller = owl_web.MainThreadCaller()
    main_id = threading.get_ident()
    bridge = owl_web.FakeBridge()
    server = owl_web.WebServer(bridge, caller=caller).start()
    c = Client(server)
    results = {}

    def worker():
        st, js, _, _ = c.req("POST", "/api/update_settings", body={"patch": {"dnd": True}})
        results["upd"] = (st, js)
        try:
            caller.call(lambda: 1 / 0)
        except ZeroDivisionError:
            results["exc"] = True

    th = threading.Thread(target=worker)
    th.start()
    deadline = time.time() + 10
    while th.is_alive() and time.time() < deadline:
        app.processEvents()
        time.sleep(0.01)
    th.join(1)
    check("經 MainThreadCaller 的請求成功", results.get("upd", (0,))[0] == 200 and results["upd"][1]["settings"]["dnd"])
    check("Bridge 在主執行緒執行", bridge.thread_ids and all(t == main_id for t in bridge.thread_ids))
    check("例外會丟回呼叫端", results.get("exc") is True)
    check("主執行緒直接呼叫不經佇列", caller.call(lambda: threading.get_ident()) == main_id)

    # 主執行緒沒在跑事件迴圈 → 逾時（伺服器回 504）
    out = {}

    def worker2():
        try:
            caller.call(lambda: 1, timeout=0.3)
        except TimeoutError:
            out["timeout"] = True
        st, js, _, _ = c.req("GET", "/api/state")
        out["state"] = st

    owl_web.BRIDGE_TIMEOUT_SEC = 0.5
    th = threading.Thread(target=worker2)
    th.start()
    th.join(5)  # 這段期間刻意不 processEvents
    check("主執行緒不回應 → TimeoutError", out.get("timeout") is True)
    check("主執行緒不回應 → API 504", out.get("state") == 504)
    owl_web.BRIDGE_TIMEOUT_SEC = 5.0
    app.processEvents()  # 讓逾時的工作被丟棄（cancelled，不會再執行）
    server.stop()


def test_https_helper():
    ok = ["https://claude.ai/", "https://chatgpt.com/codex", "https://gemini.google.com/?a=1#x"]
    bad = ["http://x.com", "https:/x.com", "https://", "ftp://x", "https://u@x.com", "https://x.com/\t"]
    check("is_safe_https_url 放行", all(owl_web.is_safe_https_url(u) for u in ok))
    check("is_safe_https_url 擋下", not any(owl_web.is_safe_https_url(u) for u in bad))


def test_web_files():
    root = owl_web.WEB_ROOT
    for rel in ("desktop-shim.js", "desktop-i18n.js", "desktop-schema.js", "popup/popup.html", "options/options.html",
                "screensaver/screensaver.html", "content/owl-screensaver.js", "shared/i18n.js"):
        check(f"web/{rel} 存在", (root / rel).is_file())
    for page in ("popup/popup.html", "options/options.html", "screensaver/screensaver.html"):
        html = (root / page).read_text(encoding="utf-8")
        first_script = html.index("<script")
        check(f"{page} 第一支 script 是 desktop-shim", html[first_script:first_script + 60].find("desktop-shim.js") > 0)


def test_webengine_fallback():
    """網頁引擎（方案 A）開視窗失敗時，自動改用 Edge（方案 B）再開一次；Edge 失敗則照常拋錯。"""
    class BrokenEngine:
        closed = []

        def launch(self, *a, **k):
            raise RuntimeError("模擬網頁引擎開不起來")

        def roles(self):
            return ["popup"]

        def close_many(self, roles, block=True):
            self.closed.extend(roles)

    launched = []

    class FakeEdge:
        def __init__(self, exe, profile):
            self.exe = exe

        def launch(self, role, url, pos, size, **kw):
            launched.append((role, url, kw))

    host = owl_web.WebHost.__new__(owl_web.WebHost)
    host.backend, host.kind = BrokenEngine(), "webengine"
    real_find, real_edge = owl_web.find_edge, owl_web._EdgeBackend
    owl_web.find_edge, owl_web._EdgeBackend = (lambda: "msedge.exe"), FakeEdge
    try:
        host._launch("ss1", "http://127.0.0.1:1/x", (0, 0), (10, 10), fullscreen=True, screen=object())
        check("網頁引擎失敗→改用 Edge", host.kind == "edge" and isinstance(host.backend, FakeEdge))
        check("改用 Edge 後重開同一個視窗", launched and launched[0][0] == "ss1")
        check("Edge 不收 screen 參數、保留 fullscreen", launched[0][2] == {"fullscreen": True})
        check("舊的網頁引擎視窗先關掉", BrokenEngine.closed == ["popup"])

        host.backend, host.kind = BrokenEngine(), "webengine"
        owl_web.find_edge = lambda: None
        try:
            host._launch("popup", "u", (0, 0), (1, 1))
            check("沒有 Edge 時要拋錯", False)
        except RuntimeError:
            check("沒有 Edge 時拋錯", True)

        host.backend, host.kind = BrokenEngine(), "edge"
        try:
            host._launch("popup", "u", (0, 0), (1, 1))
            check("Edge 本身失敗不能吞掉", False)
        except RuntimeError:
            check("Edge 本身失敗照常拋錯", True)
    finally:
        owl_web.find_edge, owl_web._EdgeBackend = real_find, real_edge


if __name__ == "__main__":
    for fn in (test_https_helper, test_web_files, test_page_url, test_server, test_main_thread_caller,
               test_webengine_fallback):
        fn()
    print(f"{len(PASS)} 項檢查")
    print("全部通過")
