"""做一份可以公開的乾淨版（不改這個資料夾裡的任何檔）。

用法：
  python tools/export_release.py <目的資料夾>     複製乾淨版到目的資料夾（必須不存在或是空的）
  python tools/export_release.py --manifest        只重算這個資料夾的 MANIFEST.sha256（安裝程式包用）

乾淨版會：
  - 略過備份（*.bak*）、紀錄、執行時產生的檔、宣傳影片工作檔、內部交接筆記（規則同 .gitignore）；
  - 把 mod 裡寫死的本機路徑換成空白（install_owl.py --apply 會填回安裝那台的路徑）；
  - 把文件裡提到的本機路徑換成一般說法；
  - 重算 MANIFEST.sha256；
  - 最後掃一遍，還有使用者名稱或本機路徑就報錯（結束碼 1）。
為什麼不直接改這個資料夾：這裡的 mod 正在被 Claude 載入，路徑改成空白，這台的貓頭鷹就叫不起來。
"""
from __future__ import annotations

import fnmatch
import hashlib
import os
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = "MANIFEST.sha256"

# 和 .gitignore 同一套規則（目錄名、檔名樣式、根目錄相對路徑）
SKIP_DIRS = {"__pycache__", ".venv", "venv", "promo", ".vscode", ".idea", ".git"}
SKIP_FILES = ["*.py[cod]", "*.bak", "*.bak-*", "*.tmp", "*.orig", "*.log", "*.lnk",
              "install_result.json", "Thumbs.db", "desktop.ini", ".DS_Store", MANIFEST]
SKIP_PATHS = {"交接說明.md", "render_promo.py", "功能規格.md", "授權選項.md"}   # 後兩份是內部開發紀錄（含討論原話）

REGISTER = "mod/owl-usage-feed/hooks/register.ts"
# 掃描時放行的通用寫法（不是誰的個人路徑）
ALLOW = ["Users" + "\\\\" + "User" + "\\\\" + "AppData"]   # register.ts：LOCALAPPDATA 讀不到時的預設值


def _sanitize_register(text: str) -> str:
    # 這兩行必須以單引號結尾：install_owl.py 用 ^const NAME = '.*'$ 找它們再填入本機路徑
    text = re.sub(r"^const PYTHONW = '.*'$", "// 下面兩行由 install_owl.py --apply 填入這台電腦的路徑\nconst PYTHONW = ''",
                  text, flags=re.M)
    text = re.sub(r"^const LAUNCHER = '.*'$", "const LAUNCHER = ''", text, flags=re.M)
    return re.sub(r"(// 格式說明：專案資料夾 ).*?(\\功能規格\.md)", r"\1<安裝資料夾>\2", text)


SANITIZE = {
    REGISTER: _sanitize_register,
    "web/STATE_CONTRACT.md": lambda t: re.sub(
        r"NightOwl Chrome 擴充功能 `[^`]*`", "NightOwl Chrome 擴充功能原始碼", t),
    "功能規格.md": lambda t: re.sub(r"[A-Za-z]:\\[^`\n]*?\\claude-owl", "<安裝資料夾>", t),
}


def wanted(rel: str) -> bool:
    parts = rel.split("/")
    if any(p in SKIP_DIRS for p in parts[:-1]):
        return False
    if rel in SKIP_PATHS:
        return False
    name = parts[-1]
    return not any(fnmatch.fnmatch(name, pat) for pat in SKIP_FILES)


def files() -> list[str]:
    out = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for fn in sorted(filenames):
            rel = (Path(dirpath) / fn).relative_to(ROOT).as_posix()
            if wanted(rel):
                out.append(rel)
    return out


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def write_manifest(base: Path, rels: list[str]) -> None:
    lines = [f"{sha256(base / r)}  {r}" for r in rels]
    (base / MANIFEST).write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def personal_markers() -> list[str]:
    bs = chr(92)  # 反斜線；兩種寫法都抓：一般路徑 C:\Users\ 與 JSON/TS 跳脫後的 C:\\Users\\
    marks = ["C:" + bs + "Users" + bs, "C:" + bs * 2 + "Users", "C:/Users/", "OneDrive",
             "F:" + bs, "Claude Code Data"]
    user = os.environ.get("USERNAME", "")
    if len(user) >= 3:
        marks.append(user)
    return marks


def scan(base: Path, rels: list[str]) -> list[str]:
    marks = personal_markers()
    hits = []
    for r in rels:
        p = base / r
        if r == "tools/export_release.py":   # 本檔的比對清單本身不算
            continue
        if p.suffix.lower() not in {".py", ".pyw", ".ts", ".js", ".json", ".md", ".html", ".css", ".txt", ".toml"}:
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        for i, line in enumerate(text.splitlines(), 1):
            if any(a in line for a in ALLOW):
                continue
            for m in marks:
                if m.lower() in line.lower():
                    hits.append(f"{r}:{i}: 含「{m}」")
    return hits


def export(dst: Path) -> int:
    if dst.exists() and any(dst.iterdir()):
        print(f"目的資料夾不是空的，不敢覆蓋：{dst}")
        return 2
    if ROOT in dst.resolve().parents or dst.resolve() == ROOT:
        print("目的資料夾不能放在專案資料夾裡面")
        return 2
    rels = files()
    for rel in rels:
        src, out = ROOT / rel, dst / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        fix = SANITIZE.get(rel)
        if fix:
            raw = src.read_bytes().decode("utf-8")
            out.write_bytes(fix(raw).encode("utf-8"))
        else:
            shutil.copy2(src, out)
    write_manifest(dst, rels)
    hits = scan(dst, rels)
    print(f"已複製 {len(rels)} 個檔到 {dst}")
    if hits:
        print("還有本機個人資訊（請處理後再公開）：")
        for h in hits:
            print("  " + h)
        return 1
    print("掃描：沒有發現使用者名稱或本機路徑")
    return 0


def main(argv: list[str]) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if argv == ["--manifest"]:
        rels = files()
        write_manifest(ROOT, rels)
        print(f"MANIFEST.sha256：{len(rels)} 個檔")
        return 0
    if len(argv) != 1 or argv[0].startswith("-"):
        print(__doc__)
        return 2
    return export(Path(argv[0]).resolve())


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
