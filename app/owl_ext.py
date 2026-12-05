"""和 Chrome 擴充功能「NightOwl」共用的規則：設定值、多語文字、睡覺時間表、顯示格式。

照擴充功能的 shared/storage-schema.js、shared/schedule-utils.js、background/brain.js 一條一條翻成 Python，
行為（預設值、範圍、進位方式、換日時間）都跟擴充功能一樣；桌面版自己多的兩項設定：
  alwaysShow（其他程式在前面時也顯示）、voiceAutosend（說完話自動送出）。
文字來自 i18n/nightowl_i18n.json（由擴充功能的 shared/i18n.js 匯出，18 種語言），桌面版新增的字在 DESKTOP_I18N。
時間一律 epoch 秒（擴充功能用毫秒，進出網頁時才換算）。這個檔不碰畫面，方便單獨測試（tests/test_settings.py）。
"""
from __future__ import annotations

import copy
import json
import math
import re
import time
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent

# ---------------------------------------------------------------- 平台

PLATFORMS = {
    "claude": {"id": "claude", "name": "Claude", "short": "CL", "color": "#D97757"},
    "codex": {"id": "codex", "name": "GPT / Codex", "short": "CX", "color": "#10A37F"},
    "gemini": {"id": "gemini", "name": "Gemini", "short": "GM", "color": "#4285F4"},
}
PLATFORM_ORDER_DEFAULT = ["codex", "gemini", "claude"]
SHORT_NAMES = {"codex": "Codex", "gemini": "Gemini", "claude": "Claude"}

EVENT_PRIORITY = {"bedtime": 6, "timer": 5, "break": 4, "week_level": 3, "five_reset": 2,
                  "pre_bedtime": 1, "summary": 0}
# 各種提醒卡多久沒人按就自動關（秒；擴充功能的 autoCloseMs）
AUTO_CLOSE = {"bedtime": 180, "timer": 90, "break": 120, "week_level": 60, "five_reset": 45,
              "summary": 30, "pre_bedtime": 45}

# ---------------------------------------------------------------- 設定

def default_sleep() -> dict:
    return {"enabled": True, "bedtime": "23:00", "useWeekendSchedule": False, "weekendBedtime": "00:00",
            "wakeTime": "05:00", "preRemindMin": 0, "repeatIntervalMin": 30, "snoozeMin": 15, "maxSnoozes": 2}


def default_settings() -> dict:
    return {
        "enabled": True, "language": "zh-TW", "dnd": False, "soundEnabled": True, "soundVolume": 0.7,
        "owlSize": 130, "owlPos": None, "edgeAutoHide": True, "platformOrder": list(PLATFORM_ORDER_DEFAULT),
        "generalDisplayMode": "auto", "pinnedPlatform": "codex", "hiddenHosts": [], "allSitesEnabled": False,
        "breakIntervalMin": 60, "sleep": default_sleep(),
        # 桌面版自己的
        "alwaysShow": False, "voiceAutosend": True,
    }


def _num(v):
    if isinstance(v, bool):
        return float(v)
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _clamp(v, lo, hi, fallback):
    f = _num(v)
    if f is None:
        return fallback
    return min(hi, max(lo, f))


def js_round(x: float) -> int:
    """JavaScript 的 Math.round（.5 一律往上），不用 Python 的五取偶。"""
    return int(math.floor(x + 0.5))


_HHMM = re.compile(r"^(\d{1,2}):(\d{2})$")


def parse_hhmm(s, fallback_min: int = 23 * 60) -> int:
    if not isinstance(s, str):
        return fallback_min
    m = _HHMM.match(s.strip())
    if not m:
        return fallback_min
    hh, mm = int(m.group(1)), int(m.group(2))
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        return fallback_min
    return hh * 60 + mm


def format_hhmm(total_min: float) -> str:
    w = int(math.floor(total_min)) % 1440
    return f"{w // 60:02d}:{w % 60:02d}"


