"""跟 Chrome 擴充功能 NightOwl 長得一樣的畫面零件：配色（含深色模式）、圖示、貓頭鷹身上的徽章／電池／腳下字／
快捷鈕／縮放把手／光環，滑過去的小儀表板、選單、計時器視窗、提醒卡、提示泡泡。

尺寸、顏色、字級都照擴充功能 content/owl-renderer.js 的 SHADOW_CSS 與 applySize()（CSS 的 px＝Qt 的邏輯像素）。
"""
from __future__ import annotations

import math
import time

from PySide6.QtCore import QByteArray, QPointF, QRect, QRectF, QSize, Qt, QTime, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QGuiApplication, QPainter, QPainterPath, QPen, QPixmap,
                           QRadialGradient)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QButtonGroup, QHBoxLayout, QLabel, QLineEdit, QPushButton, QRadioButton, QSpinBox,
                               QTimeEdit, QVBoxLayout, QWidget, QGridLayout)

import owl_ext as ext

FONT = "Microsoft JhengHei UI"

# ---------------------------------------------------------------- 配色（擴充功能 :host 變數；跟著 Windows 淺色／深色）

LIGHT = {"surface": QColor(255, 255, 255, 245), "subtle": QColor("#F2F4F9"), "border": QColor(30, 42, 72, 36),
         "divider": QColor(30, 42, 72, 23), "text": QColor("#1B2338"), "sec": QColor("#45506B"),
         "muted": QColor("#66728E"), "accent": QColor("#1E2A48"), "hover": QColor(30, 42, 72, 17),
         "danger": QColor("#C62A32"), "shadow": QColor(15, 23, 42, 36)}
DARK = {"surface": QColor(24, 32, 52, 242), "subtle": QColor(38, 49, 77, 235), "border": QColor(148, 163, 184, 56),
        "divider": QColor(148, 163, 184, 36), "text": QColor("#F1F5F9"), "sec": QColor("#CBD5E1"),
        "muted": QColor("#94A3B8"), "accent": QColor("#7DA8F8"), "hover": QColor(125, 168, 248, 31),
        "danger": QColor("#F87171"), "shadow": QColor(0, 0, 0, 107)}


def is_dark() -> bool:
    try:
        return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark
    except Exception:
        return False


def theme() -> dict:
    return DARK if is_dark() else LIGHT


def qfont(px: float, weight: int = 400) -> QFont:
    f = QFont(FONT)
    f.setPixelSize(max(1, int(round(px))))
    f.setWeight(QFont.Weight(min(900, max(100, weight))))
    return f


def css(c: QColor) -> str:
    return f"rgba({c.red()},{c.green()},{c.blue()},{c.alphaF():.3f})"

# ---------------------------------------------------------------- 圖示（擴充功能 ICON_PATHS，Feather 線條風）

ICONS = {
    "refresh": '<path d="M21 12a9 9 0 1 1-2.64-6.36"/><polyline points="21 3 21 9 15 9"/>',
    "timer": '<circle cx="12" cy="13" r="8"/><path d="M12 9v4l2.5 1.5"/><path d="M9 2h6"/>',
    "close": '<line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>',
    "break": '<path d="M17 8h1a4 4 0 1 1 0 8h-1"/><path d="M3 8h14v9a4 4 0 0 1-4 4H7a4 4 0 0 1-4-4Z"/>'
             '<line x1="6" y1="2" x2="6" y2="4"/><line x1="10" y1="2" x2="10" y2="4"/>',
    "flight": '<path d="M20.24 12.24a6 6 0 0 0-8.49-8.49L5 10.5V19h8.5z"/><line x1="16" y1="8" x2="2" y2="22"/>',
    "summary": '<line x1="18" y1="20" x2="18" y2="10"/><line x1="12" y1="20" x2="12" y2="4"/>'
               '<line x1="6" y1="20" x2="6" y2="14"/>',
    "moon": '<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>',
    "dock": '<rect x="3" y="4" width="18" height="16" rx="2"/><line x1="15" y1="4" x2="15" y2="20"/>',
    "screensaver": '<rect x="2" y="3" width="20" height="14" rx="2"/><line x1="8" y1="21" x2="16" y2="21"/>'
                   '<line x1="12" y1="17" x2="12" y2="21"/>',
    "volumeOn": '<polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M15.54 8.46a5 5 0 0 1 0 7.07"/>'
                '<path d="M19.07 4.93a10 10 0 0 1 0 14.14"/>',
    "volumeOff": '<polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><line x1="23" y1="9" x2="17" y2="15"/>'
                 '<line x1="17" y1="9" x2="23" y2="15"/>',
    "size": '<polyline points="15 3 21 3 21 9"/><polyline points="9 21 3 21 3 15"/>'
            '<line x1="21" y1="3" x2="14" y2="10"/><line x1="3" y1="21" x2="10" y2="14"/>',
    "eyeOff": '<path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94"/>'
              '<path d="M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19"/>'
              '<line x1="1" y1="1" x2="23" y2="23"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 '
                '2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 '
                '0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 '
                '1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 '
                '1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 '
                '0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 '
                '1.82V9c.26.6.85 1 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>',
    "power": '<path d="M18.36 6.64a9 9 0 1 1-12.73 0"/><line x1="12" y1="2" x2="12" y2="12"/>',
    # 桌面版自己多的三項（同一套線條風格）
    "mic": '<rect x="9" y="2" width="6" height="12" rx="3"/><path d="M19 10v1a7 7 0 0 1-14 0v-1"/>'
           '<line x1="12" y1="18" x2="12" y2="22"/><line x1="8" y1="22" x2="16" y2="22"/>',
    "micOff": '<line x1="1" y1="1" x2="23" y2="23"/><path d="M9 9v3a3 3 0 0 0 5.12 2.12M15 9.34V4a3 3 0 0 0-5.94-.6"/>'
              '<path d="M17 16.95A7 7 0 0 1 5 12v-2m14 0v2a7 7 0 0 1-.11 1.23"/>'
              '<line x1="12" y1="19" x2="12" y2="23"/><line x1="8" y1="23" x2="16" y2="23"/>',
    "layers": '<polygon points="12 2 2 7 12 12 22 7 12 2"/><polyline points="2 17 12 22 22 17"/>'
              '<polyline points="2 12 12 17 22 12"/>',
    "home": '<polyline points="15 10 20 15 15 20"/><path d="M4 4v7a4 4 0 0 0 4 4h12"/>',
}
_icon_cache: dict = {}


def icon(name: str, size: float, color: QColor, dpr: float = 1.0) -> QPixmap:
    key = (name, round(size, 1), color.rgba(), round(dpr, 2))
    pm = _icon_cache.get(key)
    if pm is None:
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
               f'stroke="{color.name()}" stroke-opacity="{color.alphaF():.3f}" stroke-width="1.85" '
               f'stroke-linecap="round" stroke-linejoin="round">{ICONS.get(name, "")}</svg>')
        px = max(1, int(round(size * dpr)))
        pm = QPixmap(px, px)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, px, px))
        p.end()
        pm.setDevicePixelRatio(dpr)
        if len(_icon_cache) > 300:
            _icon_cache.clear()
        _icon_cache[key] = pm
    return pm

# ---------------------------------------------------------------- 共用畫法


