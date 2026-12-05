"""說完話自動送出：判斷走哪條路、Win+H 要不要再按、能不能按 Enter（voice/voice_targets.py）。
不碰麥克風、不按任何鍵。用法：python -X utf8 tests/test_voice_targets.py
"""
import hashlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "voice"))
import voice_targets as vt  # noqa: E402

n, fails = 0, []
O, W, N = vt.ROUTE_ORIGINAL, vt.ROUTE_WINH, vt.ROUTE_NONE


def check(name, cond):
    global n
    n += 1
    print(("  ✓ " if cond else "  ✗ ") + name)
    if not cond:
        fails.append(name)


# ---- Claude 這條路的程式碼一行都沒改（12-05 原版的指紋；改了這段要先問過使用者）
CLAUDE_PATH_SHA256 = "560dd85a1c06d76a3a52de37405dc0e1bc3e9b99291d67a15bfd1ad5f2e13557"
src = (ROOT / "voice" / "voice_autosend.py").read_text(encoding="utf-8")
a = src.index("    def finish_and_send():")
b = src.index("    # ---------- 其他 AI 程式那條路", a)
check("Claude 這條路（session／finish_and_send）和原版一字不差",
      hashlib.sha256(src[a:b].encode("utf-8")).hexdigest() == CLAUDE_PATH_SHA256)

# ---- 走哪條路
check("Claude 桌面版 → 原本的流程", vt.route("claude.exe")[0] == O)
check("大小寫、完整路徑也認得 Claude", vt.route(r"C:\Program Files\WindowsApps\Claude_1\app\Claude.EXE")[0] == O)
check("Claude 桌面版就算標題、網址像 AI 網站也走原本的流程",
      vt.route("claude.exe", "ChatGPT", "https://chatgpt.com/")[0] == O)
check("ChatGPT 桌面版 → Win+H", vt.route("ChatGPT.exe")[0] == W)
for exe in ("notepad.exe", "WINWORD.EXE", "WindowsTerminal.exe", "Code.exe", "claude-helper.exe", ""):
    check(f"{exe or '讀不到名稱'}（不是 Claude 也不是 AI 程式）→ 不動作", vt.route(exe)[0] == N)
for url in ("https://chatgpt.com/c/abc", "chatgpt.com", "gemini.google.com/app", "https://www.perplexity.ai/search",
            "claude.ai/new", "https://copilot.microsoft.com/", "chat.deepseek.com", "https://grok.com/",
            "https://chat.openai.com/", "aistudio.google.com/prompts/new_chat", "notebooklm.google.com"):
    check(f"Chrome 開 {url} → Win+H", vt.route("chrome.exe", "隨便的標題 - Google Chrome", url)[0] == W)
for url in ("https://www.google.com/search?q=chatgpt", "wikipedia.org", "https://notchatgpt.com/",
            "https://chatgpt.com.evil.example/", "https://example.com/chatgpt.com", "mail.google.com/mail/u/0"):
    check(f"Chrome 開 {url} → 不是 AI 網站，不動作", vt.route("chrome.exe", "ChatGPT", url)[0] == N)
check("Edge、Firefox、Brave 也一樣看網址",
      all(vt.route(b, "", "gemini.google.com/app")[0] == W for b in ("msedge.exe", "firefox.exe", "brave.exe")))
check("網址列是搜尋字（有空白）→ 不算", not vt.is_ai_url("chatgpt 怎麼用"))
check("網域大小寫、www 都去掉", vt.host_of("HTTPS://WWW.Perplexity.AI:443/x?y#z") == "perplexity.ai")

# 讀不到網址時才看標題：標題要剛好是 AI 的名字，或以「 - 名字」結尾
check("讀不到網址＋標題「Google Gemini - Google Chrome」→ Win+H",
      vt.route("chrome.exe", "Google Gemini - Google Chrome", None)[0] == W)
check("讀不到網址＋標題「我的對話 - Claude - Google Chrome」→ Win+H",
      vt.route("chrome.exe", "我的對話 - Claude - Google Chrome", None)[0] == W)
check("讀不到網址＋標題只是提到 ChatGPT（新聞）→ 不算",
      vt.route("chrome.exe", "ChatGPT 推出新功能，三大重點一次看 - Google Chrome", None)[0] == N)
check("Edge 標題裡的零寬空白會去掉", vt.page_title("ChatGPT - Microsoft\u200b Edge") == "ChatGPT")

# ---- 音訊工作階段：按 Win+H 之後才開始收音、現在還在收音的程式
check("只算按下之後才開始收音的", vt.listening_new([10, 14000], [10]) == [14000])
check("自己（量音量的串流）不算", vt.listening_new([14000, 777], [], own_pid=777) == [14000])
check("pid 0 不算", vt.listening_new([0], []) == [])

