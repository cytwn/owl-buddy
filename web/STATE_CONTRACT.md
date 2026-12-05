# 設定頁狀態契約（桌面版貓頭鷹 ↔ 擴充功能設定網頁）

這份文件列出 `popup`（小設定窗）、`options`（完整設定頁）、`screensaver`（螢幕保護）三個網頁**讀哪些欄位、寫哪些欄位、送哪些動作**。主線的 `Bridge` 實作照這份回資料，網頁就能原封不動運作。

- 網頁來源：NightOwl Chrome 擴充功能原始碼（git `6abb9574`，2026-12-04）。欄位規則以 `web/shared/storage-schema.js` 的 `sanitize*` 函式為準。
- 網頁拿到資料後會先跑 `sanitizeSettings／sanitizeUsage／sanitizeRuntime`：**認不得的欄位會被丟掉、超出範圍的值會被夾回範圍**。桌面版新增的兩個欄位靠 `web/desktop-schema.js` 保留下來。

---

## 1. HTTP 介面（`app/owl_web.py` 的 WebServer）

| 路徑 | 方法 | 內容 | 對應 Bridge |
|---|---|---|---|
| `/api/state` | GET | — | `get_state()` |
| `/api/update_settings` | POST | `{"patch": {...}}` | `update_settings(patch)` |
| `/api/trigger_action` | POST | `{"action": "...", "payload": {...}}` | `trigger_action(action, payload)` |
| `/api/open` | POST | `{"url": "https://..."}`（只准 https） | `open_url(url)` |
| `/api/log` | POST | `{"level","page","message"}` | 不經 Bridge，存在 `server.client_logs` |

- 每個 `/api/*` 都要帶 `X-Owl-Token` 標頭（網址參數 `token=` 由 `desktop-shim.js` 讀進來）；Host 必須是 `127.0.0.1:<port>`；POST 必須是 `application/json`。
- Bridge 丟例外 → 500；超過 5 秒沒回 → 504（`MainThreadCaller` 逾時）。
- `get_state()` 的回傳若缺 `allSitesGranted`／`nowMs`，伺服器會自動補。

---

## 2. `get_state()` 回傳

```json
{ "ok": true, "settings": {...}, "usage": {...}, "runtime": {...}, "allSitesGranted": true, "nowMs": 1796426534871 }
```

**`settings` 和 `runtime` 一定要同時有**：兩個頁面看到其中一個缺席，就改用預設值顯示（等於沒讀到真資料）。

### 2.1 settings

| 欄位 | 型別／範圍 | 預設 | 誰會改 | 桌面版意義 |
|---|---|---|---|---|
| `enabled` | bool | true | popup 主開關 | 顯示貓頭鷹 |
| `language` | 18 種語言代碼之一（zh-TW, en, zh-CN, ja, ko, es, fr, de, pt-BR, it, ru, vi, th, id, hi, ar, tr, nl） | zh-TW | 兩頁的語言選單 | 介面語言 |
| `dnd` | bool | false | 動作 `toggle_dnd` | 勿擾 |
| `soundEnabled` | bool | true | popup 靜音鈕、options | 咕咕音效 |
| `soundVolume` | 0～1，小數兩位 | 0.7 | options 音量滑桿（放開才送） | 音量 |
| `owlSize` | 72～260 整數 | 130 | popup／options 大小滑桿與 96／130／176 預設鈕 | 貓頭鷹尺寸。**滑桿拖曳中也會連續送**（每個 input 事件一次），主線要能即時縮放 |
| `owlPos` | null 或 `{xRatio,yRatio,rightOffset,bottomOffset,x,y}` | null | options「恢復預設大小與位置」送 `null` | 收到 null＝回到預設位置 |
| `edgeAutoHide` | bool | true | popup／options | 靠螢幕邊緣自動半隱藏（主線實作） |
| `platformOrder` | `["codex","gemini","claude"]` 的排列 | 同左 | 兩頁的「調整順序」 | 卡片與氣泡排列順序 |
| `generalDisplayMode` | `auto`／`highest`／`pinned` | auto | options | 貓頭鷹顯示哪個平台 |
| `pinnedPlatform` | `claude`／`codex`／`gemini` | codex（sanitize 後備是 claude） | options | mode＝pinned 時用 |
| `hiddenHosts` | 字串陣列 | [] | （桌面版已隱藏此區塊） | 不適用，保留原值即可 |
| `allSitesEnabled` | bool | false | （桌面版不再寫入） | 不適用；popup 標題列用它決定「AI 專注」或「總專注」，建議維持 false |
| `breakIntervalMin` | 0～240 整數（0＝關） | 60 | options 選單 | 休息提醒間隔 |
| `sleep` | 物件，見下 | | 兩頁 | 睡覺提醒 |
| `alwaysShow` | bool | false | popup／options「其他程式在前面時也顯示」 | **桌面版新增**：視窗永遠置頂 |
| `voiceAutosend` | bool | false | popup／options「說完話自動送出」 | **桌面版新增**：語音輸入停頓後自動送出 |