def paint_shadow(p: QPainter, r: QRectF, radius: float, color: QColor, blur: float = 18, dy: float = 6) -> None:
    """柔和陰影（CSS box-shadow 的近似：一圈圈往外淡掉）。"""
    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    steps = 8
    for i in range(steps, 0, -1):
        k = i / steps
        c = QColor(color)
        c.setAlphaF(color.alphaF() * (1 - k) ** 1.6 * 0.9)
        grow = blur * k * 0.6
        p.setBrush(c)
        p.drawRoundedRect(r.adjusted(-grow, -grow + dy, grow, grow + dy), radius + grow, radius + grow)
    p.restore()


def paint_panel(p: QPainter, r: QRectF, radius: float, th: dict, blur: float = 18, dy: float = 6) -> None:
    paint_shadow(p, r, radius, th["shadow"], blur, dy)
    p.save()
    p.setPen(QPen(th["border"], 1))
    p.setBrush(th["surface"])
    p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
    p.restore()


def text_w(font: QFont, s: str) -> float:
    return QFontMetricsF(font).horizontalAdvance(s)


def elide(font: QFont, s: str, w: float) -> str:
    return QFontMetricsF(font).elidedText(s, Qt.TextElideMode.ElideRight, max(0.0, w))


def pill(p: QPainter, r: QRectF, fill: QColor, border: QColor | None = None) -> None:
    p.save()
    p.setPen(QPen(border, 1) if border else Qt.PenStyle.NoPen)
    p.setBrush(fill)
    p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
    p.restore()

# ---------------------------------------------------------------- 貓頭鷹身上的東西（S＝本體邊長；座標以本體左上角為原點）


def halo(p: QPainter, S: float, t: float) -> None:
    """本週 >95% 的金色光環：一閃一閃（1.3 秒），同擴充功能 .no-halo。"""
    k = 0.5 - 0.5 * math.cos(t * 2 * math.pi / 1.3)          # 0→1→0
    opacity = 0.3 + 0.7 * k
    scale = 0.97 + 0.06 * k
    p.save()
    p.setOpacity(opacity)
    c = QPointF(S / 2, S / 2)
    box = 1.08 * S * scale                                    # inset:-4%
    r = box / 2
    far = r * math.sqrt(2)                                    # radial-gradient(circle) 的半徑到最遠角
    g = QRadialGradient(c, far)
    g.setColorAt(0.58, QColor(245, 184, 65, 0))
    g.setColorAt(0.76, QColor(245, 184, 65, 148))
    g.setColorAt(1.0, QColor(245, 184, 65, 0))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(g)
    p.drawEllipse(c, r, r)
    p.setPen(QPen(QColor(245, 184, 65, 217), 3))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(c, r - 1.5, r - 1.5)
    p.restore()


def badge(p: QPainter, S: float, short: str, color: str, voice: str, t: float) -> None:
    """左腳的平台小徽章（CL／CX／GM）。桌面版：說完話自動送出開著時，右上角一個小綠點；錄音中紅圈、處理中黃圈。"""
    h = max(16, round(0.145 * S))
    minw = max(22, round(0.195 * S))
    padx = max(3, round(0.032 * S))
    font = qfont(max(8.5, round(h * 0.56)), 800)
    w = max(minw, text_w(font, short) + 2 * padx)
    cx, cy = round(0.14 * S), round(0.90 * S)
    r = QRectF(cx - w / 2, cy - h / 2, w, h)
    p.save()
    if voice in ("rec", "busy"):
        ring = QColor("#D93A3A") if voice == "rec" else QColor("#E0A100")
        k = 0.5 + 0.5 * math.sin(t * 2 * math.pi / 1.0) if voice == "rec" else 1.0
        ring.setAlpha(int(120 + 100 * k))
        pill(p, r.adjusted(-4.5, -4.5, 4.5, 4.5), ring)
    paint_shadow(p, r.adjusted(-2, -2, 2, 2), h / 2 + 2, QColor(15, 23, 42, 64), blur=5, dy=1)
    pill(p, r.adjusted(-2, -2, 2, 2), QColor(255, 255, 255, 242))
    pill(p, r, QColor(color))
    p.setPen(QColor("#FFFFFF"))
    p.setFont(font)
    p.drawText(r, Qt.AlignmentFlag.AlignCenter, short)
    if voice == "idle":
        d = max(5.0, h * 0.34)
        dot = QRectF(r.right() - d * 0.55, r.top() - d * 0.45, d, d)
        p.setPen(QPen(QColor(255, 255, 255), 1.4))
        p.setBrush(QColor("#2E9E5B"))
        p.drawEllipse(dot)
    p.restore()


def battery(p: QPainter, S: float, left: float | None, t: float) -> None:
    """右腳的小電池（5 小時剩餘）。≤10% 慢慢閃。"""
    bw, bh = max(14, round(0.13 * S)), max(8, round(0.07 * S))
    padv, padh = max(2, round(0.018 * S)), max(3, round(0.022 * S))
    radius, gap = max(4, round(0.032 * S)), max(2, round(0.022 * S))
    lw = max(1, round(0.009 * S))
    nub_w, nub_h = max(1.5, round(0.012 * S)), max(3, round(bh * 0.42))
    nub_ml = max(1, round(0.016 * S))
    font = qfont(max(9, round(bh * 0.94)), 800)
    text = "?" if left is None else f"{ext.js_round(left)}%"
    tw = text_w(font, text)
    th_ = QFontMetricsF(font).height()
    inner_h = max(bh, th_ * 0.8)
    x0, y0 = round(0.62 * S), round(0.84 * S)
    W = padh + bw + nub_w - nub_ml + gap + tw + padh
    H = padv * 2 + inner_h
    p.save()
    if left is not None and left <= 10:
        p.setOpacity(0.25 + 0.75 * (0.5 + 0.5 * math.cos(t * 2 * math.pi / 1.6)))
    box = QRectF(x0, y0, W, H)
    paint_shadow(p, box, radius, QColor(15, 23, 42, 41), blur=5, dy=1)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(255, 255, 255, 242))
    p.drawRoundedRect(box, radius, radius)
    sx, sy = x0 + padh, y0 + padv + (inner_h - bh) / 2
    shell = QRectF(sx, sy, bw, bh)
    ink = QColor("#3A4054")
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#E2E5EC"))
    sr = max(2, round(0.015 * S))
    p.drawRoundedRect(shell, sr, sr)
    inner = shell.adjusted(lw, lw, -lw, -lw)
    if left is not None and left > 0:
        p.setBrush(ink)
        p.drawRect(QRectF(inner.x(), inner.y(), inner.width() * min(100.0, left) / 100, inner.height()))
    p.setPen(QPen(QColor(255, 255, 255, 166), 1))
    for k in (1, 2, 3):
        xx = inner.x() + inner.width() * k / 4
        p.drawLine(QPointF(xx, inner.top()), QPointF(xx, inner.bottom()))
    p.setPen(QPen(ink, lw))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(shell.adjusted(lw / 2, lw / 2, -lw / 2, -lw / 2), sr, sr)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(ink)
    nub = QRectF(shell.right() - nub_ml + lw, sy + (bh - nub_h) / 2, nub_w, nub_h)
    path = QPainterPath()
    path.addRoundedRect(nub, 1.5, 1.5)
    p.drawPath(path)
    p.setPen(ink)
    p.setFont(font)
    p.drawText(QRectF(nub.right() + gap, y0, tw + 2, H), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)
    p.restore()


