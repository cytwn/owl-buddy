"""把貓頭鷹各種狀態、提醒卡、提示框畫成一張總覽圖（不會真的跳到桌面上）。

用法：python tests/render_gallery.py <輸出.png>
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

from PySide6.QtCore import QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import owl_core as core  # noqa: E402
import owl_ui as ui  # noqa: E402

app = QApplication(sys.argv)
art = ui.Art()
owl = ui.OwlWidget(art)
owl._next_blink = time.monotonic() + 9999      # 截圖時不要剛好眨眼

STATES = [
    ("深藍｜5 小時剩 80%｜語音關", ui.OwlView("navy", False, "01_idle", 80, "off", "開 02:15｜休息倒數 00:45")),
    ("深藍｜剩 45%｜語音待命", ui.OwlView("navy", False, "01_idle", 45, "idle", "開 00:58｜休息倒數 00:02")),
    ("深藍｜剩 8%（會閃）｜錄音中", ui.OwlView("navy", False, "01_idle", 8, "rec", "開 02:15｜休息倒數 00:45")),
    ("橘｜剩 45%｜處理中", ui.OwlView("orange", False, "01_idle", 45, "busy", "開 05:02｜休息倒數 00:58")),
    ("紅｜剩 20%｜最長的字", ui.OwlView("red", False, "01_idle", 20, "off", "開 12:59｜休息倒數 00:59")),
    ("紅＋光環（本週 >95%）", ui.OwlView("red", True, "01_idle", 60, "off", "開 01:00｜休息倒數 01:00")),
    ("勿擾模式", ui.OwlView("navy", False, "07_sleep", 70, "off", "開 01:10｜勿擾中")),
    ("還沒讀到用量", ui.OwlView("navy", False, "01_idle", None, "off", "開 00:01｜休息倒數 00:59")),
    ("定時倒數 10 分鐘內", ui.OwlView("navy", False, "01_idle", 55, "idle", "⏰ 8:32 出門去開會")),
]


def grab_owl(view: ui.OwlView, t: float) -> QImage:
    owl.set_view(view)
    owl._t0 = time.monotonic() - t      # 固定動畫時間點：光環最亮、電池閃到亮的那一下
    return owl.grab().toImage()


def card(pose, title, body, buttons, timeout, color="navy"):
    pic = art.get(pose, color, 92, 1.0) if pose else None
    c = ui.Card(pic, title, body, buttons, timeout)
    c.adjustSize()
    img = c.grab().toImage()
    c.timer.stop()
    return img


CARDS = [
    card("06_hoot", "Claude 做完了", "這次跑了 7 分。", [("好", "ok", True)], 15),
    card("06_hoot", "本週用量超過 70%", "本週額度已經用了 72%。\n週六 05:00 重置。", [("知道了", "ok", True)], 60, "red"),
    card("10_energy_full", "5 小時額度已重置", "可以繼續用了！", [("好", "ok", True)], 60),
    card("01_idle", "又過 1 小時了", "站起來動一動、喝口水吧！",
         [("好，去走走", "ok", True), ("10 分鐘後再提醒", "snooze", True)], 120),
    card(None, "晚上 11:05 了，該準備睡覺囉", "Claude 開了 4 小時 12 分，辛苦了。早點休息，明天再繼續！",
         [("好，準備睡了", "ok", True), ("再 15 分鐘", "snooze", True)], 180),
    card(None, "時間到！", "出門去開會", [("知道了", "ok", True)], 60),
    card("01_idle", "今日小結", "Claude 開了 6 小時 20 分｜離開座位休息 3 次", [("好", "ok", True)], 60),
]

info = ui.InfoBubble()
b = core.Brain(core.default_state())
now = time.time()
b.s["day"].update(key=core.day_key(now), openedAt=now - 8100, breakAnchor=now - 8100, nextBreak=now + 900, breaks=2)
b.add_timer(now + 1800, "出門去開會")
u = core.Usage(core.Window(55, now + 4320), core.Window(62, now + 2 * 86400 + 3600), now - 180)
info.set_lines(b.info_lines(now, u, "idle"))
INFO = info.grab().toImage()


def big(pose, size, color="navy"):
    return art.get(pose, color, size, 1.0).toImage()


BIG = [("睡覺提醒（飛到畫面中間、打哈欠）", big("08_bedtime_v2", 240)), ("定時提醒（抱著鬧鐘、抖動）", big("13_alarm", 170)),
       ("飛行（翅膀上）", big("05_fly_up", 156)), ("飛行（翅膀下）", big("05_fly_down", 160))]

# ---- 排版
W = 1500
pad = 18
cell_w, cell_h = 160, 210
rows_y = []
y = 60
p_states = y
y += cell_h * 2 + 70
p_info = y
y += INFO.height() / INFO.devicePixelRatio() + 50
p_cards = y
card_rows = []
x, row_h = pad, 0
for img in CARDS:
    w, h = img.width() / img.devicePixelRatio(), img.height() / img.devicePixelRatio()
    if x + w > W - pad:
        x, y = pad, y + row_h + 10
        row_h = 0
    card_rows.append((x, y, img))
    x += w + 6
    row_h = max(row_h, h)
y += row_h + 50
p_big = y
y += 300
H = int(y)

out = QImage(W, H, QImage.Format.Format_ARGB32)
out.fill(QColor("#F6F4EF"))
p = QPainter(out)
p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
p.setFont(ui.qfont(20, True))
p.setPen(QColor("#1E2A48"))
p.drawText(QPointF(pad, 36), "Claude 貓頭鷹｜程式實際畫出來的樣子（實際大小）")
p.setFont(ui.qfont(13))
p.setPen(QColor("#5D6380"))
for row, bg in enumerate([QColor("#FFFFFF"), QColor("#2A2F3A")]):
    yy = p_states + row * (cell_h + 30)
    for i, (label, view) in enumerate(STATES):
        xx = pad + i * cell_w
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(QRectF(xx + 2, yy, cell_w - 6, cell_h), 12, 12)
        img = grab_owl(view, 0.32 if "光環" in label else 0.0)
        p.drawImage(QRectF(xx + (cell_w - 130) / 2, yy + 12, 130, 154), img)
        p.setPen(QColor("#5D6380") if row == 0 else QColor("#C9CDD8"))
        p.setFont(ui.qfont(11.5))
        p.drawText(QRectF(xx + 4, yy + 170, cell_w - 14, 36), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                   label)
p.setPen(QColor("#1E2A48"))
p.setFont(ui.qfont(15, True))
p.drawText(QPointF(pad, p_info - 10), "滑鼠移到貓頭鷹上的提示框")
p.drawImage(QPointF(pad, p_info), INFO)
p.drawText(QPointF(pad, p_cards - 10), "提醒卡（左邊是倒數自動關閉）")
for x, yy, img in card_rows:
    p.drawImage(QPointF(x, yy), img)
p.drawText(QPointF(pad, p_big - 10), "大動作用的大圖（飛行圖已用眼睛位置對齊）")
xx = pad
for label, img in BIG:
    p.drawImage(QPointF(xx, p_big + 10), img)
    p.setFont(ui.qfont(12))
    p.setPen(QColor("#5D6380"))
    p.drawText(QPointF(xx, p_big + 10 + img.height() + 18), label)
    p.setFont(ui.qfont(15, True))
    p.setPen(QColor("#1E2A48"))
    xx += img.width() + 40
p.end()
out.save(sys.argv[1])
print("ok", sys.argv[1], W, H)