`sleep` 子欄位（**兩頁都送整個 sleep 物件**，不是只送改到的那一格）：

| 欄位 | 型別／範圍 | 預設 |
|---|---|---|
| `enabled` | bool | true |
| `bedtime` | "HH:MM" | "23:00" |
| `useWeekendSchedule` | bool | false |
| `weekendBedtime` | "HH:MM" | "00:00" |
| `wakeTime` | "HH:MM"（換日時間） | "05:00" |
| `preRemindMin` | 0～60 | 0 |
| `repeatIntervalMin` | 5～120 | 30 |
| `snoozeMin` | 5～60 | 15 |
| `maxSnoozes` | -1（不限）或 0～10 | 2 |

### 2.2 usage

```json
{ "claude": {...} | null, "codex": {...} | null, "gemini": {...} | null }
```

每個平台的快照：

| 欄位 | 說明 |
|---|---|
| `platform` | 必須等於鍵名，否則整筆被丟成 null |
| `quality` | `exact_api`（實測）／`dom_sync`（頁面同步）／`unavailable`（待同步）／`manual`（桌面模式）；其他值視為 unavailable |
| `fiveHour`、`sevenDay` | `{pctUsed: 0～100, resetsAt: 毫秒時間戳或 ISO 字串 或 null}`；缺 `pctUsed` 整個視窗變 null，卡片顯示「?」 |
| `updatedAt` | 毫秒時間戳 |
| `accountLabel` | 字串（≤60 字）或 null |
| `note` | 字串（≤140 字）或 null |

popup 的 5h 條顯示「剩餘 ＝ 100 − pctUsed」，7d 條顯示「已用 ＝ pctUsed」；`resetsAt` 過了就當作已重置（`getEffectiveWindowPct`）。

### 2.3 runtime

形狀與 `createDefaultRuntime()`（也就是 `owl_web.default_runtime()`）相同：

| 欄位 | 網頁用途 |
|---|---|
| `dayKey` | "YYYY-MM-DD"（以 `sleep.wakeTime` 換日） |
| `lastActivePlatform` | `auto` 模式顯示哪個平台（優先順序：這個 → 最新快照 → claude） |
| `awayBreaksToday` | popup 標題列「離開休息 N 次」 |
| `dailyStats.platformSec.{codex,gemini,claude}`、`dailyStats.generalSec` | popup 標題列「今日 AI 專注 X 分」 |
| `dailyStats.prompts`、`timersCompleted`、`pomodorosCompleted`、`lastHeartbeatAt`、`isSystemIdle` | sanitize 會保留；頁面目前不直接顯示 |
| `bedtimeState.{dismissedDayKey,snoozeCount,snoozeUntil,lastFiredAt,preRemindedDayKey}` | 判斷「現在是不是睡覺時間」、還能不能延後 |
| `timers[]` | `{id, at(毫秒), note(≤40字), isPomodoro}`，最多 3 個 |
| `activeEvent` | 目前跳出的提醒，見下；沒有就 null |
| `openStartedAt`、`activeSecToday`、`breakAnchorAt`、`breakNextAt`、`breakSnoozeUntil`、`idleAwayCounted`、`alertedThresholds`、`lastFiveResetCheer` | sanitize 會保留；頁面目前不直接顯示 |

