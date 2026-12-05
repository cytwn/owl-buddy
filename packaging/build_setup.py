"""做出 貓頭鷹小夥伴的安裝程式 ClaudeOwl-Setup-<版本>.exe。

用法（在專案資料夾執行）：
  python packaging/build_setup.py 1.0.0 <輸出資料夾>              不包網頁引擎（設定介面用 Edge 開；建議）
  python packaging/build_setup.py 1.0.0 <輸出資料夾> --webengine  連 PySide6-Addons 的網頁引擎一起包

需要：PyInstaller、Inno Setup 6（ISCC.exe）、專案的 Python 套件（PySide6-Essentials、Pillow、numpy、sounddevice、
opencc-python-reimplemented；--webengine 另需 PySide6-Addons）。

步驟：
  1. tools/export_release.py 匯出乾淨版到 <輸出資料夾>/src（和公開在 GitHub 的內容一致、不含本機路徑）
  2. PyInstaller 把 src/app/owl.pyw 打包成 <輸出資料夾>/dist/ClaudeOwl（ClaudeOwl.exe ＋ app\）
  3. Inno Setup 編譯 src/packaging/ClaudeOwl.iss → <輸出資料夾>/ClaudeOwl-Setup-<版本>.exe
  4. 印出大小與 SHA-256，另存 build_info.json
輸出資料夾必須不存在或是空的（不覆蓋舊的成品）。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

VERSION_TEMPLATE = """VSVersionInfo(
  ffi=FixedFileInfo(filevers=({a}, {b}, {c}, 0), prodvers=({a}, {b}, {c}, 0), mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'CY Lab'),
      StringStruct('FileDescription', 'Owl Buddy'),
      StringStruct('FileVersion', '{v}'),
      StringStruct('InternalName', 'ClaudeOwl'),
      StringStruct('LegalCopyright', 'Copyright (C) 2026 CY Lab. MIT License.'),
      StringStruct('OriginalFilename', 'ClaudeOwl.exe'),
      StringStruct('ProductName', 'Owl Buddy'),
      StringStruct('ProductVersion', '{v}')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""


def find_iscc() -> Path:
    cands = [shutil.which("ISCC")]
    for base in (os.environ.get("LOCALAPPDATA"), os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles")):
        if base:
            cands.append(str(Path(base) / ("Programs" if base == os.environ.get("LOCALAPPDATA") else "")
                             / "Inno Setup 6" / "ISCC.exe"))
    for c in cands:
        if c and Path(c).exists():
            return Path(c)
    raise SystemExit("找不到 Inno Setup 6 的 ISCC.exe")


def dir_size(p: Path) -> int:
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())


def run(cmd: list[str], **kw) -> None:
    print("> " + " ".join(f'"{c}"' if " " in c else c for c in cmd), flush=True)
    subprocess.run(cmd, check=True, **kw)


def main(argv: list[str]) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = [a for a in argv if not a.startswith("--")]
    webengine = "--webengine" in argv
    if len(args) != 2 or not re.fullmatch(r"\d+\.\d+\.\d+", args[0]):
        print(__doc__)
        return 2
    ver, out = args[0], Path(args[1]).resolve()
    if out.exists() and any(out.iterdir()):
        print(f"輸出資料夾不是空的，不覆蓋：{out}")
        return 2
    if ROOT in out.parents or out == ROOT:
        print("輸出資料夾不能放在專案資料夾裡面（會被下次匯出一起帶走）")
        return 2
    out.mkdir(parents=True, exist_ok=True)
    src, work, dist = out / "src", out / "work", out / "dist"
    t0 = time.time()

    run([sys.executable, str(ROOT / "tools" / "export_release.py"), str(src)])

    work.mkdir()
    a, b, c = ver.split(".")
    vfile = work / "version_info.txt"
    vfile.write_text(VERSION_TEMPLATE.format(a=a, b=b, c=c, v=ver), encoding="utf-8")
    env = dict(os.environ, OWL_VERSION_FILE=str(vfile), OWL_WEBENGINE="1" if webengine else "0")
    run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN",
         "--distpath", str(dist), "--workpath", str(work / "pyi"), str(src / "packaging" / "claude_owl.spec")], env=env)
    app_dir = dist / "ClaudeOwl"
    if not (app_dir / "ClaudeOwl.exe").exists():
        print("PyInstaller 沒有產出 ClaudeOwl.exe")
        return 1
    has_web = (app_dir / "app" / "PySide6" / "QtWebEngineCore.pyd").exists()
    if has_web != webengine:
        print(f"網頁引擎打包結果和要求不符（要求 {webengine}，實際 {has_web}）")
        return 1

    run([str(find_iscc()), "/Qp", f"/DAppVer={ver}", f"/DSrcDir={src}", f"/DDistDir={app_dir}", f"/DOutDir={out}",
         str(src / "packaging" / "ClaudeOwl.iss")])
    setup = out / f"ClaudeOwl-Setup-{ver}.exe"
    digest = hashlib.sha256(setup.read_bytes()).hexdigest()
    info = {
        "version": ver, "webengine": webengine, "setup": setup.name, "sha256": digest,
        "setup_bytes": setup.stat().st_size, "pyinstaller_bytes": dir_size(app_dir),
        "data_bytes": sum(dir_size(src / d) for d in ("assets", "voice", "web", "mod")),
        "python": sys.version.split()[0], "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "seconds": round(time.time() - t0),
    }
    (out / "build_info.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / f"ClaudeOwl-Setup-{ver}.exe.sha256").write_text(f"{digest}  {setup.name}\n", encoding="utf-8")
    mb = lambda n: f"{n / 1024 / 1024:.1f} MB"   # noqa: E731
    print(f"\n完成：{setup}")
    print(f"  Setup.exe {mb(info['setup_bytes'])}；裝好後約 {mb(info['pyinstaller_bytes'] + info['data_bytes'])}"
          f"（程式 {mb(info['pyinstaller_bytes'])}＋素材網頁等 {mb(info['data_bytes'])}）")
    print(f"  SHA-256 {digest}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