def _valid_hhmm(v, fallback: str) -> str:
    if isinstance(v, str) and _HHMM.match(v.strip()):
        mins = parse_hhmm(v, -1)
        if mins >= 0:
            return format_hhmm(mins)
    return fallback


LANG_CODES: list[str] = []


def sanitize_language(v, fallback="zh-TW") -> str:
    return v if isinstance(v, str) and v in _i18n()["codes"] else fallback


def sanitize_sleep(inp, base=None) -> dict:
    d = default_sleep()
    if isinstance(base, dict):
        d.update(base)
    if not isinstance(inp, dict):
        return d
    raw = _num(inp["maxSnoozes"]) if "maxSnoozes" in inp else _num(d["maxSnoozes"])
    ms = d["maxSnoozes"]
    if raw is not None:
        ms = -1 if raw < 0 else min(10, max(0, js_round(raw)))
    g = lambda k: inp[k] if k in inp else d[k]  # noqa: E731
    return {
        "enabled": bool(g("enabled")),
        "bedtime": _valid_hhmm(inp.get("bedtime"), d["bedtime"]),
        "useWeekendSchedule": bool(g("useWeekendSchedule")),
        "weekendBedtime": _valid_hhmm(inp.get("weekendBedtime"), d["weekendBedtime"]),
        "wakeTime": _valid_hhmm(inp.get("wakeTime"), d["wakeTime"]),
        "preRemindMin": js_round(_clamp(g("preRemindMin"), 0, 60, d["preRemindMin"])),
        "repeatIntervalMin": js_round(_clamp(g("repeatIntervalMin"), 5, 120, d["repeatIntervalMin"])),
        "snoozeMin": js_round(_clamp(g("snoozeMin"), 5, 60, d["snoozeMin"])),
        "maxSnoozes": ms,
    }


def _sanitize_pos(pos):
    if not isinstance(pos, dict):
        return None
    out = {}
    for k in ("x", "y"):
        f = _num(pos.get(k))
        if f is not None:
            out[k] = js_round(f)
    for k in ("xRatio", "yRatio"):
        f = _num(pos.get(k))
        if f is not None:
            out[k] = min(1.0, max(0.0, f))
    return out or None


def _sanitize_order(v, base):
    if isinstance(v, list) and len(v) == 3 and sorted(v) == sorted(PLATFORM_ORDER_DEFAULT):
        return list(v)
    if isinstance(base, list) and len(base) == 3 and sorted(base) == sorted(PLATFORM_ORDER_DEFAULT):
        return list(base)
    return list(PLATFORM_ORDER_DEFAULT)


def sanitize_settings(inp, current=None) -> dict:
    """照擴充功能 sanitizeSettings：patch（inp）蓋在 current 上，每一項檢查型別與範圍。"""
    base = default_settings()
    if isinstance(current, dict):
        base.update(copy.deepcopy(current))
    if not isinstance(inp, dict):
        inp = {}
    g = lambda k: inp[k] if k in inp else base.get(k)  # noqa: E731
    modes = ("auto", "highest", "pinned")
    plats = ("claude", "codex", "gemini")
    hosts = inp.get("hiddenHosts") if isinstance(inp.get("hiddenHosts"), list) else base.get("hiddenHosts") or []
    clean_hosts = []
    for h in hosts:
        if isinstance(h, str) and h.strip() and h.strip().lower() not in clean_hosts:
            clean_hosts.append(h.strip().lower())
    return {
        "enabled": bool(g("enabled")),
        "language": sanitize_language(g("language"), sanitize_language(base.get("language"))),
        "dnd": bool(g("dnd")),
        "soundEnabled": bool(g("soundEnabled")),
        "soundVolume": round(_clamp(g("soundVolume"), 0, 1, 0.7), 2),
        "owlSize": js_round(_clamp(g("owlSize"), 72, 260, 130)),
        "owlPos": _sanitize_pos(g("owlPos")),
        "edgeAutoHide": bool(g("edgeAutoHide")) if g("edgeAutoHide") is not None else True,
        "platformOrder": _sanitize_order(inp.get("platformOrder"), base.get("platformOrder")),
        "generalDisplayMode": inp.get("generalDisplayMode") if inp.get("generalDisplayMode") in modes
        else (base.get("generalDisplayMode") if base.get("generalDisplayMode") in modes else "auto"),
        "pinnedPlatform": inp.get("pinnedPlatform") if inp.get("pinnedPlatform") in plats
        else (base.get("pinnedPlatform") if base.get("pinnedPlatform") in plats else "claude"),
        "hiddenHosts": clean_hosts,
        "allSitesEnabled": bool(g("allSitesEnabled")),
        "breakIntervalMin": js_round(_clamp(g("breakIntervalMin"), 0, 240, 60)),
        "sleep": sanitize_sleep(inp.get("sleep"), base.get("sleep")),
        "alwaysShow": bool(g("alwaysShow")),
        "voiceAutosend": bool(g("voiceAutosend")),
    }