def battery_right(S: float) -> float:
    """電池最寬時（顯示 100%）右邊界的 x（相對本體左上角）：小尺寸時會超出本體，視窗要留邊。"""
    bw, bh = max(14, round(0.13 * S)), max(8, round(0.07 * S))
    padh, gap = max(3, round(0.022 * S)), max(2, round(0.022 * S))
    nub_w, nub_ml = max(1.5, round(0.012 * S)), max(1, round(0.016 * S))
    tw = text_w(qfont(max(9, round(bh * 0.94)), 800), "100%")
    return round(0.62 * S) + padh + bw + nub_w - nub_ml + gap + tw + padh + 2


def foot_metrics(S: float) -> tuple[QFont, float, float]:
    scale = S / 130
    font = qfont(max(10, min(14, round(11.5 * scale ** 0.45))), 600)
    padv = max(2, round(2 * scale))
    padh = max(7, round(9 * math.sqrt(scale)))
    return font, padv, padh


def foot_size(S: float, text: str) -> QSize:
    font, padv, padh = foot_metrics(S)
    h = QFontMetricsF(font).height() * 1.08 + 2 * padv + 2
    return QSize(int(math.ceil(text_w(font, text) + 2 * padh + 2)), int(math.ceil(h)))


def foot(p: QPainter, cx: float, top: float, S: float, text: str) -> None:
    """腳下小字（白色膠囊）。"""
    font, padv, padh = foot_metrics(S)
    sz = foot_size(S, text)
    r = QRectF(cx - sz.width() / 2, top, sz.width(), sz.height())
    p.save()
    paint_shadow(p, r, r.height() / 2, QColor(15, 23, 42, 31), blur=5, dy=1)
    pill(p, r, QColor(255, 255, 255, 240), QColor(221, 224, 232, 217))
    p.setPen(QColor("#3A4054"))
    p.setFont(font)
    p.drawText(r, Qt.AlignmentFlag.AlignCenter, text)
    p.restore()


def quick_btn_size(S: float) -> int:
    return 20 if S < 96 else 24


def quick_rects(S: float) -> dict[str, QRectF]:
    """快捷鈕與縮放把手的位置（相對本體左上角）。mic＝左上角，和右上角的螢幕保護鈕左右對稱。"""
    b = quick_btn_size(S)
    return {"ss": QRectF(S + 4 - b, -4, b, b),
            "mic": QRectF(-4, -4, b, b),
            "mute": QRectF(S + 6 - b, round(0.38 * S), b, b),
            "resize": QRectF(S + 4 - 18, S + 4 - 18, 18, 18)}


def quick_button(p: QPainter, r: QRectF, name: str, *, hovered: bool, muted: bool = False, opacity: float = 0.84,
                 on: bool = False) -> None:
    """muted＝紅底（靜音中）；on＝綠底（說完話自動送出開著）；都不是＝深藍底。"""
    p.save()
    p.setOpacity(opacity)
    sc = 1.12 if hovered else (1.0 if opacity >= 1 else 0.96)
    c = r.center()
    rr = QRectF(c.x() - r.width() * sc / 2, c.y() - r.height() * sc / 2, r.width() * sc, r.height() * sc)
    if muted:
        bg = QColor(153, 27, 27, 250) if hovered else QColor(180, 52, 52, 235)
        bd = QColor("#FECACA") if hovered else QColor(254, 226, 226, 245)
        fg = QColor("#FFFFFF") if hovered else QColor("#FEF2F2")
    elif on:
        bg = QColor("#217A46") if hovered else QColor(46, 158, 91, 235)
        bd = QColor("#BBF7D0") if hovered else QColor(255, 255, 255, 240)
        fg = QColor("#FFFFFF")
    else:
        bg = QColor("#141E38") if hovered else QColor(30, 42, 72, 219)
        bd = QColor("#F5B841") if hovered else QColor(255, 255, 255, 240)
        fg = QColor("#FDE68A") if hovered else QColor("#F8FAFC")
    hover_glow = QColor(220, 38, 38, 92) if muted else QColor(46, 158, 91, 92) if on else QColor(245, 184, 65, 89)
    glow = hover_glow if hovered else QColor(15, 23, 42, 71)
    paint_shadow(p, rr, rr.height() / 2, glow, blur=7, dy=2)
    p.setPen(QPen(bd, 1.5))
    p.setBrush(bg)
    p.drawEllipse(rr.adjusted(0.75, 0.75, -0.75, -0.75))
    isz = 12 * sc * (r.width() / 24)
    pm = icon(name, isz, fg, 2.0)
    p.drawPixmap(QPointF(c.x() - isz / 2, c.y() - isz / 2), pm)
    p.restore()


def resize_handle(p: QPainter, r: QRectF, hovered: bool, opacity: float) -> None:
    if opacity <= 0:
        return
    p.save()
    p.setOpacity(opacity)
    sc = 1.12 if hovered else 1.0
    c = r.center()
    rr = QRectF(c.x() - 9 * sc, c.y() - 9 * sc, 18 * sc, 18 * sc)
    paint_shadow(p, rr, 9 * sc, QColor(0, 0, 0, 64), blur=6, dy=1)
    p.setPen(QPen(QColor(255, 255, 255, 235), 1.5))
    p.setBrush(QColor("#1E2A48") if hovered else QColor(30, 42, 72, 184))
    p.drawEllipse(rr.adjusted(0.75, 0.75, -0.75, -0.75))
    pen = QPen(QColor("#FFFFFF"), 2)
    pen.setCapStyle(Qt.PenCapStyle.SquareCap)
    p.setPen(pen)
    g = 3.5 * sc
    p.drawLine(QPointF(c.x() + g - 0.5, c.y() - g - 0.5), QPointF(c.x() + g - 0.5, c.y() + g - 0.5))
    p.drawLine(QPointF(c.x() - g - 0.5, c.y() + g - 0.5), QPointF(c.x() + g - 0.5, c.y() + g - 0.5))
    p.restore()


def size_tip(p: QPainter, anchor_right: float, top: float, S: int) -> None:
    font = qfont(11, 700)
    text = f"{S}px"
    w = text_w(font, text) + 14
    r = QRectF(anchor_right + 8 - w, top, w, 18)
    paint_shadow(p, r, 9, QColor(0, 0, 0, 64), blur=7, dy=2)
    pill(p, r, QColor("#1E2A48"))
    p.setPen(QColor("#FFFFFF"))
    p.setFont(font)
    p.drawText(r, Qt.AlignmentFlag.AlignCenter, text)

# ---------------------------------------------------------------- 浮在上面的小視窗共用底


