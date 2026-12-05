"""貓頭鷹小夥伴：在另一台電腦安裝（2026-12-03 桌機寫，給筆電用；桌機重裝也可以用）。

先把整個 claude-owl 資料夾放到工作資料夾（不要放在 AppData 底下），再在那個資料夾裡執行：
  python install_owl.py            只檢查、列出會做什麼，不改任何東西
  python install_owl.py --apply    真的安裝
可加：--no-settings（不改 settings.json）、--no-startup（不建開機捷徑）、--no-launch（裝完不叫出貓頭鷹）

為什麼有一段要「透過檔案總管」執行：Claude 桌面版是 Microsoft Store 封裝程式，從 Claude 裡面（Bash、
它叫起來的程式）寫進 AppData 的東西，Windows 會改放到 Claude 自己的快取，開機時看不到（12-03 桌機實測）。
所以「裝套件、建捷徑、最後檢查」交給檔案總管啟動的程式去做（跟使用者自己雙擊一樣），結果寫回這個資料夾。
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parent
APP = ROOT / "app"
MOD = ROOT / "mod" / "owl-usage-feed"
REGISTER = MOD / "hooks" / "register.ts"
MANIFEST = ROOT / "MANIFEST.sha256"
RESULT = ROOT / "install_result.json"
STEP_LNK = ROOT / "_install_step.lnk"
LNK_NAME = "貓頭鷹小夥伴.lnk"
OLD_LNK_NAMES = ["Claude 貓頭鷹.lnk"]      # 2026-12-05 改名前的捷徑：指向同一支程式才換掉，免得桌面出現兩個
DESC = "貓頭鷹小夥伴：顯示 Claude 用量、每小時提醒起身"
KEY = "CLAUDE_CODE_PLUGIN_DIRS"
NO_WINDOW = 0x08000000
# pip 套件名: (匯入名, 桌機 12-03 用的版本)；沒裝的才裝，已經有的不動
PACKAGES = {
    "PySide6-Essentials": ("PySide6", "6.11.3"),
    "Pillow": ("PIL", "12.2.0"),
    "numpy": ("numpy", "2.4.5"),
    "sounddevice": ("sounddevice", "0.5.6"),
    "opencc-python-reimplemented": ("opencc", "0.1.7"),
}

if hasattr(sys.stdout, "reconfigure") and sys.stdout:
    sys.stdout.reconfigure(encoding="utf-8")


# ---------------------------------------------------------------- 小工具

def python_exe(windowless: bool) -> Path:
    return Path(sys.executable).with_name("pythonw.exe" if windowless else "python.exe")


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def ts_str(s) -> str:
    """寫進 TypeScript 單引號字串"""
    return "'" + str(s).replace("\\", "\\\\").replace("'", "\\'") + "'"


def ps_quote(s) -> str:
    return "'" + str(s).replace("'", "''") + "'"


def run_ps(script: str) -> str:
    """用 Windows PowerShell 跑一段指令（UTF-16 編碼傳入，中文路徑不會壞），回傳 UTF-8 文字。"""
    script = "[Console]::OutputEncoding=[Text.Encoding]::UTF8\n$ErrorActionPreference='Stop'\n" + script
    r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand",
                        base64.b64encode(script.encode("utf-16-le")).decode()],
                       capture_output=True, creationflags=NO_WINDOW)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode("utf-8", "replace").strip()[-600:])
    return r.stdout.decode("utf-8", "replace").strip()


def under(p: Path, parent: str | None) -> bool:
    if not parent:
        return False
    try:
        p.resolve().relative_to(Path(parent).resolve())
        return True
    except ValueError:
        return False


def missing_packages() -> list[str]:
    out = []
    for pip_name, (_imp, ver) in PACKAGES.items():
        try:
            metadata.version(pip_name)
        except metadata.PackageNotFoundError:
            out.append(f"{pip_name}=={ver}")
    return out


# ---------------------------------------------------------------- 檢查

def check_files() -> list[str] | None:
    """和桌機打包時的檔案清單逐一比對；沒有清單（例如直接在桌機專案資料夾跑）就回 None。"""
    if not MANIFEST.exists():
        return None
    bad = []
    launcher_patched = str(APP / "launch_owl.pyw").replace("\\", "\\\\") in REGISTER.read_text(encoding="utf-8")
    for line in MANIFEST.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        h, rel = line.split("  ", 1)
        p = ROOT / rel
        if not p.exists():
            bad.append(f"少了 {rel}")
        elif sha256(p) != h and not (p == REGISTER and launcher_patched):
            bad.append(f"內容和桌機不同 {rel}")
    return bad


def claude_kind() -> str:
    base = Path(os.environ.get("LOCALAPPDATA", ""))
    pk = [p.name for p in base.glob("Packages/Claude_*") if p.is_dir()]
    return f"Microsoft Store 版（{', '.join(pk)}）" if pk else "一般安裝版（沒有 Packages\\Claude_… 資料夾）"


def data_dir() -> Path:
    sys.path.insert(0, str(APP))
    import owl_core
    return owl_core.DATA_DIR


# ---------------------------------------------------------------- 改 mod 路徑

def patch_register(pythonw: Path, apply: bool) -> str:
    text = REGISTER.read_text(encoding="utf-8")
    new = text
    for name, val in (("PYTHONW", pythonw), ("LAUNCHER", APP / "launch_owl.pyw")):
        pat = re.compile(rf"^const {name} = '.*'$", re.M)
        if len(pat.findall(new)) != 1:
            raise RuntimeError(f"register.ts 裡找不到唯一一行 const {name}，不敢改")
        new = pat.sub(lambda _m, n=name, v=val: f"const {n} = {ts_str(v)}", new)
    new = re.sub(r"(// 格式說明：專案資料夾 ).*?(\\功能規格\.md)", lambda m: m.group(1) + str(ROOT) + m.group(2), new)
    if new == text:
        return "mod 路徑：已經是這台的路徑，不用改"
    if apply:
        REGISTER.write_text(new, encoding="utf-8", newline="")
        return f"mod 路徑：已改成 {pythonw}、{APP / 'launch_owl.pyw'}"
    return f"mod 路徑：會改成 {pythonw}、{APP / 'launch_owl.pyw'}"


# ---------------------------------------------------------------- settings.json

def add_plugin_dir(path: Path, value: str, apply: bool) -> str:
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    data = json.loads(text) if text.strip() else {}
    env = data.get("env")
    if env is not None and not isinstance(env, dict):
        raise RuntimeError("settings.json 的 env 不是物件，不敢改")
    cur = (env or {}).get(KEY)
    if cur == value:
        return f"settings.json：已經有 {KEY}，不用改"
    if cur:
        raise RuntimeError(f"settings.json 已經有 {KEY}＝{cur}（指向別的資料夾）；請人工決定要不要合併，不自動改")
    expected = json.loads(json.dumps(data))
    expected.setdefault("env", {})[KEY] = value
    new = None
    if env:      # env 有內容：只在 env 第一行前插一行，其他字一個都不動
        for m in re.finditer(r'"env"\s*:\s*\{', text):
            after = text[m.end():]
            ws = (re.match(r'(\s*)"', after) or re.match(r"(\s*)", after)).group(1) or "\n    "
            cand = text[:m.end()] + ws + json.dumps(KEY) + ": " + json.dumps(value, ensure_ascii=False) + "," + after
            try:
                if json.loads(cand) == expected:
                    new = cand
                    break
            except ValueError:
                continue
    if new is None:
        new = json.dumps(expected, ensure_ascii=False, indent=2) + "\n"
    if json.loads(new) != expected:
        raise RuntimeError("settings.json 改完核對不符，沒有寫入")
    if not apply:
        return f"settings.json：會在 env 加 {KEY}＝{value}（先備份）"
    if path.exists():
        bk = path.with_name(path.name + time.strftime(".bak-owl-%Y%m%d-%H%M%S"))
        shutil.copy2(path, bk)
    else:
        bk = None
        path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(new, encoding="utf-8", newline="")
    return f"settings.json：已加 {KEY}（備份：{bk or '原本沒有這個檔'}）"


# ---------------------------------------------------------------- 檔案總管那一段（裝套件、建捷徑、檢查）

def outside_step(a) -> None:
    res = {"token": a.outside, "ok": True, "steps": [], "errors": []}

    def note(ok: bool, msg: str):
        (res["steps"] if ok else res["errors"]).append(msg)
        if not ok:
            res["ok"] = False
    try:
        need = [] if a.no_pip else missing_packages()
        if need:
            r = subprocess.run([str(python_exe(False)), "-m", "pip", "install", "--disable-pip-version-check", *need],
                               capture_output=True, creationflags=NO_WINDOW)
            note(r.returncode == 0, f"裝套件 {' '.join(need)}：" + ("完成" if r.returncode == 0 else
                 r.stderr.decode("utf-8", "replace").strip()[-500:]))
        else:
            note(True, "套件：都已經有了" if not a.no_pip else "套件：這次跳過")
        imp = "import " + ", ".join(v[0] for v in PACKAGES.values())
        r = subprocess.run([str(python_exe(False)), "-c", imp], capture_output=True, creationflags=NO_WINDOW)
        note(r.returncode == 0, "從檔案總管這邊載入套件：" + ("成功" if r.returncode == 0 else
             r.stderr.decode("utf-8", "replace").strip()[-400:]))
        folders = json.loads(run_ps("@{d=[Environment]::GetFolderPath('Desktop');"
                                    "s=[Environment]::GetFolderPath('Startup')} | ConvertTo-Json -Compress"))
        dirs = [("桌面", Path(a.desktop_dir or folders["d"]))]
        if not a.no_startup:
            dirs.append(("開機啟動", Path(a.startup_dir or folders["s"])))
        target, args = python_exe(True), f'"{APP / "launch_owl.pyw"}"'
        icon = f"{APP / 'claude_owl.ico'},0"
        for label, d in dirs:
            lnk = d / LNK_NAME
            try:
                run_ps(f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut({ps_quote(lnk)});"
                       f"$s.TargetPath={ps_quote(target)};$s.Arguments={ps_quote(args)};"
                       f"$s.WorkingDirectory={ps_quote(APP)};$s.IconLocation={ps_quote(icon)};"
                       f"$s.Description={ps_quote(DESC)};$s.Save()")
            except Exception as e:      # noqa: BLE001
                if label != "開機啟動":
                    raise
                # 12-04 依筆電回報：Dr.Web 等防毒的「開機自動啟動保護」只擋往「啟動」資料夾寫 .lnk，
                # 不讓它整個停下，改提示使用者手動處理（其餘步驟照做）
                res["steps"].append(f"⚠ 開機捷徑沒建成（{type(e).__name__}）：可能是防毒擋了建立自動啟動項目。"
                                    f"其他都裝好了；要開機自動啟動，請自己把桌面捷徑複製到 shell:startup")
                continue
            back = run_ps(f"$r=(New-Object -ComObject WScript.Shell).CreateShortcut({ps_quote(lnk)});$r.TargetPath")
            note(lnk.exists() and Path(back) == target, f"{label}捷徑：{lnk}")
            res.setdefault("shortcuts", {})[label] = str(lnk)
            for old_name in OLD_LNK_NAMES:     # 改名前建的舊捷徑：確定指向同一支程式才刪
                old = d / old_name
                if not old.exists():
                    continue
                o = run_ps(f"$r=(New-Object -ComObject WScript.Shell).CreateShortcut({ps_quote(old)});"
                           f"$r.TargetPath + '|' + $r.Arguments")
                if o == f"{target}|{args}":
                    old.unlink()
                    res["steps"].append(f"已換掉改名前的舊捷徑：{old}")
        hidden = list(Path(os.environ.get("LOCALAPPDATA", "")).glob(
            "Packages/Claude_*/LocalCache/Roaming/Microsoft/Windows/Start Menu/Programs/Startup/" + LNK_NAME))
        note(not hidden, "開機捷徑沒有被藏進 Claude 的快取" if not hidden else f"開機捷徑被藏進 Claude 快取：{hidden}")
    except Exception as e:      # noqa: BLE001  一定要把結果寫回去，主程式才不會一直等
        note(False, f"{type(e).__name__}: {e}")
    tmp = RESULT.with_suffix(".tmp")
    tmp.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, RESULT)


def run_outside(a, timeout: int) -> dict | None:
    token = f"{time.time():.3f}"
    RESULT.unlink(missing_ok=True)
    args = [f'"{Path(__file__).resolve()}"', "--outside", token]
    for flag, val in (("--desktop-dir", a.desktop_dir), ("--startup-dir", a.startup_dir)):
        if val:
            args += [flag, f'"{val}"']
    args += [f for f, on in (("--no-pip", a.no_pip), ("--no-startup", a.no_startup)) if on]
    run_ps(f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut({ps_quote(STEP_LNK)});"
           f"$s.TargetPath={ps_quote(python_exe(True))};$s.Arguments={ps_quote(' '.join(args))};"
           f"$s.WorkingDirectory={ps_quote(ROOT)};$s.Save()")
    subprocess.run(["explorer.exe", str(STEP_LNK)])
    t0 = time.time()
    while time.time() - t0 < timeout:
        time.sleep(1)
        try:
            res = json.loads(RESULT.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if res.get("token") == token:
            STEP_LNK.unlink(missing_ok=True)
            return res
    return None


# ---------------------------------------------------------------- 主程式

def main() -> int:
    ap = argparse.ArgumentParser(description="安裝 貓頭鷹小夥伴")
    ap.add_argument("--apply", action="store_true", help="真的安裝（沒加就只檢查）")
    ap.add_argument("--no-settings", action="store_true", help="不改 ~/.claude/settings.json")
    ap.add_argument("--no-startup", action="store_true", help="不建開機捷徑")
    ap.add_argument("--no-launch", action="store_true", help="裝完不叫出貓頭鷹")
    ap.add_argument("--no-pip", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--settings-file", help=argparse.SUPPRESS)    # 測試用
    ap.add_argument("--desktop-dir", help=argparse.SUPPRESS)      # 測試用
    ap.add_argument("--startup-dir", help=argparse.SUPPRESS)      # 測試用
    ap.add_argument("--outside", help=argparse.SUPPRESS)          # 檔案總管那一段
    ap.add_argument("--wait", type=int, default=900, help=argparse.SUPPRESS)
    a = ap.parse_args()
    if a.outside:
        outside_step(a)
        return 0

    print(f"== 貓頭鷹小夥伴安裝{'（實際安裝）' if a.apply else '（只檢查，不改東西；確認後加 --apply）'}")
    print(f"程式資料夾：{ROOT}")
    temp = os.environ.get("TEMP")
    if under(ROOT, os.environ.get("APPDATA")) or (under(ROOT, os.environ.get("LOCALAPPDATA")) and not under(ROOT, temp)):
        print("✗ 程式資料夾在 AppData 底下：Claude 裡面寫進去的檔會被改放到別處。請搬到工作資料夾再裝。")
        return 1
    if os.name != "nt":
        print("✗ 只支援 Windows")
        return 1
    pyw = python_exe(True)
    print(f"Python：{sys.version.split()[0]}（{sys.executable}）；無視窗版：{pyw}{'' if pyw.exists() else ' ✗ 找不到'}")
    if not pyw.exists() or sys.version_info < (3, 10):
        print("✗ 需要 Python 3.10 以上，而且要有 pythonw.exe")
        return 1
    bad = check_files()
    if bad is None:
        print("檔案核對：沒有 MANIFEST.sha256（不是從程式包解出來的），跳過")
    else:
        print("檔案核對：" + ("全部和桌機一致" if not bad else "✗ " + "；".join(bad[:8])))
        if bad:
            return 1
    print(f"Claude 桌面版：{claude_kind()}")
    print(f"貓頭鷹資料位置：{data_dir()}")
    need = missing_packages()
    print("套件：" + ("都已經有了" if not need else f"要裝 {' '.join(need)}") + ("（這次跳過）" if a.no_pip else ""))

    try:
        print(patch_register(pyw, a.apply))
        settings = Path(a.settings_file) if a.settings_file else Path.home() / ".claude" / "settings.json"
        if a.no_settings:
            print("settings.json：這次不改（新對話不會自動載入 mod，就讀不到用量）")
        else:
            print(add_plugin_dir(settings, str(MOD), a.apply))
    except RuntimeError as e:
        print(f"✗ {e}")
        return 1
    if not a.apply:
        print("桌面捷徑＋" + ("" if a.no_startup else "開機捷徑＋") + "裝套件：會交給檔案總管那一段去做")
        print("== 以上是會做的事；確認後執行：python install_owl.py --apply")
        return 0

    print("交給檔案總管執行：裝套件、建捷徑、檢查（裝 PySide6 可能要幾分鐘）…")
    res = run_outside(a, a.wait)
    if res is None:
        print(f"✗ 等不到結果。請使用者雙擊 {STEP_LNK}，完成後再跑一次 python install_owl.py --apply")
        return 1
    for s in res["steps"]:
        print("  ✓ " + s)
    for s in res["errors"]:
        print("  ✗ " + s)
    if not res["ok"]:
        return 1
    for name, test in (("大腦自動測試", "test_core.py"), ("飛行引擎自動測試", "test_flight.py"),
                       ("螢幕縮放位置測試", "test_phys.py")):
        r = subprocess.run([sys.executable, "-X", "utf8", "-I", str(ROOT / "tests" / test)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        last = (r.stdout.strip().splitlines() or ["（沒有輸出）"])[-1]
        print(("✓ " if r.returncode == 0 else "✗ ") + f"{name}：" + (last if r.returncode == 0 else r.stderr.strip()[-400:]))
        if r.returncode != 0:
            return 1
    if not a.no_launch and res.get("shortcuts", {}).get("桌面"):
        subprocess.run(["explorer.exe", res["shortcuts"]["桌面"]])
        print("✓ 已用桌面捷徑叫出貓頭鷹（跟使用者雙擊一樣）")
    print("== 安裝完成。下一個新開的 Claude 對話會自動載入 mod；用量要等那個對話裡 Claude 回覆一次後才讀得到。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
