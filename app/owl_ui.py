"""貓頭鷹的畫面與控制器：本體（平台徽章、電池、腳下字、快捷鈕、縮放把手、靠邊收合）、飛行動畫、語音工具開關、
系統匣圖示，以及把提醒卡、選單、小儀表板、計時器、設定頁串起來的 OwlApp。
外觀與行為照 Chrome 擴充功能 NightOwl（畫面零件在 owl_widgets.py；設定頁沿用擴充功能原網頁，見 owl_web.py）。"""
from __future__ import annotations

import array
import logging
import math
import os
import random
import re
import subprocess
import sys
import threading
import time
import wave
import webbrowser
import winsound
from dataclasses import dataclass
from pathlib import Path

from PIL import Image
from PySide6.QtCore import (QEasingCurve, QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer,
                            QVariantAnimation, Signal)
from PySide6.QtGui import QCursor, QGuiApplication, QIcon, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QWidget

import owl_core as core
import owl_ext as ext
import owl_flight as flight
import owl_widgets as ui
import owl_win32 as w32

log = logging.getLogger("owl")

try:                                    # 設定頁（沿用擴充功能網頁）：載入失敗時貓頭鷹照樣跑，只是設定頁打不開
    import owl_web as web
except Exception:                       # noqa: BLE001
    web = None
    log.exception("owl_web 載入失敗")

APP_DIR = Path(__file__).resolve().parent
ROOT = APP_DIR.parent
OWL_DIR = ROOT / "assets" / "owl" / "final"
HOOT_WAV = ROOT / "assets" / "sounds" / "trial" / "A_clear_bright.wav"
HOOT_SECS = 1.6         # 叫聲長度（上面那個檔 1.55 秒）：叫的時候換成張嘴圖這麼久，叫完才起飛
HOOT_CACHE = core.DATA_DIR / "sound_cache"   # 依音量縮小過的叫聲（winsound 不能調音量）
VOICE_DIR = ROOT / "voice"
ICON_FILE = APP_DIR / "claude_owl.ico"
_VT = []                # 載入過的 voice_targets（載入失敗存 None）
# 只讓貓頭鷹出現、不走語音自動送出的 AI 程式（編輯器類：游標可能在程式碼裡，自動按 Enter 會改到程式）
SHOW_ONLY_AI_EXES = frozenset({"antigravity.exe"})


def _voice_targets():
    """借用語音工具的「哪些是 AI 程式」判斷（voice/voice_targets.py，只讀查詢、不碰麥克風）。
    找不到或載入失敗回傳 None：貓頭鷹照舊只在 Claude 在前面時出現。"""
    if not _VT:
        try:
            import importlib.util
            spec = importlib.util.spec_from_file_location("voice_targets", VOICE_DIR / "voice_targets.py")
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            _VT.append(mod)
        except Exception:      # noqa: BLE001
            log.exception("voice_targets 載入失敗：AI 程式在前面時不會自動顯示")
            _VT.append(None)
    return _VT[0]

OWL_SIZE = 130          # 貓頭鷹本體邊長預設（邏輯像素；設定 owlSize 可改 72–260）
SIZE_MIN, SIZE_MAX = 72, 260
DOCK_EDGE = 48          # 靠邊收合：本體離螢幕左右邊 48 像素以內
DOCK_IDLE = 2.5         # 2.5 秒沒碰它
DOCK_SHIFT = 0.52       # 往外藏 52%
DOCK_ALPHA = 0.42       # 變半透明
DOCK_ANIM_MS = 280
HOVER_HIDE_MS = 220     # 滑鼠離開 220 毫秒後才收起小儀表板（來得及移進去按「更新」）
PLATFORM = "claude"     # 桌面版只讀得到 Claude 的用量
# 飛行圖的對齊點、放大倍數放在 owl_flight.py（畫面和離線預覽共用同一份）


# ---------------------------------------------------------------- 圖

class Art:
    """載入並快取各姿勢、各顏色、各尺寸的圖（用 Lanczos 縮小，邊緣比 Qt 內建的清楚）。"""

    def __init__(self):
        self._src: dict[tuple, Image.Image] = {}
        self._cache: dict[tuple, QPixmap] = {}

    def get(self, pose: str, color: str, size: float, dpr: float = 1.0, mirror: bool = False) -> QPixmap:
        px = max(8, int(round(size * dpr)))
        key = (pose, color, px, mirror)
        pm = self._cache.get(key)
        if pm is None:
            src = self._src.get((pose, color))
            if src is None:
                path = OWL_DIR / f"{pose}_{color}.png"
                if not path.exists():
                    path = OWL_DIR / f"{pose}_navy.png"
                src = Image.open(path).convert("RGBA")
                self._src[(pose, color)] = src
            im = src.resize((px, px), Image.LANCZOS)
            if mirror:
                im = im.transpose(Image.FLIP_LEFT_RIGHT)
            qi = QImage(im.tobytes("raw", "RGBA"), px, px, 4 * px, QImage.Format.Format_RGBA8888).copy()
            pm = QPixmap.fromImage(qi)
            if len(self._cache) > 120:
                self._cache.clear()
            self._cache[key] = pm
        pm.setDevicePixelRatio(px / size)
        return pm


# ---------------------------------------------------------------- 聲音

def hoot_file(volume: float) -> Path:
    """依音量（0–1）回傳要播的叫聲檔：100% 用原檔，其他音量把 16-bit 樣本等比縮小後存一份快取。"""
    v = max(0.0, min(1.0, float(volume)))
    if v >= 0.995:
        return HOOT_WAV
    out = HOOT_CACHE / f"hoot_{int(round(v * 100)):03d}.wav"
    if out.exists():
        return out
    try:
        with wave.open(str(HOOT_WAV), "rb") as r:
            params = r.getparams()
            frames = r.readframes(r.getnframes())
        if params.sampwidth != 2:
            return HOOT_WAV
        a = array.array("h")
        a.frombytes(frames)
        if sys.byteorder != "little":
            a.byteswap()
        a = array.array("h", (int(x * v) for x in a))
        if sys.byteorder != "little":
            a.byteswap()
        HOOT_CACHE.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(".tmp")
        with wave.open(str(tmp), "wb") as w:
            w.setparams(params)
            w.writeframes(a.tobytes())
        os.replace(tmp, out)
        return out
    except (OSError, wave.Error, EOFError) as e:
        log.warning("調整叫聲音量失敗：%s", e)
        return HOOT_WAV


