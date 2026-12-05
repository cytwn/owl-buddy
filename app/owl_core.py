"""貓頭鷹的「大腦」：讀資料、算時間、決定什麼時候提醒。

這個檔不碰畫面也不碰 Windows，所有時間都由呼叫的人傳進來，方便單獨測試（tests/test_core.py）。
時間一律用 epoch 秒（time.time()）；顯示時才換成本機時間（台灣時間）。
"""
from __future__ import annotations

import json
import math
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

import owl_ext as ext


def pick_data_dir(env=os.environ) -> Path:
    """資料夾位置。Claude 桌面版是 Microsoft Store 封裝的程式：mod 在它裡面寫 %LOCALAPPDATA%\\claude-owl，
    Windows 會悄悄改放到 %LOCALAPPDATA%\\Packages\\Claude_…\\LocalCache\\Local\\claude-owl，封裝外面的程式看不到。
    所以直接指定那個實際位置：不論貓頭鷹是 Claude 叫起來的，還是從桌面／開機捷徑叫起來的，讀到的都是同一份。"""
    if env.get("CLAUDE_OWL_DIR"):                      # 貓頭鷹叫語音工具時會帶這個，兩邊才會用同一個資料夾
        return Path(env["CLAUDE_OWL_DIR"])
    base = Path(env.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local"))
    # 只要裝的是 Store 版 Claude（有 Packages\Claude_… 資料夾）就用它，裡面的 LocalCache\Local 還沒建也一樣：
    # 新電腦第一次裝好、mod 還沒寫過資料時，貓頭鷹才不會先選到一般位置、要重開才對。已有資料的優先。
    pkgs = sorted((p / "LocalCache" / "Local" for p in base.glob("Packages/Claude_*") if p.is_dir()),
                  key=lambda p: not (p / "claude-owl").exists())
    return (pkgs[0] if pkgs else base) / "claude-owl"


DATA_DIR = pick_data_dir()
USAGE_FILE = DATA_DIR / "usage.json"          # mod 寫：最後一次讀到的 5 小時／每週用量（任何帳號；舊版 mod 只寫這個）
USAGE_DIR = DATA_DIR / "usage"                # mod 寫：每個帳號一份 usage\<帳號>.json（12-03 起；切換帳號不會互相蓋掉）
CLAUDE_CONFIG = Path.home() / ".claude.json"  # Claude Code 的登入紀錄：只讀帳號方案（claude_max、claude_team…）來顯示帳號名稱
SESSIONS_DIR = DATA_DIR / "sessions"          # mod 寫：每個工作階段在不在工作
STATE_FILE = DATA_DIR / "owl_state.json"      # 貓頭鷹自己記：位置、今天的時間、提醒紀錄
VOICE_STATE_FILE = DATA_DIR / "voice_state.json"  # 語音工具寫：idle／rec／busy／off

DAY_START_HOUR = 5            # 每天清晨 5 點換日：熬夜到半夜仍算同一天
IDLE_BREAK = 5 * 60           # 電腦閒置滿 5 分鐘＝離開座位一次（只記次數，不影響休息計時）
ACTIVE_NOW = 60               # 1 分鐘內動過鍵盤滑鼠＝人在電腦前
BREAK_EVERY = 60 * 60         # 從 Claude 啟動起，固定每 1 小時提醒起身（12-03 使用者定：不管 Claude 有沒有在工作、中途離開也照算）
BREAK_SNOOZE = 10 * 60        # 「10 分鐘後再提醒」
BREAK_LATE = 2 * 60           # 電腦睡眠醒來時，錯過超過 2 分鐘的整點不補叫
SESSION_STALE = 3 * 60        # 工作階段 3 分鐘沒回報＝當作已關（mod 每分鐘回報一次）
LONG_TASK = 3 * 60            # Claude 一輪跑超過 3 分鐘才叫一聲
BEDTIME_HOUR = 23             # 晚上 11 點後提醒睡覺（到清晨 5 點）
BEDTIME_REPEAT = 30 * 60      # 之後每 30 分鐘再提醒
BEDTIME_SNOOZE = 15 * 60      # 「再 15 分鐘」
BEDTIME_MAX_SNOOZE = 2        # 最多延 2 次
MAX_TIMERS = 3                # 最多同時 3 個定時提醒
TIMER_LABEL_WINDOW = 10 * 60  # 最後 10 分鐘倒數直接顯示在腳下
WEEK_LEVELS = (70, 95)        # 每週用量跨過這兩個門檻各提醒一次
RESET_FRESH = 10 * 60         # 5 小時重置後 10 分鐘內發現才提醒（太久以前的重置就不提了）

WEEKDAYS = "一二三四五六日"


# ---------------------------------------------------------------- 讀檔

def read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write_json_atomic(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def parse_iso(s) -> float | None:
    if not isinstance(s, str) or not s:
        return None
    import datetime as _dt
    try:
        return _dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


@dataclass
class Window:
    pct: float                  # 已用 %，0–100
    resets_at: float | None     # 何時重置（epoch 秒）


@dataclass
class Usage:
    five: Window | None
    week: Window | None
    updated_at: float           # mod 讀到這組數字的時間
    account: str | None = None  # 哪個帳號的數字（組織代號）；舊版 mod 寫的沒有


def safe_account(org) -> str | None:
    """帳號代號 → 檔名用的寫法，和 mod 的 account() 一致：只留英數字和連字號。"""
    if not isinstance(org, str) or not org:
        return None
    return re.sub(r"[^A-Za-z0-9-]", "_", org)


def read_usage(path: Path = USAGE_FILE) -> Usage | None:
    d = read_json(path)
    if not isinstance(d, dict):
        return None

    def win(x):
        if not isinstance(x, dict) or not isinstance(x.get("percentUsed"), (int, float)):
            return None
        return Window(float(x["percentUsed"]), parse_iso(x.get("resetsAt")))

    five, week = win(d.get("fiveHour")), win(d.get("sevenDay"))
    if five is None and week is None:
        return None
    return Usage(five, week, float(d.get("updatedAt") or 0) / 1000, safe_account(d.get("org")))


def read_usage_for(account: str | None, folder: Path = USAGE_DIR, legacy: Path = USAGE_FILE) -> Usage | None:
    """現在用的帳號的用量。換帳號後，那個帳號還沒讀到用量就回 None（顯示「?」），不拿別的帳號的數字充數。
    不知道現在是哪個帳號（舊版 mod，工作階段檔沒寫帳號）時，照舊讀 usage.json。"""
    if account is None:
        return read_usage(legacy)
    u = read_usage(folder / f"{account}.json")
    if u is not None:
        return u
    u = read_usage(legacy)                       # 新版 mod 剛寫、usage 資料夾還沒有這個帳號：usage.json 是同一個帳號才用
    if u is not None and u.account == account:
        return u
    # 剛升級的過渡期：還在跑的舊對話用的是舊版 mod，寫的 usage.json 沒標帳號；還沒有任何帳號的新格式資料前，照舊顯示它
    if u is not None and u.account is None and not any(folder.glob("*.json")):
        return u
    return None


_PLAN_NAMES = {"claude_max": "個人（Max）", "claude_pro": "個人（Pro）", "claude_free": "個人（免費）",
               "claude_team": "Team", "claude_enterprise": "Enterprise"}
LABEL_RECHECK = 10 * 60       # 還不知道名稱的帳號，每 10 分鐘再看一次登入紀錄（檔案很大，不每秒讀）
_label_checked: dict[str, float] = {}


def account_label(account: str | None, known: dict, now: float, config: Path | None = None) -> str | None:
    """帳號代號 → 給人看的名稱（個人（Max）、Team…）。名稱只從 Claude Code 的登入紀錄讀方案；
    讀到就記進 known（存在貓頭鷹的存檔，之後登入紀錄換成別的帳號也記得）。不知道的叫「另一個帳號」。"""
    if account is None:
        return None
    if account in known:
        return known[account]
    if now - _label_checked.get(account, -LABEL_RECHECK) >= LABEL_RECHECK:
        _label_checked[account] = now
        d = read_json(config or CLAUDE_CONFIG)
        oa = d.get("oauthAccount") if isinstance(d, dict) else None
        if isinstance(oa, dict) and safe_account(oa.get("organizationUuid")) == account \
                and oa.get("organizationType") in _PLAN_NAMES:
            known[account] = _PLAN_NAMES[oa["organizationType"]]
            return known[account]
    return "另一個帳號"


def current_pct(w: Window | None, now: float) -> float | None:
    """讀到的數字如果已經過了重置時間，就當作歸零（新的視窗還沒人用）。"""
    if w is None:
        return None
    if w.resets_at is not None and now >= w.resets_at:
        return 0.0
    return w.pct


def week_color(pct: float | None) -> str:
    """每週用量 → 身體顏色：≤40 深藍、41–70 橘、71 以上紅。"""
    if pct is None or pct <= 40:
        return "navy"
    if pct <= 70:
        return "orange"
    return "red"


def week_halo(pct: float | None) -> bool:
    return pct is not None and pct > 95


@dataclass
class TurnEnd:
    session: str
    end: float
    seconds: float | None
    reason: str | None


@dataclass
class Activity:
    busy: bool = False                  # 有任何工作階段正在執行（目前只記錄，計時不再看它）
    last_prompt: float | None = None    # 你最後一次送出訊息（同上）
    sessions: int = 0                   # 還活著的工作階段數
    turn_ends: list[TurnEnd] = field(default_factory=list)
    account: str | None = None          # 現在用的帳號：最近一次開啟或送出訊息的工作階段的帳號（舊版 mod 沒寫就是 None）


def read_activity(now: float, folder: Path = SESSIONS_DIR) -> Activity:
    act = Activity()
    try:
        files = list(folder.glob("*.json"))
    except OSError:
        return act
    # 帳號：換帳號、重開 Claude 時，新帳號的工作階段一開始就會寫檔，所以「最近開啟或送出訊息」的那個就是現在的帳號。
    # 只看人的動作（開啟、送出），不看 Claude 做完一輪：舊帳號背景做完不該把貓頭鷹搶回去。
    # 還活著的優先；全都關了（Claude 沒開）就沿用最後一個。
    best_alive: tuple[float, str] | None = None
    best_any: tuple[float, str] | None = None
    for p in files:
        d = read_json(p)
        if not isinstance(d, dict):
            continue
        updated = float(d.get("updatedAt") or 0) / 1000
        if now - updated > 2 * 86400:          # 兩天前的舊檔順手清掉
            try:
                p.unlink()
            except OSError:
                pass
            continue
        alive = now - updated <= SESSION_STALE and not d.get("ended")
        if alive:
            act.sessions += 1
            if d.get("turnRunning"):
                act.busy = True
        acct = safe_account(d.get("org"))
        if acct is not None:
            touched = max(v for v in (d.get("startedAt"), d.get("lastPromptAt"), 0)
                          if isinstance(v, (int, float))) / 1000
            if best_any is None or touched > best_any[0]:
                best_any = (touched, acct)
            if alive and (best_alive is None or touched > best_alive[0]):
                best_alive = (touched, acct)
        lp = d.get("lastPromptAt")
        if isinstance(lp, (int, float)):
            act.last_prompt = max(act.last_prompt or 0.0, lp / 1000)
        te = d.get("lastTurnEndAt")
        if isinstance(te, (int, float)):
            ms = d.get("lastTurnMs")
            act.turn_ends.append(TurnEnd(str(d.get("sessionId") or p.stem), te / 1000,
                                         ms / 1000 if isinstance(ms, (int, float)) else None,
                                         d.get("lastTurnReason")))
    best = best_alive or best_any
    act.account = best[1] if best else None
    return act


# ---------------------------------------------------------------- 顯示用的格式

def day_key(t: float) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(t - DAY_START_HOUR * 3600))


def fmt_clock(seconds: float) -> str:
    """腳下用的純數字（時:分，補零，無條件捨去）：01:10（12-03 使用者定：不要寫「小時／分」）"""
    h, m = divmod(int(max(0, seconds) // 60), 60)
    return f"{h:02d}:{m:02d}"


def fmt_dur(seconds: float) -> str:
    """經過多久（無條件捨去）：58 分／1 小時／1 小時 5 分"""
    h, m = divmod(int(max(0, seconds) // 60), 60)
    if h and m:
        return f"{h} 小時 {m} 分"
    if h:
        return f"{h} 小時"
    return f"{m} 分"


def fmt_long(seconds: float) -> str:
    """2 小時 5 分／45 分"""
    m = int(round(max(0, seconds) / 60))
    h, m = divmod(m, 60)
    if h and m:
        return f"{h} 小時 {m} 分"
    if h:
        return f"{h} 小時"
    return f"{m} 分"


def fmt_ampm(t: float) -> str:
    """凌晨 1:05／上午 9:30／中午 12:10／下午 3:10／晚上 11:05"""
    lt = time.localtime(t)
    h = lt.tm_hour
    tag = "凌晨" if h < 5 else "上午" if h < 12 else "中午" if h < 13 else "下午" if h < 18 else "晚上"
    h12 = h % 12 or 12
    return f"{tag} {h12}:{lt.tm_min:02d}"


def fmt_when(t: float, now: float) -> str:
    """今天：下午 3:10；其他天：週六 05:00"""
    a, b = time.localtime(t), time.localtime(now)
    if (a.tm_year, a.tm_yday) == (b.tm_year, b.tm_yday):
        return fmt_ampm(t)
    return f"週{WEEKDAYS[a.tm_wday]} {a.tm_hour:02d}:{a.tm_min:02d}"


def fmt_ago(seconds: float) -> str:
    if seconds < 90:
        return "剛剛"
    if seconds < 3600:
        return f"{int(seconds // 60)} 分鐘前"
    if seconds < 86400:
        return f"{int(seconds // 3600)} 小時前"
    return f"{int(seconds // 86400)} 天前"


# ---------------------------------------------------------------- 大腦

@dataclass
class Event:
    kind: str                   # break／bedtime／timer／five_reset／week_level／long_task
    data: dict = field(default_factory=dict)


def new_day(key: str) -> dict:
    return {
        "key": key,
        "openedAt": None,       # 「開」從什麼時候算：Claude 啟動時間；Claude 昨天就開著的話，今天第一次動電腦的時間
        "claudeStart": None,    # 認得是哪一次啟動的 Claude（換了就是重開過，重新計時）
        "breakAnchor": None,    # 休息計時的起點：同「開」，按「休息重新計時」會改成按的那一刻
        "nextBreak": None,      # 下一次提醒起身的時間
        "breaks": 0,            # 離開電腦 5 分鐘以上的次數（今日小結用）
        "stats": ext.default_daily_stats(),   # 今日統計（同擴充功能 dailyStats：AI 專注秒數、對話輪數、完成計時）
        "lastPrompt": None,     # 最後一次看到你送出訊息的時間（算「幾輪對話」用）
    }


def next_mark(anchor: float, now: float, every: float = BREAK_EVERY) -> float:
    """從 anchor 起每整整 every 秒（預設 1 小時）一次，回傳 now 之後的下一次。"""
    return anchor + (int((now - anchor) // every) + 1) * every


def _settings_store_default() -> dict:
    d = ext.default_settings()
    d.pop("dnd")
    d.pop("alwaysShow")
    return d


def default_state() -> dict:
    return {
        "v": 2,                         # 2＝貓頭鷹視窗左右多了透明邊（12-03）；讀到 1 會把位置往左挪
        "pos": None,                    # 貓頭鷹視窗左上角 [x, y]（螢幕邏輯座標）
        "dnd": False,                   # 勿擾模式
        "alwaysShow": False,            # 其他程式在前面時也顯示
        "day": new_day(""),
        "breakSnoozeUntil": 0.0,
        "timers": [],                   # [{"id", "at", "note"}]
        "weekNotified": {"key": None, "levels": []},   # 最近一次用到的那一份（舊版存檔只有這個）
        "fiveResetNotified": None,
        "weekNotifiedBy": {},           # {帳號: {"key", "levels"}}：每個帳號各記各的，切換帳號不會重複提醒
        "fiveResetBy": {},              # {帳號: 已提醒過的重置時間}
        "accountNames": {},             # {帳號: 名稱}：從登入紀錄讀到的方案名稱（個人（Max）、Team…）
        "bedtime": {"night": None, "nextAt": None, "snoozes": 0, "dismissed": None, "preReminded": None,
                    "lastFired": None, "snoozeUntil": None},
        "seenTurnEnds": {},
        "settings": _settings_store_default(),   # 跟擴充功能一樣的設定（勿擾、置頂另外放在上面兩格，舊存檔相容）
    }


def load_state(path: Path = STATE_FILE) -> dict:
    s = default_state()
    d = read_json(path)
    if isinstance(d, dict):
        for k, v in d.items():
            if k in s and isinstance(v, type(s[k])) or (k in s and s[k] is None):
                s[k] = v
        for k in ("day", "weekNotified", "bedtime"):
            merged = default_state()[k]
            if isinstance(d.get(k), dict):
                merged.update({kk: vv for kk, vv in d[k].items() if kk in merged})
            s[k] = merged
        st = ext.sanitize_settings(d.get("settings") if isinstance(d.get("settings"), dict) else {})
        st.pop("dnd")
        st.pop("alwaysShow")
        s["settings"] = st
        if not isinstance(s["day"].get("stats"), dict):
            s["day"]["stats"] = ext.default_daily_stats()
    return s


class Brain:
    """每秒被呼叫一次 tick()，回傳這一秒該發生的提醒。狀態都放在 self.s（會存檔）。"""

    def __init__(self, state: dict):
        self.s = state
        self.s.setdefault("settings", _settings_store_default())
        self._idle_counted = True  # 一開機就閒置著的那一段不算一次休息
        self._primed = False      # 第一次讀到工作紀錄時不叫（那些是開程式前就做完的）
        self.active_event: dict | None = None   # 畫面上正在顯示的提醒（給設定頁的「睡覺提醒中」用）

    # ---- 設定（跟擴充功能同一套欄位）
    @property
    def settings(self) -> dict:
        st = dict(self.s["settings"])
        st["dnd"] = bool(self.s["dnd"])
        st["alwaysShow"] = bool(self.s["alwaysShow"])
        return st

    @property
    def lang(self) -> str:
        return ext.normalize_lang(self.s["settings"].get("language"))

    def update_settings(self, patch: dict, now: float) -> dict:
        """改設定（擴充功能 UPDATE_SETTINGS）：檢查過再存；改了休息間隔就從現在重新計時，改了睡覺時間表就重算今晚。"""
        old = self.settings
        new = ext.sanitize_settings(patch, old)
        self.s["dnd"], self.s["alwaysShow"] = new.pop("dnd"), new.pop("alwaysShow")
        self.s["settings"] = new
        if isinstance(patch, dict) and "breakIntervalMin" in patch and new["breakIntervalMin"] != old["breakIntervalMin"]:
            self.break_reset(now)
        if isinstance(patch, dict) and isinstance(patch.get("sleep"), dict):
            keys = ("bedtime", "weekendBedtime", "useWeekendSchedule", "wakeTime", "enabled")
            if any(old["sleep"].get(k) != new["sleep"].get(k) for k in keys):
                self.s["bedtime"] = default_state()["bedtime"]
        return self.settings

    def reset_all(self) -> None:
        """清除所有本機資料並還原預設（擴充功能 RESET_ALL_DATA）：位置、設定、今天的紀錄、計時器全部回到剛安裝。"""
        keep = {k: self.s[k] for k in ("accountNames",)}
        self.s.clear()
        self.s.update(default_state())
        self.s.update(keep)
        self.active_event = None

    # ---- 今天
    def _wake(self) -> str:
        return self.s["settings"].get("sleep", {}).get("wakeTime") or "05:00"

    def _roll_day(self, now: float) -> None:
        key = ext.day_key(now, self._wake())
        if self.s["day"]["key"] != key:
            self.s["day"] = new_day(key)

    def stats(self) -> dict:
        st = self.s["day"].get("stats")
        if not isinstance(st, dict):
            st = self.s["day"]["stats"] = ext.default_daily_stats()
        return st

    def break_every(self) -> float:
        """休息提醒間隔（秒）；設定成 0＝關閉。"""
        return max(0, int(self.s["settings"].get("breakIntervalMin", 60) or 0)) * 60

    def opened_seconds(self, now: float) -> float:
        o = self.s["day"]["openedAt"]
        return 0.0 if o is None else max(0.0, now - o)

    def _start_clock(self, day: dict, now: float, claude_started_at: float | None, idle: float) -> None:
        """開：Claude 今天啟動的，從啟動那一刻算；昨天就開著沒關的，從今天第一次動電腦算。休息計時同一個起點。"""
        cs = claude_started_at
        if day["openedAt"] is not None and day["claudeStart"] is None:
            day["claudeStart"] = cs                    # 舊版存檔沒記這個：沿用原本的「開」，不要歸零
        elif day["openedAt"] is None or (cs is not None and cs != day["claudeStart"]):
            day.update(claudeStart=cs, openedAt=None, breakAnchor=None, nextBreak=None)   # 第一次看到或重開過
            if cs is not None and day_key(cs) == day["key"] and cs <= now:
                day["openedAt"] = cs
            elif idle < ACTIVE_NOW:
                day["openedAt"] = now
        if day["openedAt"] is not None and day["breakAnchor"] is None:
            day["breakAnchor"] = day["openedAt"]
        every = self.break_every()
        if every <= 0:
            day["nextBreak"] = None
            self.s["breakSnoozeUntil"] = 0.0
        elif day["breakAnchor"] is not None and day["nextBreak"] is None:
            day["nextBreak"] = next_mark(day["breakAnchor"], now, every)   # 貓頭鷹晚開時，已經過去的整點不補叫

    def tick(self, now: float, dt: float, *, claude_open: bool, claude_started_at: float | None,
             idle: float, act: Activity, usage: Usage | None) -> list[Event]:
        ev: list[Event] = []
        self._roll_day(now)
        day = self.s["day"]
        if claude_open:
            self._start_clock(day, now, claude_started_at, idle)

        # 離開電腦 5 分鐘以上：記一次休息（只給今日小結看，不會重設休息計時）
        if idle >= IDLE_BREAK:
            if not self._idle_counted and claude_open and day["openedAt"] is not None:
                day["breaks"] += 1
            self._idle_counted = True
        else:
            self._idle_counted = False

        # 今日統計：Claude 開著、人在電腦前（5 分鐘內動過）就算 AI 專注時間；每多送出一則訊息算一輪對話
        stats = self.stats()
        if claude_open and day["openedAt"] is not None and idle < IDLE_BREAK:
            credit = min(60.0, max(0.0, dt))
            stats["platformSec"]["claude"] = stats["platformSec"].get("claude", 0) + credit
        if act.last_prompt is not None:
            lp = day.get("lastPrompt")
            if lp is not None and act.last_prompt > lp and ext.day_key(act.last_prompt, self._wake()) == day["key"]:
                stats["prompts"]["claude"] = stats["prompts"].get("claude", 0) + 1
            if lp is None or act.last_prompt > lp:
                day["lastPrompt"] = act.last_prompt

        # 起身提醒：從起點每滿「休息間隔」一次（預設 1 小時；設 0＝關閉）；勿擾模式不提醒，時間照樣往下排
        enabled = bool(self.s["settings"].get("enabled", True))
        every = self.break_every()
        want_break = False
        if every <= 0:
            day["nextBreak"] = None
            self.s["breakSnoozeUntil"] = 0.0
        if claude_open and every > 0 and day["nextBreak"] is not None and now >= day["nextBreak"]:
            want_break = now - day["nextBreak"] <= BREAK_LATE
            day["nextBreak"] = next_mark(day["breakAnchor"], now, every)
        snooze = self.s["breakSnoozeUntil"]
        if claude_open and snooze and now >= snooze:
            self.s["breakSnoozeUntil"] = 0.0
            want_break = want_break or now - snooze <= BREAK_LATE
        if want_break and not self.s["dnd"] and enabled:
            ev.append(Event("break", {"intervalMin": every // 60}))

        # 每週用量跨過 70%／95%：每個帳號、每一週各提醒一次（同時跨兩級只提最高那級）
        acct = (usage.account if usage else None) or ""
        if usage and usage.week and claude_open:
            wk = current_pct(usage.week, now)
            key = usage.week.resets_at
            by = self.s["weekNotifiedBy"]
            if acct not in by:                       # 第一次看到這個帳號：舊版存檔記的是同一週就沿用，不重複提醒
                old = self.s["weekNotified"]
                by[acct] = ({"key": old.get("key"), "levels": list(old.get("levels") or [])}
                            if old.get("key") == key else {"key": None, "levels": []})
            wn = self.s["weekNotified"] = by[acct]
            if wn["key"] != key:
                wn["key"], wn["levels"] = key, []
            crossed = [lv for lv in WEEK_LEVELS if wk is not None and wk >= lv and lv not in wn["levels"]]
            if crossed:
                wn["levels"].extend(crossed)
                ev.append(Event("week_level", {"level": max(crossed), "pct": wk, "reset": key}))

        # 5 小時額度重置：時間一到就提醒（只用在 5 小時；每週重置不提醒）
        if usage and usage.five and usage.five.resets_at:
            r = usage.five.resets_at
            by = self.s["fiveResetBy"]
            if acct not in by and self.s["fiveResetNotified"] == r:   # 舊版存檔已提醒過這一次
                by[acct] = r
            if now >= r and by.get(acct) != r:
                by[acct] = r
                self.s["fiveResetNotified"] = r
                if claude_open and now - r <= RESET_FRESH and usage.five.pct > 0:
                    ev.append(Event("five_reset", {"at": r}))

        # 長任務完成：Claude 一輪跑超過 3 分鐘，做完叫一聲
        seen = self.s["seenTurnEnds"]
        present = set()
        for te in act.turn_ends:
            present.add(te.session)
            if seen.get(te.session) == te.end:
                continue
            seen[te.session] = te.end
            if (self._primed and te.seconds is not None and te.seconds >= LONG_TASK
                    and te.reason in (None, "answer") and now - te.end <= 120):
                ev.append(Event("long_task", {"seconds": te.seconds}))
        for sid in list(seen):
            if sid not in present:
                del seen[sid]
        self._primed = True

        # 睡覺提醒（照設定的就寢／起床時間，預設晚上 11 點到清晨 5 點）；Claude 開著才提醒。
        # 按「好，準備睡了」＝今晚不再提醒；「再 N 分鐘」有次數上限（-1＝不限）；可設就寢前 N 分鐘先提醒一次。
        sl = self.s["settings"].get("sleep") or ext.default_sleep()
        if claude_open and enabled and sl.get("enabled", True):
            win = ext.current_window(now, sl)
            b = self.s["bedtime"]
            if b["night"] != win["dayKey"]:
                b.update(night=win["dayKey"], nextAt=None, snoozes=0, lastFired=None, snoozeUntil=None)
            if (ext.in_pre_bedtime(now, sl) and b.get("preReminded") != win["dayKey"]
                    and b.get("dismissed") != win["dayKey"]):
                b["preReminded"] = win["dayKey"]
                if not self.s["dnd"]:
                    ev.append(Event("pre_bedtime", {"bedtimeStr": win["bedtimeStr"],
                                                    "preRemindMin": sl.get("preRemindMin", 0)}))
            if ext.in_bedtime(now, sl) and b.get("dismissed") != win["dayKey"]:
                if b["nextAt"] is None or now >= b["nextAt"]:
                    repeat = max(5, int(sl.get("repeatIntervalMin") or 30)) * 60
                    b["nextAt"] = now + repeat          # 先排好下一次；按「再 N 分鐘」會改
                    b["lastFired"], b["snoozeUntil"] = now, None
                    mx = int(sl.get("maxSnoozes", 2))
                    ev.append(Event("bedtime", {"canSnooze": mx < 0 or b["snoozes"] < mx,
                                                "snoozeMin": int(sl.get("snoozeMin") or 15),
                                                "bedtimeStr": win["bedtimeStr"], "snoozeCount": b["snoozes"],
                                                "maxSnoozes": mx}))

        # 定時提醒（不管 Claude 開不開都要響）；完成的次數記進今日統計（番茄鐘另外記）
        due = [t for t in self.s["timers"] if now >= t["at"]]
        for t in due:
            self.s["timers"].remove(t)
            stats["timersCompleted"] = stats.get("timersCompleted", 0) + 1
            if t.get("isPomodoro"):
                stats["pomodorosCompleted"] = stats.get("pomodorosCompleted", 0) + 1
            ev.append(Event("timer", {"note": t.get("note", ""), "at": t["at"], "isPomodoro": bool(t.get("isPomodoro")),
                                      "id": t["id"]}))

        ev.sort(key=lambda e: -ext.EVENT_PRIORITY.get(e.kind, 0))   # 同一秒有好幾個：重要的先（同擴充功能）
        return ev

    # ---- 按鈕
    def break_ack(self) -> None:
        self.s["breakSnoozeUntil"] = 0.0

    def break_snooze(self, now: float) -> None:
        self.s["breakSnoozeUntil"] = now + BREAK_SNOOZE

    def break_reset(self, now: float) -> None:
        """「休息重新計時」：從現在起重新算 1 小時，之後每小時一次。"""
        day = self.s["day"]
        every = self.break_every()
        day["breakAnchor"] = now
        day["nextBreak"] = now + every if every > 0 else None
        self.s["breakSnoozeUntil"] = 0.0

    def next_break_at(self, now: float) -> float | None:
        """下一次提醒起身的時間（含「10 分鐘後再提醒」）。"""
        cand = [t for t in (self.s["day"]["nextBreak"], self.s["breakSnoozeUntil"]) if t and t > now]
        return min(cand) if cand else None

    def bedtime_snooze(self, now: float) -> bool:
        """「再 N 分鐘」：還能延就延（回 True）；超過每晚上限回 False。"""
        sl = self.s["settings"].get("sleep") or ext.default_sleep()
        b = self.s["bedtime"]
        mx = int(sl.get("maxSnoozes", BEDTIME_MAX_SNOOZE))
        if mx >= 0 and b["snoozes"] >= mx:
            return False
        b["snoozes"] += 1
        b["nextAt"] = b["snoozeUntil"] = now + max(5, int(sl.get("snoozeMin") or 15)) * 60
        return True

    def bedtime_sleep(self, now: float) -> None:
        """「好，準備睡了」：今晚不再提醒（擴充功能 handleBedtimeSleep）。"""
        sl = self.s["settings"].get("sleep") or ext.default_sleep()
        b = self.s["bedtime"]
        b["dismissed"] = ext.day_key(now, sl.get("wakeTime") or "05:00")
        b["snoozeUntil"] = None

    def add_timer(self, at: float, note: str, now: float | None = None, pomodoro: bool = False) -> bool:
        if len(self.s["timers"]) >= MAX_TIMERS:
            return False
        if now is not None and at <= now:
            return False
        note = (note or "").strip()[:40]
        minutes = (at - now) / 60 if now is not None else 0
        tid = f"{at:.0f}-{os.urandom(2).hex()}"
        self.s["timers"].append({"id": tid, "at": at, "note": note,
                                 "isPomodoro": ext.is_pomodoro(note, minutes, pomodoro) if now is not None
                                 else ext.is_pomodoro(note, -1, pomodoro)})
        self.s["timers"].sort(key=lambda t: t["at"])
        return True

    def cancel_timer(self, tid: str) -> None:
        self.s["timers"] = [t for t in self.s["timers"] if t["id"] != tid]

    # ---- 文字
    def foot_label(self, now: float) -> str:
        soon = [t for t in self.s["timers"] if 0 <= t["at"] - now <= TIMER_LABEL_WINDOW]
        if soon:
            t = soon[0]
            left = int(t["at"] - now)
            note = t.get("note") or ext.t(self.lang, "owlFootTimerNote")
            if len(note) > 6:
                note = note[:6] + "…"
            return f"⏰ {left // 60}:{left % 60:02d} {note}"
        opened = ext.t(self.lang, "owlFootOpen", {"clock": fmt_clock(self.opened_seconds(now))})
        if self.s["dnd"]:
            return ext.t(self.lang, "owlFootDnd", {"open": opened})
        nb = self.next_break_at(now)
        if nb is None:
            return opened
        return ext.t(self.lang, "owlFootBreak",
                     {"open": opened, "clock": fmt_clock(max(1, math.ceil((nb - now) / 60)) * 60)})

    def summary_lines(self) -> list[str]:
        """今日總結三行（同擴充功能）：AI 專注時間與離席次數／各平台時間與對話輪數／完成計時次數。"""
        return ext.daily_summary_lines(self.stats(), self.s["day"]["breaks"], self.settings)

    def summary_text(self, now: float) -> str:
        return "\n".join(self.summary_lines())

    def next_bedtime_at(self, now: float) -> float | None:
        st = self.s["settings"]
        if not st.get("enabled", True):
            return None
        return ext.next_bedtime(now, st.get("sleep") or ext.default_sleep())

    def ext_runtime(self, now: float) -> dict:
        """給設定頁（擴充功能原版網頁）看的 runtime：欄位名稱、毫秒時間都照擴充功能。"""
        ms = lambda v: None if not v else int(v * 1000)  # noqa: E731
        d, b = self.s["day"], self.s["bedtime"]
        st = self.stats()
        ai = sum(st["platformSec"].get(k, 0) for k in ("codex", "gemini", "claude")) + (st.get("generalSec") or 0)
        return {
            "dayKey": d["key"], "openStartedAt": ms(d["openedAt"]), "activeSecToday": int(ai),
            "awayBreaksToday": d["breaks"], "lastActivePlatform": "claude",
            "breakAnchorAt": ms(d["breakAnchor"]), "breakNextAt": ms(d["nextBreak"]),
            "breakSnoozeUntil": ms(self.s["breakSnoozeUntil"]), "idleAwayCounted": self._idle_counted,
            "dailyStats": {**st, "platformSec": {k: int(v) for k, v in st["platformSec"].items()},
                           "lastHeartbeatAt": None, "isSystemIdle": False},
            "bedtimeState": {"dismissedDayKey": b.get("dismissed"), "snoozeCount": b.get("snoozes", 0),
                             "snoozeUntil": ms(b.get("snoozeUntil")), "lastFiredAt": ms(b.get("lastFired")),
                             "preRemindedDayKey": b.get("preReminded")},
            "timers": [{"id": t["id"], "at": int(t["at"] * 1000), "note": t.get("note", ""),
                        "isPomodoro": bool(t.get("isPomodoro"))} for t in self.s["timers"]],
            "alertedThresholds": {}, "lastFiveResetCheer": {},
            "activeEvent": self.active_event,
        }

    def info_lines(self, now: float, usage: Usage | None, voice: str, account: str | None = None) -> list[str]:
        lines = []
        label = account_label(account, self.s["accountNames"], now)
        if label:
            lines.append(f"帳號：{label}")
        if usage is None and label:
            lines.append("這個帳號還沒讀到用量：在 Claude 送出一則訊息、它回覆後就有")
        elif usage is None:
            lines.append("還沒讀到用量：在 Claude 送出第一則訊息、它回覆後才有")
        else:
            five = current_pct(usage.five, now)
            if five is not None:
                left = max(0.0, 100 - five)
                s = f"5 小時：剩 {left:.0f}%"
                r = usage.five.resets_at
                if r and r > now:
                    s += f"｜{fmt_when(r, now)} 重置（還有 {fmt_long(r - now)}）"
                lines.append(s)
            week = current_pct(usage.week, now)
            if week is not None:
                s = f"本週：用了 {week:.0f}%"
                r = usage.week.resets_at
                if r and r > now:
                    s += f"｜{fmt_when(r, now)} 重置"
                lines.append(s)
            lines.append(f"（用量是 {fmt_ago(now - usage.updated_at)}讀到的）")
        d = self.s["day"]
        lines.append(f"Claude 開了 {fmt_dur(self.opened_seconds(now))}｜離開座位休息 {d['breaks']} 次")
        nb = self.next_break_at(now)
        if self.s["dnd"]:
            lines.append("起身提醒：勿擾模式中，暫停")
        elif nb is not None:
            lines.append(f"下次提醒起身：{fmt_ampm(nb)}（點貓頭鷹可重新計時）")
        lines.append({"off": "語音自動送出：關", "idle": "語音自動送出：開（按 Caps Lock 說話）",
                      "rec": "語音自動送出：錄音中", "busy": "語音自動送出：處理中",
                      "missing": "語音自動送出：還沒安裝"}.get(voice, "語音自動送出：關"))
        for t in self.s["timers"]:
            note = t.get("note") or "定時提醒"
            lines.append(f"定時：{fmt_ampm(t['at'])} {note}（還有 {fmt_long(t['at'] - now)}）")
        if self.s["dnd"]:
            lines.append("勿擾模式中：不出聲、不飛")
        return lines
