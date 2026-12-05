"""說完自動送出：搭配 Claude 桌面 App 的語音輸入（Ctrl+D）。

用法：
  python voice_autosend.py              # 正式使用
  python voice_autosend.py --calibrate  # 只量 5 秒麥克風音量，不按任何鍵
  python voice_autosend.py --dry-run    # 測試模式：只記錄、不按任何鍵
  pythonw voice_autosend.py             # 背景執行（沒有視窗；響兩聲高音＝準備好）
  pythonw voice_autosend.py --stop      # 關掉背景那一個（響兩聲低音）
  python voice_autosend.py --silence 2.0 --no-convert

流程：按 Caps Lock（或 Fn+F9；鍵盤有右 Ctrl 的話單按也行）→ 工具替你按 Ctrl+D 開始錄音
     → 聽到你講話、再停下 N 秒 → 按 Ctrl+D 結束錄音 → 等文字落進輸入框（簡體自動轉台灣繁體）→ 按 Enter 送出。
錄音中：再按一次 Caps Lock ＝ 立刻結束並送出；按 Esc ＝ 取消（不送出）。
Caps Lock 被工具借走、不會切換大小寫；要切大小寫請按 Shift+Caps Lock。
關閉：直接關掉這個視窗。
注意：開始前，游標要在 Claude 的輸入框裡。

其他 AI 程式（12-05 加；Claude 這條路的程式完全沒改）：
  按下開始那一刻，最前面如果是 ChatGPT 桌面版，或瀏覽器裡的網頁版 AI（ChatGPT、Gemini、Claude 網頁版、Copilot…），
  就改用 Windows 語音輸入（Win+H）聽寫，其他步驟一樣：停頓 N 秒結束、簡轉繁、補標點、按 Enter。
  多兩道保險：輸入框真的多出新字才按 Enter；中途換到別的視窗就一個鍵都不按。
  怎麼判斷是不是 AI 程式見 voice_targets.py（讀瀏覽器網址列）。不是 AI 的程式（記事本、Word…）照舊走原本的流程。
  Windows 語音輸入要網路；第一次用要自己同意 Microsoft 語音服務。
  python voice_autosend.py --no-enter   # 試用：其他 AI 程式那條路把字放好但不按 Enter（Claude 這條路不受影響）
"""
import argparse
import ctypes
import ctypes.wintypes as wt
import os
import re
import sys
import threading
import time
from collections import deque

import numpy as np
import sounddevice as sd

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import voice_targets as vt  # noqa: E402  其他 AI 程式用：判斷前景是不是 AI 程式、Win+H 在不在聽

LOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "voice_autosend.log")

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

VK_CONTROL, VK_RETURN, VK_ESCAPE = 0x11, 0x0D, 0x1B
VK_RCONTROL = 0xA3
VK_CAPITAL, VK_SHIFT = 0x14, 0x10
VK_A, VK_C, VK_D, VK_V = 0x41, 0x43, 0x44, 0x56
VK_F9 = 0x78
VK_LWIN, VK_H, VK_END = 0x5B, 0x48, 0x23  # 其他 AI 程式那條路才用
KEYEVENTF_KEYUP = 0x0002
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312
WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP = 0x100, 0x101, 0x104, 0x105
WH_KEYBOARD_LL = 13
LLKHF_INJECTED = 0x10
CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002

LRESULT = ctypes.c_ssize_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wt.WPARAM, wt.LPARAM)


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wt.DWORD), ("scanCode", wt.DWORD), ("flags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


user32.SetWindowsHookExW.restype = wt.HHOOK
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wt.HINSTANCE, wt.DWORD]
user32.CallNextHookEx.restype = LRESULT
user32.CallNextHookEx.argtypes = [wt.HHOOK, ctypes.c_int, wt.WPARAM, wt.LPARAM]
kernel32.GetModuleHandleW.restype = wt.HMODULE
user32.OpenClipboard.argtypes = [wt.HWND]
user32.GetClipboardData.restype = wt.HANDLE
user32.GetClipboardData.argtypes = [wt.UINT]
user32.SetClipboardData.restype = wt.HANDLE
user32.SetClipboardData.argtypes = [wt.UINT, wt.HANDLE]
kernel32.GlobalAlloc.restype = wt.HGLOBAL
kernel32.GlobalAlloc.argtypes = [wt.UINT, ctypes.c_size_t]
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalLock.argtypes = [wt.HGLOBAL]
kernel32.GlobalUnlock.argtypes = [wt.HGLOBAL]

