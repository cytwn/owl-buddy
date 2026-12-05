"""說完話自動送出：判斷這次要走哪一條路，以及 Windows 語音輸入（Win+H）是不是還在聽。

這個檔只放判斷與唯讀查詢的小函式（不碰麥克風、不按鍵），voice_autosend.py 與測試都用它。

三種結果：
  original ＝ 原本的流程（Ctrl+D 開始／結束，Claude 桌面版內建語音輸入）。只給 Claude 桌面版，程式一行都沒改。
  winh     ＝ Windows 語音輸入（Win+H）。只給「其他 AI 程式」用：
             ChatGPT 桌面版，以及瀏覽器裡的網頁版 AI（ChatGPT、Gemini、Claude 網頁版、Copilot…）。
             用 Microsoft 的線上語音服務，要有網路。
  none     ＝ 不是 Claude、也不是 AI 程式（記事本、Word、Excel、LINE…）：不動作，只響一聲提示
             （這些程式講完自動按 Enter 可能造成麻煩）。

怎麼判斷是不是 AI 網頁：讀瀏覽器網址列（Windows 內建的 UI Automation，只讀），網域在 AI_SITES 才算。
讀不到網址時，才退回看視窗標題（標題要剛好是 AI 的名字，或以「 - 名字」結尾）。

怎麼知道 Win+H 還在不在聽：看「現在有哪些程式正在從麥克風收音」（Windows 的音訊工作階段，
和右下角麥克風圖示同一個來源）。按 Win+H 之前先記下已經在收音的程式，之後多出來的那一個就是語音輸入。
（12-05 實測：這台的登錄 CapabilityAccessManager 使用紀錄已經不更新，最新一筆是 55 天前，不能拿來判斷。）
"""
import ctypes
import ctypes.wintypes as wt
import os
import time

ROUTE_ORIGINAL, ROUTE_WINH, ROUTE_NONE = "original", "winh", "none"
CLAUDE_EXES = frozenset({"claude.exe"})
AI_APP_EXES = frozenset({"chatgpt.exe"})          # 桌面版 AI 程式（執行檔名稱）
BROWSER_EXES = frozenset({"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe",
                          "arc.exe"})
# 網頁版 AI 的網域（子網域也算，例如 www.perplexity.ai）
AI_SITES = ("chatgpt.com", "chat.openai.com", "gemini.google.com", "aistudio.google.com", "notebooklm.google.com",
            "claude.ai", "copilot.microsoft.com", "perplexity.ai", "chat.deepseek.com", "grok.com", "chat.mistral.ai",
            "poe.com")
# 讀不到網址時才用：標題剛好是這些字，或以「 - 這些字」「 | 這些字」結尾
AI_TITLE_NAMES = ("ChatGPT", "Gemini", "Google Gemini", "Claude", "Copilot", "Microsoft Copilot", "Perplexity",
                  "DeepSeek", "Grok")
BROWSER_TITLE_SUFFIXES = (" - Google Chrome", " - Microsoft Edge", " — Mozilla Firefox", " - Mozilla Firefox",
                          " - Brave", " - Opera", " - Vivaldi")
ZERO_WIDTH = "​"


# ---------------------------------------------------------------- 走哪條路（純判斷）

def host_of(url) -> str:
    """網址 → 小寫網域（去掉 https://、www.、路徑、port）。"""
    u = (url or "").strip().lower()
    if "://" in u:
        u = u.split("://", 1)[1]
    u = u.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0].split(":", 1)[0]
    return u[4:] if u.startswith("www.") else u


def is_ai_url(url) -> bool:
    h = host_of(url)
    if not h or " " in h or "." not in h:
        return False
    return any(h == s or h.endswith("." + s) for s in AI_SITES)


def page_title(title) -> str:
    """瀏覽器視窗標題 → 網頁標題（去掉「 - Google Chrome」之類的結尾）。"""
    t = (title or "").replace(ZERO_WIDTH, "").strip()   # Edge 的標題裡夾了看不見的零寬空白
    for s in BROWSER_TITLE_SUFFIXES:
        if t.endswith(s):
            return t[: -len(s)].strip()
    return t


def is_ai_title(title) -> bool:
    t = page_title(title)
    if not t:
        return False
    return any(t == n or t.endswith(" - " + n) or t.endswith(" | " + n) for n in AI_TITLE_NAMES)