def play_hoot(volume: float = 1.0) -> None:
    try:
        if volume <= 0.005:
            return
        winsound.PlaySound(str(hoot_file(volume)), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
    except RuntimeError as e:
        log.warning("叫聲播放失敗：%s", e)


# ---------------------------------------------------------------- 本體

@dataclass
class OwlView:
    color: str = "navy"             # 本週顏色
    halo: bool = False              # 本週 >95%：閃動光環
    pose: str = "01_idle"
    five_left: float | None = None  # 5 小時剩幾 %（None＝還沒讀到）
    voice: str = "off"              # 說完話自動送出：off／missing／idle／rec／busy（顯示在徽章上）
    label: str = "開 00:00"
    muted: bool = False             # 靜音：右側快捷鈕變紅


class OwlWidget(QWidget):
    """桌面上那隻貓頭鷹：透明、浮在最上層、可拖曳；點一下出現選單，滑鼠移上去看小儀表板。
    右上兩顆快捷鈕（螢幕保護、靜音）、左上一顆（說完話自動送出）、右下縮放把手（滑過才出現），靠螢幕邊會自動半透明收進去。
    base＝本體左上角（螢幕邏輯座標，存檔用這個）；視窗比本體大一圈，留給光環、腳下字、快捷鈕。"""
    clicked = Signal(QPoint)
    moved = Signal()
    hover = Signal(bool)
    quick = Signal(str)          # "ss"＝螢幕保護、"mute"＝靜音、"mic"＝說完話自動送出
    resized = Signal(int)        # 縮放把手放開：新尺寸

    def __init__(self, art: Art, S: int = OWL_SIZE):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool | Qt.WindowType.NoDropShadowWindowHint
                         | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self.setWindowTitle("貓頭鷹小夥伴")
        self.art = art
        self.S = max(SIZE_MIN, min(SIZE_MAX, int(S)))
        self.view = OwlView()
        self.base = QPoint(0, 0)
        self.dock_dx, self.dock_alpha = 0.0, 1.0
        self.dock_target = (0.0, 1.0)
        self._dock_anim: QVariantAnimation | None = None
        self.dragging = False
        self.resizing = False
        self.hovered = False
        self.part = ""
        self._press: QPoint | None = None
        self._press_part = ""
        self._offset = QPoint()
        self._S0 = self.S
        self._foot_w = 0
        self._t0 = time.monotonic()
        self._blink_until = 0.0
        self._next_blink = time.monotonic() + random.uniform(4, 8)
        self._layout()

    # ---- 尺寸與位置
    def _layout(self) -> None:
        S = self.S
        self._foot_w = max(self._foot_w, ui.foot_size(S, self.view.label).width())
        self.PAD_X = int(max(16, math.ceil((self._foot_w - S) / 2) + 4, math.ceil(0.045 * S) + 3,
                             math.ceil(ui.battery_right(S) - S) + 2, 12))
        self.PAD_T = int(max(8, math.ceil(0.045 * S) + 3))
        self.PAD_B = int(max(ui.foot_size(S, "Ag").height() + 6, 30))
        self.setFixedSize(S + 2 * self.PAD_X, self.PAD_T + S + self.PAD_B)
        self._place()

    def _place(self) -> None:
        self.move(self.base.x() - self.PAD_X + int(round(self.dock_dx)), self.base.y() - self.PAD_T)

    def set_base(self, p: QPoint) -> None:
        self.base = QPoint(p)
        self._place()

    def body_rect(self) -> QRect:
        """本體在螢幕上的位置（含靠邊收合的位移）。"""
        return QRect(self.base + QPoint(int(round(self.dock_dx)), 0), QSize(self.S, self.S))

    def set_size(self, S: int) -> None:
        S = max(SIZE_MIN, min(SIZE_MAX, int(S)))
        if S == self.S:
            return
        self.S = S
        self._foot_w = 0
        self._layout()
        self.update()

    def set_view(self, v: OwlView) -> None:
        self.view = v
        if ui.foot_size(self.S, v.label).width() > self._foot_w:
            self._layout()
        self.update()

    def anim_time(self) -> float:
        return time.monotonic() - self._t0

    # ---- 靠邊收合
    def set_dock(self, dx: float, alpha: float, animate: bool = True) -> None:
        if abs(dx - self.dock_target[0]) < 0.5 and abs(alpha - self.dock_target[1]) < 0.01:
            return
        self.dock_target = (dx, alpha)
        if self._dock_anim is not None:
            self._dock_anim.stop()
            self._dock_anim = None
        if not animate:
            self.dock_dx, self.dock_alpha = dx, alpha
            self._place()
            self.update()
            return
        x0, a0 = self.dock_dx, self.dock_alpha
        a = QVariantAnimation(self)
        a.setStartValue(0.0)
        a.setEndValue(1.0)
        a.setDuration(DOCK_ANIM_MS)
        a.setEasingCurve(QEasingCurve.Type.OutCubic)

        def step(k):
            k = float(k)
            self.dock_dx = x0 + (dx - x0) * k
            self.dock_alpha = a0 + (alpha - a0) * k
            self._place()
            self.update()
        a.valueChanged.connect(step)
        self._dock_anim = a
        a.start()

    @property
    def docked(self) -> bool:
        return abs(self.dock_target[0]) > 0.5

    # ---- 畫
    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
                         | QPainter.RenderHint.TextAntialiasing)
        v, S, t = self.view, self.S, self.anim_time()
        now = time.monotonic()
        pose = v.pose
        if pose == "01_idle":
            if now >= self._next_blink:
                self._blink_until = now + 0.16
                self._next_blink = now + random.uniform(4, 8)
            if now < self._blink_until:
                pose = "09_blink"
        p.translate(self.PAD_X, self.PAD_T)
        p.setOpacity(self.dock_alpha)
        if v.halo:
            ui.halo(p, S, t)
        p.setOpacity(self.dock_alpha)
        p.drawPixmap(0, 0, self.art.get(pose, v.color, S, self.devicePixelRatioF()))
        meta = ext.PLATFORMS[PLATFORM]
        ui.badge(p, S, meta["short"], meta["color"], v.voice, t)
        ui.battery(p, S, v.five_left, t)
        p.setOpacity(self.dock_alpha)
        ui.foot(p, S / 2, S + 2, S, v.label)
        if not (self.dragging or self.resizing):
            op = 1.0 if self.hovered else (0.35 if self.docked else 0.84)
            r = ui.quick_rects(S)
            ui.quick_button(p, r["ss"], "screensaver", hovered=self.part == "ss", opacity=op)
            ui.quick_button(p, r["mute"], "volumeOff" if v.muted else "volumeOn", hovered=self.part == "mute",
                            muted=v.muted, opacity=op)
            if v.voice != "missing":     # 沒裝語音工具就不顯示
                on = v.voice in ("idle", "rec", "busy")
                ui.quick_button(p, r["mic"], "mic" if on else "micOff", hovered=self.part == "mic", on=on, opacity=op)
        if self.hovered or self.resizing:
            ui.resize_handle(p, ui.quick_rects(S)["resize"], self.part == "resize" or self.resizing, 0.92)
        if self.resizing:
            ui.size_tip(p, S, S + 6, S)
        p.end()

    # ---- 滑鼠
    def _part_at(self, pos: QPointF) -> str:
        x, y = pos.x() - self.PAD_X, pos.y() - self.PAD_T
        r = ui.quick_rects(self.S)
        for k in ("resize", "ss", "mute", "mic"):
            if k == "resize" and not self.hovered:
                continue
            if k == "mic" and self.view.voice == "missing":
                continue
            if r[k].adjusted(-2, -2, 2, 2).contains(QPointF(x, y)):
                return k
        return ""

    def _set_part(self, part: str) -> None:
        if part != self.part:
            self.part = part
            self.setCursor(Qt.CursorShape.SizeFDiagCursor if part == "resize" else
                           Qt.CursorShape.PointingHandCursor if part else Qt.CursorShape.ArrowCursor)
            self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._press = e.globalPosition().toPoint()
            self._press_part = self._part_at(e.position())
            self._offset = self._press - self.base
            self.dragging = False
            if self._press_part == "resize":
                self.resizing = True
                self._S0 = self.S
                self.hover.emit(False)
                self.update()
        elif e.button() == Qt.MouseButton.RightButton:
            self.clicked.emit(e.globalPosition().toPoint())

    def mouseMoveEvent(self, e):
        if self._press is None:
            self._set_part(self._part_at(e.position()))
            return
        g = e.globalPosition().toPoint()
        if self.resizing:
            d = g - self._press
            n = int(round((self._S0 + (d.x() + d.y()) / 2) / 2)) * 2       # 以 2 像素為單位（同擴充功能）
            self.set_size(n)
            return
        if self._press_part in ("ss", "mute", "mic"):
            return
        if not self.dragging and (g - self._press).manhattanLength() > 4:
            self.dragging = True
            self.hover.emit(False)
            self.update()
        if self.dragging:
            self.base = g - self._offset
            self._place()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton or self._press is None:
            return
        part, was_drag, was_resize = self._press_part, self.dragging, self.resizing
        self._press, self._press_part = None, ""
        self.dragging = self.resizing = False
        self.update()
        if was_resize:
            self.resized.emit(self.S)
        elif was_drag:
            self.moved.emit()
        elif part in ("ss", "mute", "mic"):
            if self._part_at(e.position()) == part:
                self.quick.emit(part)
        else:
            self.clicked.emit(e.globalPosition().toPoint())

    def enterEvent(self, _e):
        self.hovered = True
        if not self.dragging:
            self.hover.emit(True)
        self.update()

    def leaveEvent(self, _e):
        self.hovered = False
        self._set_part("")
        if not self.resizing:
            self.hover.emit(False)
        self.update()


# ---------------------------------------------------------------- 飛行（另一個透明視窗，不擋滑鼠）