# ---------------------------------------------------------------- 多語文字

DESKTOP_I18N = {
    "zh-TW": {
        "desktopAlwaysShow": "其他程式在前面時也顯示",
        "desktopVoiceAutosend": "說完話自動送出",
        "desktopQuit": "結束貓頭鷹程式",
        "desktopTrayTip": "Claude 貓頭鷹",
        "desktopBackHome": "回到 Claude 視窗右下角",
        "desktopShowOwl": "顯示浮動貓頭鷹",
        "desktopVoiceFailTitle": "語音自動送出沒有開成",
        "desktopToastAlwaysOn": "其他程式在前面時也會顯示貓頭鷹",
        "desktopToastAlwaysOff": "只在 Claude 或其他 AI 程式在前面時顯示",
        "desktopToastVoiceOn": "已開啟說完話自動送出（按 Caps Lock 說話）",
        "desktopToastVoiceOff": "已關閉說完話自動送出",
        "desktopQualityLocal": "本機同步",
        "desktopNoSource": "桌面版還讀不到 {plat} 的用量",
        "desktopNoUsageYet": "還沒讀到用量：在 Claude 送出一則訊息、它回覆後就有",
        "desktopHideSiteNA": "（桌面版不適用）",
        "desktopNoWeb": "設定頁開不起來：找不到 Microsoft Edge",
        "desktopVoiceMissing": "（還沒安裝）",
    },
    "en": {
        "desktopAlwaysShow": "Show even when other apps are in front",
        "desktopVoiceAutosend": "Auto-send after you finish speaking",
        "desktopQuit": "Quit NightOwl",
        "desktopTrayTip": "Claude NightOwl",
        "desktopBackHome": "Back to the Claude window corner",
        "desktopShowOwl": "Show floating owl",
        "desktopVoiceFailTitle": "Voice auto-send could not start",
        "desktopToastAlwaysOn": "The owl now shows over other apps",
        "desktopToastAlwaysOff": "The owl shows only when Claude or another AI app is in front",
        "desktopToastVoiceOn": "Voice auto-send on (hold Caps Lock to talk)",
        "desktopToastVoiceOff": "Voice auto-send off",
        "desktopQualityLocal": "Local sync",
        "desktopNoSource": "The desktop app cannot read {plat} usage yet",
        "desktopNoUsageYet": "No usage yet: send Claude a message and wait for the reply",
        "desktopHideSiteNA": " (not used on desktop)",
        "desktopNoWeb": "Settings page unavailable: Microsoft Edge not found",
        "desktopVoiceMissing": " (not installed)",
    },
}

_I18N_CACHE: dict | None = None


