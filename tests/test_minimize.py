"""貓頭鷹被最小化時要自己還原（2026-12-07 桌機回報）。

桌機實測：螢幕保護之後，貓頭鷹本體被縮成 160×28 的一條（Windows 最小化視窗在 100% 縮放的尺寸），
一直沒恢復，要重開才好。OwlApp.update_visibility 每次顯示時呼叫 restore_if_minimized。

這支測試開一個和貓頭鷹同樣旗標的真視窗（完全透明，畫面上看不到；不動滑鼠鍵盤），
讓 Windows 真的把它最小化，再驗證：
  1. 抓得到「被最小化」；2. 還原後回到原本大小；3. 沒有搶走前景視窗；4. 沒最小化時什麼都不做。
用法：python tests/test_minimize.py（要在 Windows 桌面上跑，不能用 offscreen）
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
sys.stdout.reconfigure(encoding="utf-8")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

import owl_ui as ui  # noqa: E402
import owl_win32 as w32  # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)
fails = []
n = 0


def check(name, ok):
    global n
    n += 1
    print(("  ✓ " if ok else "  ✗ ") + name)
    if not ok:
        fails.append(name)


def pump(sec=0.3):
    end = time.time() + sec
    while time.time() < end:
        app.processEvents()
        time.sleep(0.02)


w = QWidget(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool | Qt.WindowType.NoDropShadowWindowHint
            | Qt.WindowType.WindowDoesNotAcceptFocus)
w.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
w.setWindowOpacity(0.0)          # 完全透明：使用者看不到這個測試視窗
w.setFixedSize(168, 169)
w.move(-4000, -4000)
w.show()
pump()
hwnd = int(w.winId())


class FakeApp:                   # restore_if_minimized 只用到 self.owl
    owl = w


restore = ui.OwlApp.restore_if_minimized

check("一開始沒有最小化", not w32.is_minimized(hwnd))
check("沒最小化時不做事", restore(FakeApp()) is False)

w32.user32.ShowWindow(hwnd, 6)   # SW_MINIMIZE：模擬被 Windows 縮掉
pump()
check("Windows 真的把它最小化了", w32.is_minimized(hwnd))

fg_before = w32.user32.GetForegroundWindow()   # 最小化本身會讓 Windows 換前景，所以在還原前一刻才記
check("抓到最小化並還原", restore(FakeApp()) is True)
pump()
check("還原後不再是最小化", not w32.is_minimized(hwnd) and not w.isMinimized())
check(f"還原後回到 168×169（實際 {w.width()}×{w.height()}）", (w.width(), w.height()) == (168, 169))
check("還原後仍是可見", w.isVisible())
check("沒有搶走前景視窗", w32.user32.GetForegroundWindow() == fg_before)
check("再叫一次不做事", restore(FakeApp()) is False)

w.close()
print(f"{n} 項檢查")
if fails:
    print("失敗：", fails)
    sys.exit(1)
print("全部通過")
