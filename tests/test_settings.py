"""擴充功能同款設定的自動測試：python -I -X utf8 tests/test_settings.py（全部通過會印「全部通過」）。

測的是 owl_ext（設定檢查、多語、睡覺時間表、格式）與 owl_core.Brain 讀設定後的行為。
"""
import json
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import owl_core as core  # noqa: E402
import owl_ext as ext  # noqa: E402

PASS = []


def check(name, cond):
    if not cond:
        raise AssertionError(name)
    PASS.append(name)


def local(y, mo, d, h, mi=0, s=0):
    return time.mktime((y, mo, d, h, mi, s, 0, 0, -1))


def brain(**patch):
    b = core.Brain(core.default_state())
    if patch:
        b.update_settings(patch, local(2026, 12, 3, 8))
    return b


def tick(b, now, dt=1.0, *, open_=True, idle=0.0, act=None, usage=None, started=None):
    return b.tick(now, dt, claude_open=open_, claude_started_at=started, idle=idle,
                  act=act or core.Activity(), usage=usage)


# 1. 設定檢查：照擴充功能的預設值與範圍
d = ext.default_settings()
check("預設值同擴充功能", d["owlSize"] == 130 and d["breakIntervalMin"] == 60 and d["soundVolume"] == 0.7
      and d["sleep"]["bedtime"] == "23:00" and d["sleep"]["maxSnoozes"] == 2 and d["platformOrder"] == ["codex", "gemini", "claude"]
      and d["edgeAutoHide"] is True and d["language"] == "zh-TW")
s = ext.sanitize_settings({"owlSize": 999, "soundVolume": 3, "breakIntervalMin": -5, "language": "xx",
                           "generalDisplayMode": "bad", "platformOrder": ["claude", "x", "y"],
                           "sleep": {"bedtime": "25:00", "snoozeMin": 1, "repeatIntervalMin": 500, "maxSnoozes": -7}})
check("超出範圍會被夾回", s["owlSize"] == 260 and s["soundVolume"] == 1 and s["breakIntervalMin"] == 0
      and s["language"] == "zh-TW" and s["generalDisplayMode"] == "auto" and s["platformOrder"] == ["codex", "gemini", "claude"])
check("睡覺設定檢查", s["sleep"]["bedtime"] == "23:00" and s["sleep"]["snoozeMin"] == 5
      and s["sleep"]["repeatIntervalMin"] == 120 and s["sleep"]["maxSnoozes"] == -1)
check("大小 72 以下夾到 72、四捨五入同 JS", ext.sanitize_settings({"owlSize": 10})["owlSize"] == 72
      and ext.sanitize_settings({"owlSize": 130.5})["owlSize"] == 131)
check("只改一項其他不變", ext.sanitize_settings({"dnd": True}, s)["owlSize"] == 260)
check("桌面版兩項設定", ext.sanitize_settings({"alwaysShow": 1, "voiceAutosend": 0})["alwaysShow"] is True
      and ext.sanitize_settings({"voiceAutosend": 0})["voiceAutosend"] is False)

# 2. 多語文字
check("繁中", ext.t("zh-TW", "owlMenuDnd") == "勿擾模式" and ext.t("zh-TW", "owlCardAutoClose", {"m": 1, "s": "05"}) == "（1:05 後自動關閉）")
check("英文", ext.t("en", "owlMenuDnd") != "勿擾模式" and ext.t("en", "owlMenuDnd"))
check("18 種語言都在", len(ext.languages()) == 18)
check("沒有的 key 回 key 本身", ext.t("ja", "noSuchKey123") == "noSuchKey123")
check("桌面版新字：日文退回英文", ext.t("ja", "desktopAlwaysShow") == ext.DESKTOP_I18N["en"]["desktopAlwaysShow"])
check("阿拉伯文由右到左", ext.is_rtl("ar") and not ext.is_rtl("en"))

# 3. 格式（同擴充功能 schedule-utils）
check("時段", ext.fmt_ampm(local(2026, 12, 3, 15, 10)) == "下午 3:10")
check("別天", ext.fmt_when(local(2026, 12, 5, 5, 0), local(2026, 12, 3, 9)) == "週六 05:00")
check("剛剛／分鐘前", ext.fmt_ago(30) == "剛剛" and ext.fmt_ago(600) == "10 分鐘前")
check("重置倒數", ext.fmt_reset_countdown(local(2026, 12, 3, 15, 10), local(2026, 12, 3, 13, 0))
      == "下午 3:10 重置（還有 2 小時 10 分）")