class FloatPanel(QWidget):
    """無邊框、透明底、最上層的小視窗；自己畫圓角底和陰影（M＝陰影留白）。"""
    M = 14

    def __init__(self, focusable: bool = False, popup: bool = False):
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.NoDropShadowWindowHint
        flags |= Qt.WindowType.Popup if popup else Qt.WindowType.Tool
        if not focusable and not popup:
            flags |= Qt.WindowType.WindowDoesNotAcceptFocus
        super().__init__(None, flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        if not focusable:
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.radius = 13

    def panel_rect(self) -> QRectF:
        return QRectF(self.rect()).adjusted(self.M, self.M - 2, -self.M, -self.M - 4)

    def place_near(self, owl_rect: QRect, screen_rect: QRect) -> None:
        """同擴充功能 positionFloatingNearOwl：放在貓頭鷹正上方，放不下就放下方，再夾進螢幕。"""
        bw, bh = self.width() - 2 * self.M, self.height() - 2 * self.M
        x = owl_rect.center().x() - bw / 2
        y = owl_rect.top() - bh - 10
        if y < screen_rect.top() + 8:
            y = owl_rect.bottom() + 10
        if y + bh > screen_rect.bottom() - 8:
            y = max(screen_rect.top() + 8, screen_rect.bottom() - bh - 8)
        x = max(screen_rect.left() + 8, min(x, screen_rect.right() - bw - 8))
        self.move(int(x - self.M), int(y - self.M))

    def fade_in(self, ms: int = 160) -> None:
        self.setWindowOpacity(0.0)
        self.show()
        a = QVariantAnimation(self)
        a.setStartValue(0.0)
        a.setEndValue(1.0)
        a.setDuration(ms)
        a.valueChanged.connect(lambda v: self.setWindowOpacity(float(v)))
        a.start()

# ---------------------------------------------------------------- 滑過去的小儀表板


QUALITY_TAG = {"exact_api": (QColor(13, 138, 100, 36), QColor("#0D8A64")),
               "dom_sync": (QColor(66, 133, 244, 38), QColor("#3B82F6"))}


def five_color(pct: int) -> QColor:
    return QColor("#DC2626") if pct <= 15 else QColor("#D97706") if pct <= 40 else QColor("#0D8A64")


def week_color(tier: str) -> QColor:
    return QColor("#E8742A") if tier == "orange" else QColor("#C62A32") if tier in ("red", "red_halo") else QColor("#2B4C9B")


class DashBubble(FloatPanel):
    """滑鼠移到貓頭鷹上出現的小儀表板（擴充功能 renderInfoBubbleContent），寬 318。
    data：lang、pid、platforms（{pid: snapshot}）、order、quality、account、five_left、seven_used、five_reset、
    seven_reset、updated、focus_text、bed_text、timers（[(文字)]）。"""
    refresh_clicked = Signal()
    screensaver_clicked = Signal()
    hover_changed = Signal(bool)

    WIDTH = 318

    def __init__(self):
        super().__init__(focusable=False)
        self.setMouseTracking(True)
        self.radius = 15
        self.data: dict = {}
        self._hits: dict[str, QRectF] = {}
        self._hover_btn = ""
        self.setFixedWidth(self.WIDTH + 2 * self.M)

    def set_data(self, data: dict) -> None:
        self.data = data
        h = self._layout(None)
        self.setFixedHeight(int(math.ceil(h)) + 2 * self.M + 4)
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing
                         | QPainter.RenderHint.SmoothPixmapTransform)
        th = theme()
        r = QRectF(self.M, self.M, self.WIDTH, self.height() - 2 * self.M - 4)
        paint_shadow(p, r, 15, QColor(15, 23, 42, 41), blur=24, dy=10)
        p.setPen(QPen(th["border"], 1))
        p.setBrush(th["surface"])
        p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), 15, 15)
        self._layout(p)
        p.end()

    def _mini_btn(self, p, x_right, y, icon_name, label, key, th, primary=False) -> QRectF:
        font = qfont(11, 600)
        w = (11 + 4 if icon_name else 0) + text_w(font, label) + 16 + 2
        h = QFontMetricsF(font).height() + 6 + 2
        r = QRectF(x_right - w, y, w, h)
        self._hits[key] = r
        if p is not None:
            hov = self._hover_btn == key
            p.save()
            bg = th["accent"] if primary else (th["hover"] if hov else th["subtle"])
            p.setPen(QPen(th["accent"] if hov or primary else th["border"], 1))
            p.setBrush(bg)
            p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), 8, 8)
            fg = QColor("#FFFFFF") if primary else th["text"]
            x = r.left() + 8
            if icon_name:
                p.drawPixmap(QPointF(x, r.center().y() - 5.5), icon(icon_name, 11, fg, self.devicePixelRatioF()))
                x += 15
            p.setPen(fg)
            p.setFont(font)
            p.drawText(QRectF(x, r.top(), r.right() - x, r.height()), Qt.AlignmentFlag.AlignVCenter, label)
            p.restore()
        return r

    def _meter(self, p, y, X0, W, d, th, lang, rtl) -> float:
        """兩條額度表（5 小時剩餘／7 天已用）；回傳區塊底部的 y。p=None 時只量高度。"""
        inner_x, inner_w = X0 + 11, W - 22
        yy = y + 9
        five_left, seven = d.get("five_left"), d.get("seven_used")
        f11b, f105, f125 = qfont(11, 700), qfont(10.5), qfont(12.5, 800)
        lh12 = QFontMetricsF(qfont(12)).height() * 1.2
        blocks = []
        if five_left is None and seven is None:
            hint = d.get("hint") or ""
            f12 = qfont(12)
            fm = QFontMetricsF(f12)
            br = fm.boundingRect(QRectF(0, 0, inner_w, 1000), int(Qt.TextFlag.TextWordWrap), hint)
            if p is not None:
                p.setPen(th["text"])
                p.setFont(f12)
                p.drawText(QRectF(inner_x, yy, inner_w, br.height() + 2), int(Qt.TextFlag.TextWordWrap), hint)
            yy += br.height() * 1.15 + 4
        else:
            if five_left is not None:
                pct = max(0, min(100, ext.js_round(five_left)))
                blocks.append((ext.t(lang, "card5hLeft"), d.get("five_reset") or "", f"{pct}%", pct, five_color(pct), False))
            if seven is not None:
                pct = max(0, min(100, ext.js_round(seven)))
                blocks.append((ext.t(lang, "card7dUsed"), d.get("seven_reset") or "", f"{pct}%", pct,
                               week_color(ext.week_tier(seven)), True))
            for i, (label, sub, val, pct, col, dot) in enumerate(blocks):
                if i:
                    yy += 8
                rowh = QFontMetricsF(f125).height()
                if p is not None:
                    p.setFont(f11b)
                    p.setPen(th["sec"])
                    lw = text_w(f11b, label)
                    p.drawText(QRectF(inner_x, yy, lw + 2, rowh), Qt.AlignmentFlag.AlignVCenter, label)
                    vw = text_w(f125, val) + (10.5 if dot else 0)
                    vx = inner_x + inner_w - vw
                    if dot:
                        p.setPen(Qt.PenStyle.NoPen)
                        p.setBrush(col)
                        p.drawEllipse(QRectF(vx, yy + rowh / 2 - 3.25, 6.5, 6.5))
                    p.setFont(f125)
                    p.setPen(th["text"] if dot else col)
                    p.drawText(QRectF(inner_x + inner_w - text_w(f125, val) - 1, yy, text_w(f125, val) + 2, rowh),
                               Qt.AlignmentFlag.AlignVCenter, val)
                    if sub:
                        p.setFont(f105)
                        p.setPen(th["muted"])
                        sx = inner_x + lw + 4
                        p.drawText(QRectF(sx, yy, vx - 6 - sx, rowh), Qt.AlignmentFlag.AlignVCenter,
                                   elide(f105, sub, vx - 6 - sx))
                yy += rowh + 4
                if p is not None:
                    tr = QRectF(inner_x, yy, inner_w, 6)
                    pill(p, tr, QColor(148, 163, 184, 56))
                    if pct > 0:
                        p.save()
                        clip = QPainterPath()
                        clip.addRoundedRect(tr, 3, 3)
                        p.setClipPath(clip)
                        pill(p, QRectF(tr.left(), tr.top(), max(6.0, tr.width() * pct / 100), 6), col)
                        p.restore()
                yy += 6
            if d.get("updated"):
                yy += 8 - 2
                txt = ext.t(lang, "updatedAt", {"ago": d["updated"]})
                h_ = QFontMetricsF(f105).height()
                if p is not None:
                    p.setFont(f105)
                    p.setPen(th["muted"])
                    p.drawText(QRectF(inner_x, yy, inner_w, h_),
                               (Qt.AlignmentFlag.AlignLeft if rtl else Qt.AlignmentFlag.AlignRight) | Qt.AlignmentFlag.AlignVCenter, txt)
                yy += h_
        yy += 9
        return yy

    def _layout(self, p: QPainter | None) -> float:
        d, th = self.data, theme()
        lang = d.get("lang", "zh-TW")
        rtl = ext.is_rtl(lang)
        X0, W = self.M + 14, self.WIDTH - 28
        y = self.M + 13
        dpr = self.devicePixelRatioF()
        self._hits = {}
        meta = ext.PLATFORMS.get(d.get("pid", "claude"), ext.PLATFORMS["claude"])

        # 1. 標題列：平台徽章＋名稱·帳號＋資料品質＋「更新」
        btn = self._mini_btn(p, X0 + W, y - 1, "refresh", ext.t(lang, "owlRefreshBtn"), "refresh", th)
        head_h = max(20.0, btn.height())
        if p is not None:
            pb_font = qfont(10, 800)
            pbw = max(24, text_w(pb_font, meta["short"]) + 10)
            pr = QRectF(X0, y + (head_h - 20) / 2, pbw, 20)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(meta["color"]))
            p.drawRoundedRect(pr, 6, 6)
            p.setPen(QColor("#FFFFFF"))
            p.setFont(pb_font)
            p.drawText(pr, Qt.AlignmentFlag.AlignCenter, meta["short"])
            q = d.get("quality", "unavailable")
            tag_font = qfont(10, 700)
            tag = ext.t(lang, {"exact_api": "qExactApi", "dom_sync": "qDomSync", "manual": "qManual"}.get(q, "qUnavailable"))
            tw = text_w(tag_font, tag) + 14
            name = meta["name"] + (f" · {d['account']}" if d.get("account") else "")
            tf = qfont(13, 700)
            avail = btn.left() - 8 - (pr.right() + 6) - 6 - tw
            name = elide(tf, name, avail)
            nx = pr.right() + 6
            p.setPen(th["text"])
            p.setFont(tf)
            p.drawText(QRectF(nx, y, text_w(tf, name) + 2, head_h), Qt.AlignmentFlag.AlignVCenter, name)
            tx = nx + text_w(tf, name) + 6
            bg, fg = QUALITY_TAG.get(q, (th["subtle"], th["muted"] if q == "unavailable" else th["sec"]))
            tr = QRectF(tx, y + (head_h - 17) / 2, tw, 17)
            pill(p, tr, bg)
            p.setPen(fg)
            p.setFont(tag_font)
            p.drawText(tr, Qt.AlignmentFlag.AlignCenter, tag)
        y += head_h + 10

        # 2. 兩條額度表（先量高度畫底色，再畫內容）
        box_top = y
        y = self._meter(None, y, X0, W, d, th, lang, rtl)
        if p is not None:
            p.save()
            p.setPen(QPen(th["divider"], 1))
            p.setBrush(th["subtle"])
            p.drawRoundedRect(QRectF(X0, box_top, W, y - box_top).adjusted(0.5, 0.5, -0.5, -0.5), 11, 11)
            p.restore()
            self._meter(p, box_top, X0, W, d, th, lang, rtl)


        # 3. 分隔線＋三個平台小卡
        y += 9
        if p is not None:
            p.fillRect(QRectF(X0, y, W, 1), th["divider"])
        y += 1 + 9
        order = d.get("order") or ext.PLATFORM_ORDER_DEFAULT
        cw = (W - 12) / 3
        f105b, f10 = qfont(10.5, 800), qfont(10)
        top_h, sub_h = QFontMetricsF(f105b).height(), QFontMetricsF(f10).height()
        chip_h = 6 + top_h + 3 + sub_h + 6
        for i, pid in enumerate(order):
            if p is None:
                break
            m = ext.PLATFORMS[pid]
            snap = (d.get("platforms") or {}).get(pid) or {}
            cx = X0 + i * (cw + 6)
            cr = QRectF(cx, y, cw, chip_h)
            active = pid == d.get("pid")
            p.save()
            if active:
                paint_shadow(p, cr, 10, QColor(30, 42, 72, 26), blur=4, dy=1)
            p.setPen(QPen(th["accent"] if active else th["divider"], 1))
            p.setBrush(th["surface"] if active else th["subtle"])
            p.drawRoundedRect(cr.adjusted(0.5, 0.5, -0.5, -0.5), 10, 10)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(m["color"]))
            p.drawEllipse(QRectF(cx + 7, y + 6 + top_h / 2 - 3.25, 6.5, 6.5))
            p.setFont(f105b)
            p.setPen(th["text"])
            p.drawText(QRectF(cx + 7 + 10.5, y + 6, cw, top_h), Qt.AlignmentFlag.AlignVCenter, m["short"])
            fl = snap.get("fiveLeft")
            ftxt = "?" if fl is None else f"{ext.js_round(fl)}%"
            p.setFont(qfont(10.5, 700))
            p.setPen(th["muted"] if fl is None else (QColor("#DC2626") if fl <= 15 else th["text"]))
            p.drawText(QRectF(cx, y + 6, cw - 7, top_h), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, ftxt)
            wk = snap.get("sevenUsed")
            sy = y + 6 + top_h + 3
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#94A3B8") if wk is None else week_color(ext.week_tier(wk)))
            p.drawEllipse(QRectF(cx + 7, sy + sub_h / 2 - 3.25, 6.5, 6.5))
            p.setFont(f10)
            p.setPen(th["muted"])
            sub = ext.t(lang, "owlChipSyncing") if wk is None else ext.t(lang, "owlChipWeek", {"pct": ext.js_round(wk)})
            p.drawText(QRectF(cx + 7 + 10.5, sy, cw - 18, sub_h), Qt.AlignmentFlag.AlignVCenter, elide(f10, sub, cw - 18))
            p.restore()
        y += chip_h

        # 4. 分隔線＋今日專注／睡覺提醒／計時器
        y += 9
        if p is not None:
            p.fillRect(QRectF(X0, y, W, 1), th["divider"])
        y += 1 + 9
        f115 = qfont(11.5)
        rh = QFontMetricsF(f115).height() * 1.1
        rows = [("summary", d.get("focus_text", ""), None), ("moon", d.get("bed_text", ""), "screensaver")]
        for k, (ic, txt, btn_key) in enumerate(rows):
            if k:
                y += 5
            bh = rh
            right = X0 + W
            if btn_key:
                b = self._mini_btn(p, right, y, "screensaver", ext.t(lang, "owlMiniScreensaver"), "screensaver", th)
                bh = max(rh, b.height())
                if p is None:
                    pass
                right = b.left() - 8
            if p is not None:
                col = QColor(th["sec"])
                ico = QColor(col)
                ico.setAlphaF(0.72)
                p.drawPixmap(QPointF(X0, y + bh / 2 - 6), icon(ic, 12, ico, dpr))
                p.setFont(f115)
                p.setPen(col)
                tx = X0 + 18
                p.drawText(QRectF(tx, y, right - tx, bh), Qt.AlignmentFlag.AlignVCenter, elide(f115, txt, right - tx))
            y += bh
        for txt in d.get("timers") or []:
            y += 5
            f11 = qfont(11, 600)
            ph = QFontMetricsF(f11).height() + 8
            if p is not None:
                r = QRectF(X0, y, W, ph)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(232, 116, 42, 26))
                p.drawRoundedRect(r, 8, 8)
                p.drawPixmap(QPointF(X0 + 8, y + ph / 2 - 6), icon("timer", 12, th["text"], dpr))
                p.setFont(f11)
                p.setPen(th["text"])
                p.drawText(QRectF(X0 + 26, y, W - 34, ph), Qt.AlignmentFlag.AlignVCenter, elide(f11, txt, W - 34))
            y += ph
        return y + 13 - self.M

    def _hit(self, pos) -> str:
        for k, r in self._hits.items():
            if r.contains(QPointF(pos)):
                return k
        return ""

    def mouseMoveEvent(self, e):
        k = self._hit(e.position())
        if k != self._hover_btn:
            self._hover_btn = k
            self.setCursor(Qt.CursorShape.PointingHandCursor if k else Qt.CursorShape.ArrowCursor)
            self.update()

    def mouseReleaseEvent(self, e):
        k = self._hit(e.position())
        if k == "refresh":
            self.refresh_clicked.emit()
        elif k == "screensaver":
            self.screensaver_clicked.emit()

    def enterEvent(self, _e):
        self.hover_changed.emit(True)

    def leaveEvent(self, _e):
        self._hover_btn = ""
        self.hover_changed.emit(False)
        self.update()