class Flyer(QWidget):
    """飛行中的貓頭鷹：一個跟著眼睛位置移動的透明小視窗；每一格向 owl_flight 要「這一格長什麼樣」。"""
    TIME_SCALE = 1.0          # 測試時調快（scene_smoke 用 20）

    def __init__(self, art: Art):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool | Qt.WindowType.WindowTransparentForInput
                         | Qt.WindowType.WindowDoesNotAcceptFocus | Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.art = art
        self.color = "navy"
        self.rng = random.Random()
        self.flight: flight.Flight | None = None
        self.frame: flight.Frame | None = None
        self.last_route: str | None = None
        self.rest_pose, self.rest_size = flight.SIT, float(OWL_SIZE)   # 停在中間時的姿勢（飛回家從這裡起飛）
        self.extra_scale, self.extra_tilt = 1.0, 0.0                 # 停在中間時打哈欠、抖鬧鐘
        self._idle: tuple[str, float] | None = None
        self._on_land = None
        self._pm: dict[str, list[tuple[float, QPixmap]]] = {}
        self._gen = 0
        self._last = 0.0
        self._ox = self._oy = 0.0
        self.box = 420
        self.setFixedSize(self.box, self.box)
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.setInterval(15)
        self.timer.timeout.connect(self._tick)

    # ---- 開始一次飛行
    def stop(self):
        self.timer.stop()
        self.flight = None
        self._idle = None
        self._on_land = None

    def _prepare_art(self, fl: flight.Flight):
        """飛之前先把會用到的圖準備好（每個姿勢準備幾個停留時的尺寸），飛的時候只縮放、不再重新產生圖。"""
        k = fl.k_fly
        rests = {fl.sit, fl.start_size, fl.end_size}
        need: dict[str, set[float]] = {}
        for pose, s in ((flight.SIT, fl.sit), (flight.BLINK, fl.sit), (fl.start_pose, fl.start_size),
                        (fl.start_pose, fl.sit), (fl.end_pose, fl.end_size), (fl.end_pose, fl.sit)):
            need.setdefault(pose, set()).add(s)
        for pose in flight.FLY_POSES:
            need[pose] = {r * k * flight.FLY_FIX[pose] for r in rests}
        dpr = self.devicePixelRatioF()
        self._pm = {pose: sorted((s, self.art.get(pose, self.color, s, dpr)) for s in sizes)
                    for pose, sizes in need.items()}
        biggest = max(s for sizes in need.values() for s in sizes)
        self.box = int(biggest * 1.07 * 1.95) + 24      # 轉彎傾斜、打哈欠放大都還在視窗裡
        self.setFixedSize(self.box, self.box)

    def _pix(self, pose: str, size: float) -> QPixmap:
        options = self._pm.get(pose)
        if not options:
            options = [(size, self.art.get(pose, self.color, size, self.devicePixelRatioF()))]
            self._pm[pose] = options
        for s, pm in options:              # 用不小於需要尺寸的最小那張：停下來時剛好 1:1，最清楚
            if s >= size - 0.5:
                return pm
        return options[-1][1]

    def _start(self, fl: flight.Flight, color: str, on_land):
        self.stop()
        self._gen += 1
        self.color = color
        self.flight = fl
        self._on_land = on_land
        self.extra_scale, self.extra_tilt = 1.0, 0.0
        self._prepare_art(fl)
        self.frame = fl.step(0.0)           # 第一格＝原本那隻的樣子，接手時看不出換了視窗
        self._place()
        self.show()
        self.raise_()
        self.repaint()
        self._last = time.monotonic()
        self.timer.start()

    def _place(self):
        f = self.frame
        left, top = math.floor(f.x - self.box / 2), math.floor(f.y - self.box / 2)
        self._ox, self._oy = f.x - left, f.y - top          # 小數部分留給畫圖，移動才會順
        if self.x() != left or self.y() != top:
            self.move(left, top)

    def _tick(self):
        now = time.monotonic()
        dt = min(0.05, now - self._last) * self.TIME_SCALE
        self._last = now
        if self._idle:
            self._idle_step(now)
            return
        fl = self.flight
        if fl is None:
            self.timer.stop()
            return
        k = min(1.0, dt / 0.1)              # 剛從中間起飛：哈欠、抖動慢慢收掉
        self.extra_scale += (1.0 - self.extra_scale) * k
        self.extra_tilt += (0.0 - self.extra_tilt) * k
        self.frame = fl.step(dt)
        self._place()
        self.update()
        if self.frame.done:
            self.flight = None
            cb, self._on_land = self._on_land, None
            if cb:
                cb()

    def _idle_step(self, now: float):
        kind, t0 = self._idle
        t = (now - t0) * self.TIME_SCALE
        if kind == "yawn":                  # 打哈欠：慢慢放大縮小
            v = (t / 2.4) % 1.0
            self.extra_scale = 1.0 + 0.07 * math.sin(math.pi * (0.5 - 0.5 * math.cos(math.pi * v)))
        elif kind == "wiggle":              # 鬧鐘響：左右抖
            v = (t / 1.6) % 1.0
            self.extra_tilt = 7 * math.sin(v * 2 * math.pi * 8) * (1 - v) if v < 0.6 else 0.0
        self.update()

    def _land_and_hide(self, on_done):
        def done():
            gen = self._gen                 # 降落這一刻是第幾次飛行（80 毫秒內又起飛就不收）
            on_done()                       # 先讓本體出現，再收起飛行視窗，中間不會空一格
            QTimer.singleShot(80, lambda: self._hide_if(gen))
        return done

    def _hide_if(self, gen: int):
        if gen == self._gen and self.flight is None and self._idle is None:
            self.timer.stop()
            self.hide()

    # ---- 畫
    def paintEvent(self, _e):
        f = self.frame
        if f is None:
            return
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        size0, _ax0, ay0, _m = flight.placement(f.layers[0], f.mirror)
        sx, sy = f.sx * self.extra_scale, f.sy * self.extra_scale
        foot = (1 - ay0) * size0            # 眼睛到腳底：蹲、壓扁、打哈欠時腳底不動
        p.translate(self._ox, self._oy + (1 - sy) * foot)
        p.rotate(f.tilt + self.extra_tilt)
        for layer in f.layers:
            if layer.alpha <= 0.003:
                continue
            size, ax, ay, mirror = flight.placement(layer, f.mirror)
            pm = self._pix(layer.pose, size)
            p.save()
            p.scale(-sx if mirror else sx, sy)
            p.setOpacity(min(1.0, layer.alpha))
            p.drawPixmap(QRectF(-ax * size, -ay * size, size, size), pm, QRectF(pm.rect()))
            p.restore()
        p.end()

    # ---- 三種飛法
    @staticmethod
    def _area(area: QRect) -> tuple[float, float, float, float]:
        return (area.left(), area.top(), area.left() + area.width(), area.top() + area.height())

    def fly_loop(self, start: QPointF, area: QRect, color: str, size: float, on_done,
                 pose: str = flight.SIT, route: str | None = None) -> str:
        """從貓頭鷹的位置起飛，隨機挑一種路線飛一趟（不跟上一次一樣），再飛回原位降落。"""
        kind = route or flight.pick_route(self.rng, self.last_route)
        self.last_route = kind
        a = self._area(area)
        legs = flight.plan_route(kind, a, (start.x(), start.y()), self.rng)
        fl = flight.Flight(legs, self.rng, sit_size=size, fly_size=size * flight.FLY_SCALE,
                           start_pose=pose, end_pose=pose, area=a)
        self._start(fl, color, self._land_and_hide(on_done))
        return kind

    def hop_to(self, start: QPointF, end: QPointF, pose: str, color: str, size_from: float, size_to: float,
               on_done, wiggle: bool = False, yawn: bool = False, start_pose: str = flight.SIT):
        """沿弧線飛到畫面中間，落地時換成提醒用的大圖（睡覺、定時提醒）；到了以後打哈欠或抖動鬧鐘。"""
        legs = flight.hop_legs((start.x(), start.y()), (end.x(), end.y()))
        fl = flight.Flight(legs, self.rng, sit_size=size_from, fly_size=size_from * flight.FLY_SCALE,
                           start_pose=start_pose, end_pose=pose, end_size=size_to,
                           cruise=flight.V_MAX, land_time=0.8)
        self.rest_pose, self.rest_size = pose, float(size_to)

        def arrived():
            if yawn or wiggle:
                self._idle = ("yawn" if yawn else "wiggle", time.monotonic())
            on_done()
        self._start(fl, color, arrived)

    def go_home(self, end: QPointF, size_to: float, on_done, pose: str = flight.SIT):
        """從畫面中間拍翅飛回原位，落地時縮回原本大小。"""
        f = self.frame
        start = (f.x, f.y) if f else (end.x(), end.y() - 200)
        legs = flight.hop_legs(start, (end.x(), end.y()))
        fl = flight.Flight(legs, self.rng, sit_size=size_to, fly_size=size_to * flight.FLY_SCALE,
                           start_pose=self.rest_pose, start_size=self.rest_size, end_pose=pose,
                           cruise=flight.V_MAX)
        scale, tilt = self.extra_scale, self.extra_tilt
        self._start(fl, self.color, self._land_and_hide(on_done))
        self.extra_scale, self.extra_tilt = scale, tilt          # 從正在打哈欠的樣子慢慢收回，不跳一下


# ---------------------------------------------------------------- 語音自動送出

class Voice:
    """語音工具仍是獨立程式（當掉不會拖垮貓頭鷹）；貓頭鷹負責開關它、顯示它的狀態。"""

    def __init__(self):
        self.script = VOICE_DIR / "voice_autosend.py"
        self.pythonw = Path(sys.executable).with_name("pythonw.exe")
        self.proc: subprocess.Popen | None = None      # 最近一次 start() 開的程序（判斷「還在啟動中」用）

    def state(self) -> str:
        if not self.script.exists():
            return "missing"
        if not w32.mutex_exists(w32.VOICE_MUTEX):
            return "off"
        d = core.read_json(core.VOICE_STATE_FILE)
        s = d.get("state") if isinstance(d, dict) else None
        return s if s in ("idle", "rec", "busy") else "idle"

    ERROR_LOG = core.DATA_DIR / "voice_error.log"

    def _run(self, *args: str, keep_errors: bool = False) -> subprocess.Popen:
        flags = 0x00000008 | 0x00000200        # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        err = subprocess.DEVNULL
        if keep_errors:                         # 開不起來時要知道為什麼（例如沒有麥克風）
            core.DATA_DIR.mkdir(parents=True, exist_ok=True)
            err = open(self.ERROR_LOG, "w", encoding="utf-8")
        env = dict(os.environ, CLAUDE_OWL_DIR=str(core.DATA_DIR))   # 語音工具把狀態寫到貓頭鷹讀的同一個資料夾
        if getattr(sys, "frozen", False):       # 安裝版：同一個 OwlBuddy.exe 兼當語音工具（見 owl_frozen.py）
            cmd = [sys.executable, "--voice", *args]
        else:
            cmd = [str(self.pythonw), str(self.script), *args]
        try:
            return subprocess.Popen(cmd, cwd=str(VOICE_DIR), creationflags=flags,
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=err, close_fds=True, env=env)
        finally:
            if err is not subprocess.DEVNULL:
                err.close()

    def start(self) -> None:
        self.proc = self._run(keep_errors=True)

    def starting(self) -> bool:
        """剛開的語音工具程序還活著、只是還沒準備好（安裝版第一次開、或防毒正在掃描時可能要十幾秒）。"""
        return self.proc is not None and self.proc.poll() is None

    def stop(self) -> None:
        self._run("--stop")

    def failure_reason(self) -> str:
        """剛才啟動失敗的原因，用白話說。"""
        try:
            text = self.ERROR_LOG.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        if "querying device" in text or "PortAudioError" in text:
            return "這台電腦沒有偵測到麥克風（或麥克風被停用）。接上麥克風或耳機麥克風後，再從選單打開一次。"
        if "ModuleNotFoundError" in text:
            return "語音工具缺少需要的套件，請跟 Claude 說「語音工具缺套件」。"
        return f"語音工具開不起來，詳細原因記在：{self.ERROR_LOG}"


# ---------------------------------------------------------------- 座標

def phys_to_logical(x: float, y: float) -> QPoint:
    """Win32 給的是實體像素；Qt 的視窗位置是邏輯像素。依所在螢幕的縮放比例換算。
    點落在螢幕外（例如最大化視窗的邊框超出螢幕幾像素）時，先拉回最近的螢幕再換算；
    否則縮放不是 100% 時會原封不動傳回實體座標，貓頭鷹被放到螢幕外（筆電 125% 實測，12-03）。"""
    best = None
    for sc in QGuiApplication.screens():
        g, dpr = sc.geometry(), sc.devicePixelRatio()
        cx = min(max(x, g.x()), g.x() + g.width() * dpr - 1)
        cy = min(max(y, g.y()), g.y() + g.height() * dpr - 1)
        d = (x - cx) ** 2 + (y - cy) ** 2
        if best is None or d < best[0]:
            best = (d, g, dpr, cx, cy)
    if best is None:
        return QPoint(int(x), int(y))
    _, g, dpr, cx, cy = best
    return QPoint(int(g.x() + (cx - g.x()) / dpr), int(g.y() + (cy - g.y()) / dpr))


# ---------------------------------------------------------------- 設定頁的橋（擴充功能網頁 ↔ 貓頭鷹）

if web is not None:
    class DesktopBridge(web.Bridge):
        """擴充功能 service worker 的 GET_STATE／UPDATE_SETTINGS／TRIGGER_ACTION，在桌面版由 OwlApp 回答。"""

        def __init__(self, owl: "OwlApp"):
            self.owl = owl

        def get_state(self) -> dict:
            return self.owl.ext_state()

        def update_settings(self, patch: dict) -> dict:
            return self.owl.web_update_settings(patch)

        def trigger_action(self, action: str, payload: dict) -> dict:
            return self.owl.web_action(action, payload)

        def open_url(self, url: str) -> None:
            webbrowser.open(url)