DRY = False
NO_ENTER = False  # 試用：其他 AI 程式那條路不按 Enter
ICON_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons")

# ---------- 工作列（通知區）狀態圖示：綠＝待命、紅＝錄音中、沒有＝沒開 ----------
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", wt.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", wt.HINSTANCE), ("hIcon", wt.HICON),
                ("hCursor", wt.HANDLE), ("hbrBackground", wt.HBRUSH), ("lpszMenuName", wt.LPCWSTR),
                ("lpszClassName", wt.LPCWSTR)]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("hWnd", wt.HWND), ("uID", wt.UINT), ("uFlags", wt.UINT),
                ("uCallbackMessage", wt.UINT), ("hIcon", wt.HICON), ("szTip", wt.WCHAR * 128),
                ("dwState", wt.DWORD), ("dwStateMask", wt.DWORD), ("szInfo", wt.WCHAR * 256),
                ("uVersion", wt.UINT), ("szInfoTitle", wt.WCHAR * 64), ("dwInfoFlags", wt.DWORD),
                ("guidItem", ctypes.c_byte * 16), ("hBalloonIcon", wt.HICON)]


shell32 = ctypes.WinDLL("shell32", use_last_error=True)
shell32.Shell_NotifyIconW.argtypes = [wt.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
user32.DefWindowProcW.restype = LRESULT
user32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
user32.CreateWindowExW.restype = wt.HWND
user32.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
user32.LoadImageW.restype = wt.HANDLE
user32.LoadImageW.argtypes = [wt.HINSTANCE, wt.LPCWSTR, wt.UINT, ctypes.c_int, ctypes.c_int, wt.UINT]
user32.CreatePopupMenu.restype = wt.HMENU
user32.AppendMenuW.argtypes = [wt.HMENU, wt.UINT, ctypes.c_size_t, wt.LPCWSTR]
user32.TrackPopupMenu.argtypes = [wt.HMENU, wt.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.HWND, wt.LPVOID]
user32.SetForegroundWindow.argtypes = [wt.HWND]
user32.DestroyMenu.argtypes = [wt.HMENU]

WM_TRAY = 0x0400 + 20
WM_RBUTTONUP, WM_LBUTTONUP = 0x0205, 0x0202
NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
NIF_MESSAGE, NIF_ICON, NIF_TIP, NIF_INFO = 0x1, 0x2, 0x4, 0x10


class Tray:
    TIP_IDLE = "語音工具：開啟中（按 Caps Lock 說話）"
    TIP_REC = "語音工具：錄音中…"
    TIP_BUSY = "語音工具：處理中，馬上送出…"

    def __init__(self, on_stop):
        self.on_stop = on_stop
        self.ok = False
        hinst = kernel32.GetModuleHandleW(None)
        self._proc = WNDPROC(self._wndproc)
        wc = WNDCLASSW()
        wc.lpfnWndProc = self._proc
        wc.hInstance = hinst
        wc.lpszClassName = "ClaudeVoiceAutosendTray"
        user32.RegisterClassW(ctypes.byref(wc))
        self.hwnd = user32.CreateWindowExW(0, wc.lpszClassName, "ClaudeVoiceAutosend", 0,
                                           0, 0, 0, 0, None, None, hinst, None)
        load = lambda f: user32.LoadImageW(None, os.path.join(ICON_DIR, f), 1, 0, 0, 0x10 | 0x40)
        self.icons = {"idle": (load("voice_idle.ico"), self.TIP_IDLE),
                      "rec": (load("voice_rec.ico"), self.TIP_REC),
                      "busy": (load("voice_busy.ico"), self.TIP_BUSY)}
        self.nid = NOTIFYICONDATAW()
        self.nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        self.nid.hWnd = self.hwnd
        self.nid.uID = 1
        self.nid.uCallbackMessage = WM_TRAY

    def _wndproc(self, hwnd, msg, wparam, lparam):
        if msg == WM_TRAY and lparam in (WM_RBUTTONUP, WM_LBUTTONUP):
            menu = user32.CreatePopupMenu()
            user32.AppendMenuW(menu, 0, 1, "停止語音（Caps Lock 恢復正常）")
            pt = wt.POINT()
            user32.GetCursorPos(ctypes.byref(pt))
            user32.SetForegroundWindow(hwnd)
            cmd = user32.TrackPopupMenu(menu, 0x0100 | 0x0080, pt.x, pt.y, 0, hwnd, None)
            user32.DestroyMenu(menu)
            if cmd == 1:
                self.on_stop()
            return 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def add(self):
        self.nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP | NIF_INFO
        self.nid.hIcon, self.nid.szTip = self.icons["idle"]
        self.nid.szInfoTitle = "語音工具已開啟"
        self.nid.szInfo = "右下角綠色麥克風＝開啟中。按 Caps Lock 開始說話。"
        self.nid.dwInfoFlags = 0x1
        self.ok = bool(shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(self.nid)))
        self.nid.szInfo = ""
        return self.ok

    def set(self, status):  # "idle"／"rec"／"busy"
        if not self.ok:
            return
        self.nid.uFlags = NIF_ICON | NIF_TIP
        self.nid.hIcon, self.nid.szTip = self.icons[status]
        shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(self.nid))

    def remove(self):
        if self.ok:
            shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self.nid))
            self.ok = False