def _i18n() -> dict:
    global _I18N_CACHE
    if _I18N_CACHE is None:
        try:
            d = json.loads((HERE / "i18n" / "nightowl_i18n.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {"languages": [{"code": "zh-TW", "dir": "ltr"}], "translations": {"zh-TW": {}}}
        tr = d.get("translations") or {}
        for code, extra in DESKTOP_I18N.items():
            tr.setdefault(code, {}).update(extra)
        _I18N_CACHE = {"languages": d.get("languages") or [], "tr": tr,
                       "codes": {l.get("code") for l in d.get("languages") or []} | {"zh-TW", "en"}}
    return _I18N_CACHE


def normalize_lang(code) -> str:
    return code if isinstance(code, str) and code in _i18n()["codes"] else "zh-TW"


def languages() -> list[dict]:
    return list(_i18n()["languages"])


def is_rtl(code) -> bool:
    c = normalize_lang(code)
    return any(l.get("code") == c and l.get("dir") == "rtl" for l in _i18n()["languages"])


def t(lang, key: str, params: dict | None = None) -> str:
    """同擴充功能 i18n.t：先找該語言，沒有就英文，再沒有就繁中，再沒有就回 key 本身。"""
    tr = _i18n()["tr"]
    code = normalize_lang(lang)
    s = tr.get(code, {}).get(key)
    if s is None:
        s = DESKTOP_I18N["en"].get(key) if code not in DESKTOP_I18N else None
    if s is None:
        s = tr.get("en", {}).get(key)
    if s is None:
        s = tr.get("zh-TW", {}).get(key)
    if s is None:
        return str(key)
    if params:
        s = re.sub(r"\{(\w+)\}", lambda m: "" if params.get(m.group(1)) is None else str(params[m.group(1)]), s)
    return str(s)

# ---------------------------------------------------------------- 時間表

def _local(t_sec: float) -> datetime:
    return datetime.fromtimestamp(t_sec)


def _ts(d: datetime) -> float:
    return d.timestamp()


def logical_date(now: float, wake_time: str = "05:00") -> datetime:
    """起床時間以前算前一天（熬夜到半夜仍算同一晚）。回傳那一天的 00:00（本機時間）。"""
    wake = parse_hhmm(wake_time, 5 * 60)
    d = _local(now)
    day = datetime(d.year, d.month, d.day)
    if d.hour * 60 + d.minute < wake:
        day -= timedelta(days=1)
    return day


def day_key(now: float, wake_time: str = "05:00") -> str:
    return logical_date(now, wake_time).strftime("%Y-%m-%d")


def _at(day: datetime, add_days: int, minutes: int) -> datetime:
    base = day + timedelta(days=add_days)
    return datetime(base.year, base.month, base.day, minutes // 60, minutes % 60)


def bedtime_window(ld: datetime, sleep: dict) -> dict:
    """某一晚的睡覺時段：從就寢時間到隔天起床時間（週五、週六晚可用假日就寢時間）。"""
    sleep = sleep or {}
    wake = parse_hhmm(sleep.get("wakeTime"), 5 * 60)
    weekend = bool(sleep.get("useWeekendSchedule")) and ld.weekday() in (4, 5)   # 週五晚、週六晚
    bed_str = (sleep.get("weekendBedtime") or "00:00") if weekend else (sleep.get("bedtime") or "23:00")
    bed = parse_hhmm(bed_str, 0 if weekend else 23 * 60)
    start = _ts(_at(ld, 1 if bed < wake else 0, bed))
    end = _ts(_at(ld, 1, wake))
    pre = max(0.0, _num(sleep.get("preRemindMin")) or 0)
    return {"dayKey": ld.strftime("%Y-%m-%d"), "start": start, "end": end,
            "pre": start - pre * 60 if pre > 0 else None, "bedtimeStr": format_hhmm(bed),
            "wakeTimeStr": format_hhmm(wake), "isWeekend": weekend}


def current_window(now: float, sleep: dict) -> dict:
    return bedtime_window(logical_date(now, (sleep or {}).get("wakeTime") or "05:00"), sleep)


def in_bedtime(now: float, sleep: dict) -> bool:
    if (sleep or {}).get("enabled") is False:
        return False
    w = current_window(now, sleep)
    return w["start"] <= now < w["end"]


def in_pre_bedtime(now: float, sleep: dict) -> bool:
    if (sleep or {}).get("enabled") is False:
        return False
    w = current_window(now, sleep)
    return w["pre"] is not None and w["pre"] <= now < w["start"]


def next_bedtime(now: float, sleep: dict) -> float | None:
    if (sleep or {}).get("enabled") is False:
        return None
    ld = logical_date(now, sleep.get("wakeTime") or "05:00")
    w = bedtime_window(ld, sleep)
    if now < w["start"]:
        return w["start"]
    return bedtime_window(ld + timedelta(days=1), sleep)["start"]


def next_break_epoch(anchor: float | None, now: float, interval_min: float = 60) -> float:
    iv = max(1.0, _num(interval_min) or 60) * 60
    if anchor is None:
        return now + iv
    if now < anchor:
        return anchor + iv
    return anchor + (math.floor((now - anchor) / iv) + 1) * iv

# ---------------------------------------------------------------- 顯示格式（跟擴充功能一樣的字）

def fmt_minutes_hm(total_min: int, lang="zh-TW") -> str:
    h, m = divmod(int(total_min), 60)
    if h and m:
        return t(lang, "fmtDurHM", {"h": h, "m": m})
    if h:
        return t(lang, "fmtDurH", {"h": h})
    return t(lang, "fmtDurM", {"m": m})


def fmt_duration(seconds: float, lang="zh-TW") -> str:
    return fmt_minutes_hm(int(max(0, seconds or 0) // 60), lang)


def fmt_long_duration(seconds: float, lang="zh-TW") -> str:
    return fmt_minutes_hm(js_round(max(0, seconds or 0) / 60), lang)


def fmt_compact(seconds: float, lang="zh-TW") -> str:
    total = int(max(0, seconds or 0) // 60)
    if total < 60:
        return t(lang, "fmtCompactMin", {"m": total})
    h, m = divmod(total, 60)
    return t(lang, "fmtCompactHM", {"h": h, "m": m}) if m else t(lang, "fmtCompactH", {"h": h})


def fmt_clock(seconds: float) -> str:
    h, m = divmod(int(max(0, seconds) // 60), 60)
    return f"{h:02d}:{m:02d}"


def fmt_ampm(t_sec: float, lang="zh-TW") -> str:
    d = _local(t_sec)
    h = d.hour
    idx = 0 if h < 5 else 1 if h < 12 else 2 if h < 13 else 3 if h < 18 else 4
    tags = t(lang, "fmtDayTags").split(",")
    return t(lang, "fmtClockAmPm", {"tag": tags[idx] if idx < len(tags) else "", "h12": h % 12 or 12,
                                    "mm": f"{d.minute:02d}", "hhmm": f"{h:02d}:{d.minute:02d}"})


def _js_weekday(d: datetime) -> int:
    return (d.weekday() + 1) % 7          # JS getDay()：週日 0


def fmt_when(target: float, now: float, lang="zh-TW") -> str:
    a, b = _local(target), _local(now)
    if a.date() == b.date():
        return fmt_ampm(target, lang)
    wd = t(lang, "fmtWeekdays").split(",")
    return t(lang, "fmtWeekdayShort", {"weekday": wd[_js_weekday(a)], "hhmm": f"{a.hour:02d}:{a.minute:02d}"})


def fmt_reset_countdown(resets_at: float | None, now: float, lang="zh-TW") -> str:
    if resets_at is None:
        return ""
    diff = resets_at - now
    if diff <= 0:
        return t(lang, "fmtResetFullNow")
    return t(lang, "fmtResetFull", {"when": fmt_when(resets_at, now, lang), "dur": fmt_long_duration(diff, lang)})


def fmt_ago(seconds: float, lang="zh-TW") -> str:
    s = max(0, seconds or 0)
    if s < 90:
        return t(lang, "fmtJustNow")
    if s < 3600:
        return t(lang, "fmtMinsAgo", {"n": int(s // 60)})
    if s < 86400:
        return t(lang, "fmtHoursAgo", {"n": int(s // 3600)})
    return t(lang, "fmtDaysAgo", {"n": int(s // 86400)})


def fmt_next_bedtime(next_t: float | None, now: float, lang="zh-TW") -> str:
    if next_t is None:
        return t(lang, "fmtNextBedOff")
    a, b = _local(next_t), _local(now)
    hhmm = f"{a.hour:02d}:{a.minute:02d}"
    if a.date() == b.date():
        return t(lang, "fmtNextBedTodayEarly" if a.hour < 5 else "fmtNextBedTonight", {"hhmm": hhmm})
    if a.date() == (b + timedelta(days=1)).date():
        return t(lang, "fmtNextBedTomorrowEarly" if a.hour < 5 else "fmtNextBedTomorrow", {"hhmm": hhmm})
    wd = t(lang, "fmtWeekdays").split(",")
    return t(lang, "fmtNextBedWeekday", {"weekday": wd[_js_weekday(a)], "hhmm": hhmm})


def week_tier(pct: float | None) -> str:
    """每週用量 → 顏色等級：≤40 深藍、≤70 橘、≤95 紅、>95 紅＋光環。"""
    if pct is None:
        return "navy"
    if pct <= 40:
        return "navy"
    if pct <= 70:
        return "orange"
    if pct <= 95:
        return "red"
    return "red_halo"


def is_pomodoro(note: str, minutes: float, explicit: bool = False) -> bool:
    return bool(explicit) or bool(re.search(r"番茄|pomodoro|🍅", note or "", re.I)) or js_round(minutes) == 25


def daily_summary_lines(stats: dict, away: int, settings: dict) -> list[str]:
    """今日總結三行（擴充功能 buildDailySummary）。"""
    lang = normalize_lang((settings or {}).get("language"))
    p_sec = stats.get("platformSec") or {}
    prompts = stats.get("prompts") or {}
    ai = sum(p_sec.get(k, 0) or 0 for k in ("codex", "gemini", "claude"))
    gen = stats.get("generalSec") or 0
    if (settings or {}).get("allSitesEnabled"):
        l1 = t(lang, "sumLine1All", {"total": fmt_duration(ai + gen, lang), "ai": fmt_compact(ai, lang),
                                      "gen": fmt_compact(gen, lang), "away": away})
    else:
        l1 = t(lang, "sumLine1AI", {"ai": fmt_duration(ai, lang), "away": away})
    order = _sanitize_order((settings or {}).get("platformOrder"), None)
    parts = [t(lang, "sumPlatItem", {"name": SHORT_NAMES[p], "dur": fmt_compact(p_sec.get(p, 0) or 0, lang),
                                     "cnt": prompts.get(p, 0) or 0}) for p in order]
    l2 = t(lang, "sumLine2", {"parts": " · ".join(parts)})
    done, pomo = stats.get("timersCompleted") or 0, stats.get("pomodorosCompleted") or 0
    l3 = (t(lang, "sumLine3Pomo", {"total": done, "pomo": pomo}) if pomo > 0
          else t(lang, "sumLine3Plain", {"total": done}))
    return [l1, l2, l3]


def default_daily_stats() -> dict:
    return {"platformSec": {"codex": 0, "gemini": 0, "claude": 0}, "generalSec": 0,
            "prompts": {"codex": 0, "gemini": 0, "claude": 0}, "timersCompleted": 0, "pomodorosCompleted": 0,
            "lastHeartbeatAt": None, "isSystemIdle": False}