# ---------------------------------------------------------------- 選單


class OwlMenu(FloatPanel):
    """點貓頭鷹出現的選單（擴充功能 showMenu）：圖示＋文字，勾選的打 ✓，「大小」一列有三顆尺寸鈕。
    items：("item", key, icon, label, checked|None, disabled, danger)／("sep",)／("size", label, current, presets)
    presets：[(文字, px)]。選了就送出 chosen(key)；尺寸鈕送出 "size:<px>"。"""
    chosen = Signal(str)

    def __init__(self, items: list, lang: str):
        super().__init__(popup=True)
        self.items = items
        self.lang = lang
        self.setMouseTracking(True)
        self._hover = ""
        self._rects: list[tuple[str, QRectF, bool]] = []
        self._build()

    def _build(self):
        f = qfont(12.5, 500)
        fm = QFontMetricsF(f)
        self.item_h = fm.height() + 14
        w = 262.0
        for it in self.items:
            if it[0] == "item":
                w = max(w, 12 + 14 + 9 + fm.horizontalAdvance(it[3]) + 10 + 20 + 12 + 10)
            elif it[0] == "size":
                pf = qfont(11, 700)
                pills = sum(text_w(pf, lab) + 16 for lab, _ in it[3]) + 3 * (len(it[3]) - 1) + 6
                w = max(w, 12 + 14 + 9 + text_w(qfont(12, 600), it[1]) + 10 + pills + 10 + 12)
        self.menu_w = math.ceil(w)
        y = 6.0
        self._rects = []
        for it in self.items:
            if it[0] == "sep":
                self._rects.append(("", QRectF(6, y, self.menu_w - 12, 9), False))
                y += 9
            elif it[0] == "size":
                h = QFontMetricsF(qfont(12, 600)).height() + 12
                self._rects.append(("size", QRectF(6, y, self.menu_w - 12, h), False))
                y += h
            else:
                self._rects.append((it[1], QRectF(6, y, self.menu_w - 12, self.item_h), not it[5]))
                y += self.item_h
        self.menu_h = y + 6
        self.setFixedSize(int(self.menu_w) + 2 * self.M, int(math.ceil(self.menu_h)) + 2 * self.M)
        self._pill_rects: list[tuple[int, QRectF]] = []

    def popup_at(self, gx: int, gy: int, screen_rect: QRect):
        x = max(screen_rect.left() + 10, min(gx, screen_rect.right() - self.menu_w - 10))
        y = max(screen_rect.top() + 10, min(gy, screen_rect.bottom() - self.menu_h - 10))
        self.move(int(x - self.M), int(y - self.M))
        self.show()
        self.activateWindow()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing
                         | QPainter.RenderHint.SmoothPixmapTransform)
        th = theme()
        rtl = ext.is_rtl(self.lang)
        base = QRectF(self.M, self.M, self.menu_w, self.menu_h)
        paint_panel(p, base, 13, th)
        p.translate(self.M, self.M)
        dpr = self.devicePixelRatioF()
        f = qfont(12.5, 500)
        self._pill_rects = []
        for it, (key, r, enabled) in zip(self.items, self._rects):
            if it[0] == "sep":
                p.fillRect(QRectF(r.left() + 6 - 6, r.top() + 4, r.width(), 1), th["divider"])
                continue
            if it[0] == "size":
                _, label, current, presets = it
                p.setPen(th["sec"])
                ic = QColor(th["sec"])
                ic.setAlphaF(0.78)
                lx = r.left() + 10
                p.drawPixmap(QPointF(lx, r.center().y() - 7), icon("size", 14, ic, dpr))
                p.setFont(qfont(12, 600))
                p.drawText(QRectF(lx + 23, r.top(), r.width(), r.height()), Qt.AlignmentFlag.AlignVCenter, label)
                pf = qfont(11, 700)
                widths = [text_w(pf, lab) + 16 for lab, _ in presets]
                total = sum(widths) + 3 * (len(widths) - 1) + 6
                bx = r.right() - 10 - total
                ph = QFontMetricsF(pf).height() + 6
                box = QRectF(bx, r.center().y() - ph / 2 - 3, total, ph + 6)
                p.setPen(QPen(th["border"], 1))
                p.setBrush(th["subtle"])
                p.drawRoundedRect(box.adjusted(0.5, 0.5, -0.5, -0.5), 8, 8)
                x = bx + 3
                for (lab, px), w in zip(presets, widths):
                    pr = QRectF(x, box.top() + 3, w, ph)
                    active = abs(current - px) <= 6
                    hov = self._hover == f"size:{px}"
                    if active:
                        p.setPen(Qt.PenStyle.NoPen)
                        p.setBrush(th["accent"])
                        p.drawRoundedRect(pr, 6, 6)
                    p.setPen(QColor("#FFFFFF") if active else (th["text"] if hov else th["sec"]))
                    p.setFont(pf)
                    p.drawText(pr, Qt.AlignmentFlag.AlignCenter, lab)
                    self._pill_rects.append((px, pr))
                    x += w + 3
                continue
            _, key, ic_name, label, checked, disabled, danger = it
            hov = self._hover == key and not disabled
            if hov:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(198, 42, 50, 28) if danger else th["hover"])
                p.drawRoundedRect(r, 8, 8)
            col = th["danger"] if danger else th["text"]
            p.save()
            if disabled:
                col = th["muted"]
                p.setOpacity(0.6)
            ic = QColor(col)
            ic.setAlphaF(1.0 if hov else 0.78)
            if rtl:
                p.drawPixmap(QPointF(r.right() - 10 - 14, r.center().y() - 7), icon(ic_name, 14, ic, dpr))
                p.setPen(col)
                p.setFont(f)
                p.drawText(QRectF(r.left() + 30, r.top(), r.width() - 30 - 33, r.height()),
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, label)
            else:
                p.drawPixmap(QPointF(r.left() + 10, r.center().y() - 7), icon(ic_name, 14, ic, dpr))
                p.setPen(col)
                p.setFont(f)
                p.drawText(QRectF(r.left() + 33, r.top(), r.width() - 33 - 30, r.height()), Qt.AlignmentFlag.AlignVCenter, label)
            if checked is not None and checked:
                p.setPen(th["accent"])
                p.setFont(qfont(12, 800))
                cr = QRectF(r.left() + 10, r.top(), 16, r.height()) if rtl else QRectF(r.right() - 26, r.top(), 16, r.height())
                p.drawText(cr, Qt.AlignmentFlag.AlignCenter, "✓")
            p.restore()
        p.end()

    def _key_at(self, pos: QPointF) -> str:
        pos = QPointF(pos.x() - self.M, pos.y() - self.M)
        for px, r in self._pill_rects:
            if r.contains(pos):
                return f"size:{px}"
        for key, r, enabled in self._rects:
            if key and key != "size" and enabled and r.contains(pos):
                return key
        return ""

    def mouseMoveEvent(self, e):
        k = self._key_at(e.position())
        if k != self._hover:
            self._hover = k
            self.setCursor(Qt.CursorShape.PointingHandCursor if k else Qt.CursorShape.ArrowCursor)
            self.update()

    def leaveEvent(self, _e):
        self._hover = ""
        self.update()

    def mouseReleaseEvent(self, e):
        k = self._key_at(e.position())
        if k:
            self.hide()
            self.chosen.emit(k)
            self.deleteLater()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.hide()
            self.deleteLater()