TRAY = {"obj": None}

# 給桌機貓頭鷹看的狀態檔（2026-12-03 桌機加）：idle＝待命、rec＝錄音中、busy＝處理中、off＝關
# 資料夾由貓頭鷹用 CLAUDE_OWL_DIR 帶進來（Claude 桌面版是封裝程式，%LOCALAPPDATA% 會被 Windows 改放到別處）
STATUS_PATH = os.path.join(os.environ.get("CLAUDE_OWL_DIR")
                           or os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "claude-owl"),
                           "voice_state.json")


def set_status(status):
    if TRAY["obj"] and status != "off":
        TRAY["obj"].set(status)
    try:
        os.makedirs(os.path.dirname(STATUS_PATH), exist_ok=True)
        tmp = STATUS_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write('{"state": "%s", "pid": %d, "t": %.0f}' % (status, os.getpid(), time.time()))
        os.replace(tmp, STATUS_PATH)
    except OSError:
        pass


def log(msg):
    line = time.strftime("%H:%M:%S ") + msg
    print(msg)
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def key(vk, up=False):
    if DRY:
        return
    user32.keybd_event(vk, 0, KEYEVENTF_KEYUP if up else 0, 0)


def tap(vk):
    if DRY:
        log(f"  [測試模式] 會按 0x{vk:02X}"); return
    key(vk); time.sleep(0.03); key(vk, True); time.sleep(0.03)


def ctrl(vk):
    if DRY:
        log(f"  [測試模式] 會按 Ctrl+{chr(vk)}"); return
    key(VK_CONTROL); time.sleep(0.03)
    tap(vk)
    key(VK_CONTROL, True); time.sleep(0.05)


def win_h():
    """Win+H：Windows 語音輸入的開關（按一次開始聽、聽的時候再按一次停）。只有其他 AI 程式那條路用。"""
    if DRY:
        log("  [測試模式] 會按 Win+H"); return
    key(VK_LWIN); time.sleep(0.04)
    tap(VK_H)
    key(VK_LWIN, True); time.sleep(0.05)


def clip_get():
    for _ in range(10):
        if user32.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        return None
    try:
        h = user32.GetClipboardData(CF_UNICODETEXT)
        if not h:
            return ""
        p = kernel32.GlobalLock(h)
        try:
            return ctypes.wstring_at(p)
        finally:
            kernel32.GlobalUnlock(h)
    finally:
        user32.CloseClipboard()