# ---- Win+H 是開關：只有確定還在聽才再按
seq = iter([[10], [10, 14000], [10]])          # 按下前、按下後在聽、之後停了
w = vt.ListenWatch(reader=lambda: next(seq), own_pid=1)
check("建立時記下基準", w.baseline == {10})
w.listening_now()
check("看過它在聽", w.seen == [14000])
press, why = w.stop_decision()
check("已經自己停了 → 不再按（再按會重新開始聽）", press is False and "已經停了" in why)

seq2 = iter([[], [14000]])                    # 按下前沒有、結束時還在聽
w2 = vt.ListenWatch(reader=lambda: next(seq2), own_pid=1)
press, why = w2.stop_decision()
check("還在聽 → 按 Win+H 結束", press is True)

w3 = vt.ListenWatch(reader=lambda: [], own_pid=1)
press, why = w3.stop_decision()
check("從沒偵測到在聽 → 不按", press is False and "沒偵測到" in why)

clock2 = {"t": 0.0}
seq5 = iter([[], [], [14000]])
w5 = vt.ListenWatch(reader=lambda: next(seq5, [14000]), own_pid=1)
check("wait_listening：等到開始收音就回 True",
      w5.wait_listening(3.0, sleep=lambda x: clock2.__setitem__("t", clock2["t"] + x), clock=lambda: clock2["t"]))
clock2["t"] = 0.0
w6 = vt.ListenWatch(reader=lambda: [], own_pid=1)
check("wait_listening：一直沒收音 → 逾時回 False",
      not w6.wait_listening(1.0, sleep=lambda x: clock2.__setitem__("t", clock2["t"] + x), clock=lambda: clock2["t"]))


def boom():
    raise OSError("讀不到音訊")


w4 = vt.ListenWatch(reader=boom)
check("音訊讀不到 → 當作沒在聽、不出錯", w4.stop_decision()[0] is False and w4.baseline == set())

real = vt.capture_pids()
check("真的讀得出正在收音的程式（整數清單）", isinstance(real, list) and all(isinstance(x, int) for x in real))

# ---- 能不能按 Enter（Win+H 這條路）
check("有新字 → 可以送", vt.new_text_ready("", "今天天氣如何"))
check("原本就有字、後面多了語音的字 → 可以送", vt.new_text_ready("請幫我", "請幫我查天氣"))
check("內容沒變（沒辨識到）→ 不送", not vt.new_text_ready("我的草稿", "我的草稿"))
check("只差空白 → 不送", not vt.new_text_ready("草稿", "草稿  "))
check("空的 → 不送", not vt.new_text_ready("", "   "))
check("超過 4000 字（可能全選到整個網頁）→ 不送", not vt.new_text_ready("", "字" * 4001))
check("開始前讀不到內容 → 只要有字就送", vt.new_text_ready(None, "你好"))

# ---- 等文字到齊
clock = {"t": 0.0}


def fake_sleep(s):
    clock["t"] += s


reads = iter(["", "今天", "今天天氣", "今天天氣", "今天天氣"])
got = vt.wait_stable(lambda: next(reads), sleep=fake_sleep, clock=lambda: clock["t"])
check("連續兩次一樣才算到齊", got == "今天天氣")
clock["t"] = 0.0
got = vt.wait_stable(lambda: "", sleep=fake_sleep, clock=lambda: clock["t"], timeout=5)
check("一直是空的 → 逾時回空字串", got == "" and clock["t"] >= 5)
clock["t"] = 0.0
check("讀到 None（前景換了）→ 立刻放棄", vt.wait_stable(lambda: None, sleep=fake_sleep,
                                                    clock=lambda: clock["t"]) == "" and clock["t"] < 1)

# ---- 前景視窗、網址列（只讀）
hwnd, exe = vt.foreground()
check("讀得到前景視窗（有視窗時有程式名稱）", hwnd is None or isinstance(exe, str))
check("網址列讀不到（不是瀏覽器、沒視窗）→ None、不出錯", vt.browser_url(None) is None)
way, why = vt.detect(None, "notepad.exe")
check("detect：不是瀏覽器就不讀網址、直接判斷（記事本 → 不動作）", way == N and "notepad.exe" in why)

# ---- 語音工具本身：參數與匯入
r = subprocess.run([sys.executable, "-I", "-X", "utf8", str(ROOT / "voice" / "voice_autosend.py"), "--help"],
                   capture_output=True, text=True, encoding="utf-8", cwd=str(ROOT / "voice"))
check("voice_autosend.py 載得起來、有 --no-enter、沒有 --engine",
      r.returncode == 0 and "--no-enter" in r.stdout and "--engine" not in r.stdout)

print(f"{n} 項檢查")
print("全部通過" if not fails else f"有 {len(fails)} 項失敗：{fails}")
sys.exit(1 if fails else 0)
