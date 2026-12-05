"""安裝版（Setup.exe 裝的 ClaudeOwl.exe）的其他角色。原始碼版用不到這支（各自有 .pyw／.py）。

一個 ClaudeOwl.exe 依參數做不同的事：
  ClaudeOwl.exe                               貓頭鷹本體（已經有一隻在跑就直接結束）
  ClaudeOwl.exe --launch                      啟動器：mod 在每次 Claude 對話開始時呼叫；沒在跑才在背景叫起來
  ClaudeOwl.exe --voice [--stop]              語音工具：用打包好的 Python 執行 voice\\voice_autosend.py 原始檔
  ClaudeOwl.exe --post-install [--settings]   安裝精靈裝完檔案後呼叫：填入 mod 的路徑；有勾選才改 settings.json
  ClaudeOwl.exe --uninstall [--delete-data]   解除安裝時呼叫：關掉貓頭鷹、還原 settings.json；有勾選才刪個人資料
後兩個的結果寫在安裝資料夾的 setup_log.txt（安裝版沒有主控台）；結束碼 0＝成功。

settings.json 的位置：有 CLAUDE_CONFIG_DIR 就用它（Claude Code 自己也認這個），否則 %USERPROFILE%\\.claude。
"""
from __future__ import annotations

import copy
import ctypes
import json
import os
import re
import runpy
import shutil
import subprocess
import sys
import time
from pathlib import Path

KEY = "CLAUDE_CODE_PLUGIN_DIRS"
REGISTER_REL = Path("mod") / "owl-usage-feed" / "hooks" / "register.ts"
RECORD_NAME = "settings_change.json"      # 安裝時改了什麼（解除安裝照這個還原）
LOG_NAME = "setup_log.txt"
NO_WINDOW = 0x08000000
DETACHED = 0x00000008 | 0x00000200        # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
BREAKAWAY = 0x01000000                    # CREATE_BREAKAWAY_FROM_JOB


