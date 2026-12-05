(function (root) {
  'use strict';

  const utils = (root.NightOwlShared && root.NightOwlShared.scheduleUtils)
    || (typeof require === 'function' ? require('./schedule-utils.js') : null);
  const i18n = root.NightOwlI18n
    || (root.NightOwlShared && root.NightOwlShared.i18n)
    || (typeof require === 'function' ? require('./i18n.js') : null);

  function sanitizeLanguage(code, fallback = 'zh-TW') {
    const valid = i18n && i18n.VALID_CODES;
    if (typeof code === 'string' && valid && valid.has(code)) return code;
    if (typeof fallback === 'string' && valid && valid.has(fallback)) return fallback;
    return 'zh-TW';
  }

  function clamp(val, min, max, fallback) {
    const num = Number(val);
    if (!Number.isFinite(num)) return fallback;
    return Math.min(max, Math.max(min, num));
  }

  function validHHMM(val, fallback) {
    if (typeof val !== 'string') return fallback;
    const trimmed = val.trim();
    const m = /^(\d{1,2}):(\d{2})$/.exec(trimmed);
    if (!m) return fallback;
    const h = Number(m[1]);
    const min = Number(m[2]);
    if (h < 0 || h > 23 || min < 0 || min > 59) return fallback;
    return `${String(h).padStart(2, '0')}:${String(min).padStart(2, '0')}`;
  }

  function createDefaultSleepSettings() {
    return {
      enabled: true,
      bedtime: '23:00',
      useWeekendSchedule: false,
      weekendBedtime: '00:00',
      wakeTime: '05:00',
      preRemindMin: 0,
      repeatIntervalMin: 30,
      snoozeMin: 15,
      maxSnoozes: 2,
    };
  }

  const DEFAULT_PLATFORM_ORDER = ['codex', 'gemini', 'claude'];

  function sanitizePlatformOrder(input, base) {
    const valid = DEFAULT_PLATFORM_ORDER;
    const source = Array.isArray(input) ? input : (Array.isArray(base) ? base : valid);
    const out = [];
    for (const item of source) {
      if (valid.includes(item) && !out.includes(item)) {
        out.push(item);
      }
    }
    for (const fallback of valid) {
      if (!out.includes(fallback)) out.push(fallback);
    }
    return out;
  }

  function createDefaultSettings() {
    return {
      enabled: true,
      language: 'zh-TW',
      dnd: false,
      soundEnabled: true,
      soundVolume: 0.7,
      owlSize: 130,
      owlPos: null,
      edgeAutoHide: true,
      platformOrder: DEFAULT_PLATFORM_ORDER.slice(),
      generalDisplayMode: 'auto',
      pinnedPlatform: 'codex',
      hiddenHosts: [],
      allSitesEnabled: false,
      breakIntervalMin: 60,
      sleep: createDefaultSleepSettings(),
    };
  }

  function createDefaultUsage() {
    return {
      claude: null,
      codex: null,
      gemini: null,
    };
  }

  function createDefaultDailyStats() {
    return {
      platformSec: { codex: 0, gemini: 0, claude: 0 },
      generalSec: 0,
      prompts: { codex: 0, gemini: 0, claude: 0 },
      timersCompleted: 0,
      pomodorosCompleted: 0,
      lastHeartbeatAt: null,
      isSystemIdle: false,
    };
  }

  function sanitizeDailyStats(input) {
    const def = createDefaultDailyStats();
    if (!input || typeof input !== 'object') return def;
    const ps = (input.platformSec && typeof input.platformSec === 'object') ? input.platformSec : {};
    const pr = (input.prompts && typeof input.prompts === 'object') ? input.prompts : {};
    return {
      platformSec: {
        codex: Math.max(0, Math.floor(Number(ps.codex) || 0)),
        gemini: Math.max(0, Math.floor(Number(ps.gemini) || 0)),
        claude: Math.max(0, Math.floor(Number(ps.claude) || 0)),
      },
      generalSec: Math.max(0, Math.floor(Number(input.generalSec) || 0)),
      prompts: {
        codex: Math.max(0, Math.floor(Number(pr.codex) || 0)),
        gemini: Math.max(0, Math.floor(Number(pr.gemini) || 0)),
        claude: Math.max(0, Math.floor(Number(pr.claude) || 0)),
      },
      timersCompleted: Math.max(0, Math.floor(Number(input.timersCompleted) || 0)),
      pomodorosCompleted: Math.max(0, Math.floor(Number(input.pomodorosCompleted) || 0)),
      lastHeartbeatAt: typeof input.lastHeartbeatAt === 'number' && Number.isFinite(input.lastHeartbeatAt)
        ? input.lastHeartbeatAt
        : null,
      isSystemIdle: Boolean(input.isSystemIdle),
    };
  }

  function createDefaultRuntime(nowMs = Date.now(), wakeTime = '05:00') {
    const dayKey = utils ? utils.getDayKey(nowMs, wakeTime) : '';
    return {
      dayKey,
      openStartedAt: null,
      activeSecToday: 0,
      awayBreaksToday: 0,
      lastActivePlatform: null,
      breakAnchorAt: null,
      breakNextAt: null,
      breakSnoozeUntil: null,
      idleAwayCounted: true,
      dailyStats: createDefaultDailyStats(),
      bedtimeState: {
        dismissedDayKey: null,
        snoozeCount: 0,
        snoozeUntil: null,
        lastFiredAt: null,
        preRemindedDayKey: null,
      },
      timers: [],
      alertedThresholds: {},
      lastFiveResetCheer: {},
      activeEvent: null,
    };
  }

  function sanitizeSleepSettings(input, base) {
    const defaults = base ? Object.assign(createDefaultSleepSettings(), base) : createDefaultSleepSettings();
    if (!input || typeof input !== 'object') return defaults;

    const maxSnoozesRaw = input.maxSnoozes !== undefined ? Number(input.maxSnoozes) : defaults.maxSnoozes;
    // Allow 0 (no snooze), 1..10, or -1 (unlimited)
    let maxSnoozes = defaults.maxSnoozes;
    if (Number.isFinite(maxSnoozesRaw)) {
      maxSnoozes = maxSnoozesRaw < 0 ? -1 : Math.min(10, Math.max(0, Math.round(maxSnoozesRaw)));
    }

    return {
      enabled: input.enabled !== undefined ? Boolean(input.enabled) : defaults.enabled,
      bedtime: validHHMM(input.bedtime, defaults.bedtime),
      useWeekendSchedule: input.useWeekendSchedule !== undefined
        ? Boolean(input.useWeekendSchedule)
        : defaults.useWeekendSchedule,
      weekendBedtime: validHHMM(input.weekendBedtime, defaults.weekendBedtime),
      wakeTime: validHHMM(input.wakeTime, defaults.wakeTime),
      preRemindMin: Math.round(clamp(
        input.preRemindMin !== undefined ? input.preRemindMin : defaults.preRemindMin,
        0,
        60,
        defaults.preRemindMin
      )),
      repeatIntervalMin: Math.round(clamp(
        input.repeatIntervalMin !== undefined ? input.repeatIntervalMin : defaults.repeatIntervalMin,
        5,
        120,
        defaults.repeatIntervalMin
      )),
      snoozeMin: Math.round(clamp(
        input.snoozeMin !== undefined ? input.snoozeMin : defaults.snoozeMin,
        5,
        60,
        defaults.snoozeMin
      )),
      maxSnoozes,
    };
  }

  function sanitizeOwlPos(pos) {
    if (pos === null) return null;
    if (!pos || typeof pos !== 'object') return null;
    const out = {};
    if (typeof pos.xRatio === 'number' && Number.isFinite(pos.xRatio)) {
      out.xRatio = clamp(pos.xRatio, 0, 1, 0.9);
    }
    if (typeof pos.yRatio === 'number' && Number.isFinite(pos.yRatio)) {
      out.yRatio = clamp(pos.yRatio, 0, 1, 0.8);
    }
    if (typeof pos.rightOffset === 'number' && Number.isFinite(pos.rightOffset)) {
      out.rightOffset = Math.max(0, Math.round(pos.rightOffset));
    }
    if (typeof pos.bottomOffset === 'number' && Number.isFinite(pos.bottomOffset)) {
      out.bottomOffset = Math.max(0, Math.round(pos.bottomOffset));
    }
    if (typeof pos.x === 'number' && Number.isFinite(pos.x)) {
      out.x = Math.round(pos.x);
    }
    if (typeof pos.y === 'number' && Number.isFinite(pos.y)) {
      out.y = Math.round(pos.y);
    }
    return Object.keys(out).length > 0 ? out : null;
  }

  function sanitizeSettings(input, current) {
    const base = current ? Object.assign(createDefaultSettings(), current) : createDefaultSettings();
    if (!input || typeof input !== 'object') {
      base.language = sanitizeLanguage(base.language, 'zh-TW');
      base.owlSize = Math.round(clamp(base.owlSize, 72, 260, 130));
      base.sleep = sanitizeSleepSettings(base.sleep);
      return base;
    }

    const validModes = ['auto', 'highest', 'pinned'];
    const validPlatforms = ['claude', 'codex', 'gemini'];

    const merged = {
      enabled: input.enabled !== undefined ? Boolean(input.enabled) : Boolean(base.enabled),
      language: sanitizeLanguage(
        input.language !== undefined ? input.language : base.language,
        sanitizeLanguage(base.language, 'zh-TW')
      ),
      dnd: input.dnd !== undefined ? Boolean(input.dnd) : Boolean(base.dnd),
      soundEnabled: input.soundEnabled !== undefined ? Boolean(input.soundEnabled) : Boolean(base.soundEnabled),
      soundVolume: Number(clamp(
        input.soundVolume !== undefined ? input.soundVolume : base.soundVolume,
        0,
        1,
        0.7
      ).toFixed(2)),
      owlSize: Math.round(clamp(
        input.owlSize !== undefined ? input.owlSize : base.owlSize,
        72,
        260,
        130
      )),
      owlPos: input.owlPos !== undefined ? sanitizeOwlPos(input.owlPos) : sanitizeOwlPos(base.owlPos),
      edgeAutoHide: input.edgeAutoHide !== undefined
        ? Boolean(input.edgeAutoHide)
        : (base.edgeAutoHide !== undefined ? Boolean(base.edgeAutoHide) : true),
      platformOrder: sanitizePlatformOrder(input.platformOrder, base.platformOrder),
      generalDisplayMode: validModes.includes(input.generalDisplayMode)
        ? input.generalDisplayMode
        : (validModes.includes(base.generalDisplayMode) ? base.generalDisplayMode : 'auto'),
      pinnedPlatform: validPlatforms.includes(input.pinnedPlatform)
        ? input.pinnedPlatform
        : (validPlatforms.includes(base.pinnedPlatform) ? base.pinnedPlatform : 'claude'),
      hiddenHosts: Array.isArray(input.hiddenHosts)
        ? Array.from(new Set(
          input.hiddenHosts
            .filter((h) => typeof h === 'string' && h.trim().length > 0)
            .map((h) => h.trim().toLowerCase())
        ))
        : (Array.isArray(base.hiddenHosts) ? base.hiddenHosts.slice() : []),
      allSitesEnabled: input.allSitesEnabled !== undefined
        ? Boolean(input.allSitesEnabled)
        : Boolean(base.allSitesEnabled),
      breakIntervalMin: Math.round(clamp(
        input.breakIntervalMin !== undefined ? input.breakIntervalMin : base.breakIntervalMin,
        0,
        240,
        60
      )),
      sleep: sanitizeSleepSettings(input.sleep, base.sleep),
    };

    return merged;
  }

  function sanitizeWindow(win) {
    if (!win || typeof win !== 'object') return null;
    const pct = Number(win.pctUsed);
    if (!Number.isFinite(pct)) return null;
    let resetsAt = null;
    if (typeof win.resetsAt === 'number' && Number.isFinite(win.resetsAt)) {
      resetsAt = win.resetsAt;
    } else if (typeof win.resetsAt === 'string' && win.resetsAt) {
      const parsed = Date.parse(win.resetsAt);
      if (Number.isFinite(parsed)) resetsAt = parsed;
    }
    return {
      pctUsed: Number(clamp(pct, 0, 100, 0).toFixed(1)),
      resetsAt,
    };
  }

  function sanitizeUsageSnapshot(snapshot, nowMs = Date.now()) {
    if (!snapshot || typeof snapshot !== 'object') return null;
    const validPlatforms = ['claude', 'codex', 'gemini'];
    const platform = snapshot.platform;
    if (!validPlatforms.includes(platform)) return null;

    const validQualities = ['exact_api', 'dom_sync', 'unavailable', 'manual'];
    const quality = validQualities.includes(snapshot.quality) ? snapshot.quality : 'unavailable';

    return {
      platform,
      accountLabel: typeof snapshot.accountLabel === 'string' ? snapshot.accountLabel.slice(0, 60) : null,
      fiveHour: sanitizeWindow(snapshot.fiveHour),
      sevenDay: sanitizeWindow(snapshot.sevenDay),
      quality,
      note: typeof snapshot.note === 'string' ? snapshot.note.slice(0, 140) : null,
      updatedAt: (typeof snapshot.updatedAt === 'number' && Number.isFinite(snapshot.updatedAt))
        ? snapshot.updatedAt
        : nowMs,
    };
  }

  function sanitizeUsage(input) {
    const out = createDefaultUsage();
    if (!input || typeof input !== 'object') return out;
    for (const pid of Object.keys(out)) {
      if (input[pid]) {
        out[pid] = sanitizeUsageSnapshot(input[pid]);
      }
    }
    return out;
  }

  function sanitizeRuntime(input, nowMs = Date.now(), wakeTime = '05:00') {
    const defaults = createDefaultRuntime(nowMs, wakeTime);
    if (!input || typeof input !== 'object') return defaults;

    const merged = Object.assign({}, defaults, {
      dayKey: typeof input.dayKey === 'string' && input.dayKey ? input.dayKey : defaults.dayKey,
      openStartedAt: typeof input.openStartedAt === 'number' ? input.openStartedAt : null,
      activeSecToday: Math.max(0, Number(input.activeSecToday) || 0),
      awayBreaksToday: Math.max(0, Math.floor(Number(input.awayBreaksToday) || 0)),
      lastActivePlatform: typeof input.lastActivePlatform === 'string' ? input.lastActivePlatform : null,
      breakAnchorAt: typeof input.breakAnchorAt === 'number' ? input.breakAnchorAt : null,
      breakNextAt: typeof input.breakNextAt === 'number' ? input.breakNextAt : null,
      breakSnoozeUntil: typeof input.breakSnoozeUntil === 'number' ? input.breakSnoozeUntil : null,
      idleAwayCounted: input.idleAwayCounted !== undefined ? Boolean(input.idleAwayCounted) : true,
      dailyStats: sanitizeDailyStats(input.dailyStats),
      bedtimeState: Object.assign({}, defaults.bedtimeState, (input.bedtimeState && typeof input.bedtimeState === 'object') ? {
        dismissedDayKey: input.bedtimeState.dismissedDayKey || null,
        snoozeCount: Math.max(0, Math.floor(Number(input.bedtimeState.snoozeCount) || 0)),
        snoozeUntil: typeof input.bedtimeState.snoozeUntil === 'number' ? input.bedtimeState.snoozeUntil : null,
        lastFiredAt: typeof input.bedtimeState.lastFiredAt === 'number' ? input.bedtimeState.lastFiredAt : null,
        preRemindedDayKey: input.bedtimeState.preRemindedDayKey || null,
      } : {}),
      timers: Array.isArray(input.timers)
        ? input.timers
            .filter((t) => t && typeof t.at === 'number' && Number.isFinite(t.at))
            .slice(0, 3)
            .map((t) => ({
              id: String(t.id || `${Math.floor(t.at)}`),
              at: t.at,
              note: typeof t.note === 'string' ? t.note.trim().slice(0, 40) : '',
              isPomodoro: Boolean(t.isPomodoro),
            }))
        : [],
      alertedThresholds: (input.alertedThresholds && typeof input.alertedThresholds === 'object')
        ? input.alertedThresholds
        : {},
      lastFiveResetCheer: (input.lastFiveResetCheer && typeof input.lastFiveResetCheer === 'object')
        ? input.lastFiveResetCheer
        : {},
      activeEvent: (input.activeEvent && typeof input.activeEvent === 'object')
        ? input.activeEvent
        : null,
    });

    return merged;
  }

  /**
   * Read full extension state from chrome.storage.local (with defaults applied).
   */
  async function readFullState(storageArea, nowMs = Date.now()) {
    const area = storageArea || (typeof chrome !== 'undefined' && chrome.storage && chrome.storage.local);
    if (!area) {
      const settings = createDefaultSettings();
      return {
        settings,
        usage: createDefaultUsage(),
        runtime: createDefaultRuntime(nowMs, settings.sleep.wakeTime),
      };
    }
    const raw = await area.get(['settings', 'usage', 'runtime']);
    const settings = sanitizeSettings(raw.settings);
    const usage = sanitizeUsage(raw.usage);
    const runtime = sanitizeRuntime(raw.runtime, nowMs, settings.sleep.wakeTime);
    return { settings, usage, runtime };
  }

  const storageSchema = Object.freeze({
    createDefaultSleepSettings,
    createDefaultSettings,
    createDefaultUsage,
    createDefaultDailyStats,
    sanitizeDailyStats,
    createDefaultRuntime,
    sanitizeSleepSettings,
    sanitizeOwlPos,
    sanitizePlatformOrder,
    sanitizeSettings,
    sanitizeWindow,
    sanitizeUsageSnapshot,
    sanitizeUsage,
    sanitizeRuntime,
    readFullState,
  });

  root.NightOwlShared = root.NightOwlShared || {};
  root.NightOwlShared.storageSchema = storageSchema;
  Object.assign(root.NightOwlShared, storageSchema);

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = storageSchema;
  }
})(typeof globalThis !== 'undefined' ? globalThis : self);