def route(exe_name, title="", url=None):
    """前景程式 → (走哪條路, 說明)。url＝None 代表沒讀到網址（或不是瀏覽器）。"""
    name = os.path.basename(exe_name or "").lower()
    if name in CLAUDE_EXES:
        return ROUTE_ORIGINAL, "Claude 桌面版"
    if name in AI_APP_EXES:
        return ROUTE_WINH, f"AI 桌面程式 {name}"
    if name in BROWSER_EXES:
        if url:
            if is_ai_url(url):
                return ROUTE_WINH, f"網頁版 AI（{host_of(url)}）"
            return ROUTE_NONE, f"瀏覽器，但不是 AI 網站（{host_of(url)[:40]}）"
        if is_ai_title(title):
            return ROUTE_WINH, f"網頁版 AI（讀不到網址，看標題「{page_title(title)[:30]}」）"
        return ROUTE_NONE, "瀏覽器，讀不到網址、標題也不像 AI 網站"
    return ROUTE_NONE, f"不是 Claude 也不是 AI 程式（{name or '讀不到程式名稱'}）"


# ---------------------------------------------------------------- Win+H 在不在聽、文字到齊沒（純判斷）

def listening_new(active, baseline, own_pid=None):
    """active＝現在正在收音的程式（pid）；baseline＝按 Win+H 之前就在收音的。
    回傳「按下之後才開始收音」的程式（語音工具自己量音量的串流早就開著，也排除自己）。"""
    return sorted(p for p in set(active) - set(baseline) if p and p != own_pid)


class ListenWatch:
    """追蹤一次 Win+H：按下後有沒有程式開始收音（＝Windows 語音輸入在聽）、現在還在不在聽。
    要在按 Win+H 之前建立（建立時記下已經在收音的程式）。"""

    def __init__(self, reader=None, own_pid=None):
        self.reader = reader or capture_pids
        self.own = os.getpid() if own_pid is None else own_pid
        try:
            self.baseline = set(self.reader())
        except Exception:
            self.baseline = set()
        self.seen = []          # 這次看過在聽的程式

    def listening_now(self):
        try:
            cur = listening_new(self.reader(), self.baseline, self.own)
        except Exception:
            cur = []
        for p in cur:
            if p not in self.seen:
                self.seen.append(p)
        return cur

    def wait_listening(self, timeout=3.0, sleep=time.sleep, clock=time.monotonic):
        """按 Win+H 之後等它真的開始收音（最多 timeout 秒）。回傳有沒有等到。"""
        t0 = clock()
        while clock() - t0 < timeout:
            if self.listening_now():
                return True
            sleep(0.15)
        return False

    def stop_decision(self):
        """結束錄音時要不要再按一次 Win+H。
        Win+H 是開關：語音輸入已經停了再按，會重新開始聽。所以只有「現在確定還在聽」才按；其他情況都不按。
        回傳 (要不要按, 說明)。"""
        if self.listening_now():
            return True, "Windows 語音輸入還在聽，按 Win+H 結束"
        if self.seen:
            return False, "Windows 語音輸入已經停了，不再按 Win+H（再按會重新開始聽）"
        return False, "沒偵測到 Windows 語音輸入在聽，不按 Win+H"


def new_text_ready(before, after, max_len=4000):
    """Windows 語音輸入這條路：確定這次真的有新字進到輸入框，才可以按 Enter。
    before＝開始前輸入框的內容（讀不到時是 None）；after＝結束後讀到的內容。"""
    if not after or not after.strip() or len(after) > max_len:
        return False
    if before is None:
        return True
    return after.strip() != before.strip()


def wait_stable(read, sleep=time.sleep, timeout=10.0, interval=0.8, clock=time.monotonic):
    """每隔 interval 秒讀一次輸入框，連續兩次一樣（而且不是空的）就當作文字到齊了。讀不到回傳空字串。"""
    t0 = clock()
    last = None
    while clock() - t0 < timeout:
        sleep(interval)
        cur = read()
        if cur is None:
            return ""
        if cur.strip() and cur == last:
            return cur
        last = cur
    return ""


# ---------------------------------------------------------------- 前景視窗是哪個程式（唯讀）

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_user32.GetForegroundWindow.restype = wt.HWND
_user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
_user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
_kernel32.OpenProcess.restype = wt.HANDLE
_kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
_kernel32.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]
_kernel32.CloseHandle.argtypes = [wt.HANDLE]


def exe_of_pid(pid) -> str:
    """程式編號 → 執行檔名稱（小寫）。拿不到時是空字串。"""
    if not pid:
        return ""
    h = _kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        n = wt.DWORD(1024)
        if _kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
            return os.path.basename(buf.value).lower()
        return ""
    finally:
        _kernel32.CloseHandle(h)


def exe_of_window(hwnd) -> str:
    """視窗 → 執行檔名稱（小寫，例如 chrome.exe）。拿不到時是空字串。"""
    if not hwnd:
        return ""
    pid = wt.DWORD()
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return exe_of_pid(pid.value)


def window_title(hwnd) -> str:
    if not hwnd:
        return ""
    buf = ctypes.create_unicode_buffer(512)
    _user32.GetWindowTextW(hwnd, buf, 512)
    return buf.value