def install_root() -> Path:
    """安裝資料夾：ClaudeOwl.exe 所在處（底下有 app\\、assets\\、voice\\、web\\、mod\\）。原始碼版＝專案資料夾。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def settings_path(env=os.environ) -> Path:
    base = env.get("CLAUDE_CONFIG_DIR") or str(Path.home() / ".claude")
    return Path(base) / "settings.json"


class Log:
    def __init__(self, path: Path):
        self.path = path
        self.lines: list[str] = []

    def __call__(self, msg: str) -> None:
        self.lines.append(time.strftime("%Y-%m-%d %H:%M:%S ") + msg)

    def save(self) -> None:
        try:
            with open(self.path, "a", encoding="utf-8") as f:
                f.write("\n".join(self.lines) + "\n")
        except OSError:
            pass


# ---------------------------------------------------------------- 啟動器、語音工具

def launch() -> int:
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenMutexW.restype = ctypes.c_void_p
    k32.OpenMutexW.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_wchar_p]
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    h = k32.OpenMutexW(0x00100000, False, "Local\\ClaudeOwlMutex")     # SYNCHRONIZE
    if h:
        k32.CloseHandle(h)
        return 0                                  # 已經在跑
    exe = Path(sys.executable)
    # 先試著脫離呼叫者的工作群組：叫醒貓頭鷹的 Claude 對話結束時，貓頭鷹才不會被一起關掉
    for flags in (DETACHED | BREAKAWAY, DETACHED):
        try:
            subprocess.Popen([str(exe)], cwd=str(exe.parent), creationflags=flags, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
            return 0
        except OSError:
            continue
    return 1


def voice(args: list[str]) -> int:
    vdir = install_root() / "voice"
    script = vdir / "voice_autosend.py"
    sys.path.insert(0, str(vdir))
    sys.argv = [str(script), *args]
    try:
        runpy.run_path(str(script), run_name="__main__")
    except SystemExit as e:
        return e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
    return 0


# ---------------------------------------------------------------- mod 路徑

def ts_str(s) -> str:
    """寫進 TypeScript 單引號字串"""
    return "'" + str(s).replace("\\", "\\\\").replace("'", "\\'") + "'"


def patch_register(register: Path, exe: Path) -> str:
    """mod 叫貓頭鷹用的兩個常數：PYTHONW＝ClaudeOwl.exe、LAUNCHER＝--launch（register.ts 執行 [PYTHONW, LAUNCHER]）。"""
    text = register.read_text(encoding="utf-8")
    new = text
    for name, val in (("PYTHONW", exe), ("LAUNCHER", "--launch")):
        pat = re.compile(rf"^const {name} = '.*'$", re.M)
        if len(pat.findall(new)) != 1:
            raise RuntimeError(f"register.ts 裡找不到唯一一行 const {name}，不敢改")
        new = pat.sub(lambda _m, n=name, v=val: f"const {n} = {ts_str(v)}", new)
    if new != text:
        register.write_text(new, encoding="utf-8", newline="")
    return f"mod 路徑：{exe} --launch"


# ---------------------------------------------------------------- settings.json

def _backup(path: Path, tag: str) -> Path:
    bk = path.with_name(path.name + time.strftime(f".bak-owl{tag}-%Y%m%d-%H%M%S"))
    shutil.copy2(path, bk)
    return bk


def add_plugin_dir(path: Path, value: str) -> tuple[str, dict | None]:
    """在 env 加 KEY＝value；其他字一個都不動（做法同 install_owl.py）。回傳（說明, 改了什麼的紀錄或 None）。"""
    existed = path.exists()
    text = path.read_text(encoding="utf-8") if existed else ""
    data = json.loads(text) if text.strip() else {}
    if not isinstance(data, dict):
        raise RuntimeError("settings.json 不是 JSON 物件，不敢改")
    env = data.get("env")
    if env is not None and not isinstance(env, dict):
        raise RuntimeError("settings.json 的 env 不是物件，不敢改")
    cur = (env or {}).get(KEY)
    if cur == value:
        return f"settings.json：已經有 {KEY}，不用改", None
    if cur:
        raise RuntimeError(f"settings.json 已經有 {KEY}＝{cur}（指向別的資料夾）。為了不弄壞你原本的設定，"
                           f"這一項沒有自動改；貓頭鷹其他功能照常，只是讀不到用量。")
    expected = copy.deepcopy(data)
    expected.setdefault("env", {})[KEY] = value
    new = None
    if env is not None:      # 已經有 env：只在 env 第一行前插一行
        for m in re.finditer(r'"env"\s*:\s*\{', text):
            after = text[m.end():]
            ws = (re.match(r'(\s*)"', after) or re.match(r"(\s*)", after)).group(1) or "\n    "
            cand = text[:m.end()] + ws + json.dumps(KEY) + ": " + json.dumps(value, ensure_ascii=False) + ("," if env else "") + after
            try:
                if json.loads(cand) == expected:
                    new = cand
                    break
            except ValueError:
                continue
    elif env is None and text.strip():     # 沒有 env：在最外層第一行前插 "env": {…}，原本的字不動
        i = text.index("{")
        after = text[i + 1:]
        ws = re.match(r"(\s*)", after).group(1) or " "
        entry = '"env": {' + json.dumps(KEY) + ": " + json.dumps(value, ensure_ascii=False) + "}"
        cand = text[:i + 1] + ws + entry + ("," if data else "") + after
        try:
            if json.loads(cand) == expected:
                new = cand
        except ValueError:
            pass
    if new is None:
        new = json.dumps(expected, ensure_ascii=False, indent=2) + "\n"
    if json.loads(new) != expected:
        raise RuntimeError("settings.json 改完核對不符，沒有寫入")
    bk = _backup(path, "") if existed else None
    if not existed:
        path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(new, encoding="utf-8", newline="")
    rec = {"settings": str(path), "key": KEY, "value": value, "created_file": not existed,
           "created_env": env is None, "backup": str(bk) if bk else None, "at": time.strftime("%Y-%m-%d %H:%M:%S")}
    return f"settings.json：已在 env 加 {KEY}（備份：{bk or '原本沒有這個檔'}）", rec


def _drop_pair(text: str, pair: str) -> list[str]:
    """刪掉一個 "鍵": 值（連同它的逗號）的幾種寫法：後面有逗號、前面有逗號、唯一一項。"""
    return [re.sub(p, "", text, count=1) for p in (r"\s*" + pair + r"\s*,", r"\s*,\s*" + pair, r"\s*" + pair)]


def remove_plugin_dir(rec: dict) -> str:
    """把安裝時加的那一項拿掉：只有值還是貓頭鷹加的那個才動；其他字一個都不動，改之前先備份。"""
    path, value = Path(rec["settings"]), rec["value"]
    if not path.exists():
        return "settings.json 已經不在，不用還原"
    text = path.read_text(encoding="utf-8")
    data = json.loads(text) if text.strip() else {}
    env = data.get("env") if isinstance(data, dict) else None
    if not isinstance(env, dict) or env.get(KEY) != value:
        return f"settings.json 的 {KEY} 已經不是貓頭鷹加的值（可能你自己改過），不動"
    expected = copy.deepcopy(data)
    del expected["env"][KEY]
    if rec.get("created_env") and not expected["env"]:
        del expected["env"]
    if rec.get("created_file") and expected == {}:
        bk = _backup(path, "-uninstall")
        path.unlink()
        return f"settings.json：這個檔是安裝時新建的，已刪除（備份：{bk}）"
    pair = re.escape(json.dumps(KEY)) + r"\s*:\s*" + re.escape(json.dumps(value, ensure_ascii=False))
    new = None
    for cand in _drop_pair(text, pair):
        variants = [cand]
        if "env" not in expected:            # 安裝時連 env 都是新加的：空的 env 也拿掉
            variants = _drop_pair(cand, r'"env"\s*:\s*\{\s*\}')
        for v in variants:
            try:
                if json.loads(v) == expected:
                    new = v
                    break
            except ValueError:
                continue
        if new is not None:
            break
    if new is None:
        new = json.dumps(expected, ensure_ascii=False, indent=2) + "\n"
    if json.loads(new) != expected:
        raise RuntimeError("settings.json 還原後核對不符，沒有寫入")
    bk = _backup(path, "-uninstall")
    path.write_text(new, encoding="utf-8", newline="")
    return f"settings.json：已拿掉 {KEY}（改之前的備份：{bk}）"


# ---------------------------------------------------------------- 安裝／解除安裝步驟

def post_install(args: list[str]) -> int:
    root = install_root()
    log = Log(root / LOG_NAME)
    code = 0
    try:
        log(patch_register(root / REGISTER_REL, Path(sys.executable).resolve()))
        if "--settings" in args:
            mod = root / "mod" / "owl-usage-feed"
            try:
                msg, rec = add_plugin_dir(settings_path(), str(mod))
                log(msg)
                if rec:
                    (root / RECORD_NAME).write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
            except (RuntimeError, ValueError, OSError) as e:
                log(f"✗ {e}")
                code = 3                          # 安裝精靈會把原因顯示給使用者看
        else:
            log("settings.json：使用者沒勾，不改")
    except Exception as e:      # noqa: BLE001
        log(f"✗ {type(e).__name__}: {e}")
        code = 2
    log.save()
    return code


def _stop_others() -> str:
    """關掉其他正在跑的 ClaudeOwl.exe（貓頭鷹、語音工具），不然檔案刪不掉。
    /T 連它們開的子程序一起關：貓頭鷹開的 Edge 設定視窗（獨立的 --user-data-dir，是貓頭鷹的子程序），
    不會碰到使用者自己開的 Edge。"""
    if not getattr(sys, "frozen", False):
        return "原始碼版：不關程式"
    name = Path(sys.executable).name
    r = subprocess.run(["taskkill", "/F", "/T", "/IM", name, "/FI", f"PID ne {os.getpid()}"],
                       capture_output=True, creationflags=NO_WINDOW)
    time.sleep(0.8)
    return f"關掉其他 {name}（連同它開的設定視窗）：結束碼 {r.returncode}"


def uninstall(args: list[str]) -> int:
    root = install_root()
    log = Log(root / LOG_NAME)
    code = 0
    log(_stop_others())
    rec_file = root / RECORD_NAME
    try:
        if rec_file.exists():
            log(remove_plugin_dir(json.loads(rec_file.read_text(encoding="utf-8"))))
        else:
            log("settings.json：安裝時沒有改，不用還原")
    except Exception as e:      # noqa: BLE001
        log(f"✗ 還原 settings.json 失敗：{type(e).__name__}: {e}")
        code = 3
    if "--delete-data" in args:
        try:
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            import owl_core
            dirs = {owl_core.pick_data_dir(), Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "claude-owl"}
            for d in dirs:
                if d.is_dir() and d.name == "claude-owl":
                    shutil.rmtree(d, ignore_errors=True)
                    log(f"個人資料：已刪除 {d}" + ("（有檔案刪不掉）" if d.exists() else ""))
        except Exception as e:  # noqa: BLE001
            log(f"✗ 刪個人資料失敗：{type(e).__name__}: {e}")
    else:
        log("個人資料：保留")
    log.save()
    return code


def dispatch(argv: list[str]) -> int | None:
    """認得的參數回傳結束碼；不認得的回傳 None（照常開貓頭鷹）。"""
    cmd, rest = argv[0], argv[1:]
    if cmd == "--launch":
        return launch()
    if cmd == "--voice":
        return voice(rest)
    if cmd == "--post-install":
        return post_install(rest)
    if cmd == "--uninstall":
        return uninstall(rest)
    return None