n9 = local(2026, 12, 3, 9)
check("下次睡覺：今晚", ext.fmt_next_bedtime(ext.next_bedtime(n9, ext.default_sleep()), n9) == "今晚 23:00")
check("顏色等級", [ext.week_tier(p) for p in (None, 40, 41, 70, 95, 96)] == ["navy", "navy", "orange", "orange", "red", "red_halo"])

# 4. 睡覺時間表
sl = dict(ext.default_sleep(), useWeekendSchedule=True, weekendBedtime="00:30")
fri = local(2026, 12, 4, 23, 30)                      # 2026-12-04 是週五
check("週五晚 23:30 還沒到假日就寢時間", not ext.in_bedtime(fri, sl))
check("週五晚 00:30 起提醒", ext.in_bedtime(local(2026, 12, 5, 0, 31), sl))
check("週四晚照平日 23:00", ext.in_bedtime(local(2026, 12, 3, 23, 1), sl))
check("起床時間 05:00 以後就不在睡覺時段", not ext.in_bedtime(local(2026, 12, 4, 5, 0), sl))
check("凌晨 4:59 還算前一晚", ext.day_key(local(2026, 12, 4, 4, 59)) == "2026-12-03")

# 5. 自訂就寢時間、提前提醒、好準備睡了
b = brain(sleep={"bedtime": "22:30", "preRemindMin": 15})
ev = tick(b, local(2026, 12, 3, 22, 16))
check("就寢前 15 分鐘先提醒一次", [e.kind for e in ev] == ["pre_bedtime"] and ev[0].data["bedtimeStr"] == "22:30")
check("提前提醒只一次", tick(b, local(2026, 12, 3, 22, 20)) == [])
ev = tick(b, local(2026, 12, 3, 22, 30))
check("22:30 睡覺提醒", [e.kind for e in ev] == ["bedtime"] and ev[0].data["snoozeMin"] == 15)
b.bedtime_sleep(local(2026, 12, 3, 22, 31))
check("按「好，準備睡了」：今晚不再提醒", all(tick(b, local(2026, 12, 3, 22, 31) + i * 600) == [] for i in range(1, 30)))
check("隔天晚上照常提醒", [e.kind for e in tick(b, local(2026, 12, 4, 22, 30))] == ["bedtime"])

b = brain(sleep={"repeatIntervalMin": 15, "snoozeMin": 10, "maxSnoozes": 0})
n = local(2026, 12, 3, 23, 0)
ev = tick(b, n)
check("每晚 0 次延後：一開始就不能延", ev[0].data["canSnooze"] is False and b.bedtime_snooze(n + 5) is False)
check("自訂每 15 分鐘重複", [e.kind for e in tick(b, n + 15 * 60)] == ["bedtime"])
b = brain(sleep={"maxSnoozes": -1, "snoozeMin": 10})
tick(b, n)
check("不限次數：延 5 次都可以", all(b.bedtime_snooze(n + i) for i in range(5)))
check("延後 10 分鐘", tick(b, n + 4 + 9 * 60) == [] and [e.kind for e in tick(b, n + 4 + 10 * 60)] == ["bedtime"])
b = brain(sleep={"enabled": False})
check("關掉睡覺提醒", tick(b, n) == [])
b = brain(enabled=False)
check("關閉浮動貓頭鷹：不提醒睡覺與休息", tick(b, n) == [])
b = brain()
b.s["dnd"] = True
check("勿擾也照樣提醒睡覺（同擴充功能）", [e.kind for e in tick(b, n)] == ["bedtime"])

# 6. 休息間隔
t0 = local(2026, 12, 3, 9)
b = brain(breakIntervalMin=30)
tick(b, t0 + 60, started=t0)
check("休息間隔 30 分鐘", b.s["day"]["nextBreak"] == t0 + 1800 and b.foot_label(t0 + 60) == "開 00:01｜休息倒數 00:29")
check("30 分鐘到提醒", [e.kind for e in tick(b, t0 + 1800, started=t0)] == ["break"] and b.s["day"]["nextBreak"] == t0 + 3600)
b.update_settings({"breakIntervalMin": 90}, t0 + 2000)
check("改間隔：從現在重新計時", b.s["day"]["nextBreak"] == t0 + 2000 + 5400)
b.update_settings({"breakIntervalMin": 0}, t0 + 2100)
check("間隔 0＝關閉休息提醒", tick(b, t0 + 9000, started=t0) == [] and b.next_break_at(t0 + 9000) is None
      and b.foot_label(t0 + 9000) == "開 02:30")
b.update_settings({"breakIntervalMin": 60}, t0 + 9100)
check("再打開：從打開那刻起算", b.s["day"]["nextBreak"] == t0 + 9100 + 3600)