# ---------------------------------------------------------------- 控制器

class OwlApp(QObject):
    def __init__(self, app: QApplication):
        super().__init__()
        self.app = app
        self.state = core.load_state()
        self.brain = core.Brain(self.state)
        self.art = Art()
        self.owl = OwlWidget(self.art, self.st.get("owlSize", OWL_SIZE))
        self.bubble = ui.DashBubble()
        self.toaster = ui.Toast()
        self.flyer = Flyer(self.art)
        self.voice = Voice()
        self._voice_gen = 0             # 每開／關一次加一：開了又很快關掉時，5 秒後的「有沒有開成」檢查就作廢
        self.act = core.read_activity(time.time())
        self.usage = core.read_usage_for(self.act.account)
        self.claude: w32.ClaudeWindow | None = None
        self.claude_started: dict[int, float | None] = {}
        self.exe_cache: dict[int, str] = {}
        self.fg_lost_at: float | None = None
        self.ai_cache: dict[tuple, bool] = {}     # (視窗, 標題) → 是不是 AI 網頁（讀網址列在背景做，不卡畫面）
        self.ai_pending: set[tuple] = set()
        self.menu: ui.OwlMenu | None = None
        self.timer_modal: ui.TimerModal | None = None
        self.active_card: ui.Card | None = None
        self.active_kind: str | None = None
        self.hovering = False
        self.bubble_hover = False
        self.away = False                  # 飛出去的時候本體先藏起來
        self.override: tuple[str, float] | None = None   # 暫時換姿勢（姿勢, 到期 monotonic）
        self.scenes: list = []
        self.scene_running = False
        self.last_tick = time.time()
        self.last_read = 0.0
        self.last_save = time.time()
        self.last_interact = time.monotonic()
        self.voice_state = "off"
        self.web_caller = None
        self.web_server = None
        self.web_host = None

        self.owl.clicked.connect(self.show_menu)
        self.owl.moved.connect(self.on_moved)
        self.owl.hover.connect(self.on_hover)
        self.owl.quick.connect(self.on_quick)
        self.owl.resized.connect(self.on_resized)
        self.bubble.hover_changed.connect(self.on_bubble_hover)
        self.bubble.refresh_clicked.connect(self.on_bubble_refresh)
        self.bubble.screensaver_clicked.connect(self.start_screensaver)
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.setInterval(HOVER_HIDE_MS)
        self._hide_timer.timeout.connect(self._hide_bubble_if_left)

        self.setup_tray()
        self.tick_timer = QTimer(self)
        self.tick_timer.timeout.connect(self.tick)
        self.tick_timer.start(1000)
        self.anim_timer = QTimer(self)
        self.anim_timer.timeout.connect(self.animate)
        self.anim_timer.start(80)
        self.place_initial()
        self.tick()
        log.info("貓頭鷹啟動")

    # ---- 設定與文字
    @property
    def st(self) -> dict:
        return self.brain.settings

    @property
    def lang(self) -> str:
        return self.brain.lang

    def T(self, key: str, params: dict | None = None) -> str:
        return ext.t(self.lang, key, params)

    @property
    def dnd(self) -> bool:
        return bool(self.state["dnd"])

    def sound_on(self) -> bool:
        return bool(self.st.get("soundEnabled", True))

    def voice_on(self, vs: str | None = None) -> bool:
        return (vs or self.voice.state()) in ("idle", "rec", "busy")

    def apply_settings(self, patch: dict) -> dict:
        """改設定（選單、快捷鈕、設定頁都走這裡）：存檔，並把會影響畫面的立刻套用。"""
        now = time.time()
        old = self.st
        new = self.brain.update_settings(patch, now)
        if int(new.get("owlSize", OWL_SIZE)) != self.owl.S:
            self.owl.set_size(int(new["owlSize"]))
        if "voiceAutosend" in patch:
            self.set_voice(bool(patch["voiceAutosend"]))
        if old.get("enabled", True) and not new.get("enabled", True):
            self.owl.hide()
            self.bubble.hide()
        if new.get("language") != old.get("language") and self.tray is not None:
            self.tray.setToolTip(self.T("desktopTrayTip"))
        if not new.get("edgeAutoHide", True):
            self.owl.set_dock(0.0, 1.0)
        self.update_visibility(now)
        self.refresh_view(now)
        self.save()
        return new

    # ---- 系統匣（擴充功能的工具列圖示：點一下開 popup）
    def setup_tray(self):
        self.tray = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            log.warning("找不到系統匣，略過系統匣圖示")
            return
        self.tray = QSystemTrayIcon(QIcon(str(ICON_FILE)), self)
        self.tray.setToolTip(self.T("desktopTrayTip"))
        self.tray.activated.connect(self.on_tray)
        self.tray_menu = QMenu()
        self.tray_menu.aboutToShow.connect(self.fill_tray_menu)
        self.tray.setContextMenu(self.tray_menu)
        self.tray.show()

    def fill_tray_menu(self):
        m = self.tray_menu
        m.clear()
        a = m.addAction(self.T("desktopShowOwl"))
        a.setCheckable(True)
        a.setChecked(bool(self.st.get("enabled", True)))
        a.triggered.connect(lambda _=False: self.toggle_enabled())
        m.addAction(self.T("owlMenuOptions")).triggered.connect(lambda _=False: self.open_options())
        home = m.addAction(self.T("desktopBackHome"))
        home.setEnabled(self.claude is not None)
        home.triggered.connect(lambda _=False: self.go_home_corner())
        m.addSeparator()
        m.addAction(self.T("desktopQuit")).triggered.connect(lambda _=False: self.quit())

    def on_tray(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.open_popup()

    def toggle_enabled(self):
        on = not self.st.get("enabled", True)
        self.apply_settings({"enabled": on})
        if on:
            self.update_visibility(time.time())
            self.toast(self.T("toastOwlOn"))

    def quit(self):
        self.save()
        log.info("使用者結束貓頭鷹程式")
        try:
            if self.web_host is not None:
                self.web_host.close_all(block=False)
            if self.web_server is not None:
                self.web_server.stop()
        except Exception:      # noqa: BLE001
            log.exception("關閉設定頁失敗")
        if self.tray is not None:
            self.tray.hide()
        self.app.quit()

    # ---- 位置
    def claude_corner(self) -> QPoint | None:
        """Claude 視窗右下角往內一點（本體左上角）。"""
        if not self.claude:
            return None
        l, t, r, b = self.claude.rect
        br = phys_to_logical(r - 8, b - 8)
        return QPoint(br.x() - self.owl.S - 36, br.y() - self.owl.S - 174)

    def place_initial(self):
        self.claude = w32.find_claude()
        pos = self.state.get("pos")
        p = QPoint(int(pos[0]), int(pos[1])) if isinstance(pos, list) and len(pos) == 2 else None
        if p is not None and self.state.get("v", 1) == 2:
            p += QPoint(16, 0)              # 第 2 版存的是視窗左上角（本體左邊有 16 像素透明邊）；第 3 版起存本體左上角
        self.state["v"] = 3
        if p is not None:
            self.state["pos"] = [p.x(), p.y()]
        if p is None or not any(sc.availableGeometry().contains(p + QPoint(40, 40)) for sc in QGuiApplication.screens()):
            p = self.claude_corner()
        if p is None:
            a = QGuiApplication.primaryScreen().availableGeometry()
            p = QPoint(a.right() - self.owl.S - 56, a.bottom() - self.owl.S - 184)
        self.owl.set_base(p)

    def on_moved(self):
        b = self.owl.base
        self.state["pos"] = [b.x(), b.y()]
        self.last_interact = time.monotonic()
        self.save()

    def go_home_corner(self):
        p = self.claude_corner()
        if p:
            self.owl.set_dock(0.0, 1.0, animate=False)
            self.owl.set_base(p)
            self.on_moved()

    def owl_eye(self) -> QPointF:
        """本體眼睛在螢幕上的位置：飛行都以眼睛對齊，起飛、降落時頭不會跳。"""
        b = self.owl.body_rect()
        ex, ey = flight.SIT_EYE
        return QPointF(b.x() + self.owl.S * ex, b.y() + self.owl.S * ey)

    def work_screen(self):
        return QGuiApplication.screenAt(self.owl.body_rect().center()) or self.owl.screen() \
            or QGuiApplication.primaryScreen()

    # ---- 每秒
    def tick(self):
        try:
            self._tick()
        except Exception:
            log.exception("tick 失敗")

    def _tick(self):
        now = time.time()
        dt = now - self.last_tick
        self.last_tick = now
        self.claude = w32.find_claude()
        open_ = self.claude is not None
        started = None
        if open_:
            if self.claude.pid not in self.claude_started:
                self.claude_started[self.claude.pid] = w32.process_started_at(self.claude.pid)
            started = self.claude_started[self.claude.pid]
        if now - self.last_read >= 2:
            self.act = core.read_activity(now)
            u = core.read_usage_for(self.act.account)
            if u is None and self.usage is not None and self.usage.account == self.act.account:
                u = self.usage                     # 同一個帳號、剛好讀到寫一半的檔：沿用上一次的數字
            if self.usage is not None and (u is None or u.account != self.usage.account):
                log.info("換帳號：%s → %s（%s）", (self.usage.account or "?")[:8], (self.act.account or "?")[:8],
                         "已有用量" if u else "還沒讀到用量")
            self.usage = u
            self.last_read = now
        self.voice_state = self.voice.state()
        events = self.brain.tick(now, dt, claude_open=open_, claude_started_at=started,
                                 idle=w32.idle_seconds(), act=self.act, usage=self.usage)
        for e in events:
            log.info("事件 %s %s", e.kind, e.data)
            self.enqueue(e)
        self.update_visibility(now)
        self.refresh_view(now)
        if self.bubble.isVisible():
            self.update_bubble(now)
        self.update_dock()
        if now - self.last_save >= 30:
            self.save()

    def animate(self):
        if self.owl.isVisible():
            self.owl.update()

    def refresh_view(self, now: float):
        u = self.usage
        week = core.current_pct(u.week, now) if u else None
        five = core.current_pct(u.five, now) if u else None
        pose = "07_sleep" if self.dnd else "01_idle"
        if self.override and time.monotonic() < self.override[1]:
            pose = self.override[0]
        self.owl.set_view(OwlView(
            color=core.week_color(week), halo=core.week_halo(week), pose=pose,
            five_left=None if five is None else max(0.0, 100.0 - five),
            voice=self.voice_state, label=self.brain.foot_label(now), muted=not self.sound_on()))

    def exe(self, pid: int) -> str:
        if pid not in self.exe_cache:
            if len(self.exe_cache) > 200:
                self.exe_cache.clear()
            self.exe_cache[pid] = w32.exe_of_pid(pid)
        return self.exe_cache[pid]

    def menu_open(self) -> bool:
        try:
            return self.menu is not None and self.menu.isVisible()
        except RuntimeError:              # 選單已經關掉、刪除
            self.menu = None
            return False

    def modal_open(self) -> bool:
        try:
            return self.timer_modal is not None and self.timer_modal.isVisible()
        except RuntimeError:
            self.timer_modal = None
            return False

    def ai_in_front(self, pid: int) -> bool:
        """前景是不是其他 AI 程式：ChatGPT／Codex 桌面版、Antigravity，或瀏覽器裡的 AI 網頁（Gemini、ChatGPT、Claude 網頁版…）。
        判斷規則和「說完話自動送出」走 Win+H 的那條路同一套（voice_targets.py）。
        瀏覽器要讀網址列，放到背景做；結果還沒出來前先當「不是」，下一秒再看。"""
        if not pid:
            return False
        exe = self.exe(pid)
        if exe in SHOW_ONLY_AI_EXES:
            return True
        vt = _voice_targets()
        if vt is None:
            return False
        if exe in vt.AI_APP_EXES:
            return True
        if exe not in vt.BROWSER_EXES:
            return False
        hwnd, _ = vt.foreground()
        if not hwnd:
            return False
        key = (int(hwnd), vt.window_title(hwnd))
        hit = self.ai_cache.get(key)
        if hit is not None:
            return hit
        if key not in self.ai_pending:
            self.ai_pending.add(key)
            threading.Thread(target=self._detect_ai, args=(vt, key, hwnd, exe), daemon=True).start()
        return False

    def _detect_ai(self, vt, key, hwnd, exe):
        try:
            ok = vt.detect(hwnd, exe)[0] == vt.ROUTE_WINH
        except Exception:      # noqa: BLE001
            ok = False
        if len(self.ai_cache) > 200:
            self.ai_cache.clear()
        self.ai_cache[key] = ok
        self.ai_pending.discard(key)

    def update_visibility(self, now: float):
        want = False
        c = self.claude
        claude_ok = bool(c and not c.minimized)
        if not self.away and self.st.get("enabled", True) and not self.screensaver_open():
            fg = w32.foreground_pid()
            ours = (self.menu_open() or self.modal_open() or self.owl.dragging or self.owl.resizing
                    or fg == os.getpid())
            if claude_ok:
                show = (self.state["alwaysShow"] or ours or self.exe(fg) == w32.CLAUDE_EXE
                        or self.ai_in_front(fg))
            else:              # Claude 沒開或縮小：AI 程式在前面時照樣出現（點貓頭鷹、開選單時不收起來）
                show = self.ai_in_front(fg) or (ours and self.owl.isVisible())
            if show:
                want, self.fg_lost_at = True, None
            elif claude_ok or self.owl.isVisible():
                if self.fg_lost_at is None:
                    self.fg_lost_at = now
                want = now - self.fg_lost_at < 1.2      # 切換視窗時不要一閃一閃
        if want and not self.owl.isVisible():
            self.owl.show()
            self.owl.raise_()
        elif not want and self.owl.isVisible():
            self.owl.hide()
            self.bubble.hide()
        if want and self.owl.isVisible():
            self.restore_if_minimized()

    def restore_if_minimized(self) -> bool:
        """貓頭鷹被最小化時還原。2026-12-07 桌機：螢幕保護之後本體被縮成 160×28 的一條（Windows 最小化視窗的尺寸），
        之後一直沒恢復，要重開才好。可能是 Win+D／Win+M 或全螢幕視窗切換時被 Windows 縮掉；不管原因，看到就還原。"""
        o = self.owl
        try:
            hwnd = int(o.winId())
            iconic = o.isMinimized() or w32.is_minimized(hwnd)
        except Exception:      # noqa: BLE001
            return False
        if not iconic:
            return False
        log.warning("貓頭鷹被最小化（%dx%d），還原", o.width(), o.height())
        # 順序要緊：先用 Win32 不搶前景地還原，再同步 Qt 的狀態。
        # 反過來做（視窗還在最小化時就 setWindowState），Qt 會順便把它叫到前景（12-07 筆電實測）。
        try:
            w32.restore_no_activate(hwnd)
        except Exception:      # noqa: BLE001
            o.showNormal()
        o.setWindowState(o.windowState() & ~Qt.WindowState.WindowMinimized)
        return True

    def screensaver_open(self) -> bool:
        """螢幕保護開著時貓頭鷹先藏起來（它是置頂視窗，會疊在螢幕保護上面）。"""
        try:
            return self.web_host is not None and self.web_host.is_screensaver_open()
        except Exception:      # noqa: BLE001
            return False

    def update_dock(self):
        """靠邊自動半透明收合（擴充功能 edgeAutoHide）：靠近螢幕左右邊、2.5 秒沒碰，就往外藏一半、變淡。"""
        o = self.owl
        if (not self.st.get("edgeAutoHide", True) or not o.isVisible() or o.dragging or o.resizing or o.hovered
                or self.bubble.isVisible() or self.menu_open() or self.modal_open() or self.scene_running
                or self.away):
            o.set_dock(0.0, 1.0)
            return
        if time.monotonic() - self.last_interact < DOCK_IDLE:
            return
        a = (QGuiApplication.screenAt(o.base + QPoint(o.S // 2, o.S // 2)) or QGuiApplication.primaryScreen()).availableGeometry()
        S = o.S
        if o.base.x() - a.left() <= DOCK_EDGE:
            o.set_dock(-DOCK_SHIFT * S, DOCK_ALPHA)
        elif a.right() + 1 - (o.base.x() + S) <= DOCK_EDGE:
            o.set_dock(DOCK_SHIFT * S, DOCK_ALPHA)
        else:
            o.set_dock(0.0, 1.0)

    def save(self):
        try:
            core.write_json_atomic(core.STATE_FILE, self.state)
            self.last_save = time.time()
        except OSError as e:
            log.warning("存檔失敗：%s", e)

    # ---- 小儀表板（滑鼠移上去）
    def on_hover(self, on: bool):
        self.hovering = on
        self.last_interact = time.monotonic()
        if on:
            self._hide_timer.stop()
            self.owl.set_dock(0.0, 1.0)
            self.show_bubble()
        else:
            self._hide_timer.start()

    def on_bubble_hover(self, on: bool):
        self.bubble_hover = on
        self.last_interact = time.monotonic()
        if on:
            self._hide_timer.stop()
        else:
            self._hide_timer.start()

    def _hide_bubble_if_left(self):
        if not self.hovering and not self.bubble_hover:
            self.bubble.hide()

    def show_bubble(self):
        if (self.away or self.menu_open() or self.modal_open() or self.owl.dragging or self.owl.resizing
                or not self.owl.isVisible()):
            return
        self.update_bubble(time.time())
        self.bubble.show()
        self.bubble.raise_()

    def update_bubble(self, now: float):
        self.bubble.set_data(self.bubble_data(now))
        self.bubble.place_near(self.owl.body_rect(), self.work_screen().availableGeometry())

    def bubble_data(self, now: float) -> dict:
        """小儀表板的內容（擴充功能 renderInfoBubbleContent）。"""
        lang, st, u = self.lang, self.st, self.usage
        five = core.current_pct(u.five, now) if u else None
        seven = core.current_pct(u.week, now) if u else None
        five_left = None if five is None else max(0.0, 100.0 - five)
        five_reset = ext.fmt_reset_countdown(u.five.resets_at, now, lang) if u and u.five and u.five.resets_at else ""
        seven_reset = (self.T("owlWeekReset", {"when": ext.fmt_when(u.week.resets_at, now, lang)})
                       if u and u.week and u.week.resets_at else "")
        stats = self.brain.stats()
        ai = sum(int(stats["platformSec"].get(k, 0) or 0) for k in ("codex", "gemini", "claude"))
        prompts = sum(int((stats.get("prompts") or {}).get(k, 0) or 0) for k in ("codex", "gemini", "claude"))
        extras = ([self.T("owlStatsPrompts", {"n": prompts})] if prompts > 0 else []) + \
            [self.T("owlStatsAway", {"n": self.state["day"]["breaks"]})]
        focus = f"{self.T('owlStatsAI', {'dur': ext.fmt_duration(ai, lang)})} · {' · '.join(extras)}"
        sl = st.get("sleep") or ext.default_sleep()
        bed = (self.T("owlBedtimeLine", {"label": ext.fmt_next_bedtime(ext.next_bedtime(now, sl), now, lang)})
               if sl.get("enabled") else self.T("owlBedtimeOff"))
        timers = [self.T("owlTimerPillLeft", {"time": ext.fmt_ampm(t["at"], lang),
                                              "note": t.get("note") or self.T("owlDefaultTimerNote"),
                                              "dur": ext.fmt_long_duration(max(0, t["at"] - now), lang)})
                  for t in self.state["timers"]]
        return {"lang": lang, "pid": PLATFORM, "quality": "exact_api" if u else "unavailable",
                "account": core.account_label(self.act.account, self.state["accountNames"], now),
                "five_left": five_left, "seven_used": seven, "five_reset": five_reset, "seven_reset": seven_reset,
                "updated": ext.fmt_ago(now - u.updated_at, lang) if u and u.updated_at else None,
                "hint": self.T("desktopNoUsageYet"),
                "platforms": {PLATFORM: {"fiveLeft": five_left, "sevenUsed": seven}},
                "order": st.get("platformOrder") or ext.PLATFORM_ORDER_DEFAULT,
                "focus_text": focus, "bed_text": bed, "timers": timers}

    def on_bubble_refresh(self):
        self.toast(self.T("owlRefreshing"))
        self.request_refresh()

    def request_refresh(self):
        """立即重讀用量（桌面版的用量由 Claude 每次回覆後寫進來；這裡只是馬上重讀一次，不等 2 秒）。"""
        self.last_read = 0.0
        self.tick()

    # ---- 提示泡泡
    def toast(self, text: str):
        if self.owl.isVisible():
            r = self.owl.body_rect()
        else:
            c = QCursor.pos()
            r = QRect(c.x() - 40, c.y() + 40, 80, 80)
        scr = (QGuiApplication.screenAt(r.center()) or QGuiApplication.primaryScreen()).availableGeometry()
        self.toaster.show_text(text, r, scr)

    # ---- 快捷鈕與縮放
    def on_quick(self, part: str):
        self.last_interact = time.monotonic()
        if part == "ss":
            self.start_screensaver()
        elif part == "mute":
            self.toggle_mute()
        elif part == "mic":
            self.toggle_voice()

    def on_resized(self, S: int):
        self.last_interact = time.monotonic()
        self.apply_settings({"owlSize": S})
        log.info("貓頭鷹大小 %spx", S)

    def toggle_mute(self):
        nxt = not self.sound_on()
        self.apply_settings({"soundEnabled": nxt})
        self.toast(self.T("toastUnmuted" if nxt else "toastMuted"))

    # ---- 語音自動送出（桌面版自己的功能）
    def set_voice(self, on: bool) -> bool:
        vs = self.voice.state()
        if vs == "missing":
            return False
        if on and not self.voice_on(vs):
            self.voice.start()
            self._voice_gen += 1
            log.info("語音自動送出：開")
            QTimer.singleShot(5000, lambda g=self._voice_gen: self.check_voice_started(g))
        elif not on and self.voice_on(vs):
            self.voice.stop()
            self._voice_gen += 1
            log.info("語音自動送出：關")
        return True

    def toggle_voice(self):
        vs = self.voice.state()
        if vs == "missing":
            return
        on = not self.voice_on(vs)
        self.apply_settings({"voiceAutosend": on})
        self.toast(self.T("desktopToastVoiceOn" if on else "desktopToastVoiceOff"))

    def check_voice_started(self, gen: int | None = None, waited: int = 5):
        if gen is not None and gen != self._voice_gen:
            return                      # 這 5 秒內又被關掉（或重開）了：不是沒開成
        if self.voice.state() == "off":
            if self.voice.starting() and waited < 30:      # 程序還在、只是慢：再等，不要誤報
                QTimer.singleShot(2000, lambda: self.check_voice_started(gen, waited + 2))
                return
            reason = self.voice.failure_reason()
            log.warning("語音工具沒開起來：%s", reason)
            self.enqueue(core.Event("voice_fail", {"reason": reason}))

    # ---- 選單（擴充功能 showMenu 的每一項，加上桌面版的三項）
    def show_menu(self, at: QPoint):
        self.bubble.hide()
        self._hide_timer.stop()
        if self.modal_open():
            self.timer_modal.close()
        T = self.T
        timers = self.state["timers"]
        full = len(timers) >= core.MAX_TIMERS
        muted = not self.sound_on()
        vs = self.voice.state()
        items = [
            ("item", "refresh", "refresh", T("owlMenuRefresh"), None, False, False),
            ("item", "timer", "timer", T("owlMenuTimerFull", {"max": core.MAX_TIMERS}) if full else T("owlMenuTimer"),
             None, full, False),
        ]
        for t in timers:
            items.append(("item", f"cancel:{t['id']}", "close",
                          T("owlMenuCancelTimer", {"time": ext.fmt_ampm(t["at"], self.lang),
                                                   "note": t.get("note") or T("owlDefaultTimerNote")}),
                          None, False, False))
        items += [
            ("item", "break", "break", T("owlMenuBreakReset"), None, False, False),
            ("sep",),
            ("item", "flight", "flight", T("owlMenuFlight"), None, self.scene_running, False),
            ("item", "screensaver", "screensaver", T("owlMenuScreensaver"), None, False, False),
            ("item", "summary", "summary", T("owlMenuSummary"), None, False, False),
            ("item", "dnd", "moon", T("owlMenuDnd"), self.dnd, False, False),
            ("item", "mute", "volumeOff" if muted else "volumeOn", T("owlMenuMute"), muted, False, False),
            ("item", "dock", "dock", T("owlMenuEdgeHide"), bool(self.st.get("edgeAutoHide", True)), False, False),
            ("item", "voice", "mic", T("desktopVoiceAutosend") + (T("desktopVoiceMissing") if vs == "missing" else ""),
             self.voice_on(vs), vs == "missing", False),
            ("item", "always", "layers", T("desktopAlwaysShow"), bool(self.state["alwaysShow"]), False, False),
            ("sep",),
            ("size", T("owlMenuSize", {"size": self.owl.S}), self.owl.S,
             [(re.sub(r"\s*\d+$", "", T(k)), px) for k, px in
              (("sizeShortSmall", 96), ("sizeShortStd", 130), ("sizeShortLarge", 176))]),
            ("sep",),
            ("item", "hide", "eyeOff", T("owlMenuHideSite") + T("desktopHideSiteNA"), None, True, False),
            ("item", "options", "settings", T("owlMenuOptions"), None, False, False),
            ("item", "home", "home", T("desktopBackHome"), None, self.claude is None, False),
            ("item", "off", "power", T("owlMenuDisable"), None, False, True),
        ]
        m = ui.OwlMenu(items, self.lang)
        m.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        m.chosen.connect(self.on_menu)
        m.destroyed.connect(lambda *_: setattr(self, "menu", None))
        self.menu = m
        scr = (QGuiApplication.screenAt(at) or QGuiApplication.primaryScreen()).availableGeometry()
        m.popup_at(at.x(), at.y(), scr)

    def on_menu(self, key: str):
        now = time.time()
        T = self.T
        self.last_interact = time.monotonic()
        if key == "refresh":
            self.toast(T("owlRefreshing"))
            self.request_refresh()
        elif key == "timer":
            self.open_timer_modal()
        elif key.startswith("cancel:"):
            self.brain.cancel_timer(key[len("cancel:"):])
            self.toast(T("owlToastTimerCancelled"))
        elif key == "break":
            self.brain.break_reset(now)
            log.info("休息重新計時")
            self.toast(T("owlToastBreakReset"))
        elif key == "flight":
            self.enqueue(core.Event("fly_demo"))
        elif key == "screensaver":
            self.start_screensaver()
        elif key == "summary":
            self.enqueue(core.Event("summary"))
        elif key == "dnd":
            self.apply_settings({"dnd": not self.dnd})
        elif key == "mute":
            self.toggle_mute()
        elif key == "dock":
            nxt = not self.st.get("edgeAutoHide", True)
            self.apply_settings({"edgeAutoHide": nxt})
            self.toast(T("toastEdgeOn" if nxt else "toastEdgeOff"))
        elif key == "voice":
            self.toggle_voice()
        elif key == "always":
            nxt = not self.state["alwaysShow"]
            self.apply_settings({"alwaysShow": nxt})
            self.toast(T("desktopToastAlwaysOn" if nxt else "desktopToastAlwaysOff"))
        elif key.startswith("size:"):
            px = int(key[len("size:"):])
            self.apply_settings({"owlSize": px})
            self.toast(T("owlToastSizeSet", {"size": px}))
        elif key == "options":
            self.open_options()
        elif key == "home":
            self.go_home_corner()
        elif key == "off":
            self.toast(T("toastOwlOff"))
            self.apply_settings({"enabled": False})
        self.save()
        self.refresh_view(time.time())     # 用點完的這一刻（選單可能開了好幾秒），重新計時後馬上顯示

    # ---- 計時器
    def open_timer_modal(self):
        if self.modal_open():
            self.timer_modal.close()
        m = ui.TimerModal(self.lang)
        m.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        m.done.connect(self.on_timer_set)
        m.destroyed.connect(lambda *_: setattr(self, "timer_modal", None))
        self.timer_modal = m
        m.adjustSize()
        m.place_near(self.owl.body_rect(), self.work_screen().availableGeometry())
        m.show()
        m.raise_()
        m.activateWindow()
        m.spin.setFocus()

    def on_timer_set(self, at: float, note: str, pomodoro: bool, label: str):
        now = time.time()
        if len(self.state["timers"]) >= core.MAX_TIMERS:
            self.toast(self.T("toastMaxTimers"))
            return
        if self.brain.add_timer(at, note, now, pomodoro=pomodoro):
            log.info("新增定時 %s %s", core.fmt_ampm(at), note)
            self.toast(self.T("toastTimerStarted", {"label": label}) if label else self.T("owlToastTimerSet"))
            self.save()
            self.refresh_view(now)
        else:
            self.toast(self.T("owlToastTimerBad"))

    # ---- 設定頁（擴充功能原網頁：popup／options／螢幕保護）
    def ensure_web(self) -> bool:
        if self.web_host is not None:
            return True
        if web is None:
            self.toast(self.T("desktopNoWeb"))
            return False
        try:
            if self.web_server is None:
                self.web_caller = web.MainThreadCaller(self)
                self.web_server = web.WebServer(DesktopBridge(self), caller=self.web_caller).start()
            self.web_host = web.WebHost(self.web_server)
            self.web_host.on_screensaver_closed = self.on_screensaver_closed
            log.info("設定頁使用 %s", self.web_host.kind)
            return True
        except Exception:      # noqa: BLE001
            log.exception("設定頁開不起來")
            self.toast(self.T("desktopNoWeb"))
            return False

    def on_screensaver_closed(self):
        log.info("螢幕保護結束")
        self.update_visibility(time.time())

    def open_popup(self):
        if self.ensure_web():
            c = QCursor.pos()
            self.web_host.open_popup(c.x(), c.y())

    def open_options(self, section: str | None = None):
        if self.ensure_web():
            self.web_host.open_options(section)

    def start_screensaver(self) -> int:
        self.bubble.hide()
        if not self.ensure_web():
            return 0
        n = self.web_host.open_screensaver()
        self.owl.hide()
        log.info("螢幕保護：%s 個螢幕", n)
        self.toast(self.T("toastScreensaverStarted"))
        return n

    def ext_settings(self) -> dict:
        st = self.st
        st["owlSize"] = self.owl.S
        st["voiceAutosend"] = self.voice_on()
        return st

    def ext_usage(self, now: float) -> dict:
        """擴充功能 usage 的形狀（時間都是毫秒）。桌面版只有 Claude；Codex／Gemini 標成讀不到。"""
        ms = lambda v: None if not v else int(v * 1000)  # noqa: E731
        u = self.usage
        label = core.account_label(self.act.account, self.state["accountNames"], now)
        out = {}
        for pid in ("codex", "gemini", "claude"):
            if pid != PLATFORM:
                out[pid] = {"platform": pid, "accountLabel": None, "quality": "unavailable",
                            "note": self.T("desktopNoSource", {"plat": ext.SHORT_NAMES[pid]}),
                            "fiveHour": None, "sevenDay": None, "updatedAt": None}
            elif u is None:
                out[pid] = {"platform": pid, "accountLabel": label, "quality": "unavailable",
                            "note": self.T("desktopNoUsageYet"), "fiveHour": None, "sevenDay": None, "updatedAt": None}
            else:
                win = lambda w: None if w is None else {"pctUsed": w.pct, "resetsAt": ms(w.resets_at)}  # noqa: E731
                out[pid] = {"platform": pid, "accountLabel": label, "quality": "exact_api", "note": None,
                            "fiveHour": win(u.five), "sevenDay": win(u.week), "updatedAt": ms(u.updated_at)}
        return out

    def ext_state(self) -> dict:
        now = time.time()
        return {"ok": True, "settings": self.ext_settings(), "usage": self.ext_usage(now),
                "runtime": self.brain.ext_runtime(now), "allSitesGranted": True, "nowMs": int(now * 1000)}

    def web_update_settings(self, patch: dict) -> dict:
        self.apply_settings(patch if isinstance(patch, dict) else {})
        now = time.time()
        return {"ok": True, "settings": self.ext_settings(), "runtime": self.brain.ext_runtime(now)}

    def web_action(self, action: str, payload: dict) -> dict:
        """擴充功能 TRIGGER_ACTION 的 18 個動作。"""
        now = time.time()
        payload = payload if isinstance(payload, dict) else {}
        res: dict = {}
        sl = self.st.get("sleep") or ext.default_sleep()
        if action == "reset_break":
            self.brain.break_reset(now)
        elif action == "snooze_break":
            self.brain.break_snooze(now)
        elif action == "dismiss_event":
            self.close_active_card("")
        elif action == "bedtime_sleep":
            if self.active_kind == "bedtime" and self.active_card is not None:
                self.close_active_card("ok")
            else:
                self.brain.bedtime_sleep(now)
        elif action == "bedtime_snooze":
            if self.active_kind == "bedtime" and self.active_card is not None:
                self.close_active_card("snooze")
            else:
                res["snoozed"] = self.brain.bedtime_snooze(now)
        elif action == "test_bedtime":
            ev = {"isPreview": True, "bedtimeStr": sl.get("bedtime", "23:00"), "canSnooze": True,
                  "snoozeMin": int(sl.get("snoozeMin") or 15)}
            self.enqueue(core.Event("bedtime", ev))
            res["event"] = {"kind": "bedtime", **ev, "firedAt": int(now * 1000)}
        elif action == "test_flight":
            self.enqueue(core.Event("fly_demo"))
        elif action == "start_screensaver":
            res.update({"mode": "multi_window", "count": self.start_screensaver()})
        elif action == "close_screensaver":
            if self.web_host is not None:
                self.web_host.close_screensaver()
                QTimer.singleShot(300, lambda: self.update_visibility(time.time()))
        elif action == "show_summary":
            self.enqueue(core.Event("summary"))
            res["summary"] = {"kind": "summary", "text": "\n".join(self.brain.summary_lines()),
                              "firedAt": int(now * 1000)}
        elif action == "toggle_dnd":
            self.apply_settings({"dnd": bool(payload.get("dnd", not self.dnd))})
        elif action == "add_timer":
            try:
                if payload.get("at") is not None:
                    at = float(payload["at"]) / 1000
                elif payload.get("minutes") is not None:
                    at = now + float(payload["minutes"]) * 60
                else:
                    raise ValueError
            except (TypeError, ValueError):
                return {"ok": False, "reason": "invalid_time"}
            if len(self.state["timers"]) >= core.MAX_TIMERS:
                return {"ok": False, "reason": "max_timers_reached"}
            if not self.brain.add_timer(at, str(payload.get("note") or ""), now,
                                        pomodoro=bool(payload.get("isPomodoro"))):
                return {"ok": False, "reason": "invalid_time"}
            log.info("新增定時（設定頁）%s", core.fmt_ampm(at))
            rt = self.brain.ext_runtime(now)
            res["timer"] = next((t for t in rt["timers"] if t["at"] == int(at * 1000)), None)
        elif action == "cancel_timer":
            self.brain.cancel_timer(str(payload.get("timerId") or payload.get("id") or ""))
        elif action == "play_hoot":
            self.hoot(force=bool(payload.get("force")))
        elif action == "sync_all_sites_script":
            pass                                   # 擴充功能專用（全站顯示）；桌面版沒有網頁可注入
        elif action == "request_refresh":
            self.request_refresh()
        elif action == "open_options":
            self.open_options(payload.get("section"))
        elif action == "reset_all_data":
            self.reset_all()
        else:
            return {"ok": False, "error": "unknown_action"}
        self.save()
        self.refresh_view(now)
        return {"ok": True, **res, "settings": self.ext_settings(), "usage": self.ext_usage(now),
                "runtime": self.brain.ext_runtime(now)}

    def reset_all(self):
        """清除所有本機資料並還原預設（位置回到 Claude 視窗右下角）。"""
        self.brain.reset_all()
        self.state = self.brain.s
        self.owl.set_size(int(self.st.get("owlSize", OWL_SIZE)))
        self.owl.set_dock(0.0, 1.0, animate=False)
        p = self.claude_corner()
        if p is None:
            a = QGuiApplication.primaryScreen().availableGeometry()
            p = QPoint(a.right() - self.owl.S - 56, a.bottom() - self.owl.S - 184)
        self.owl.set_base(p)
        self.state["pos"], self.state["v"] = [p.x(), p.y()], 3
        log.info("清除所有資料、還原預設")
        self.update_visibility(time.time())

    # ---- 提醒：一次演一個
    def enqueue(self, e: core.Event):
        self.scenes.append(e)
        self.next_scene()

    def next_scene(self):
        if self.scene_running or not self.scenes:
            return
        e = self.scenes.pop(0)
        self.scene_running = True
        self.owl.set_dock(0.0, 1.0, animate=False)
        try:
            getattr(self, f"scene_{e.kind}")(e.data)
        except Exception:
            log.exception("提醒失敗 %s", e.kind)
            self.scene_done()

    def scene_done(self):
        self.scene_running = False
        self.away = False
        self.override = None
        self.last_interact = time.monotonic()
        QTimer.singleShot(300, self.next_scene)

    def color(self) -> str:
        now = time.time()
        return core.week_color(core.current_pct(self.usage.week, now) if self.usage else None)

    def hoot(self, force: bool = False):
        """叫一聲。勿擾、靜音時不叫；設定頁的「試聽」（force）照叫。音量照設定。"""
        if force or (not self.dnd and self.sound_on()):
            play_hoot(float(self.st.get("soundVolume", 0.7)))

    def hoot_then(self, then):
        """站著叫一聲，叫的時候本體換成張嘴圖；叫完（約 1.6 秒）再做下一步（起飛、結束）。勿擾時不叫、不張嘴，直接做。
        12-03 改：叫的時候換成張嘴的圖。"""
        if self.dnd:
            then()
            return
        self.override = ("06_hoot", time.monotonic() + HOOT_SECS)
        self.refresh_view(time.time())
        self.hoot()

        def after():
            self.override = None           # 先閉嘴：起飛那一格、降落後都回到平常的坐姿
            self.refresh_view(time.time())
            then()
        QTimer.singleShot(int(HOOT_SECS * 1000), after)

    def pic(self, pose: str, size: int = 84) -> QPixmap:
        return self.art.get(pose, self.color(), size, self.owl.devicePixelRatioF())

    def card_near_owl(self, card: ui.Card):
        card.adjustSize()
        M = card.M
        cw, ch = card.width() - 2 * M, card.height() - 2 * M
        scr = self.work_screen().availableGeometry()
        if self.owl.isVisible():
            g = self.owl.body_rect()
            x = g.left() - cw + 6
            if x < scr.left():
                x = g.right() - 6
            y = g.bottom() - ch + 4
        else:
            x, y = scr.right() - cw - 20, scr.bottom() - ch - 20
        x = max(scr.left(), min(x, scr.right() - cw))
        y = max(scr.top(), min(y, scr.bottom() - ch))
        card.move(int(x - M), int(y - M))

    def show_card(self, kind: str, pose: str | None, title: str, body: str, buttons, timeout: int, on_close,
                  center_below: QPointF | None = None, data: dict | None = None):
        card = ui.Card(self.pic(pose) if pose else None, title, body, buttons, timeout, self.lang)
        self.active_card, self.active_kind = card, kind
        self.brain.active_event = {"kind": kind, **(data or {}), "firedAt": int(time.time() * 1000)}

        def closed(k):
            if self.active_card is card:
                self.active_card, self.active_kind = None, None
                self.brain.active_event = None
            on_close(k)
        card.closed.connect(closed)
        if center_below is not None:
            card.adjustSize()
            card.move(int(center_below.x() - card.width() / 2), int(center_below.y() - card.M))
        else:
            self.card_near_owl(card)
        card.fade_in(220)
        return card

    def close_active_card(self, key: str):
        if self.active_card is not None:
            try:
                self.active_card.finish(key)
            except RuntimeError:
                self.active_card = None

    # 長任務完成：不提醒（不叫、不換圖、不跳卡片），只留紀錄檔裡的「事件 long_task」
    # 12-03 改：工作完成時不通知（會打擾）。原本叫一聲＋小卡「Claude 做完了」
    def scene_long_task(self, _d):
        self.scene_done()

    # 每週用量跨門檻
    def scene_week_level(self, d):
        now = time.time()
        self.override = ("06_hoot", time.monotonic() + 3)
        self.hoot()
        plat = ext.SHORT_NAMES[PLATFORM]
        body = self.T("owlCardWeekBody", {"plat": plat, "pct": ext.js_round(d.get("pct") or 0)})
        reset = d.get("reset")
        if reset:
            body += "\n" + self.T("owlCardWeekResetSuffix", {"when": ext.fmt_when(reset, now, self.lang)})
        self.show_card("week_level", "06_hoot", self.T("owlCardWeekTitle", {"plat": plat, "level": d.get("level")}),
                       body, [(self.T("btnGotIt"), "ok", True)], ext.AUTO_CLOSE["week_level"],
                       lambda _k: self.scene_done(), data=d)

    # 5 小時額度重置：歡呼
    def scene_five_reset(self, d):
        self.override = ("10_energy_full", time.monotonic() + ext.AUTO_CLOSE["five_reset"])
        self.hoot()
        plat = ext.SHORT_NAMES[PLATFORM]
        self.show_card("five_reset", "10_energy_full", self.T("owlCardFiveTitle", {"plat": plat}),
                       self.T("owlCardFiveBody"), [(self.T("owlOkBtn"), "ok", True)], ext.AUTO_CLOSE["five_reset"],
                       lambda _k: self.scene_done(), data=d)

    # 語音工具開不起來
    def scene_voice_fail(self, d):
        self.show_card("voice_fail", "04_tired", self.T("desktopVoiceFailTitle"), d.get("reason", ""),
                       [(self.T("btnGotIt"), "ok", True)], 60, lambda _k: self.scene_done())

    # 今日總結
    def scene_summary(self, _d):
        st = self.brain.stats()
        empty = (not any(st["platformSec"].values()) and not any((st.get("prompts") or {}).values())
                 and not st.get("timersCompleted") and not self.state["day"]["breaks"])
        body = self.T("owlCardSummaryEmpty") if empty else "\n".join(self.brain.summary_lines())
        self.show_card("summary", "01_idle", self.T("owlCardSummaryTitle"), body, [(self.T("owlOkBtn"), "ok", True)],
                       ext.AUTO_CLOSE["summary"], lambda _k: self.scene_done())

    # 就寢前提醒（設定「提前幾分鐘提醒」）
    def scene_pre_bedtime(self, d):
        self.hoot()
        self.show_card("pre_bedtime", "01_idle",
                       self.T("owlCardPreBedTitle", {"min": d.get("preRemindMin", 0)}),
                       self.T("owlCardPreBedBody", {"time": d.get("bedtimeStr", "")}),
                       [(self.T("btnGotIt"), "ok", True)], ext.AUTO_CLOSE["pre_bedtime"],
                       lambda _k: self.scene_done(), data=d)

    # 每隔一段時間（預設 1 小時）：繞螢幕飛一圈，再跳提醒
    def scene_break(self, d):
        mins = int(d.get("intervalMin") or self.brain.break_every() // 60 or 60)

        def closed(k):
            if k == "ok":                  # 「好，去走走」＝從現在重新計時（同擴充功能 reset_break）
                self.brain.break_reset(time.time())
            elif k == "snooze":
                self.brain.break_snooze(time.time())
            else:                          # 沒人按、自動關掉：照原本的下一個整點
                self.brain.break_ack()
            self.save()
            self.scene_done()

        def card():
            self.show_card("break", "01_idle", self.T("owlCardBreakTitle", {"min": mins}), self.T("owlCardBreakBody"),
                           [(self.T("btnBreakOk"), "ok", True), (self.T("btnBreakSnooze"), "snooze", True)],
                           ext.AUTO_CLOSE["break"], closed, data=d)
        if self.dnd:                       # 勿擾：不叫、不飛，直接出卡
            card()
            return

        def landed():
            self.away = False
            self.update_visibility(time.time())
            card()

        def take_off():
            self.away = True
            self._take_off(landed)
        self.hoot_then(take_off)       # 先站著張嘴叫一聲，叫完再起飛（12-03 筆電改，原本邊起飛邊叫、不張嘴）

    def _take_off(self, landed) -> str:
        """從本體的位置起飛：飛行視窗先出現（和本體一模一樣），再把本體藏起來。"""
        route = self.flyer.fly_loop(self.owl_eye(), self.work_screen().availableGeometry(), self.color(),
                                    self.owl.S, landed, pose=self.owl.view.pose)
        self.owl.hide()
        self.bubble.hide()
        log.info("飛一趟：%s", flight.ROUTE_NAMES[route])
        return route

    # 選單「飛一圈測試」：先站著張嘴叫一聲再起飛，降落站穩後再張嘴叫一聲，不跳卡片
    # （勿擾中也飛，因為是使用者自己按的；勿擾時不叫、不張嘴）
    # 12-03 改：試飛時也叫一聲、叫的時候換成張嘴的圖，原本只飛、不叫
    def scene_fly_demo(self, _d):
        self.toast(self.T("toastFlightStarted"))

        def landed():
            self.away = False
            self.update_visibility(time.time())
            self.hoot_then(self.scene_done)    # 落地壓一下、站穩後張嘴叫第二聲，叫完才算演完

        def take_off():
            self.away = True
            self._take_off(landed)
        self.hoot_then(take_off)               # 第一聲：站著張嘴叫，叫完再蹲下起飛

    def _center_target(self) -> tuple[QPointF, QRect]:
        scr = self.work_screen()
        if self.claude:
            l, t, r, b = self.claude.rect
            c = phys_to_logical((l + r) / 2, (t + b) / 2)
            for sc in QGuiApplication.screens():
                if sc.geometry().contains(c):
                    scr = sc
                    break
        a = scr.availableGeometry()
        return QPointF(a.center().x(), a.top() + a.height() * 0.36), a

    def _big_scene(self, kind: str, pose: str, big: int, title: str, body: str, buttons, timeout: int, on_key,
                   wiggle=False, yawn=False, data: dict | None = None):
        target, _area = self._center_target()
        eye = QPointF(target.x(), target.y() - (0.5 - flight.SIT_EYE[1]) * big)   # 大圖的中心在 target
        if self.dnd:       # 勿擾：不飛、不叫，只跳卡片
            self.show_card(kind, pose, title, body, buttons, timeout, lambda k: (on_key(k), self.scene_done()),
                           data=data)
            return

        def take_off():
            start, home_pose = self.owl_eye(), self.owl.view.pose     # 叫完、閉上嘴以後才取：起飛用平常的坐姿
            self.away = True

            def arrived():
                def closed(k):
                    on_key(k)

                    def home():
                        self.scene_done()
                        self.update_visibility(time.time())
                    self.flyer.go_home(self.owl_eye(), self.owl.S, home, pose=home_pose)
                self.show_card(kind, None, title, body, buttons, timeout, closed,
                               center_below=QPointF(target.x(), target.y() + big * 0.52), data=data)

            self.flyer.hop_to(start, eye, pose, self.color(), self.owl.S, big, arrived, wiggle=wiggle, yawn=yawn,
                              start_pose=home_pose)
            self.owl.hide()
            self.bubble.hide()
        # 先站著張嘴叫一聲（定時提醒照樣準時叫），叫完再飛到中間（12-03 筆電改，原本邊起飛邊叫、不張嘴）
        self.hoot_then(take_off)

    # 睡覺時間：戴睡帽、打哈欠、飛到中間（3 分鐘沒人按就自動關）
    def scene_bedtime(self, d):
        now = time.time()
        preview = bool(d.get("isPreview"))
        mins = int(d.get("snoozeMin") or 15)

        def on_key(k):
            if preview:
                return
            if k == "ok":
                self.brain.bedtime_sleep(time.time())
                self.toast(self.T("toastGoodnight"))
            elif k == "snooze":
                if self.brain.bedtime_snooze(time.time()):
                    self.toast(self.T("toastBedtimeSnoozed", {"min": mins}))
                else:
                    self.toast(self.T("toastBedtimeMaxSnooze"))
            self.save()
        when = d.get("bedtimeStr") or ext.fmt_ampm(now, self.lang)
        title = self.T("owlCardBedtimePreviewTitle" if preview else "owlCardBedtimeTitle", {"time": when})
        body = self.T("owlCardBedtimeBody", {"dur": ext.fmt_duration(self.brain.opened_seconds(now), self.lang)})
        self._big_scene("bedtime", "08_bedtime_v2", 240, title, body,
                        [(self.T("btnBedtimeSleep"), "ok", True),
                         (self.T("btnBedtimeSnooze", {"min": mins}), "snooze", bool(d.get("canSnooze", True)))],
                        ext.AUTO_CLOSE["bedtime"], on_key, yawn=True, data=d)

    # 定時提醒：抱著鬧鐘飛出來
    def scene_timer(self, d):
        note = d.get("note") or self.T("owlCardTimerDefaultBody")
        self._big_scene("timer", "13_alarm", 170, self.T("owlCardTimerTitle"), note,
                        [(self.T("btnGotIt"), "ok", True)], ext.AUTO_CLOSE["timer"], lambda _k: None,
                        wiggle=True, data=d)
