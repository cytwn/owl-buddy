# Claude 貓頭鷹（桌面版 NightOwl）

[English](README.en.md)

一隻住在 Windows 桌面上的貓頭鷹，陪你用 Claude 桌面版：顯示 Claude 的 5 小時／每週用量、每小時提醒你起身、晚上提醒你睡覺，也能幫你「說完話自動送出」——在 Claude 桌面版，以及 ChatGPT 桌面版、瀏覽器裡的 ChatGPT／Gemini 等其他 AI 程式都能用。
外觀、選單與設定頁和 Chrome 擴充功能「NightOwl 夜梟小夥伴」一模一樣，差別是它不只活在瀏覽器分頁裡，而是整個桌面都能飛。

> 這是個人作品，與 Anthropic 沒有任何關係，也不是 Anthropic 官方產品。

## 功能

| 功能 | 說明 |
|---|---|
| 用量顯示 | 身體顏色＝每週用量（深藍／橘／紅），腳邊小電池＝5 小時剩餘；滑過去看重置時間 |
| 小儀表板 | 滑過貓頭鷹：各平台用量、今天專注多久、離座幾次、睡覺提醒、計時器 |
| 休息提醒 | 每隔設定的時間飛一圈、叫一聲，提醒起身；可延後 10 分鐘 |
| 睡覺提醒 | 到了設定的就寢時間飛到畫面中央提醒；可延後（有次數上限）、可預覽 |
| 計時器 | 「幾分鐘後」或「幾點幾分」，可附備註、可用番茄鐘 |
| 勿擾／靜音 | 勿擾＝不出聲、不飛、改睡覺姿勢；靜音＝只關聲音 |
| 螢幕保護 | 一鍵開全螢幕夜景（月下守夜等四種場景），按 Esc 離開 |
| 靠邊收合 | 拖到螢幕左右邊 2.5 秒不碰，就半透明收進邊緣，滑過去再出來 |
| 說完話自動送出 | 按 Caps Lock（或 Fn+F9、單按右 Ctrl）開始語音輸入，講完停頓 3 秒自動按 Enter 送出。Claude 桌面版用它內建的語音輸入；其他 AI 程式（ChatGPT、Gemini 網頁版…）用 Windows 語音輸入 |
| 其他程式在前面時也顯示 | 關掉時，只有 Claude、ChatGPT／Codex 桌面版、Antigravity，或瀏覽器裡的 AI 網頁（Gemini…）在最前面才顯示貓頭鷹；Claude 沒開或縮小也一樣會出現 |
| 完整設定頁 | 18 種語言、就寢時間（平日／假日）、休息間隔、聲音音量、大小與外觀等 |

## 系統需求

- Windows 10／11（用到 Win32 API，目前只支援 Windows）
- Python 3.13（3.11 以上應可，但只測過 3.13）
- Claude 桌面版（Microsoft Store 版或一般安裝版）；用量資料來自 Claude Code 的 mod（`mod/owl-usage-feed`）

### 套件

| 套件 | 必裝？ | 用途 |
|---|---|---|
| `PySide6-Essentials` 6.11.3 | 必裝 | 貓頭鷹視窗、選單、提醒卡 |
| `Pillow`、`numpy` | 必裝 | 圖片與聲音處理 |
| `sounddevice`、`opencc-python-reimplemented` | 用「說完話自動送出」才需要 | 量麥克風音量、簡體轉台灣繁體 |
| `PySide6-Addons` 6.11.3（約 200MB） | **選裝** | 內含網頁引擎；裝了，設定頁會開在貓頭鷹自己的無邊框視窗 |

**PySide6-Addons 是選裝，裝與不裝的差別**：

| | 有裝（方案 A） | 沒裝（方案 B） |
|---|---|---|
| 小視窗、完整設定頁、螢幕保護 | 開在貓頭鷹自己的無邊框視窗 | 用 Microsoft Edge 的 App 模式開（同一個網頁、外觀一樣，視窗外框是 Edge 的） |
| 功能 | 全部 | 全部 |
| 需要 | 多下載約 200MB | 電腦裡有 Microsoft Edge（Windows 內建） |