# 7. 計時器：番茄鐘、完成次數、今日總結
b = brain()
now = local(2026, 12, 3, 14)
check("25 分鐘＝番茄鐘", b.add_timer(now + 25 * 60, "", now) and b.s["timers"][0]["isPomodoro"])
check("備註寫番茄也算", b.add_timer(now + 10 * 60, "番茄 2", now) and b.s["timers"][0]["isPomodoro"])
check("一般計時", b.add_timer(now + 5 * 60, "倒垃圾", now) and not b.s["timers"][0]["isPomodoro"])
check("過去的時間不行", not brain().add_timer(now - 1, "x", now))
tick(b, now + 30 * 60, open_=False)
st = b.stats()
check("完成 3 次、含 2 個番茄", st["timersCompleted"] == 3 and st["pomodorosCompleted"] == 2)
check("今日總結第三行", b.summary_lines()[2] == "完成計時：3 次（含 2 🍅）")

# 8. AI 專注時間、對話輪數、離席
b = brain()
act = core.Activity(last_prompt=t0 + 10)
tick(b, t0 + 60, started=t0, act=act)
for i in range(1, 600):
    tick(b, t0 + 60 + i, started=t0, act=core.Activity(last_prompt=t0 + 10 + (i // 100) * 50))
check("人在電腦前算 AI 專注（Claude）", 590 <= b.stats()["platformSec"]["claude"] <= 600)
check("每多送一則訊息算一輪", b.stats()["prompts"]["claude"] == 5)
tick(b, t0 + 1000, started=t0, idle=400)
check("離開 5 分鐘以上不算專注、記離席一次", b.s["day"]["breaks"] == 1)
lines = b.summary_lines()
check("今日總結第一行", lines[0].startswith("AI 專注時間：10 分｜離席休息 1 次"))
check("今日總結第二行照平台順序", lines[1] == "AI 實戰：Codex 0分 (0次) · Gemini 0分 (0次) · Claude 10分 (5次)")
b.update_settings({"language": "en"}, t0 + 1001)
check("換英文：腳下與總結跟著換", "Claude" in b.summary_lines()[1] and not b.foot_label(t0 + 1001).startswith("開"))

# 9. 給設定頁的資料（擴充功能形狀，毫秒）
b = brain()
tick(b, t0 + 60, started=t0)
b.add_timer(t0 + 600, "會議", t0)
rt = b.ext_runtime(t0 + 61)
check("runtime 欄位", rt["openStartedAt"] == int(t0 * 1000) and rt["breakNextAt"] == int((t0 + 3600) * 1000)
      and rt["timers"][0]["at"] == int((t0 + 600) * 1000) and rt["timers"][0]["note"] == "會議"
      and set(rt["bedtimeState"]) == {"dismissedDayKey", "snoozeCount", "snoozeUntil", "lastFiredAt", "preRemindedDayKey"})
check("JSON 可序列化", json.loads(json.dumps(rt))["dayKey"] == rt["dayKey"])
check("settings 合併勿擾與置頂", b.settings["dnd"] is False and "alwaysShow" in b.settings and "voiceAutosend" in b.settings)

# 10. 存檔：設定一起存、壞掉的設定值會被修好；舊存檔沒有 settings 用預設
with tempfile.TemporaryDirectory() as td:
    p = Path(td) / "s.json"
    p.write_text(json.dumps({"v": 2, "dnd": True, "settings": {"owlSize": "大", "breakIntervalMin": 45,
                                                                 "sleep": {"bedtime": "22:00"}}}), encoding="utf-8")
    s2 = core.load_state(p)
    check("讀存檔：設定", s2["settings"]["owlSize"] == 130 and s2["settings"]["breakIntervalMin"] == 45
          and s2["settings"]["sleep"]["bedtime"] == "22:00" and "dnd" not in s2["settings"] and s2["dnd"] is True)
    p.write_text(json.dumps({"v": 2, "pos": [1, 2]}), encoding="utf-8")
    check("舊存檔：預設設定", core.load_state(p)["settings"]["owlSize"] == 130)

# 11. 清除所有本機資料
b = brain(owlSize=200)
b.s["dnd"] = True
b.s["accountNames"] = {"a": "Team"}
b.reset_all()
check("清除：設定回預設、帳號名稱保留", b.settings["owlSize"] == 130 and b.s["dnd"] is False
      and b.s["accountNames"] == {"a": "Team"} and b.s["timers"] == [])

# 12. 改睡覺時間表：今晚的紀錄重算（同擴充功能）
b = brain()
tick(b, n)
b.bedtime_sleep(n + 1)
b.update_settings({"sleep": {"bedtime": "23:30"}}, n + 2)
check("改就寢時間後今晚重新提醒", [e.kind for e in tick(b, local(2026, 12, 3, 23, 30))] == ["bedtime"])

print(f"全部通過（{len(PASS)} 項）")