def clip_set(text):
    data = ctypes.create_unicode_buffer(text)
    size = ctypes.sizeof(data)
    for _ in range(10):
        if user32.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        return False
    try:
        user32.EmptyClipboard()
        h = kernel32.GlobalAlloc(GMEM_MOVEABLE, size)
        p = kernel32.GlobalLock(h)
        ctypes.memmove(p, data, size)
        kernel32.GlobalUnlock(h)
        user32.SetClipboardData(CF_UNICODETEXT, h)
        return True
    finally:
        user32.CloseClipboard()


END_PUNCT = "。？！.?!…」』）)～~，,；;：:"
QUESTION_END = re.compile(r"(嗎|呢|吗|什麼|什么|怎麼|怎么|怎樣|如何|為什麼|为什么|為何|哪裡|哪里|哪個|哪些|誰|谁|幾個|多少|是不是|能不能|可不可以|有沒有|有没有|好不好|對不對|行不行|會不會)$")


def add_end_punct(text):
    """語音辨識有時不在句尾加標點：問句補「？」，其他補「。」。"""
    t = text.rstrip()
    if not t or t[-1] in END_PUNCT:
        return t
    return t + ("？" if QUESTION_END.search(t) else "。")


def beep(freq, ms):
    threading.Thread(target=lambda: kernel32.Beep(freq, ms), daemon=True).start()


class Meter:
    """持續量麥克風音量；閒置時更新背景噪音基準。"""

    def __init__(self):
        self.level = 0.0
        self.history = deque(maxlen=100)  # 約 5 秒（每塊 50ms）
        self.stream = sd.InputStream(channels=1, samplerate=16000, blocksize=800,
                                     callback=self._cb)

    def _cb(self, indata, frames, t, status):
        self.level = float(np.sqrt(np.mean(indata[:, 0] ** 2)))

    def floor(self):
        if len(self.history) < 10:
            return 0.0
        return float(np.percentile(self.history, 20))


def calibrate(meter):
    print("量 5 秒麥克風音量：前 2 秒請安靜，後 3 秒請正常說話…")
    vals = []
    t0 = time.time()
    while time.time() - t0 < 5:
        vals.append(meter.level)
        time.sleep(0.05)
    q = np.array(vals)
    quiet, talk = q[:40], q[40:]
    print(f"安靜時：中位數 {np.median(quiet):.4f}  最大 {quiet.max():.4f}")
    print(f"說話時：中位數 {np.median(talk):.4f}  最大 {talk.max():.4f}")
    print(f"工具會用的門檻 ≈ {max(np.percentile(quiet, 20) * 4.0, 0.004):.4f}（說話時的中位數要明顯高於它）")