def foreground():
    """回傳 (視窗代號, 執行檔名稱小寫)。拿不到名稱時是空字串。"""
    hwnd = _user32.GetForegroundWindow()
    return (hwnd, exe_of_window(hwnd)) if hwnd else (None, "")


# ---------------------------------------------------------------- COM 小工具（只讀查詢用）

class _GUID(ctypes.Structure):
    _fields_ = [("Data1", ctypes.c_ulong), ("Data2", ctypes.c_ushort), ("Data3", ctypes.c_ushort),
                ("Data4", ctypes.c_ubyte * 8)]


class _VARIANT(ctypes.Structure):
    # 只用到 VT_I4（整數）與 VT_BSTR（字串）；64 位元下 VARIANT 是 24 個位元組
    _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort), ("r3", ctypes.c_ushort),
                ("val", ctypes.c_void_p), ("pad", ctypes.c_void_p)]


def _guid(s):
    g = _GUID()
    ctypes.WinDLL("ole32").CLSIDFromString(s, ctypes.byref(g))
    return g


def _vcall(obj, index, *args, argtypes=()):
    """呼叫 COM 物件 vtable 上第 index 個函式（回傳 HRESULT）。"""
    vtbl = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    fn = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)(vtbl[index])
    return fn(obj, *args)


def _release(obj):
    if obj:
        _vcall(obj, 2)


def _create(clsid, iid):
    p = ctypes.c_void_p()
    hr = ctypes.WinDLL("ole32").CoCreateInstance(ctypes.byref(_guid(clsid)), None, 0x17, ctypes.byref(_guid(iid)),
                                                 ctypes.byref(p))
    return p.value if hr == 0 else None


class _Com:
    """with _Com(): …　在這段期間初始化 COM，結束時配對釋放。"""

    def __enter__(self):
        self.ole32 = ctypes.WinDLL("ole32")
        self.inited = self.ole32.CoInitializeEx(None, 0x2) in (0, 1)  # S_OK／S_FALSE 才要配對 CoUninitialize
        return self

    def __exit__(self, *a):
        if self.inited:
            self.ole32.CoUninitialize()


# ---------------------------------------------------------------- 誰正在從麥克風收音（音訊工作階段，只讀）

_CLSID_MMDeviceEnumerator = "{BCDE0395-E52F-467C-8E3D-C4579291692E}"
_IID_IMMDeviceEnumerator = "{A95664D2-9614-4F35-A746-DE8DB63617E6}"
_IID_IAudioSessionManager2 = "{77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F}"
_IID_IAudioSessionControl2 = "{bfb7ff88-7239-4fc9-8fa2-07c950be9c6d}"
_eCapture, _DEVICE_STATE_ACTIVE, _AudioSessionStateActive = 1, 1, 1
_PP = ctypes.POINTER(ctypes.c_void_p)


def capture_sessions():
    """所有啟用中的錄音裝置上的音訊工作階段：[(pid, 狀態)]，狀態 1＝正在收音、0＝沒在收音。讀不到回傳空清單。"""
    out, held = [], []
    with _Com():
        try:
            en = _create(_CLSID_MMDeviceEnumerator, _IID_IMMDeviceEnumerator)
            if not en:
                return out
            held.append(en)
            coll = ctypes.c_void_p()
            if _vcall(en, 3, _eCapture, _DEVICE_STATE_ACTIVE, ctypes.byref(coll),          # EnumAudioEndpoints
                      argtypes=(ctypes.c_int, wt.DWORD, _PP)) != 0 or not coll.value:
                return out
            held.append(coll.value)
            n = ctypes.c_uint()
            _vcall(coll.value, 3, ctypes.byref(n), argtypes=(ctypes.POINTER(ctypes.c_uint),))  # GetCount
            iid_mgr, iid_ctl2 = _guid(_IID_IAudioSessionManager2), _guid(_IID_IAudioSessionControl2)
            for i in range(n.value):
                dev = ctypes.c_void_p()
                if _vcall(coll.value, 4, i, ctypes.byref(dev), argtypes=(ctypes.c_uint, _PP)) != 0 or not dev.value:
                    continue
                held.append(dev.value)
                mgr = ctypes.c_void_p()
                if _vcall(dev.value, 3, ctypes.byref(iid_mgr), 0x17, None, ctypes.byref(mgr),  # IMMDevice::Activate
                          argtypes=(ctypes.POINTER(_GUID), wt.DWORD, ctypes.c_void_p, _PP)) != 0 or not mgr.value:
                    continue
                held.append(mgr.value)
                sen = ctypes.c_void_p()
                if _vcall(mgr.value, 5, ctypes.byref(sen), argtypes=(_PP,)) != 0 or not sen.value:  # GetSessionEnumerator
                    continue
                held.append(sen.value)
                cnt = ctypes.c_int()
                _vcall(sen.value, 3, ctypes.byref(cnt), argtypes=(ctypes.POINTER(ctypes.c_int),))
                for j in range(cnt.value):
                    ctl = ctypes.c_void_p()
                    if _vcall(sen.value, 4, j, ctypes.byref(ctl), argtypes=(ctypes.c_int, _PP)) != 0 or not ctl.value:
                        continue
                    held.append(ctl.value)
                    state = ctypes.c_int()
                    _vcall(ctl.value, 3, ctypes.byref(state), argtypes=(ctypes.POINTER(ctypes.c_int),))  # GetState
                    ctl2 = ctypes.c_void_p()
                    if _vcall(ctl.value, 0, ctypes.byref(iid_ctl2), ctypes.byref(ctl2),            # QueryInterface
                              argtypes=(ctypes.POINTER(_GUID), _PP)) != 0 or not ctl2.value:
                        continue
                    held.append(ctl2.value)
                    pid = wt.DWORD()
                    _vcall(ctl2.value, 14, ctypes.byref(pid), argtypes=(ctypes.POINTER(wt.DWORD),))  # GetProcessId
                    out.append((pid.value, state.value))
        except Exception:
            pass
        finally:
            for o in reversed(held):
                try:
                    _release(o)
                except Exception:
                    pass
    return out


