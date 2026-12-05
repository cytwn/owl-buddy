import type { EngineInterface, Register, SessionRateLimit } from 'claude-code'

// 桌機貓頭鷹的隱形資料來源：不畫任何東西，只把資料寫成檔案給貓頭鷹程式讀。
// 資料夾：%LOCALAPPDATA%\claude-owl\
//   usage\<帳號>.json     這個帳號的 5 小時／每週用量與重置時間（每個帳號一份，切換帳號不會互相蓋掉）
//   usage.json            最後一次讀到的用量（任何帳號；舊版貓頭鷹讀這個）
//   sessions\<id>.json    這個工作階段：哪個帳號、是否正在工作、何時開始、上一輪花多久；每分鐘更新一次「還活著」
// 「帳號」＝Claude 桌面版交給這個工作階段的組織代號（個人方案、Team 各是不同的組織）。
// 格式說明：專案資料夾 <安裝資料夾>\功能規格.md 的「資料交接格式」。

// 下面兩行由 install_owl.py --apply 填入這台電腦的路徑
const PYTHONW = ''
const LAUNCHER = ''
const HEARTBEAT_MS = 60_000

type SessionFile = {
  v: 1
  sessionId: string
  org: string
  startUsage: boolean | null
  startedAt: number
  updatedAt: number
  turnRunning: boolean
  turnStartedAt: number | null
  lastPromptAt: number | null
  lastTurnEndAt: number | null
  lastTurnMs: number | null
  lastTurnReason: string | null
  ended: boolean
}

type UsageWindow = { percentUsed: number; resetsAt: string | null } | null

// 每次載入（含重新載入）都從頭開始；檔案才是貓頭鷹讀的依據
let dir: string | undefined
let org: string | undefined
let current: SessionFile | undefined

async function dataDir($: EngineInterface): Promise<string> {
  if (dir === undefined) {
    const base = (await $.env.get('LOCALAPPDATA')) ?? 'C:\\Users\\User\\AppData\\Local'
    dir = `${base}\\claude-owl`
  }
  return dir
}

// 這個工作階段登入的帳號（組織代號）；當檔名用，只留英數字和連字號。讀不到就是 unknown。
async function account($: EngineInterface): Promise<string> {
  if (org === undefined) {
    const raw = (await $.env.get('CLAUDE_CODE_ORGANIZATION_UUID')) ?? ''
    org = raw.replace(/[^A-Za-z0-9-]/g, '_') || 'unknown'
  }
  return org
}

async function sessionFile($: EngineInterface): Promise<SessionFile> {
  if (current === undefined) {
    const now = await $.clock.now()
    current = {
      v: 1,
      sessionId: await $.session.id(),
      org: await account($),
      startUsage: null,
      startedAt: now,
      updatedAt: now,
      turnRunning: false,
      turnStartedAt: null,
      lastPromptAt: null,
      lastTurnEndAt: null,
      lastTurnMs: null,
      lastTurnReason: null,
      ended: false,
    }
  }
  return current
}

async function saveSession($: EngineInterface, change: Partial<SessionFile>): Promise<void> {
  const f = Object.assign(await sessionFile($), change, { updatedAt: await $.clock.now() })
  await $.fs.write(`${await dataDir($)}\\sessions\\${f.sessionId}.json`, JSON.stringify(f))
}

function pick(limits: readonly SessionRateLimit[], kind: string): UsageWindow {
  const w = limits.find((l) => l.kind === kind)
  return w ? { percentUsed: w.percentUsed, resetsAt: w.resetsAt ?? null } : null
}

// 回傳有沒有讀到數字
async function saveUsage($: EngineInterface, limits: readonly SessionRateLimit[]): Promise<boolean> {
  const fiveHour = pick(limits, 'five_hour')
  const sevenDay = pick(limits, 'seven_day')
  if (fiveHour === null && sevenDay === null) return false // 還沒讀到（第一次回應前），不要蓋掉上次的數字
  const acct = await account($)
  const usage = { v: 1, updatedAt: await $.clock.now(), sessionId: await $.session.id(), org: acct, fiveHour, sevenDay }
  const text = JSON.stringify(usage)
  await $.fs.write(`${await dataDir($)}\\usage\\${acct}.json`, text)
  await $.fs.write(`${await dataDir($)}\\usage.json`, text)
  return true
}

async function markTurnStart($: EngineInterface, text: string): Promise<void> {
  const now = await $.clock.now()
  await saveSession($, { turnRunning: true, turnStartedAt: now, ...(text.trim() !== '' ? { lastPromptAt: now } : {}) })
}

async function markTurnEnd($: EngineInterface, reason: string): Promise<void> {
  const now = await $.clock.now()
  const f = await sessionFile($)
  await saveSession($, {
    turnRunning: false,
    lastTurnEndAt: now,
    lastTurnMs: f.turnStartedAt === null ? null : now - f.turnStartedAt,
    lastTurnReason: reason,
  })
}

async function onStart($: EngineInterface): Promise<void> {
  await saveSession($, { ended: false }) // 先寫：貓頭鷹一看到這個檔，就知道現在換成哪個帳號
  const { rateLimits } = await $.session.usage()
  const got = await saveUsage($, rateLimits)
  await saveSession($, { startUsage: got }) // 記下「一開始就讀得到用量嗎」，方便日後查問題
}

async function launchOwl($: EngineInterface): Promise<void> {
  // 啟動器自己會檢查貓頭鷹是否已經在跑：在跑就什麼都不做，馬上結束
  await $.process.run([PYTHONW, LAUNCHER], { timeoutMs: 15_000 })
}

// 寫檔失敗只記在除錯紀錄，絕不影響 Claude 本身
async function logFailure($: EngineInterface, label: string, err: unknown): Promise<void> {
  await $.ui.log(`owl-usage-feed ${label}: ${String(err)}`, { to: 'debug' })
}

export const register: Register = (on) => {
  on('session.start', async ($, e, next) => {
    const started = await next(e)
    void onStart($).catch((err: unknown) => logFailure($, 'start', err))
    void launchOwl($).catch((err: unknown) => logFailure($, 'launch', err))
    $.clock.every(HEARTBEAT_MS, () => {
      void saveSession($, {}).catch((err: unknown) => logFailure($, 'heartbeat', err))
    })
    return started
  })

  on('session.measure', async ($, e, next) => {
    if (e.changed.includes('rateLimits')) {
      void saveUsage($, e.rateLimits).catch((err: unknown) => logFailure($, 'usage', err))
    }
    return next(e)
  })

  on('turn.start', async ($, e, next) => {
    if (e.agentId === undefined) {
      void markTurnStart($, e.text).catch((err: unknown) => logFailure($, 'turn-start', err))
    }
    return next(e)
  })

  on('turn.complete', async ($, e, next) => {
    const result = await next(e)
    if (e.agentId === undefined) {
      void markTurnEnd($, e.reason).catch((err: unknown) => logFailure($, 'turn-end', err))
    }
    return result
  })

  on('session.end', async ($, e, next) => {
    await saveSession($, { turnRunning: false, ended: true }).catch((err: unknown) => logFailure($, 'end', err))
    return next(e)
  })
}