# ---------------------------------------------------------------- 計時器視窗


def _modal_css(th: dict) -> str:
    return f"""
    QWidget#modal {{ background: transparent; }}
    QLabel {{ color: {css(th['text'])}; font-family: "{FONT}"; font-size: 13px; }}
    QLabel#h3 {{ font-size: 14.5px; font-weight: 800; }}
    QLabel#presetsLabel {{ color: {css(th['muted'])}; font-size: 11.5px; }}
    QPushButton#preset {{ border: 1px solid {css(th['border'])}; background: {css(th['subtle'])}; color: {css(th['text'])};
        border-radius: 8px; padding: 6px 4px; font-size: 11.5px; font-weight: 700; font-family: "{FONT}"; }}
    QPushButton#preset:hover {{ background: {css(th['accent'])}; border-color: {css(th['accent'])}; color: #FFFFFF; }}
    QAbstractSpinBox {{ border: 1px solid {css(th['border'])}; border-radius: 8px; padding: 5px 0px;
        font-size: 13px; color: {css(th['text'])}; background: {css(th['subtle'])}; font-family: "{FONT}"; }}
    QLineEdit#note {{ border: 1px solid {css(th['border'])}; border-radius: 8px; padding: 5px 8px;
        font-size: 13px; color: {css(th['text'])}; background: {css(th['subtle'])}; font-family: "{FONT}"; }}
    QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{ width: 0px; border: none; }}
    QRadioButton {{ color: {css(th['text'])}; font-size: 13px; font-family: "{FONT}"; spacing: 6px; }}
    QPushButton#btn {{ font-size: 12.5px; padding: 6px 14px; border-radius: 9px; border: 1px solid {css(th['border'])};
        background: {css(th['subtle'])}; color: {css(th['text'])}; font-weight: 600; font-family: "{FONT}"; }}
    QPushButton#btn:hover {{ background: {css(th['hover'])}; }}
    QPushButton#primary {{ font-size: 12.5px; padding: 6px 14px; border-radius: 9px; border: 1px solid {css(th['accent'])};
        background: {css(th['accent'])}; color: #FFFFFF; font-weight: 600; font-family: "{FONT}"; }}
    QPushButton#primary:hover {{ background: {css(th['accent'].lighter(115))}; }}
    QPushButton:disabled {{ color: {css(th['muted'])}; }}
    QLabel#count {{ color: {css(th['muted'])}; font-size: 11px; }}
    QLabel#title {{ font-size: 15.5px; font-weight: 800; color: {css(th['text'])}; }}
    QLabel#body {{ font-size: 13px; color: {css(th['sec'])}; }}
    """