`activeEvent.kind` 與頁面讀的欄位：

| kind | 讀的欄位 | popup 顯示 |
|---|---|---|
| `bedtime` | `bedtimeStr`、`snoozeMin`、`canSnooze`、`isPreview` | 「去睡覺／延後 N 分」列 |
| `break` | `intervalMin` | 「好，休息一下／10 分鐘後」 |
| `timer` | `note` | 計時到 |
| `pre_bedtime` | `preRemindMin`、`bedtimeStr` | 睡前預告 |
| `week_level` | `platform`、`pct`（或 `level`） | 週額度警示 |
| `five_reset` | `platform` | 5 小時額度已重置 |
| `summary` | `text` | 今日摘要 |

**省資源提醒**：網頁每秒輪詢 `/api/state`，只要 settings／usage／runtime 的 JSON 有變就整頁重畫。沒真的變的時候不要改 runtime（例如每秒更新的計數器請別放進 runtime，或改成分鐘級更新）。

---

## 3. `update_settings(patch)`

- `patch` 是部分設定（例：`{"owlSize": 150}`、`{"alwaysShow": true}`、`{"sleep": {整個 sleep}}`、`{"owlSize":130,"owlPos":null}`、`{"language":"ja"}`）。
- 回傳 `{"ok": true, "settings": <合併後完整 settings>, "runtime": <可省略>}`。**一定要回完整 settings**，popup 會直接拿它重畫；沒回 settings 時 popup 會改走 `storage.local.set`（也會變成 update_settings，但多一趟）。
- 主線收到後要自己再檢查範圍（網頁端雖有夾值，但 API 是本機任何持有 token 的程式都能打）。

---

## 4. `trigger_action(action, payload)`

回傳格式：`{"ok": true, ...}`；若附 `settings`／`usage`／`runtime`（或整包 `state`），頁面會立刻用它重畫，不必等下一次輪詢。`ok: false` 時頁面看 `reason`。

| action | payload | 誰送 | 主線要做 | 回傳頁面會用到的欄位 |
|---|---|---|---|---|
| `toggle_dnd` | `{}`（可選 `dnd: bool`） | popup 勿擾鈕 | 切換 `settings.dnd` | `settings` |
| `bedtime_sleep` | `{}` | popup | 今天不再提醒（`bedtimeState.dismissedDayKey`），清 activeEvent | `runtime` |
| `bedtime_snooze` | `{}` | popup | 延後 `sleep.snoozeMin` 分；超過 `maxSnoozes` 回 `ok:false` | `ok`、`runtime` |
| `dismiss_event` | `{}` | popup 事件列「知道了」 | 清 activeEvent | `runtime` |
| `reset_break` | `{}` | popup、options「休息重新計時」、break 事件「好」 | 休息計時歸零 | `runtime` |
| `snooze_break` | `{}` | break 事件「10 分鐘後」 | 休息提醒延 10 分 | `runtime` |
| `test_bedtime` | `{}` | options「立即預覽睡覺提醒」 | 跳一次 `kind:"bedtime", isPreview:true` 的提醒 | `runtime` |
| `test_flight` | `{}` | popup「試飛」 | 貓頭鷹飛一圈 | — |
| `show_summary` | `{}` | popup「今日摘要」 | 產生摘要 | `summary.text`（顯示成 toast） |
| `start_screensaver` | `{}` | popup 兩個按鈕、options 標頭按鈕 | **呼叫 `web_host.open_screensaver()`** | — |
| `close_screensaver` | `{}` | 螢幕保護頁按 Esc／結束 | **呼叫 `web_host.close_screensaver()`**（全部螢幕一起關） | — |
| `open_options` | `{}` 或 `{section}` | popup 齒輪（`chrome.runtime.openOptionsPage`） | **呼叫 `web_host.open_options(payload.get("section"))`** | — |
| `add_timer` | `{at: 毫秒, note: 字串, isPomodoro?: bool}` | popup 計時預設鈕與自訂表單 | 加計時器；滿 3 個回 `{ok:false, reason:"max_timers_reached"}` | `ok`、`reason`、`runtime` |
| `cancel_timer` | `{timerId}` | popup 計時列表 ✕ | 刪計時器 | `runtime` |
| `play_hoot` | `{force: true}` | options「試聽咕咕聲」 | 播一次叫聲（force＝無視勿擾／靜音） | — |
| `request_refresh` | `{}` | popup「立即更新用量」 | 重新抓用量 | — |
| `reset_all_data` | `{}` | options 重設對話框確認 | 設定、統計、計時器全部回預設 | 頁面之後會自己重抓 state |

