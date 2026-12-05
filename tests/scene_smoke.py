"""把 10 種提醒和「試飛一次」從頭演一次（不顯示在螢幕上、不出聲、動畫加速 20 倍），確認每一種都能順利演完、不出錯。

用法：python tests/scene_smoke.py
不會碰到正在跑的那隻貓頭鷹的存檔（改存到暫存資料夾）。
"""
import logging
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
sys.stdout.reconfigure(encoding="utf-8")

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import owl_core as core  # noqa: E402
import owl_ui as ui  # noqa: E402
import owl_widgets as wd  # noqa: E402
from PySide6.QtWidgets import QLabel  # noqa: E402

tmp = Path(tempfile.mkdtemp())
core.STATE_FILE = tmp / "owl_state.json"
hoots = []                        # 每叫一聲記（第幾個提醒、叫的當下本體的圖）；12-04 桌機依筆電建議加，12-05 併入
ui.play_hoot = lambda *a, **k: hoots.append((len(done), ctrl.owl.view.pose))
ui.Flyer.TIME_SCALE = 20          # 飛行加速 20 倍

errors, done = [], []


class Catch(logging.Handler):
    def emit(self, rec):
        if rec.levelno >= logging.ERROR:
            errors.append(self.format(rec))


logging.getLogger("owl").addHandler(Catch())
logging.getLogger("owl").setLevel(logging.INFO)

app = QApplication(sys.argv)
ctrl = ui.OwlApp(app)
ctrl.tick_timer.stop()            # 不讀真的資料，只演提醒
_orig_done = ctrl.scene_done


leftover = []


def scene_done():
    done.append(time.monotonic())
    _orig_done()
    n = len(done)
    # 降落後飛行視窗要收起來，不然拖動本體時原地會留一隻殘影（12-03 實測抓到）
    QTimer.singleShot(300, lambda: leftover.append(KINDS[n - 1][0]) if ctrl.flyer.isVisible() and not ctrl.scene_running else None)


ctrl.scene_done = scene_done
KINDS = [("long_task", {"seconds": 420}), ("week_level", {"level": 70, "pct": 72, "reset": time.time() + 86400}),
         ("five_reset", {}), ("summary", {}), ("voice_fail", {"reason": "測試"}), ("break", {}),
         ("bedtime", {"canSnooze": True}), ("timer", {"note": "出門去開會"}), ("fly_demo", {}),
         ("pre_bedtime", {"bedtimeStr": "23:00", "preRemindMin": 15}), ("bedtime", {"isPreview": True, "bedtimeStr": "23:00"})]
for kind, data in KINDS:
    ctrl.enqueue(core.Event(kind, data))
seen_cards = []


def press_cards():
    for w in app.topLevelWidgets():
        if isinstance(w, wd.Card) and w.isVisible() and not w._done:
            seen_cards.append(w.findChild(QLabel, "title").text())
            w.finish("ok")
    if len(done) >= len(KINDS) or time.monotonic() - t0 > 40:
        app.quit()


t0 = time.monotonic()
timer = QTimer()
timer.timeout.connect(press_cards)
timer.start(150)
app.exec()

print("演完的提醒：", len(done), "/", len(KINDS))
print("出現過的卡片：", seen_cards)
print("錯誤：", errors or "沒有")
print("還在排隊：", len(ctrl.scenes), "｜還在演：", ctrl.scene_running)
print("飛行視窗收起來了：", not ctrl.flyer.isVisible(), "｜每次降落後 0.3 秒還沒收：", leftover or "沒有")

# 叫聲檢查（12-04 桌機依筆電建議加，12-05 併入）：長任務完成不叫；試飛叫 2 聲；叫的當下是張嘴圖 06_hoot
idx = {}
for i, (k, _d) in enumerate(KINDS):
    idx.setdefault(k, i)          # 同一種提醒排了兩次（bedtime）時，只看第一次（正式的睡覺提醒）
by = lambda k: [p for i, p in hoots if i == idx[k]]
demo, long_task = by("fly_demo"), by("long_task")
open_beak = all(by(k) and set(by(k)) == {"06_hoot"} for k in ("break", "bedtime", "timer", "fly_demo"))
print("長任務完成叫了：", len(long_task), "聲（要 0）｜試飛叫了：", len(demo), "聲（要 2）｜休息／睡覺／定時／試飛叫的當下都張嘴：", open_beak)
hoot_ok = not long_task and len(demo) == 2 and open_beak

# 勿擾中試飛：照樣飛完，但 0 聲
ctrl.state["dnd"] = True
n_before, h_before = len(done), len(hoots)
KINDS.append(("fly_demo_dnd", {}))
ctrl.enqueue(core.Event("fly_demo", {}))
t0 = time.monotonic()
app.exec()
dnd_ok = len(done) == n_before + 1 and len(hoots) == h_before and not ctrl.scene_running
print("勿擾中試飛：演完", len(done) == n_before + 1, "｜叫了", len(hoots) - h_before, "聲（要 0）")

ok = (len(done) == len(KINDS) and not errors and not ctrl.scenes and not ctrl.scene_running
      and not ctrl.flyer.isVisible() and not leftover and hoot_ok and dnd_ok)
print("結果：", "全部通過" if ok else "有問題")
sys.exit(0 if ok else 1)
