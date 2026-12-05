"""大腦（owl_core）的自動測試：python -I tests/test_core.py（全部通過會印「全部通過」）。"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import owl_core as core  # noqa: E402

PASS = []


def check(name, cond):
    if not cond:
        raise AssertionError(name)
    PASS.append(name)


def local(y, mo, d, h, mi=0, s=0):
    return time.mktime((y, mo, d, h, mi, s, 0, 0, -1))


def brain():
    return core.Brain(core.default_state())


def tick(b, now, dt=1.0, *, open_=True, idle=0.0, act=None, usage=None, started=None):
    return b.tick(now, dt, claude_open=open_, claude_started_at=started, idle=idle,
                  act=act or core.Activity(), usage=usage)


# 1. 顏色門檻
check("40 以內深藍", core.week_color(40) == "navy" and core.week_color(None) == "navy")
check("40.1 橘", core.week_color(40.1) == "orange" and core.week_color(70) == "orange")
check("70.1 紅", core.week_color(70.1) == "red" and core.week_color(100) == "red")
check("光環 >95", not core.week_halo(95) and core.week_halo(95.1) and not core.week_halo(None))

# 2. 過了重置時間就當作歸零
now = local(2026, 12, 3, 14)
check("重置後歸零", core.current_pct(core.Window(80, now - 1), now) == 0.0)
check("重置前照舊", core.current_pct(core.Window(80, now + 60), now) == 80)

# 3. 起身提醒（12-03 使用者定）：從 Claude 啟動起固定每 1 小時一次，不管 Claude 有沒有在工作、中途離開也照算
t0 = local(2026, 12, 3, 9)
b = brain()
tick(b, t0 + 60, started=t0)
check("開：從 Claude 今天啟動算", b.s["day"]["openedAt"] == t0 and b.s["day"]["nextBreak"] == t0 + 3600)
check("腳下：開＋休息倒數", b.foot_label(t0 + 60) == "開 00:01｜休息倒數 00:59")
check("Claude 沒在工作也照算", tick(b, t0 + 3599, started=t0) == []
      and [e.kind for e in tick(b, t0 + 3600, started=t0)] == ["break"])
check("下一次排在滿 2 小時", b.s["day"]["nextBreak"] == t0 + 7200)
tick(b, t0 + 4000, started=t0, idle=1200)
check("中途離開 20 分鐘：不重設，只記一次休息", b.s["day"]["nextBreak"] == t0 + 7200 and b.s["day"]["breaks"] == 1)
tick(b, t0 + 4001, started=t0, idle=1201)
check("同一次離開只算一次", b.s["day"]["breaks"] == 1)
check("滿 2 小時再提醒", [e.kind for e in tick(b, t0 + 7200, started=t0)] == ["break"])
b.break_snooze(t0 + 7230)
check("按「10 分鐘後再提醒」：腳下倒數跟著變", b.foot_label(t0 + 7230) == "開 02:00｜休息倒數 00:10")
check("10 分鐘後再叫一次", tick(b, t0 + 7829, started=t0) == []
      and [e.kind for e in tick(b, t0 + 7830, started=t0)] == ["break"])
check("再提醒不影響整點", b.s["day"]["nextBreak"] == t0 + 10800)
b.break_reset(t0 + 8000)
check("休息重新計時：從按下去起 1 小時", b.next_break_at(t0 + 8000) == t0 + 11600
      and b.foot_label(t0 + 8000) == "開 02:13｜休息倒數 01:00")
check("重新計時後照樣每小時一次", [e.kind for e in tick(b, t0 + 11600, started=t0)] == ["break"]
      and b.s["day"]["nextBreak"] == t0 + 15200)
check("電腦睡眠醒來：錯過的整點不補叫", tick(b, t0 + 15200 + 3 * 3600 + 500, started=t0) == [])
check("醒來後排到下一個整點", b.s["day"]["nextBreak"] == t0 + 15200 + 4 * 3600)
b2 = brain()
b2.s["dnd"] = True
tick(b2, t0 + 60, started=t0)
check("勿擾模式不提醒，時間照排", tick(b2, t0 + 3600, started=t0) == [] and b2.s["day"]["nextBreak"] == t0 + 7200)
check("勿擾模式腳下", b2.foot_label(t0 + 3600) == "開 01:00｜勿擾中")
b3 = brain()
tick(b3, t0 + 60, started=t0)
tick(b3, t0 + 5000, started=t0 + 4900)
check("Claude 關掉重開：重新計時", b3.s["day"]["openedAt"] == t0 + 4900 and b3.s["day"]["nextBreak"] == t0 + 8500)
b4 = brain()
check("貓頭鷹晚開：已經過去的整點不補叫", tick(b4, t0 + 3700, started=t0) == [] and b4.s["day"]["nextBreak"] == t0 + 7200)
b5 = brain()
tick(b5, t0, started=local(2026, 12, 2, 8, 47), idle=900)
check("Claude 昨天就開著、人還沒回來：先不計時", b5.s["day"]["openedAt"] is None and b5.foot_label(t0) == "開 00:00")
tick(b5, t0 + 300, started=local(2026, 12, 2, 8, 47), idle=3)
check("Claude 昨天就開著：從今天第一次動電腦算", b5.s["day"]["openedAt"] == t0 + 300
      and b5.s["day"]["nextBreak"] == t0 + 3900)
b6 = brain()
b6.s["day"].update(key=core.day_key(t0), openedAt=t0 - 600)     # 舊版存檔：有「開」、沒記是哪一次啟動
tick(b6, t0, started=local(2026, 12, 2, 8, 47))
check("舊版存檔升級：開不歸零", b6.s["day"]["openedAt"] == t0 - 600 and b6.s["day"]["nextBreak"] == t0 + 3000)
check("提醒卡沒人按：下一次就是下一個整點", (b6.break_ack(), b6.s["breakSnoozeUntil"])[1] == 0.0)

# 5. 每週門檻：70%、95% 各一次；同時跨兩級只提最高
reset = now + 3 * 86400
u = lambda pct, r=reset: core.Usage(None, core.Window(pct, r), now)  # noqa: E731
b = brain()
ev = tick(b, now, usage=u(72))
check("跨 70%", [(e.kind, e.data["level"]) for e in ev] == [("week_level", 70)])
check("70% 不重複", tick(b, now + 1, usage=u(80)) == [])
ev = tick(b, now + 2, usage=u(96))
check("跨 95%", [(e.kind, e.data["level"]) for e in ev] == [("week_level", 95)])
b = brain()
ev = tick(b, now, usage=u(96))
check("同時跨兩級只提一次", len(ev) == 1 and ev[0].data["level"] == 95 and b.s["weekNotified"]["levels"] == [70, 95])
ev = tick(b, now + 5, usage=u(75, reset + 7 * 86400))
check("新的一週重新計算", [(e.kind, e.data["level"]) for e in ev] == [("week_level", 70)])
b = brain()
check("Claude 沒開不提醒門檻", tick(b, now, usage=u(80), open_=False) == [])

# 6. 5 小時重置提醒
r5 = now + 30
b = brain()
uf = core.Usage(core.Window(60, r5), None, now)
check("還沒到不提醒", tick(b, now, usage=uf) == [])
ev = tick(b, r5 + 1, usage=uf)
check("時間一到提醒", [e.kind for e in ev] == ["five_reset"])
check("只提醒一次", tick(b, r5 + 2, usage=uf) == [])
b = brain()
check("太久以前的重置不提", tick(b, r5 + 3600, usage=uf) == [])
b = brain()
check("用量 0% 的重置不提", tick(b, r5 + 1, usage=core.Usage(core.Window(0, r5), None, now)) == [])

# 7. 長任務完成
b = brain()
old = core.Activity(turn_ends=[core.TurnEnd("s1", now - 50, 400, "answer")])
check("開程式前就做完的不叫", tick(b, now, act=old) == [])
new = core.Activity(turn_ends=[core.TurnEnd("s1", now + 5, 200, "answer")])
ev = tick(b, now + 6, act=new)
check("跑超過 3 分鐘叫一聲", [e.kind for e in ev] == ["long_task"])
check("同一輪不重複叫", tick(b, now + 7, act=new) == [])
short = core.Activity(turn_ends=[core.TurnEnd("s1", now + 20, 100, "answer")])
check("短任務不叫", tick(b, now + 21, act=short) == [])
stopped = core.Activity(turn_ends=[core.TurnEnd("s1", now + 30, 500, "aborted")])
check("被你按停的不叫", tick(b, now + 31, act=stopped) == [])

# 8. 晚上 11 點睡覺提醒
n = local(2026, 12, 3, 23, 5)
b = brain()
ev = tick(b, n)
check("11 點後提醒", [e.kind for e in ev] == ["bedtime"] and ev[0].data["canSnooze"])
check("不會每秒提醒", tick(b, n + 60) == [])
check("30 分鐘後再提醒", [e.kind for e in tick(b, n + 30 * 60 + 1)] == ["bedtime"])
b.bedtime_snooze(n + 31 * 60)
check("再 15 分鐘", tick(b, n + 31 * 60 + 14 * 60) == [] and len(tick(b, n + 31 * 60 + 15 * 60 + 1)) == 1)
b.bedtime_snooze(n + 50 * 60)
ev = tick(b, n + 50 * 60 + 15 * 60 + 1)
check("延 2 次後不能再延", ev and ev[0].data["canSnooze"] is False)
b = brain()
check("晚上 10 點不提醒", tick(b, local(2026, 12, 3, 22, 59)) == [])
check("Claude 沒開不提醒", tick(b, n, open_=False) == [])
check("半夜 1 點也算同一晚", [e.kind for e in tick(brain(), local(2026, 12, 4, 1, 0))] == ["bedtime"])

# 9. 定時提醒
b = brain()
check("可設 3 個", all(b.add_timer(now + 60 * i, f"事{i}") for i in (1, 2, 3)))
check("第 4 個不行", not b.add_timer(now + 999, "x"))
ev = tick(b, now + 61, open_=False)
check("時間到就響（Claude 沒開也響）", [(e.kind, e.data["note"]) for e in ev] == [("timer", "事1")])
check("響過就移除", len(b.s["timers"]) == 2)
check("腳下倒數", b.foot_label(now + 61).startswith("⏰ 0:59 事2"))
b.cancel_timer(b.s["timers"][0]["id"])
check("取消定時", [t["note"] for t in b.s["timers"]] == ["事3"])

# 10. 換日（清晨 5 點）與「開」
b = brain()
tick(b, local(2026, 12, 3, 9), started=local(2026, 12, 3, 8, 30))
check("開：以 Claude 今天啟動的時間為準", b.s["day"]["openedAt"] == local(2026, 12, 3, 8, 30))
b = brain()
tick(b, local(2026, 12, 3, 9), started=local(2026, 12, 2, 8, 47))
check("Claude 昨天就開著：從今天第一次看到算", b.s["day"]["openedAt"] == local(2026, 12, 3, 9))
k1 = core.day_key(local(2026, 12, 4, 4, 59))
check("凌晨 4:59 還算前一天", k1 == "2026-12-03" and core.day_key(local(2026, 12, 4, 5, 0)) == "2026-12-04")
tick(b, local(2026, 12, 3, 11, 15))
check("腳下時間（純數字、補零）", b.foot_label(local(2026, 12, 3, 11, 15)) == "開 02:15｜休息倒數 00:45")

# 11. 讀檔（mod 寫的格式）
with tempfile.TemporaryDirectory() as td:
    td = Path(td)
    (td / "usage.json").write_text(json.dumps({"v": 1, "updatedAt": now * 1000, "sessionId": "x",
                                               "fiveHour": {"percentUsed": 23.5, "resetsAt": "2026-12-03T06:10:00Z"},
                                               "sevenDay": {"percentUsed": 62, "resetsAt": None}}), encoding="utf-8")
    uu = core.read_usage(td / "usage.json")
    check("讀用量", uu.five.pct == 23.5 and uu.week.pct == 62 and uu.week.resets_at is None
          and uu.five.resets_at == local(2026, 12, 3, 14, 10))
    (td / "bad.json").write_text("{壞掉", encoding="utf-8")
    check("壞檔不當掉", core.read_usage(td / "bad.json") is None and core.read_usage(td / "none.json") is None)
    s = td / "sessions"
    s.mkdir()
    base = {"v": 1, "turnRunning": True, "lastPromptAt": (now - 30) * 1000, "lastTurnEndAt": None, "ended": False}
    (s / "a.json").write_text(json.dumps({**base, "sessionId": "a", "updatedAt": (now - 10) * 1000}), encoding="utf-8")
    (s / "b.json").write_text(json.dumps({**base, "sessionId": "b", "updatedAt": (now - 600) * 1000}), encoding="utf-8")
    (s / "c.json").write_text(json.dumps({**base, "sessionId": "c", "updatedAt": (now - 3 * 86400) * 1000}),
                              encoding="utf-8")
    a = core.read_activity(now, s)
    check("讀工作狀態", a.busy and a.sessions == 1 and abs(a.last_prompt - (now - 30)) < 1e-3)
    (s / "a.json").unlink()
    check("太久沒回報的不算在跑", not core.read_activity(now, s).busy)
    check("兩天前的舊檔清掉", not (s / "c.json").exists())
    (td / "state.json").write_text(json.dumps({"v": 1, "dnd": True, "pos": [10, 20], "timers": "壞",
                                               "day": {"breaks": 2, "openedAt": 5.0, "work": 5.0, "junk": 1}}),
                                   encoding="utf-8")
    st = core.load_state(td / "state.json")
    check("讀狀態：好的留下、壞的與舊欄位（做）拿掉", st["dnd"] is True and st["pos"] == [10, 20]
          and st["day"]["breaks"] == 2 and st["day"]["openedAt"] == 5.0 and "work" not in st["day"]
          and "junk" not in st["day"] and st["timers"] == [] and st["v"] == 1)

# 12. 顯示格式
check("腳下數字格式", core.fmt_clock(3600 + 10 * 60) == "01:10" and core.fmt_clock(59) == "00:00"
      and core.fmt_clock(13 * 3600) == "13:00")
check("時間格式", core.fmt_dur(3600 + 5 * 60) == "1 小時 5 分" and core.fmt_dur(3599) == "59 分"
      and core.fmt_dur(7200) == "2 小時" and core.fmt_long(3600 + 5 * 60) == "1 小時 5 分")
check("時段說法", core.fmt_ampm(local(2026, 12, 3, 15, 10)) == "下午 3:10"
      and core.fmt_ampm(local(2026, 12, 3, 0, 5)) == "凌晨 12:05"
      and core.fmt_ampm(local(2026, 12, 3, 12, 10)) == "中午 12:10"
      and core.fmt_ampm(local(2026, 12, 3, 23, 5)) == "晚上 11:05"
      and core.fmt_ampm(local(2026, 12, 3, 9, 30)) == "上午 9:30")
check("別天顯示星期", core.fmt_when(local(2026, 12, 5, 5, 0), local(2026, 12, 3, 9)) == "週六 05:00")

# 13. 資料夾位置：Claude 是 Store 封裝程式，資料實際在 Packages\Claude_…\LocalCache 裡
with tempfile.TemporaryDirectory() as t:
    base = Path(t)
    check("沒有封裝資料夾＝一般位置", core.pick_data_dir({"LOCALAPPDATA": t}) == base / "claude-owl")
    (base / "Packages" / "Claude_new").mkdir(parents=True)
    check("新電腦：封裝裡還沒有快取資料夾也用封裝位置", core.pick_data_dir({"LOCALAPPDATA": t})
          == base / "Packages" / "Claude_new" / "LocalCache" / "Local" / "claude-owl")
    (base / "Packages" / "Claude_new").rmdir()
    (base / "Packages" / "Claude_abc" / "LocalCache" / "Local").mkdir(parents=True)
    (base / "Packages" / "Claude_xyz" / "LocalCache" / "Local" / "claude-owl").mkdir(parents=True)
    (base / "Packages" / "Other_1" / "LocalCache" / "Local" / "claude-owl").mkdir(parents=True)
    check("有封裝資料夾＝用封裝裡、已有資料的那個",
          core.pick_data_dir({"LOCALAPPDATA": t}) == base / "Packages" / "Claude_xyz" / "LocalCache" / "Local" / "claude-owl")
    check("語音工具帶來的位置優先", core.pick_data_dir({"LOCALAPPDATA": t, "CLAUDE_OWL_DIR": r"X:\owl"}) == Path(r"X:\owl"))
_store = list(Path(os.environ.get("LOCALAPPDATA", "")).glob("Packages/Claude_*"))
check("這台電腦的資料位置跟 Claude 的安裝方式一致",
      core.DATA_DIR.name == "claude-owl" and (("Packages" in core.DATA_DIR.parts) == bool(_store)))

# 14. 換帳號（12-03 使用者回報：個人帳號和 Team 帳號切換、或換帳號後重開 Claude，貓頭鷹的用量都沒跟著變）
P, T = "16db43a8-aaaa-4bbb-8ccc-000000000001", "7e57team-aaaa-4bbb-8ccc-000000000002"
with tempfile.TemporaryDirectory() as td:
    td = Path(td)
    s = td / "sessions"
    s.mkdir()

    def sess(name, org, started, prompt=None, updated=now - 5, turn_end=None, ended=False):
        d = {"v": 1, "sessionId": name, "startedAt": started * 1000, "updatedAt": updated * 1000,
             "lastPromptAt": None if prompt is None else prompt * 1000, "turnRunning": False,
             "lastTurnEndAt": None if turn_end is None else turn_end * 1000, "lastTurnMs": None, "ended": ended}
        if org is not None:
            d["org"] = org
        (s / f"{name}.json").write_text(json.dumps(d), encoding="utf-8")

    sess("old", None, now - 9000)
    check("舊版 mod（沒寫帳號）：不知道帳號", core.read_activity(now, s).account is None)
    sess("p1", P, now - 3600, prompt=now - 100)
    check("只有個人帳號的對話：就是個人", core.read_activity(now, s).account == P)
    sess("t1", T, now - 50)
    check("換到 Team、新對話一開：馬上換成 Team（不用等回覆）", core.read_activity(now, s).account == T)
    sess("p1", P, now - 3600, prompt=now - 10)
    check("回到個人帳號送出訊息：換回個人", core.read_activity(now, s).account == P)
    sess("t1", T, now - 50, turn_end=now - 1)
    check("Claude 做完一輪不算人的動作：不會被搶回去", core.read_activity(now, s).account == P)
    sess("t2", T, now - 1, updated=now - 600)
    check("已經關掉的對話不算", core.read_activity(now, s).account == P)
    sess("p1", P, now - 3600, prompt=now - 10, ended=True)
    sess("t1", T, now - 50, updated=now - 900)
    check("Claude 全關了：沿用最後一個帳號", core.read_activity(now, s).account == T)
    check("帳號代號當檔名：怪字元換掉", core.safe_account("ab/c:d") == "ab_c_d" and core.safe_account("") is None)

    ud, legacy = td / "usage", td / "usage.json"
    ud.mkdir()
    (legacy).write_text(json.dumps({"v": 1, "updatedAt": now * 1000, "sessionId": "x",
                                    "sevenDay": {"percentUsed": 88, "resetsAt": None}}), encoding="utf-8")
    check("剛升級、舊對話還在用舊版 mod（沒標帳號）：照舊顯示", core.read_usage_for(P, ud, legacy).week.pct == 88)

    def usage_file(path, org, five, week):
        d = {"v": 1, "updatedAt": now * 1000, "sessionId": "x",
             "fiveHour": {"percentUsed": five, "resetsAt": None}, "sevenDay": {"percentUsed": week, "resetsAt": None}}
        if org is not None:
            d["org"] = org
        path.write_text(json.dumps(d), encoding="utf-8")

    usage_file(ud / f"{P}.json", P, 15, 99)
    usage_file(legacy, P, 15, 99)
    up = core.read_usage_for(P, ud, legacy)
    check("個人帳號：讀自己的那份", up.week.pct == 99 and up.account == P)
    check("Team 還沒讀到用量：顯示「?」，不拿個人帳號的數字充數", core.read_usage_for(T, ud, legacy) is None)
    usage_file(legacy, T, 3, 20)
    check("usage 資料夾還沒有、usage.json 正好是這個帳號：用它", core.read_usage_for(T, ud, legacy).week.pct == 20)
    usage_file(ud / f"{T}.json", T, 4, 21)
    check("Team 讀自己的那份", core.read_usage_for(T, ud, legacy).week.pct == 21)
    check("切回個人：個人的數字還在（沒被 Team 蓋掉）", core.read_usage_for(P, ud, legacy).week.pct == 99)
    usage_file(legacy, None, 50, 60)
    check("舊版 mod：照舊讀 usage.json", core.read_usage_for(None, ud, legacy).week.pct == 60)
    (ud / f"{T}.json").unlink()
    check("已經有新格式資料後：沒標帳號的舊數字不拿來充數", core.read_usage_for(T, ud, legacy) is None)

# 門檻與 5 小時重置提醒：每個帳號各記各的，來回切換不重複提醒
wr = now + 3 * 86400
up = lambda pct: core.Usage(None, core.Window(pct, wr), now, P)          # noqa: E731
ut = lambda pct: core.Usage(None, core.Window(pct, wr + 999), now, T)    # noqa: E731
b = brain()
check("個人 96%：提醒 95%", [e.data["level"] for e in tick(b, now, usage=up(96))] == [95])
check("切到 Team 50%：不提醒", tick(b, now + 1, usage=ut(50)) == [])
check("切回個人：不重複提醒", tick(b, now + 2, usage=up(97)) == [])
check("Team 過 70%：Team 自己提醒一次", [e.data["level"] for e in tick(b, now + 3, usage=ut(72))] == [70])
check("再切回個人還是不重複", tick(b, now + 4, usage=up(98)) == [])
b = core.Brain(core.load_state(Path(tempfile.gettempdir()) / "owl_no_such_state.json"))
b.s["weekNotified"] = {"key": wr, "levels": [70, 95]}                    # 舊版存檔：已提醒過這一週
check("舊版存檔升級：同一週不重複提醒", tick(b, now, usage=up(99)) == [] and b.s["weekNotifiedBy"][P]["levels"] == [70, 95])
r5p, r5t = now + 30, now + 90
b = brain()
fp = core.Usage(core.Window(60, r5p), None, now, P)
ft = core.Usage(core.Window(40, r5t), None, now, T)
check("個人 5 小時重置：提醒", [e.kind for e in tick(b, r5p + 1, usage=fp)] == ["five_reset"])
check("Team 自己的重置：也提醒", [e.kind for e in tick(b, r5t + 1, usage=ft)] == ["five_reset"])
check("切回個人：不重複提醒", tick(b, r5t + 2, usage=fp) == [])
b = brain()
b.s["fiveResetNotified"] = r5p                                             # 舊版存檔：已提醒過這一次
check("舊版存檔升級：已提醒過的重置不再提", tick(b, r5p + 1, usage=fp) == [])

# 帳號名稱：從 Claude Code 登入紀錄讀方案；讀到就記住
with tempfile.TemporaryDirectory() as td:
    cfg = Path(td) / ".claude.json"
    cfg.write_text(json.dumps({"oauthAccount": {"organizationUuid": P, "organizationType": "claude_max"}}), encoding="utf-8")
    known = {}
    check("個人帳號名稱", core.account_label(P, known, now, cfg) == "個人（Max）" and known == {P: "個人（Max）"})
    check("登入紀錄裡沒有的帳號：另一個帳號", core.account_label(T, known, now, cfg) == "另一個帳號")
    cfg.write_text(json.dumps({"oauthAccount": {"organizationUuid": T, "organizationType": "claude_team"}}), encoding="utf-8")
    check("10 分鐘內不重讀登入紀錄", core.account_label(T, known, now + 60, cfg) == "另一個帳號")
    check("之後再讀：認出 Team", core.account_label(T, known, now + core.LABEL_RECHECK + 1, cfg) == "Team")
    check("登入紀錄換成 Team 了，個人帳號的名稱還記得", core.account_label(P, known, now, cfg) == "個人（Max）")
    b = brain()
    b.s["accountNames"] = dict(known)
    lines = b.info_lines(now, None, "off", T)
    check("滑過去看：寫出帳號、說明還沒讀到", lines[0] == "帳號：Team" and lines[1].startswith("這個帳號還沒讀到用量"))
    lines = b.info_lines(now, core.Usage(core.Window(15, None), core.Window(99, None), now - 60, P), "off", P)
    check("滑過去看：個人帳號的用量", lines[0] == "帳號：個人（Max）" and lines[1] == "5 小時：剩 85%")
    check("舊版 mod（不知道帳號）：照舊不寫帳號", not b.info_lines(now, None, "off")[0].startswith("帳號"))

print(f"全部通過（{len(PASS)} 項）")