class TimerModal(FloatPanel):
    """設定定時提醒（擴充功能 openTimerModal）：寬 300，四顆一鍵預設（5／15／25🍅／45 分），幾分鐘後或幾點幾分，備註。
    done(at 秒, 備註, 是否番茄鐘, 預設按鈕文字或空字串)。"""
    done = Signal(float, str, bool, str)
    toast = Signal(str)

    def __init__(self, lang: str):
        super().__init__(focusable=True)
        self.lang = lang
        self.radius = 14
        th = theme()
        self.setObjectName("modal")
        self.setStyleSheet(_modal_css(th))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(self.M + 16, self.M - 2 + 15, self.M + 16, self.M + 4 + 15)
        lay.setSpacing(0)
        h3 = QLabel(ext.t(lang, "owlModalTitle"))
        h3.setObjectName("h3")
        lay.addWidget(h3)
        lay.addSpacing(10)
        pl = QLabel(ext.t(lang, "owlModalPresets"))
        pl.setObjectName("presetsLabel")
        lay.addWidget(pl)
        lay.addSpacing(5)
        self.note = QLineEdit()
        self.note.setObjectName("note")
        self.note.setMaxLength(40)
        self.note.setPlaceholderText(ext.t(lang, "owlModalNotePh"))
        grid = QGridLayout()
        grid.setSpacing(5)
        for i, (mins, kl, kn) in enumerate(((5, "timerP5", "timerN5"), (15, "timerP15", "timerN15"),
                                            (25, "timerP25", "timerN25"), (45, "timerP45", "timerN45"))):
            b = QPushButton(ext.t(lang, kl))
            b.setObjectName("preset")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, m=mins, lab=ext.t(lang, kl), dn=ext.t(lang, kn): self._preset(m, lab, dn))
            grid.addWidget(b, 0, i)
        lay.addLayout(grid)
        lay.addSpacing(10)
        grp = QButtonGroup(self)
        self.rb_in = QRadioButton(ext.t(lang, "owlModalInMin"))
        self.rb_at = QRadioButton(ext.t(lang, "owlModalAtTime"))
        grp.addButton(self.rb_in)
        grp.addButton(self.rb_at)
        self.rb_in.setChecked(True)
        self.spin = QSpinBox()
        self.spin.setRange(1, 720)
        self.spin.setValue(30)
        self.spin.setFixedWidth(74)
        self.spin.lineEdit().setTextMargins(8, 0, 0, 0)
        self.spin.valueChanged.connect(lambda _v: self.rb_in.setChecked(True))
        r1 = QHBoxLayout()
        r1.setSpacing(8)
        r1.addWidget(self.rb_in)
        r1.addWidget(self.spin)
        r1.addWidget(QLabel(ext.t(lang, "owlModalMinUnit")))
        r1.addStretch(1)
        lay.addLayout(r1)
        lay.addSpacing(8)
        self.tedit = QTimeEdit(QTime.currentTime().addSecs(30 * 60))
        self.tedit.setDisplayFormat("HH:mm")
        self.tedit.setFixedWidth(96)
        self.tedit.lineEdit().setTextMargins(8, 0, 0, 0)
        self.tedit.timeChanged.connect(lambda _v: self.rb_at.setChecked(True))
        r2 = QHBoxLayout()
        r2.setSpacing(8)
        r2.addWidget(self.rb_at)
        r2.addWidget(self.tedit)
        r2.addStretch(1)
        lay.addLayout(r2)
        lay.addSpacing(8)
        lay.addWidget(self.note)
        lay.addSpacing(10)
        acts = QHBoxLayout()
        acts.setSpacing(8)
        acts.addStretch(1)
        cancel = QPushButton(ext.t(lang, "owlModalCancel"))
        cancel.setObjectName("btn")
        cancel.clicked.connect(self.close)
        ok = QPushButton(ext.t(lang, "owlModalConfirm"))
        ok.setObjectName("primary")
        ok.setDefault(True)
        ok.clicked.connect(self._ok)
        for b in (cancel, ok):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            acts.addWidget(b)
        lay.addLayout(acts)
        self.setFixedWidth(300 + 2 * self.M)
        self.adjustSize()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint_panel(p, self.panel_rect(), 14, theme())
        p.end()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.close()
        elif e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._ok()
        else:
            super().keyPressEvent(e)

    def _preset(self, mins: int, label: str, default_note: str):
        note = self.note.text().strip() or default_note
        self.close()
        self.done.emit(time.time() + mins * 60, note, mins == 25, label)

    def _ok(self):
        now = time.time()
        if self.rb_in.isChecked():
            at = now + max(1, min(720, self.spin.value())) * 60
        else:
            lt = time.localtime(now)
            q = self.tedit.time()
            at = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, q.hour(), q.minute(), 0, 0, 0, -1))
            if at <= now:
                at += 86400
        self.close()
        self.done.emit(at, self.note.text().strip(), False, "")