- 送出時 popup 會把 payload 的鍵同時攤平在訊息最外層（擴充功能舊習慣）；`desktop-shim.js` 只轉 `payload`，主線只需看 `payload`。
- `sync_all_sites_script` 在桌面版已不會送出（「所有網站」那一列改成 `alwaysShow`）。
- `section` 可用值：`sleep`、`appearance`、`platforms`、`break-audio`、`privacy`（`owl_web.OPTIONS_SECTIONS`）。

---

## 5. `open_url(url)`

目前只有 popup 平台卡片的「開啟 ↗」（`chrome.tabs.create`）會走這裡；options 沒有外部連結。伺服器已擋掉非 https、帶帳密、含空白或控制字元的網址；主線用 `webbrowser.open(url)` 即可。

---

## 6. 螢幕保護頁網址參數

`WebHost.open_screensaver()` 會為每個螢幕開一個全螢幕視窗，網址帶：

- `scene`：第幾個場景（0～3，依螢幕輪流）
- `display`、`total`：第幾個螢幕／共幾個（>1 時頁面右上顯示「螢幕 N / M」）

任何一個視窗被關掉（Esc、Alt+F4），`WebHost` 會在 0.7 秒內把其他螢幕的也關掉，並呼叫 `web_host.on_screensaver_closed`。

---

## 7. 桌面版改動清單（相對於擴充功能原檔）

所有改動處都有 `[桌面版]` 註解。

| 檔案 | 改了什麼 |
|---|---|
| `popup/popup.html` | 加視窗圖示；「所有 Chrome 頁面」列改成 `alwaysShow`（`toggle-always-show`）；新增「說完話自動送出」列（`toggle-voice-autosend`）；載入 `desktop-shim.js`、`desktop-i18n.js`、`desktop-schema.js` |
| `popup/popup.js` | 上述兩個開關的讀寫與 toast；不再要求網站權限 |
| `options/options.html` | 加視窗圖示；「所有網站」列改成 `alwaysShow`（`opt-always-show`）；「已隱藏貓頭鷹的網站」區塊隱藏，改成一行「桌面版不適用」；休息與音效區加 `opt-voice-autosend`；載入三支桌面版腳本 |
| `options/options.js` | 上述開關的讀寫；說明文字改桌面版 |
| `screensaver/screensaver.html` | 加視窗圖示；先載入 `desktop-shim.js` |
| 新增 `desktop-shim.js` | 把 `chrome.*` 轉成對 `/api/*` 的呼叫 |
| 新增 `desktop-schema.js` | 讓 sanitize 保留 `alwaysShow`、`voiceAutosend` |
| 新增 `desktop-i18n.js` | 25 個字串鍵 × 18 種語言（7 個新鍵、18 個改成桌面版說法），不改 `shared/i18n.js` |

其餘檔案（`shared/*`、`content/owl-screensaver.js`、`assets/*`、`icons/*`、CSS）與擴充功能原檔相同。擴充功能更新時，照上表把改動補回去即可。
