"""安裝版步驟的自動測試：python -I -X utf8 tests/test_frozen.py（全部通過會印「全部通過」）。

測的是 owl_frozen：安裝時在 settings.json 加一項、解除安裝時拿掉（要和原本一字不差），以及 mod 路徑的填法。
只在暫存資料夾裡做，不碰這台電腦真正的 settings.json。
"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import owl_frozen as fz  # noqa: E402

PASS = []
VALUE = r"D:\Apps\Someone\ClaudeOwl\mod\owl-usage-feed"


def check(name, cond):
    if not cond:
        raise AssertionError(name)
    PASS.append(name)


def roundtrip(name, original: str | None):
    """裝（加一項）→ 解除安裝（拿掉）→ 檔案要和原本一模一樣（原本沒有檔＝刪掉）。"""
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / ".claude" / "settings.json"
        if original is not None:
            p.parent.mkdir(parents=True)
            p.write_bytes(original.encode("utf-8"))
        msg, rec = fz.add_plugin_dir(p, VALUE)
        data = json.loads(p.read_text(encoding="utf-8"))
        check(f"{name}：加上了", data["env"][fz.KEY] == VALUE and rec is not None)
        if original is not None and original.strip():
            before = json.loads(original)
            data["env"].pop(fz.KEY)
            if not data["env"] and "env" not in before:
                data.pop("env")
            check(f"{name}：其他設定沒變", data == before)
            check(f"{name}：有備份", rec["backup"] and Path(rec["backup"]).read_bytes() == original.encode("utf-8"))
        msg2, rec2 = fz.add_plugin_dir(p, VALUE)
        check(f"{name}：再裝一次不重複加", rec2 is None and "不用改" in msg2)
        out = fz.remove_plugin_dir(rec)
        if original is None:
            check(f"{name}：新建的檔解除安裝後刪掉", not p.exists() and "已刪除" in out)
        else:
            check(f"{name}：解除安裝後一字不差", p.read_bytes() == original.encode("utf-8"))
        return out


roundtrip("env 有其他設定", '{\n  "env": {\n    "FOO": "1",\n    "BAR": "x"\n  },\n  "model": "opus"\n}\n')
roundtrip("env 只有一項", '{\n  "model": "opus",\n  "env": {\n    "FOO": "1"\n  }\n}\n')
roundtrip("沒有 env", '{\n  "model": "opus",\n  "permissions": {"allow": ["Read"]}\n}\n')
roundtrip("空物件", "{}\n")
roundtrip("緊湊寫法", '{"env":{"A":"b"},"x":[1,2]}')
roundtrip("中文與跳脫", '{\n\t"env": {\n\t\t"NOTE": "貓頭鷹 \\\\ \\"q\\""\n\t},\n\t"a": null\n}\n')
roundtrip("空的 env", '{\n  "env": {},\n  "model": "opus"\n}\n')
roundtrip("沒有檔案", None)

# 已經指向別處：不改，原檔不動
with tempfile.TemporaryDirectory() as d:
    p = Path(d) / "settings.json"
    raw = '{"env": {"CLAUDE_CODE_PLUGIN_DIRS": "D:\\\\mine"}}'
    p.write_text(raw, encoding="utf-8")
    try:
        fz.add_plugin_dir(p, VALUE)
        check("指向別處要拒絕", False)
    except RuntimeError as e:
        check("指向別處要拒絕", "沒有自動改" in str(e))
    check("指向別處原檔不動", p.read_text(encoding="utf-8") == raw and len(list(Path(d).iterdir())) == 1)

# 裝完之後使用者自己改了值：解除安裝不動
with tempfile.TemporaryDirectory() as d:
    p = Path(d) / "settings.json"
    p.write_text('{"env": {"FOO": "1"}}', encoding="utf-8")
    _, rec = fz.add_plugin_dir(p, VALUE)
    changed = '{"env": {"FOO": "1", "CLAUDE_CODE_PLUGIN_DIRS": "D:\\\\other"}}'
    p.write_text(changed, encoding="utf-8")
    out = fz.remove_plugin_dir(rec)
    check("使用者改過就不動", "不動" in out and p.read_text(encoding="utf-8") == changed)

# 解除安裝前使用者重排了格式：照樣拿掉那一項、其他設定不變
with tempfile.TemporaryDirectory() as d:
    p = Path(d) / "settings.json"
    p.write_text('{"env": {"FOO": "1"}, "m": 2}', encoding="utf-8")
    _, rec = fz.add_plugin_dir(p, VALUE)
    p.write_text(json.dumps(json.loads(p.read_text(encoding="utf-8")), indent=4), encoding="utf-8")
    fz.remove_plugin_dir(rec)
    check("格式被重排也能拿掉", json.loads(p.read_text(encoding="utf-8")) == {"env": {"FOO": "1"}, "m": 2})

# settings.json 壞掉（不是 JSON）：不寫入
with tempfile.TemporaryDirectory() as d:
    p = Path(d) / "settings.json"
    p.write_text('{"env": ', encoding="utf-8")
    try:
        fz.add_plugin_dir(p, VALUE)
        check("壞掉的 JSON 不寫入", False)
    except ValueError:
        check("壞掉的 JSON 不寫入", p.read_text(encoding="utf-8") == '{"env": ' and len(list(Path(d).iterdir())) == 1)

# CLAUDE_CONFIG_DIR
check("settings 位置：預設", fz.settings_path({}) == Path.home() / ".claude" / "settings.json")
check("settings 位置：CLAUDE_CONFIG_DIR", fz.settings_path({"CLAUDE_CONFIG_DIR": r"D:\cfg"}) == Path(r"D:\cfg") / "settings.json")

# mod 路徑（用公開版的空白寫法）
with tempfile.TemporaryDirectory() as d:
    reg = Path(d) / "register.ts"
    reg.write_text("// x\nconst PYTHONW = ''\nconst LAUNCHER = ''\nconst HEARTBEAT_MS = 60_000\n", encoding="utf-8")
    exe = Path(r"D:\O'Neil Apps\ClaudeOwl\ClaudeOwl.exe")
    fz.patch_register(reg, exe)
    t = reg.read_text(encoding="utf-8")
    check("mod：PYTHONW 是 exe", "const PYTHONW = 'D:\\\\O\\'Neil Apps\\\\ClaudeOwl\\\\ClaudeOwl.exe'" in t)
    check("mod：LAUNCHER 是 --launch", "const LAUNCHER = '--launch'" in t)
    fz.patch_register(reg, exe)
    check("mod：再填一次不變", reg.read_text(encoding="utf-8") == t)

check("分派：不認得的參數照常開貓頭鷹", fz.dispatch(["--something"]) is None)

print(f"全部通過（{len(PASS)} 項）")