def capture_pids():
    """現在正在從麥克風收音的程式編號（不重複、排序）。"""
    return sorted({pid for pid, st in capture_sessions() if st == _AudioSessionStateActive and pid})


# ---------------------------------------------------------------- 讀瀏覽器網址列（UI Automation，只讀）

_CLSID_CUIAutomation = "{ff48dba4-60ef-4201-aa87-54103eef594e}"
_IID_IUIAutomation = "{30cbe57d-d9d0-452a-ab13-7ac5ac4825ee}"
_UIA_ControlTypePropertyId, _UIA_EditControlTypeId, _UIA_ValueValuePropertyId = 30003, 50004, 30045
_TreeScope_Descendants = 4
_VT_I4, _VT_BSTR = 3, 8


def browser_url(hwnd):
    """讀瀏覽器視窗網址列裡的文字（例如 gemini.google.com/app）。讀不到回傳 None；只讀，不會改任何東西。
    做法：在這個視窗底下找第一個文字框（瀏覽器的工具列排在網頁內容前面，第一個就是網址列），讀它的值。"""
    if not hwnd:
        return None
    oleaut32 = ctypes.WinDLL("oleaut32")
    uia = elem = cond = found = None
    with _Com():
        try:
            uia = _create(_CLSID_CUIAutomation, _IID_IUIAutomation)
            if not uia:
                return None
            e = ctypes.c_void_p()
            if _vcall(uia, 6, wt.HWND(hwnd), ctypes.byref(e),            # IUIAutomation::ElementFromHandle
                      argtypes=(wt.HWND, _PP)) != 0 or not e.value:
                return None
            elem = e.value
            v = _VARIANT()
            v.vt, v.val = _VT_I4, _UIA_EditControlTypeId
            c = ctypes.c_void_p()
            if _vcall(uia, 23, _UIA_ControlTypePropertyId, v, ctypes.byref(c),  # IUIAutomation::CreatePropertyCondition
                      argtypes=(ctypes.c_int, _VARIANT, _PP)) != 0 or not c.value:
                return None
            cond = c.value
            f = ctypes.c_void_p()
            if _vcall(elem, 5, _TreeScope_Descendants, cond, ctypes.byref(f),     # IUIAutomationElement::FindFirst
                      argtypes=(ctypes.c_int, ctypes.c_void_p, _PP)) != 0 or not f.value:
                return None
            found = f.value
            out = _VARIANT()
            if _vcall(found, 10, _UIA_ValueValuePropertyId, ctypes.byref(out),    # GetCurrentPropertyValue
                      argtypes=(ctypes.c_int, ctypes.POINTER(_VARIANT))) != 0:
                return None
            try:
                if out.vt == _VT_BSTR and out.val:
                    return ctypes.wstring_at(out.val) or None
                return None
            finally:
                oleaut32.VariantClear(ctypes.byref(out))
        except Exception:
            return None
        finally:
            for o in (found, cond, elem, uia):
                try:
                    _release(o)
                except Exception:
                    pass


def detect(hwnd=None, exe=None):
    """看現在前景視窗 → (走哪條路, 說明)。只有瀏覽器才去讀網址列，其他程式不多花時間。"""
    if hwnd is None and exe is None:
        hwnd, exe = foreground()
    exe = exe if exe is not None else exe_of_window(hwnd)
    if exe in BROWSER_EXES:
        return route(exe, window_title(hwnd), browser_url(hwnd))
    return route(exe)