def main():
    global DRY, NO_ENTER
    ap = argparse.ArgumentParser()
    ap.add_argument("--silence", type=float, default=3.0, help="停頓幾秒算講完（預設 3）")
    ap.add_argument("--max", type=float, default=90, help="一次最長幾秒（預設 90）")
    ap.add_argument("--no-speech-timeout", type=float, default=8, help="開始後幾秒都沒講話就取消")
    ap.add_argument("--threshold", type=float, default=0, help="手動指定音量門檻（預設自動）")
    ap.add_argument("--no-convert", action="store_true", help="不要簡轉繁")
    ap.add_argument("--calibrate", action="store_true")
    ap.add_argument("--dry-run", action="store_true", help="測試模式：只記錄、不按鍵；也接受程式模擬的按鍵")
    ap.add_argument("--stop", action="store_true", help="關掉正在執行的那一個")
    ap.add_argument("--no-enter", action="store_true", help="試用：其他 AI 程式那條路把字放好但不按 Enter")
    args = ap.parse_args()
    DRY = args.dry_run
    NO_ENTER = args.no_enter

    kernel32.CreateEventW.restype = wt.HANDLE
    kernel32.OpenEventW.restype = wt.HANDLE
    kernel32.CreateMutexW.restype = wt.HANDLE
    stop_name = "Local\\ClaudeVoiceAutosendStop"
    if args.stop:
        h = kernel32.OpenEventW(0x0002, False, stop_name)  # EVENT_MODIFY_STATE
        if h:
            kernel32.SetEvent(h)
            kernel32.CloseHandle(h)
            log("已送出停止指令")
        else:
            log("語音工具本來就沒有在執行")
            kernel32.Beep(400, 300)
        return

    if not args.calibrate:
        kernel32.CreateMutexW(None, False, "Local\\ClaudeVoiceAutosendMutex")
        if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
            log("語音工具已經在執行了，這次不重複啟動")
            kernel32.Beep(880, 120); kernel32.Beep(880, 120); kernel32.Beep(880, 120)
            return
        stop_event = kernel32.CreateEventW(None, True, False, stop_name)

        def stop_watcher():
            kernel32.WaitForSingleObject(stop_event, 0xFFFFFFFF)
            if TRAY["obj"]:
                TRAY["obj"].remove()
            set_status("off")
            log("已停止（Caps Lock 恢復原本功能）")
            kernel32.Beep(660, 150); kernel32.Beep(440, 250)
            os._exit(0)

        threading.Thread(target=stop_watcher, daemon=True).start()

    meter = Meter()
    meter.stream.start()
    if args.calibrate:
        calibrate(meter)
        return

    cc = None
    if not args.no_convert:
        try:
            from opencc import OpenCC
            cc = OpenCC("s2twp")
        except Exception as e:
            log(f"（簡轉繁套件載入失敗，改成不轉換：{e}）")

    f9_ok = bool(user32.RegisterHotKey(None, 1, MOD_NOREPEAT, VK_F9))

    state = {"mode": "idle", "force": False, "cancel": False}

    def finish_and_send():
        state["mode"] = "sending"  # 處理中：這段期間再按 Caps Lock 不理會
        set_status("busy")
        ctrl(VK_D)  # 結束錄音（實測：只把字放進輸入框，不會送出）
        beep(660, 90)
        if DRY:
            log("  [測試模式] 會等文字、轉繁體、按 Enter 送出"); return
        log("  … 等文字落進輸入框")
        old_clip = clip_get()
        # 結束錄音後 App 還要把最後幾個字辨識完；這段期間不要碰輸入框
        # （太早全選，最後的字可能被吃掉或蓋掉：11-19 實測「介紹」只剩「介」）
        time.sleep(2.0)
        text, last, t0 = "", None, time.time()
        while time.time() - t0 < 10:
            time.sleep(0.8)
            clip_set("")  # 先清空：輸入框空的時候複製不會改剪貼簿，否則會讀到舊內容
            ctrl(VK_A); ctrl(VK_C); time.sleep(0.1)
            cur = clip_get() or ""
            if cur.strip() and cur == last:
                text = cur
                break
            last = cur
        if not text.strip() or len(text) > 4000:
            log("  ✗ 輸入框沒有拿到文字（可能沒辨識到、或游標不在輸入框），這次不送出")
            if old_clip is not None:
                clip_set(old_clip)
            return
        final = cc.convert(text) if cc else text
        final = add_end_punct(final)
        if final != text:
            clip_set(final)
            ctrl(VK_A); ctrl(VK_V); time.sleep(0.2)
            text = final
        tap(VK_RETURN)
        log(f"  ✓ 已送出：{text.strip()[:60]}")
        if old_clip is not None:
            time.sleep(0.3)
            clip_set(old_clip)

    def session():
        set_status("rec")
        ctrl(VK_D)  # 開始錄音
        beep(880, 80)
        log("● 錄音中…（說完停 {:.1f} 秒會自動送出；再按 Caps Lock 立刻送出、Esc 取消）".format(args.silence))
        th = args.threshold or max(meter.floor() * 4.0, 0.004)
        log(f"  音量門檻 {th:.4f}")
        t0 = time.time()
        spoke, last_voice = False, time.time()
        recent = deque(maxlen=20)  # 最近 1 秒，每格 50ms
        levels = []
        while True:
            time.sleep(0.05)
            now = time.time()
            levels.append(meter.level)
            if state["cancel"]:
                log("  已取消（沒有送出）")
                break
            if state["force"]:
                finish_and_send(); break
            loud = meter.level > th and now - t0 >= 0.6  # 前 0.6 秒不算：避開開始的嗶聲
            recent.append(loud)
            if not spoke and sum(recent) >= 5:  # 1 秒內累積 0.25 秒有聲音才算開始講話（擋掉敲鍵盤之類的短聲響）
                log("  （聽到你的聲音了）")
                spoke = True
            if spoke and loud:
                last_voice = now
            if spoke and now - last_voice >= args.silence:
                finish_and_send(); break
            if not spoke and now - t0 >= args.no_speech_timeout:
                tap(VK_ESCAPE)
                log("  {} 秒都沒聽到聲音，已取消".format(int(args.no_speech_timeout)))
                break
            if now - t0 >= args.max:
                finish_and_send(); break
        if levels:
            a = np.array(levels)
            log("  音量紀錄：中位數 {:.4f}｜90% {:.4f}｜最大 {:.4f}｜超過門檻的比例 {:.0%}".format(
                np.median(a), np.percentile(a, 90), a.max(), float((a > th).mean())))
        state.update(mode="idle", force=False, cancel=False)
        set_status("idle")
        log("\n待命中：按 Caps Lock（或 Fn+F9）開始說話")

    # ---------- 其他 AI 程式那條路（Windows 語音輸入 Win+H）。上面 Claude 那條路的 session／finish_and_send 完全沒改。
    def read_box():
        """全選＋複製，讀輸入框現在的內容（先清空剪貼簿：輸入框空的時候複製不會改剪貼簿）。"""
        clip_set("")
        ctrl(VK_A); ctrl(VK_C); time.sleep(0.1)
        return clip_get()

    def still_in_front(ctx):
        return vt.foreground()[0] == ctx["hwnd"]

    def stop_windows_typing(ctx, why):
        # Win+H 是開關：已經自己停了再按會重新開始聽，所以確定還在聽才按
        press, note = ctx["watch"].stop_decision()
        log(f"  {why}：{note}")
        if press:
            win_h()

    def winh_finish(ctx):
        state["mode"] = "sending"  # 處理中：這段期間再按 Caps Lock 不理會
        set_status("busy")
        if not still_in_front(ctx):
            # 換到別的視窗了：全選、貼上、Enter 都可能按到別的地方，一律不按（Win+H 也不按，免得在別的視窗開始聽）
            log("  ✗ 前景視窗換了，這次不送出（剛才的字留在原本的輸入框）")
            return
        stop_windows_typing(ctx, "結束")
        beep(660, 90)
        if DRY:
            log("  [測試模式] 會等文字、轉繁體、按 Enter 送出"); return
        log("  … 等文字落進輸入框")
        old_clip = ctx["old_clip"] if ctx["old_clip"] is not None else clip_get()
        time.sleep(1.2)  # 讓 Windows 語音輸入把最後幾個字寫進去
        text = vt.wait_stable(lambda: read_box() if still_in_front(ctx) else None)
        if not vt.new_text_ready(ctx["before"], text):
            if text.strip() and ctx["before"] is not None and text.strip() == ctx["before"].strip():
                log("  ✗ 輸入框沒有多出新的字（可能沒辨識到、Windows 語音輸入沒開始聽、或游標不在輸入框），這次不送出")
            else:
                log("  ✗ 輸入框沒有拿到文字（可能沒辨識到、或游標不在輸入框），這次不送出")
            if old_clip is not None:
                clip_set(old_clip)
            return
        final = cc.convert(text) if cc else text
        final = add_end_punct(final)
        if final != text:
            clip_set(final)
            ctrl(VK_A); ctrl(VK_V); time.sleep(0.2)
            text = final
        if NO_ENTER:
            log(f"  ✓ 字已放好（試用模式：不按 Enter）：{text.strip()[:60]}")
        elif still_in_front(ctx):
            tap(VK_RETURN)
            log(f"  ✓ 已送出：{text.strip()[:60]}")
        else:
            log("  ✗ 按 Enter 前前景視窗換了，這次不送出")
        if old_clip is not None:
            time.sleep(0.3)
            clip_set(old_clip)

    def winh_session(ctx):
        set_status("rec")
        ctx.update(before=None, old_clip=None)
        if not DRY:
            # 先記下輸入框原本的內容（之後用來確認真的多出新字），再把游標放回最後面，免得語音的字蓋掉原本的內容
            ctx["old_clip"] = clip_get()
            ctx["before"] = read_box()
            ctrl(VK_END)
            if ctx["old_clip"] is not None:
                clip_set(ctx["old_clip"])
        ctx["watch"] = vt.ListenWatch()  # 按之前先記下哪些程式已經在收音
        win_h()  # 開始聽
        beep(880, 80)
        if ctx["watch"].wait_listening(3.0):
            log("  Windows 語音輸入開始聽了")
        else:
            log("  ⚠ 3 秒內沒看到 Windows 語音輸入開始聽（結束時不會再按 Win+H）")
        log(f"● 錄音中（{ctx['why']}：用 Windows 語音輸入 Win+H）…"
            "（說完停 {:.1f} 秒會自動送出；再按 Caps Lock 立刻送出、Esc 取消）".format(args.silence))
        th = args.threshold or max(meter.floor() * 4.0, 0.004)
        log(f"  音量門檻 {th:.4f}")
        t0 = time.time()
        spoke, last_voice = False, time.time()
        recent = deque(maxlen=20)  # 最近 1 秒，每格 50ms
        levels = []
        while True:
            time.sleep(0.05)
            now = time.time()
            levels.append(meter.level)
            if state["cancel"]:
                if still_in_front(ctx):
                    stop_windows_typing(ctx, "取消")
                log("  已取消（沒有送出）")
                break
            if state["force"]:
                winh_finish(ctx); break
            loud = meter.level > th and now - t0 >= 0.6  # 前 0.6 秒不算：避開開始的嗶聲
            recent.append(loud)
            if not spoke and sum(recent) >= 5:
                log("  （聽到你的聲音了）")
                spoke = True
            if spoke and loud:
                last_voice = now
            if spoke and now - last_voice >= args.silence:
                winh_finish(ctx); break
            if not spoke and now - t0 >= args.no_speech_timeout:
                if still_in_front(ctx):
                    stop_windows_typing(ctx, "沒聽到聲音")
                log("  {} 秒都沒聽到聲音，已取消".format(int(args.no_speech_timeout)))
                break
            if now - t0 >= args.max:
                winh_finish(ctx); break
        if levels:
            a = np.array(levels)
            log("  音量紀錄：中位數 {:.4f}｜90% {:.4f}｜最大 {:.4f}｜超過門檻的比例 {:.0%}".format(
                np.median(a), np.percentile(a, 90), a.max(), float((a > th).mean())))
        state.update(mode="idle", force=False, cancel=False)
        set_status("idle")
        log("\n待命中：按 Caps Lock（或 Fn+F9）開始說話")

    def pick_route():
        """按下開始那一刻看前景，回傳 (路線, ctx)：
        Claude → 原本的 session；其他 AI 程式 → Win+H 那條路；其他程式 → 不動作（只響一聲）。"""
        try:
            hwnd, exe = vt.foreground()
            way, why = vt.detect(hwnd, exe)
        except Exception:
            return vt.ROUTE_NONE, {"why": "判斷不出前景是哪個程式"}
        return way, {"hwnd": hwnd, "exe": exe, "why": why}

    def trigger(src):
        log(f"[收到觸發：{src}]")
        if state["mode"] == "sending":
            log("  （處理中，這次按鍵不理會）")
            return
        if state["mode"] == "idle":
            state["mode"] = "rec"
            way, ctx = pick_route()
            if way == vt.ROUTE_WINH:
                threading.Thread(target=winh_session, args=(ctx,), daemon=True).start()
            elif way == vt.ROUTE_NONE:
                # 不是 Claude 也不是 AI 程式（記事本、Word…）：不按任何鍵，只響一聲低音提示
                state["mode"] = "idle"
                beep(330, 200)
                log(f"  （{ctx['why']}：這裡不自動送出，沒有按任何鍵）")
            else:
                threading.Thread(target=session, daemon=True).start()
        else:
            state["force"] = True

    def idle_tracker():
        while True:
            if state["mode"] == "idle":
                meter.history.append(meter.level)
            time.sleep(0.05)

    # 低階鍵盤鉤子：單按右 Ctrl（中間沒按別的鍵）才觸發；錄音中按 Esc ＝ 取消
    rc = {"down": False, "other": False, "caps": False}

    def hook(nCode, wParam, lParam):
        if nCode == 0:
            kb = ctypes.cast(lParam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
            injected = bool(kb.flags & LLKHF_INJECTED)
            if not injected or DRY:
                vk = kb.vkCode
                # Caps Lock（沒按 Shift 時）＝觸發鍵，並吃掉這個鍵、不切換大小寫；Shift+Caps Lock 照常切大小寫
                if vk == VK_CAPITAL:
                    shift = user32.GetAsyncKeyState(VK_SHIFT) & 0x8000
                    if wParam in (WM_KEYDOWN, WM_SYSKEYDOWN):
                        if not shift or rc["caps"]:
                            rc["caps"] = True
                            return 1
                    elif wParam in (WM_KEYUP, WM_SYSKEYUP) and rc["caps"]:
                        rc["caps"] = False
                        threading.Thread(target=trigger, args=("Caps Lock",), daemon=True).start()
                        return 1
                if wParam in (WM_KEYDOWN, WM_SYSKEYDOWN):
                    if vk == VK_RCONTROL:
                        if not rc["down"]:
                            rc["down"], rc["other"] = True, False
                    else:
                        if rc["down"]:
                            rc["other"] = True
                        if vk == VK_ESCAPE and state["mode"] == "rec":
                            state["cancel"] = True  # Esc 本身會傳給 Claude，由它取消錄音
                elif wParam in (WM_KEYUP, WM_SYSKEYUP) and vk == VK_RCONTROL:
                    if rc["down"] and not rc["other"]:
                        threading.Thread(target=trigger, args=("右 Ctrl",), daemon=True).start()
                    rc["down"] = False
        return user32.CallNextHookEx(None, nCode, wParam, lParam)

    hook_proc = HOOKPROC(hook)
    hhook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, hook_proc, kernel32.GetModuleHandleW(None), 0)

    threading.Thread(target=idle_tracker, daemon=True).start()
    print(__doc__.split("流程：")[1].split("關閉：")[0].strip())
    log(f"\n啟動｜Caps Lock／右 Ctrl：{'可用' if hhook else '失敗'}｜Fn+F9：{'可用' if f9_ok else '被占用'}"
        f"｜停頓 {args.silence} 秒｜簡轉繁：{'開' if cc else '關'}{'｜測試模式' if DRY else ''}")
    log("其他 AI 程式（ChatGPT、Gemini 網頁版…）：改用 Windows 語音輸入（Win+H）"
        + ("｜試用：不按 Enter" if NO_ENTER else ""))
    log("待命中：按 Caps Lock（或 Fn+F9）開始說話")
    tray = Tray(on_stop=lambda: kernel32.SetEvent(stop_event))
    if tray.add():
        TRAY["obj"] = tray
        log("工作列圖示：已顯示（綠＝開啟、紅＝錄音中）")
    else:
        log("工作列圖示：顯示失敗")
    set_status("idle")
    if hhook:
        kernel32.Beep(880, 120); kernel32.Beep(1175, 180)  # 兩聲高音＝準備好

    msg = wt.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
        if msg.message == WM_HOTKEY and msg.wParam == 1:
            threading.Thread(target=trigger, args=("F9",), daemon=True).start()
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))


if __name__ == "__main__":
    main()