- 不用設定：貓頭鷹每次啟動會自己判斷，有裝就用 A、沒裝就用 B；有裝但網頁引擎開不起來（例如顯示卡驅動問題），也會自動改用 B，並記在 `owl.log`。
- 版本要和 `PySide6-Essentials` 相同；裝完要重新啟動貓頭鷹才會生效。
- 用 Microsoft Store 版 Claude 的人：請在**自己開的 PowerShell 視窗**裝，不要從 Claude 裡面裝。從 Claude 裡面裝的檔案，會被 Windows 放到 Claude 自己的快取，貓頭鷹看不到。

## 安裝

1. 把整個資料夾放到你的工作資料夾（**不要**放在 `AppData` 底下）。
2. 在資料夾裡執行，先只檢查、不改任何東西：
   ```
   python install_owl.py
   ```
3. 確認列出的動作沒問題，再真的安裝：
   ```
   python install_owl.py --apply
   ```
   會做的事：裝缺少的套件、把 mod 裡的路徑改成這台電腦的路徑、在桌面與「啟動」資料夾建捷徑、在 `~/.claude/settings.json` 的 `env` 加 `CLAUDE_CODE_PLUGIN_DIRS`（讓新開的 Claude 對話自動載入 mod）。
   可加 `--no-settings`（不改 settings.json）、`--no-startup`（不建開機捷徑）、`--no-launch`（裝完不叫出貓頭鷹）。
4. 想要無邊框設定視窗的話，另外選裝：`pip install PySide6-Addons==6.11.3`。

開與關：雙擊桌面「Claude 貓頭鷹」；關閉用貓頭鷹選單的「關閉浮動貓頭鷹」或系統匣右鍵「結束貓頭鷹程式」。

## 怎麼用

- **左鍵點一下或右鍵**：打開選單（立即更新用量、計時器、休息重新計時、飛一圈、螢幕保護、今日總結、勿擾、靜音、靠邊收合、說完話自動送出、其他程式在前面時也顯示、大小、完整設定、回到 Claude 視窗右下角、關閉）。
- **拖曳**：換位置，會記住。
- **右下角把手**：拖曳縮放（72～260 像素）。
- **身旁三顆快捷鈕**：右上螢幕保護、右側靜音、左上麥克風（說完話自動送出：綠色＝開、深藍有斜線＝關，點一下切換；沒裝語音工具時不顯示）。
- **系統匣圖示**：左鍵開小視窗；右鍵可重新顯示貓頭鷹、開完整設定、回到右下角、結束程式。

## 說完話自動送出

1. 點貓頭鷹左上角的麥克風鈕（或從選單）打開「說完話自動送出」：鈕變綠，右下角通知區也會出現綠色麥克風。
2. 把游標放進要送出的那個輸入框，按 **Caps Lock** 開始說話（要切大小寫請按 Shift+Caps Lock）。
3. 講完停頓 3 秒，工具會結束語音輸入、等文字放進輸入框、自動按 Enter。
   錄音中再按一次 Caps Lock＝立刻送出；按 Esc＝取消（不送出）。

按下 Caps Lock 那一刻，工具看最前面是哪個程式，自動選語音輸入：

| | Claude 內建語音輸入（Ctrl+D） | Windows 語音輸入（Win+H） |
|---|---|---|
| 用在哪裡 | Claude 桌面版 | 其他 AI 程式：ChatGPT 桌面版；瀏覽器（Chrome、Edge、Firefox…）裡的 ChatGPT、Gemini、Claude 網頁版、Copilot、Perplexity、DeepSeek、Grok… |
| 怎麼認 | 程式是 Claude 桌面版 | 瀏覽器：讀網址列，網址是這些 AI 網站才算；ChatGPT 桌面版（Microsoft Store 版）：看程式名稱 |
| 需要 | Claude 桌面版 | 網路（用 Microsoft 的線上語音服務） |
| 多的保險 | — | 輸入框真的多出新字才按 Enter；中途換到別的視窗就一個鍵都不按 |