# ---------------------------------------------------------------- 提醒卡


class Card(FloatPanel):
    """提醒卡（擴充功能 showCard）：左邊 84px 貓頭鷹、右邊標題／內文／按鈕／倒數；第一顆是主要按鈕。
    closed 送出按了哪個鈕（""＝時間到自動關閉）。"""
    closed = Signal(str)

    def __init__(self, pic: QPixmap | None, title: str, body: str, buttons: list[tuple[str, str, bool]],
                 timeout: int, lang: str):
        super().__init__(focusable=False)
        self.lang = lang
        self.radius = 16
        th = theme()
        self.setStyleSheet(_modal_css(th))
        self._done = False
        self.left = max(5, int(timeout))
        row = QHBoxLayout(self)
        row.setContentsMargins(self.M + 17, self.M - 2 + 14, self.M + 17, self.M + 4 + 14)
        row.setSpacing(13)
        if ext.is_rtl(lang):
            self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        if pic is not None:
            lab = QLabel()
            lab.setPixmap(pic)
            lab.setFixedSize(84, 84)
            lab.setAlignment(Qt.AlignmentFlag.AlignCenter)
            row.addWidget(lab, 0, Qt.AlignmentFlag.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(0)
        t = QLabel(title)
        t.setObjectName("title")
        t.setWordWrap(True)
        col.addWidget(t)
        col.addSpacing(5)
        if body:
            esc = body.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br>")
            b = QLabel(f'<div style="line-height:165%">{esc}</div>')
            b.setObjectName("body")
            b.setTextFormat(Qt.TextFormat.RichText)
            b.setWordWrap(True)
            col.addWidget(b)
            col.addSpacing(11)
        btns = QHBoxLayout()
        btns.setSpacing(8)
        for i, (text, key, enabled) in enumerate(buttons):
            pb = QPushButton(text)
            pb.setObjectName("primary" if i == 0 else "btn")
            pb.setEnabled(enabled)
            pb.setCursor(Qt.CursorShape.PointingHandCursor)
            pb.clicked.connect(lambda _=False, k=key: self.finish(k))
            btns.addWidget(pb)
        btns.addStretch(1)
        col.addLayout(btns)
        col.addSpacing(6)
        self.count = QLabel("")
        self.count.setObjectName("count")
        col.addWidget(self.count)
        row.addLayout(col, 1)
        self.setMinimumWidth(318 + 2 * self.M)
        self.setMaximumWidth(468 + 2 * self.M)
        self._tick()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(1000)
        self.adjustSize()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint_panel(p, self.panel_rect(), 16, theme())
        p.end()

    def _tick(self):
        if self.left <= 0:
            self.finish("")
            return
        m, s = divmod(self.left, 60)
        self.count.setText(ext.t(self.lang, "owlCardAutoClose", {"m": m, "s": f"{s:02d}"}))
        self.left -= 1

    def finish(self, key: str):
        if self._done:
            return
        self._done = True
        self.timer.stop()
        self.hide()
        self.closed.emit(key)
        self.deleteLater()

# ---------------------------------------------------------------- 提示泡泡（2.2 秒）


class Toast(FloatPanel):
    def __init__(self):
        super().__init__(focusable=False)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setWindowFlag(Qt.WindowType.WindowTransparentForInput, True)
        self.text = ""
        self.font_ = qfont(12, 600)
        self._hide = QTimer(self)
        self._hide.setSingleShot(True)
        self._hide.timeout.connect(self.hide)

    def show_text(self, text: str, owl_rect: QRect, screen_rect: QRect) -> None:
        self.text = text
        fm = QFontMetricsF(self.font_)
        w, h = fm.horizontalAdvance(text) + 24, fm.height() + 12
        self.setFixedSize(int(w) + 2 * self.M, int(h) + 2 * self.M)
        x = max(screen_rect.left() + 10, min(screen_rect.right() - w - 10, owl_rect.center().x() - 70))
        y = max(screen_rect.top() + 10, owl_rect.top() - 36)
        self.move(int(x - self.M), int(y - self.M))
        self.update()
        self.fade_in(200)
        self.raise_()
        self._hide.start(2200)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.M, self.M, self.width() - 2 * self.M, self.height() - 2 * self.M)
        paint_shadow(p, r, r.height() / 2, QColor(0, 0, 0, 56), blur=12, dy=4)
        pill(p, r, QColor(30, 42, 72, 235))
        p.setPen(QColor("#FFFFFF"))
        p.setFont(self.font_)
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, self.text)
        p.end()
