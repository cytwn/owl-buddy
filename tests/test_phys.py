"""phys_to_logical：Win32 實體座標換 Qt 邏輯座標（12-04 依筆電回報補）。

筆電 12-03 實測：螢幕 1920×1080、縮放 125%，Claude 最大化時 GetWindowRect=(-9,-9,1929,1029)，
拿右下角 1921 去換算會落在螢幕外 → 舊版原封不動傳回實體座標 → 貓頭鷹被放到螢幕外。
用法：python tests/test_phys.py
"""
import os
import sys
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
sys.stdout.reconfigure(encoding="utf-8")

from PySide6.QtCore import QRect  # noqa: E402

import owl_ui as ui  # noqa: E402


class FakeScreen:
    def __init__(self, x, y, w, h, dpr):
        self._g, self._dpr = QRect(x, y, w, h), dpr

    def geometry(self):
        return self._g

    def devicePixelRatio(self):
        return self._dpr


def run(screens, cases):
    ui.QGuiApplication.screens = staticmethod(lambda: screens)
    bad = []
    for (x, y), (lx, ly) in cases:
        p = ui.phys_to_logical(x, y)
        if abs(p.x() - lx) > 1 or abs(p.y() - ly) > 1:
            bad.append(f"({x},{y}) → ({p.x()},{p.y()})，應為約 ({lx},{ly})")
    return bad


bad = []
# 筆電：單螢幕 1920×1080 實體、125%（Qt 邏輯 1536×864）
laptop = [FakeScreen(0, 0, 1536, 864, 1.25)]
bad += run(laptop, [
    ((960, 540), (768, 432)),        # 螢幕中間
    ((1921, 1021), (1535, 816)),     # 最大化邊框超出右邊 1 像素 → 拉回螢幕內
    ((-9, -9), (0, 0)),              # 超出左上
    ((2500, 1500), (1535, 863)),     # 遠在螢幕外也要拉回來
])
# 桌機：100%，主螢幕 (0,0) 加左邊一個螢幕（座標為負）
desk = [FakeScreen(0, 0, 1920, 1080, 1.0), FakeScreen(-1920, 0, 1920, 1080, 1.0)]
bad += run(desk, [
    ((100, 100), (100, 100)),
    ((-500, 300), (-500, 300)),      # 左螢幕照原樣
    ((1925, 500), (1919, 500)),      # 超出主螢幕右邊 → 拉回
])
print("全部通過（7 項）" if not bad else "有問題：\n" + "\n".join(bad))
sys.exit(0 if not bad else 1)
