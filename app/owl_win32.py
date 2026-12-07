"""Windows 小工具：找 Claude 視窗、看誰在最前面、電腦閒置多久、只准開一隻貓頭鷹。"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import time
from dataclasses import dataclass

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
user32.EnumWindows.argtypes = [WNDENUMPROC, wt.LPARAM]
user32.IsWindowVisible.argtypes = [wt.HWND]
user32.IsIconic.argtypes = [wt.HWND]
user32.GetWindowTextLengthW.argtypes = [wt.HWND]
user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
user32.GetForegroundWindow.restype = wt.HWND
user32.GetAncestor.argtypes = [wt.HWND, wt.UINT]
user32.GetAncestor.restype = wt.HWND
user32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
kernel32.OpenProcess.restype = wt.HANDLE
kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
kernel32.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]
kernel32.GetProcessTimes.argtypes = [wt.HANDLE] + [ctypes.POINTER(wt.FILETIME)] * 4
kernel32.CloseHandle.argtypes = [wt.HANDLE]
kernel32.CreateMutexW.restype = wt.HANDLE
kernel32.CreateMutexW.argtypes = [wt.LPVOID, wt.BOOL, wt.LPCWSTR]
kernel32.OpenMutexW.restype = wt.HANDLE
kernel32.OpenMutexW.argtypes = [wt.DWORD, wt.BOOL, wt.LPCWSTR]
kernel32.GetTickCount64.restype = ctypes.c_ulonglong

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
SYNCHRONIZE = 0x00100000
GA_ROOTOWNER = 3
ERROR_ALREADY_EXISTS = 183

CLAUDE_EXE = "claude.exe"
OWL_MUTEX = "Local\\ClaudeOwlMutex"
VOICE_MUTEX = "Local\\ClaudeVoiceAutosendMutex"


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("dwTime", wt.DWORD)]


def _exe_of_pid(pid: int) -> str:
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        n = wt.DWORD(len(buf))
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
            return os.path.basename(buf.value).lower()
        return ""
    finally:
        kernel32.CloseHandle(h)


def _pid_of(hwnd) -> int:
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


@dataclass
class ClaudeWindow:
    hwnd: int
    pid: int
    rect: tuple[int, int, int, int]    # 實體像素（left, top, right, bottom）
    minimized: bool


def find_claude() -> ClaudeWindow | None:
    """找 Claude 桌機版的主視窗：claude.exe 的可見頂層視窗（Electron），取面積最大的那個。"""
    found: list[ClaudeWindow] = []
    exe_cache: dict[int, str] = {}

    @WNDENUMPROC
    def cb(hwnd, _lp):
        if not user32.IsWindowVisible(hwnd):
            return True
        cls = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, cls, 64)
        if cls.value != "Chrome_WidgetWin_1":
            return True
        if user32.GetWindowTextLengthW(hwnd) == 0:
            return True
        pid = _pid_of(hwnd)
        exe = exe_cache.setdefault(pid, _exe_of_pid(pid))
        if exe != CLAUDE_EXE:
            return True
        r = wt.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(r))
        found.append(ClaudeWindow(int(hwnd), pid, (r.left, r.top, r.right, r.bottom), bool(user32.IsIconic(hwnd))))
        return True

    user32.EnumWindows(cb, 0)
    if not found:
        return None
    return max(found, key=lambda w: (not w.minimized, (w.rect[2] - w.rect[0]) * (w.rect[3] - w.rect[1])))


user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
SW_SHOWNOACTIVATE = 4   # 從最小化還原成原本大小與位置，但不搶前景


def is_minimized(hwnd: int) -> bool:
    return bool(hwnd) and bool(user32.IsIconic(hwnd))


def restore_no_activate(hwnd: int) -> None:
    """被最小化的視窗還原（Windows 把最小化視窗縮成 160×28 的一條，100% 縮放時）。"""
    if hwnd:
        user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)


def foreground_pid() -> int:
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return 0
    root = user32.GetAncestor(hwnd, GA_ROOTOWNER) or hwnd
    return _pid_of(root)


def exe_of_pid(pid: int) -> str:
    return _exe_of_pid(pid) if pid else ""


def process_started_at(pid: int) -> float | None:
    """程序啟動時間（epoch 秒）。"""
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return None
    try:
        c, e, k, u = wt.FILETIME(), wt.FILETIME(), wt.FILETIME(), wt.FILETIME()
        if not kernel32.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(e), ctypes.byref(k), ctypes.byref(u)):
            return None
        ticks = (c.dwHighDateTime << 32) | c.dwLowDateTime     # 1601-01-01 起、每 100 奈秒
        return ticks / 1e7 - 11644473600
    finally:
        kernel32.CloseHandle(h)


def idle_seconds() -> float:
    """鍵盤和滑鼠多久沒動了。"""
    li = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
    if not user32.GetLastInputInfo(ctypes.byref(li)):
        return 0.0
    now32 = kernel32.GetTickCount64() & 0xFFFFFFFF
    return ((now32 - li.dwTime) & 0xFFFFFFFF) / 1000.0


_held = []


def single_instance(name: str = OWL_MUTEX) -> bool:
    """搶到具名鎖就回 True；已經有一隻在跑就回 False。鎖跟著程式結束自動放掉。"""
    h = kernel32.CreateMutexW(None, False, name)
    already = ctypes.get_last_error() == ERROR_ALREADY_EXISTS
    if h:
        _held.append(h)
    return bool(h) and not already


def mutex_exists(name: str) -> bool:
    h = kernel32.OpenMutexW(SYNCHRONIZE, False, name)
    if h:
        kernel32.CloseHandle(h)
        return True
    return False


if __name__ == "__main__":   # 手動檢查用：python owl_win32.py
    w = find_claude()
    print("Claude 視窗：", w)
    if w:
        t = process_started_at(w.pid)
        print("Claude 啟動時間：", time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t)) if t else None)
    print("前景程式：", exe_of_pid(foreground_pid()))
    print("閒置秒數：", round(idle_seconds(), 1))
    print("語音工具在跑：", mutex_exists(VOICE_MUTEX))