- Claude 桌面版的用法和以前完全一樣。
- 第一次用 Windows 語音輸入前，建議先自己在任一個文字框按一次 **Win+H** 試試。Windows 可能會跳出「Microsoft 語音服務」的說明，或問要不要提供語音片段協助改善辨識（選擇性，不提供也能用）。
- Windows 語音輸入約 1 分鐘沒聽到字會自己停。Win+H 是開關，停了再按會重新開始聽，所以工具結束時會先確認它還在聽才按；它已經自己停了就不再按。
- 辨識出來的簡體字會自動轉成台灣繁體；句尾沒有標點會補「。」或「？」。
- 不是 Claude 也不是 AI 的程式（記事本、Word…）：不動作，只響一聲低音提示，不按任何鍵。
- 想先在 AI 網頁試試看又不想真的送出：在 `voice` 資料夾執行 `python voice_autosend.py --no-enter`（Windows 語音輸入那條路照常放字，但不按 Enter；Claude 那條路不受影響）。

## 資料與隱私

- 全部資料只存在這台電腦：`%LOCALAPPDATA%\claude-owl\`（Microsoft Store 版 Claude 啟動時會放在 `%LOCALAPPDATA%\Packages\Claude_…\LocalCache\Local\claude-owl\`）。
- 設定頁由本機 HTTP 伺服器提供：只綁 `127.0.0.1`、隨機 port、每次啟動產生隨機權杖，且只接受 Host 標頭正確的請求。
- 貓頭鷹本身不連任何外部服務，也不收集或上傳任何資料。用 Windows 語音輸入時，你的語音會由 Windows 送到 Microsoft 的線上語音服務辨識（這是 Windows 內建功能的行為，不經過貓頭鷹）。

## 已知限制

- 用量要等某個 Claude 對話回覆過一次才讀得到，之前電池顯示「?」。
- 只認得 Claude 桌面版裡的對話；在一般終端機另外開的 `claude` 不會被看到。
- ChatGPT Codex、Gemini 沒有桌面資料來源，小儀表板顯示「待同步」。
- 「說完話自動送出」需要可用的麥克風；開始前游標要在要送出的那個輸入框裡。
- Windows 語音輸入需要網路，辨識的語言跟著 Windows 目前的輸入語言。

## 測試

```
python -X utf8 tests/test_core.py
python -X utf8 tests/test_flight.py
python -X utf8 tests/test_settings.py
python -X utf8 tests/test_web.py
python -X utf8 tests/test_bridge.py
python -X utf8 tests/test_voice_targets.py
python -X utf8 tests/scene_smoke.py
```

## 授權與致謝

- 程式碼授權：**MIT**（見 `LICENSE`）。叫聲檔不適用 MIT，另依下一條的 CC BY-SA 4.0。
- 貓頭鷹叫聲 `assets/sounds/trial/A_clear_bright.wav` 剪輯自 Rob Porter 的錄音 *Strix varia - Barred Owl XC457078.mp3*（Wikimedia Commons／xeno-canto），授權 **CC BY-SA 4.0**（https://creativecommons.org/licenses/by-sa/4.0/）。剪輯後的檔案沿用 CC BY-SA 4.0，詳見 `assets/sounds/CREDITS.md`。
- 設定頁、小視窗與螢幕保護的網頁來自同一作者的 Chrome 擴充功能 NightOwl（`web/`）。
- 貓頭鷹角色圖（`assets/owl/`、`web/assets/owl/`）與螢幕保護夜景（`web/assets/screensaver/`）為作者自行生成（使用 AI 產圖工具），和程式碼一樣以 MIT 授權公開：可自由使用、修改、再發布，保留 `LICENSE` 的版權聲明即可。
