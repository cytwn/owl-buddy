(function (root) {
  'use strict';

  const WEEKDAYS_ZH = '日一二三四五六';

  const i18n = root.NightOwlI18n
    || (root.NightOwlShared && root.NightOwlShared.i18n)
    || (typeof require === 'function' ? require('./i18n.js') : null);

  function resolveLang(lang) {
    if (!lang) return 'zh-TW';
    return i18n && typeof i18n.normalizeLang === 'function' ? i18n.normalizeLang(lang) : 'zh-TW';
  }

  function pad2(n) {
    return String(Math.floor(Math.max(0, n))).padStart(2, '0');
  }

  function clampNumber(val, min, max, fallback) {
    const num = Number(val);
    if (!Number.isFinite(num)) return fallback;
    return Math.min(max, Math.max(min, num));
  }

  function clampOwlSize(size) {
    return Math.round(clampNumber(size, 72, 260, 130));
  }

  /**
   * Parse "HH:MM" into minutes since local midnight (0..1439).
   */
  function parseHHMM(str, fallbackMinutes = 23 * 60) {
    if (typeof str !== 'string') return fallbackMinutes;
    const m = /^(\d{1,2}):(\d{2})$/.exec(str.trim());
    if (!m) return fallbackMinutes;
    const hh = Number(m[1]);
    const mm = Number(m[2]);
    if (!Number.isInteger(hh) || !Number.isInteger(mm) || hh < 0 || hh > 23 || mm < 0 || mm > 59) {
      return fallbackMinutes;
    }
    return hh * 60 + mm;
  }

  function formatHHMM(totalMinutes) {
    const wrapped = ((Math.floor(totalMinutes) % 1440) + 1440) % 1440;
    return `${pad2(Math.floor(wrapped / 60))}:${pad2(wrapped % 60)}`;
  }

  /**
   * Format a local Date object as YYYY-MM-DD (NEVER UTC toISOString!).
   */
  function formatLocalYMD(date) {
    return `${date.getFullYear()}-${pad2(date.getMonth() + 1)}-${pad2(date.getDate())}`;
  }

  /**
   * Compute the logical local date object for a given timestamp, rolling over
   * at local `wakeTime` (e.g. 05:00 so 01:30 still counts as the previous night).
   */
  function getLogicalDate(nowMs, wakeTime = '05:00') {
    const wakeMin = parseHHMM(wakeTime, 5 * 60);
    const d = new Date(nowMs);
    const nowMin = d.getHours() * 60 + d.getMinutes();
    const logical = new Date(d.getFullYear(), d.getMonth(), d.getDate());
    if (nowMin < wakeMin) {
      logical.setDate(logical.getDate() - 1);
    }
    return logical;
  }

  /**
   * Pure local-timezone day key ("YYYY-MM-DD") using `wakeTime` rollover.
   */
  function getDayKey(nowMs, wakeTime = '05:00') {
    return formatLocalYMD(getLogicalDate(nowMs, wakeTime));
  }

  /**
   * Weekend nights are Friday night (5 -> Sat) and Saturday night (6 -> Sun),
   * matching sleep schedules where Sunday night precedes a workday.
   */
  function isWeekendNight(logicalDate) {
    const dow = logicalDate.getDay();
    return dow === 5 || dow === 6;
  }

  /**
   * Compute exact local bedtime window { startMs, endMs, preRemindMs, bedtimeStr, isWeekend }
   * for a given logical calendar Date.
   */
  function getBedtimeWindowForLogicalDate(logicalDate, sleepSettings) {
    const sleep = sleepSettings || {};
    const wakeMin = parseHHMM(sleep.wakeTime, 5 * 60);
    const weekend = Boolean(sleep.useWeekendSchedule) && isWeekendNight(logicalDate);
    const bedtimeStr = weekend ? (sleep.weekendBedtime || '00:00') : (sleep.bedtime || '23:00');
    const bedMin = parseHHMM(bedtimeStr, weekend ? 0 : 23 * 60);

    const y = logicalDate.getFullYear();
    const m = logicalDate.getMonth();
    const day = logicalDate.getDate();

    // If bedtime is before wakeTime (e.g., 00:00 or 01:30 with 05:00 wake),
    // bedtime occurs on the next calendar date after midnight.
    const bedDayOffset = bedMin < wakeMin ? 1 : 0;
    const startDate = new Date(y, m, day + bedDayOffset, Math.floor(bedMin / 60), bedMin % 60, 0, 0);
    const endDate = new Date(y, m, day + 1, Math.floor(wakeMin / 60), wakeMin % 60, 0, 0);

    const preMin = Math.max(0, Number(sleep.preRemindMin) || 0);
    const startMs = startDate.getTime();
    const endMs = endDate.getTime();
    const preRemindMs = preMin > 0 ? startMs - preMin * 60 * 1000 : null;

    return {
      dayKey: formatLocalYMD(logicalDate),
      startMs,
      endMs,
      preRemindMs,
      bedtimeStr: formatHHMM(bedMin),
      wakeTimeStr: formatHHMM(wakeMin),
      isWeekend: weekend,
    };
  }

  /**
   * Return whether `nowMs` is currently inside the active bedtime window.
   */
  function isInBedtimeWindow(nowMs, sleepSettings) {
    const sleep = sleepSettings || {};
    if (sleep.enabled === false) return false;
    const logicalDate = getLogicalDate(nowMs, sleep.wakeTime || '05:00');
    const win = getBedtimeWindowForLogicalDate(logicalDate, sleep);
    return nowMs >= win.startMs && nowMs < win.endMs;
  }

  /**
   * Return whether `nowMs` is in the pre-bedtime nudge window before bedtime starts.
   */
  function isInPreBedtimeWindow(nowMs, sleepSettings) {
    const sleep = sleepSettings || {};
    if (sleep.enabled === false) return false;
    const preMin = Math.max(0, Number(sleep.preRemindMin) || 0);
    if (preMin <= 0) return false;
    const logicalDate = getLogicalDate(nowMs, sleep.wakeTime || '05:00');
    const win = getBedtimeWindowForLogicalDate(logicalDate, sleep);
    return win.preRemindMs !== null && nowMs >= win.preRemindMs && nowMs < win.startMs;
  }

  /**
   * Return the next upcoming bedtime start epoch in ms (or null if disabled).
   */
  function getNextBedtimeEpoch(nowMs, sleepSettings) {
    const sleep = sleepSettings || {};
    if (sleep.enabled === false) return null;

    const logicalDate = getLogicalDate(nowMs, sleep.wakeTime || '05:00');
    const currentWin = getBedtimeWindowForLogicalDate(logicalDate, sleep);
    if (nowMs < currentWin.startMs) {
      return currentWin.startMs;
    }

    const nextLogical = new Date(
      logicalDate.getFullYear(),
      logicalDate.getMonth(),
      logicalDate.getDate() + 1
    );
    const nextWin = getBedtimeWindowForLogicalDate(nextLogical, sleep);
    return nextWin.startMs;
  }

  /**
   * Return next pre-bedtime reminder epoch in ms (if configured and upcoming), else null.
   */
  function getNextPreBedtimeEpoch(nowMs, sleepSettings) {
    const sleep = sleepSettings || {};
    if (sleep.enabled === false) return null;
    const preMin = Math.max(0, Number(sleep.preRemindMin) || 0);
    if (preMin <= 0) return null;

    const logicalDate = getLogicalDate(nowMs, sleep.wakeTime || '05:00');
    const currentWin = getBedtimeWindowForLogicalDate(logicalDate, sleep);
    if (currentWin.preRemindMs !== null && nowMs < currentWin.preRemindMs) {
      return currentWin.preRemindMs;
    }

    const nextLogical = new Date(
      logicalDate.getFullYear(),
      logicalDate.getMonth(),
      logicalDate.getDate() + 1
    );
    const nextWin = getBedtimeWindowForLogicalDate(nextLogical, sleep);
    return nextWin.preRemindMs;
  }

  /**
   * Compute the next hourly break timestamp from anchor.
   */
  function getNextBreakEpoch(anchorMs, nowMs, intervalMin = 60) {
    const intervalMs = Math.max(1, Number(intervalMin) || 60) * 60 * 1000;
    if (!Number.isFinite(anchorMs)) return nowMs + intervalMs;
    if (nowMs < anchorMs) return anchorMs + intervalMs;
    const elapsedSteps = Math.floor((nowMs - anchorMs) / intervalMs) + 1;
    return anchorMs + elapsedSteps * intervalMs;
  }

  /**
   * Effective percentage for a usage window: resets to 0 if nowMs >= resetsAt.
   */
  function getEffectiveWindowPct(win, nowMs = Date.now()) {
    if (!win || typeof win !== 'object') return null;
    if (typeof win.pctUsed !== 'number' || !Number.isFinite(win.pctUsed)) return null;
    if (typeof win.resetsAt === 'number' && Number.isFinite(win.resetsAt) && nowMs >= win.resetsAt) {
      return 0;
    }
    return Math.min(100, Math.max(0, win.pctUsed));
  }

  /**
   * Map 7-day weekly % used to Owl color tier:
   * - null or <=40 -> 'navy'
   * - 41..70 (i.e. >40 && <=70) -> 'orange'
   * - 71..95 (i.e. >70 && <=95) -> 'red'
   * - >95 -> 'red_halo'
   */
  function getWeekColorTier(sevenDayPctUsed) {
    if (sevenDayPctUsed === null || sevenDayPctUsed === undefined || !Number.isFinite(Number(sevenDayPctUsed))) {
      return 'navy';
    }
    const pct = Number(sevenDayPctUsed);
    if (pct <= 40) return 'navy';
    if (pct <= 70) return 'orange';
    if (pct <= 95) return 'red';
    return 'red_halo';
  }

  /**
   * Convert a color tier ('navy' | 'orange' | 'red' | 'red_halo') to sprite folder color.
   */
  function tierToSpriteColor(tier) {
    if (tier === 'red_halo') return 'red';
    if (tier === 'orange' || tier === 'red' || tier === 'gray') return tier;
    return 'navy';
  }

  function hasWeekHalo(sevenDayPctUsed) {
    return getWeekColorTier(sevenDayPctUsed) === 'red_halo';
  }

  /**
   * Identify AI platform from a hostname, or null on general Chrome pages.
   */
  function detectPlatformFromHost(hostname) {
    if (typeof hostname !== 'string' || !hostname) return null;
    const host = hostname.toLowerCase().replace(/^www\./, '');
    if (host === 'claude.ai' || host.endsWith('.claude.ai')) return 'claude';
    if (host === 'chatgpt.com' || host.endsWith('.chatgpt.com')) {
      return 'codex';
    }
    if (host === 'gemini.google.com') {
      return 'gemini';
    }
    return null;
  }

  /**
   * Resolve which platform the owl should display on a given page hostname.
   * - On an AI site (claude.ai / chatgpt.com / gemini.google.com / etc.), ALWAYS show that site's platform.
   * - On general websites, follow `settings.generalDisplayMode`:
   *   - 'pinned': `settings.pinnedPlatform` (default 'claude')
   *   - 'highest': platform with highest effective 7-day (or 5-hour) usage
   *   - 'auto' (default): `runtime.lastActivePlatform` -> most recently updated snapshot -> 'claude'
   */
  function resolveDisplayPlatform(hostname, settings, usage, runtime, nowMs = Date.now()) {
    const hostPlatform = detectPlatformFromHost(hostname);
    if (hostPlatform) return hostPlatform;

    const mode = (settings && settings.generalDisplayMode) || 'auto';
    const order = (settings && Array.isArray(settings.platformOrder) && settings.platformOrder.length === 3)
      ? settings.platformOrder
      : ['codex', 'gemini', 'claude'];

    if (mode === 'pinned') {
      const pinned = settings && settings.pinnedPlatform;
      return order.includes(pinned) ? pinned : order[0];
    }

    if (mode === 'highest' && usage && typeof usage === 'object') {
      let bestPlatform = null;
      let bestScore = -1;
      for (const pid of order) {
        const snap = usage[pid];
        if (!snap) continue;
        const wk = getEffectiveWindowPct(snap.sevenDay, nowMs);
        const fh = getEffectiveWindowPct(snap.fiveHour, nowMs);
        const score = wk !== null ? wk : (fh !== null ? fh * 0.5 : -1);
        if (score > bestScore) {
          bestScore = score;
          bestPlatform = pid;
        }
      }
      if (bestPlatform) return bestPlatform;
    }

    if (runtime && order.includes(runtime.lastActivePlatform)) {
      return runtime.lastActivePlatform;
    }

    if (usage && typeof usage === 'object') {
      let newestPid = null;
      let newestAt = -1;
      for (const pid of order) {
        const snap = usage[pid];
        if (snap && typeof snap.updatedAt === 'number' && snap.updatedAt > newestAt) {
          newestAt = snap.updatedAt;
          newestPid = pid;
        }
      }
      if (newestPid) return newestPid;
    }

    return 'claude';
  }

  /**
   * Format pure HH:MM clock (floor to minutes, matching owl_core.fmt_clock).
   */
  function formatClock(seconds) {
    const totalMin = Math.floor(Math.max(0, Number(seconds) || 0) / 60);
    const h = Math.floor(totalMin / 60);
    const m = totalMin % 60;
    return `${pad2(h)}:${pad2(m)}`;
  }

  function formatMinutesHM(totalMin, lang = 'zh-TW') {
    const h = Math.floor(totalMin / 60);
    const m = totalMin % 60;
    const code = resolveLang(lang);
    if (code === 'zh-TW' || !i18n) {
      if (h > 0 && m > 0) return `${h} 小時 ${m} 分`;
      if (h > 0) return `${h} 小時`;
      return `${m} 分`;
    }
    if (h > 0 && m > 0) return i18n.t(code, 'fmtDurHM', { h, m });
    if (h > 0) return i18n.t(code, 'fmtDurH', { h });
    return i18n.t(code, 'fmtDurM', { m });
  }

  /**
   * Format human-readable duration (floor to minutes).
   */
  function formatDuration(seconds, lang = 'zh-TW') {
    const totalMin = Math.floor(Math.max(0, Number(seconds) || 0) / 60);
    return formatMinutesHM(totalMin, lang);
  }

  /**
   * Format rounded duration (matching owl_core.fmt_long).
   */
  function formatLongDuration(seconds, lang = 'zh-TW') {
    const totalMin = Math.round(Math.max(0, Number(seconds) || 0) / 60);
    return formatMinutesHM(totalMin, lang);
  }

  /**
   * Format local time with localized time-of-day tag.
   */
  function formatAmPm(epochMs, lang = 'zh-TW') {
    const d = new Date(epochMs);
    const h = d.getHours();
    const m = d.getMinutes();
    const idx =
      h < 5 ? 0 :
      h < 12 ? 1 :
      h < 13 ? 2 :
      h < 18 ? 3 : 4;
    const h12 = h % 12 || 12;
    const mm = pad2(m);
    const code = resolveLang(lang);
    if (code === 'zh-TW' || !i18n) {
      const tags = ['凌晨', '上午', '中午', '下午', '晚上'];
      return `${tags[idx]} ${h12}:${mm}`;
    }
    const tags = i18n.getDayTags(code);
    const tag = tags[idx] !== undefined ? tags[idx] : '';
    return i18n.t(code, 'fmtClockAmPm', {
      tag,
      h12,
      mm,
      hhmm: `${pad2(h)}:${mm}`,
    });
  }

  /**
   * Format reset timestamp relative to now (same day vs weekday).
   */
  function formatWhen(targetMs, nowMs = Date.now(), lang = 'zh-TW') {
    const a = new Date(targetMs);
    const b = new Date(nowMs);
    const code = resolveLang(lang);
    if (
      a.getFullYear() === b.getFullYear() &&
      a.getMonth() === b.getMonth() &&
      a.getDate() === b.getDate()
    ) {
      return formatAmPm(targetMs, code);
    }
    const hhmm = `${pad2(a.getHours())}:${pad2(a.getMinutes())}`;
    if (code === 'zh-TW' || !i18n) {
      return `週${WEEKDAYS_ZH[a.getDay()]} ${hhmm}`;
    }
    const weekdays = i18n.getWeekdays(code);
    const weekday = weekdays[a.getDay()] || WEEKDAYS_ZH[a.getDay()];
    return i18n.t(code, 'fmtWeekdayShort', { weekday, hhmm });
  }

  /**
   * Format reset countdown string ("還有 X 小時 Y 分" / "已重置").
   */
  function formatResetCountdown(resetsAtMs, nowMs = Date.now(), lang = 'zh-TW') {
    if (typeof resetsAtMs !== 'number' || !Number.isFinite(resetsAtMs)) return '';
    const code = resolveLang(lang);
    const diffSec = (resetsAtMs - nowMs) / 1000;
    if (code === 'zh-TW' || !i18n) {
      if (diffSec <= 0) return '已重置';
      return `${formatWhen(resetsAtMs, nowMs, 'zh-TW')} 重置（還有 ${formatLongDuration(diffSec, 'zh-TW')}）`;
    }
    if (diffSec <= 0) return i18n.t(code, 'fmtResetFullNow');
    return i18n.t(code, 'fmtResetFull', {
      when: formatWhen(resetsAtMs, nowMs, code),
      dur: formatLongDuration(diffSec, code),
    });
  }

  /**
   * Format relative freshness ("剛剛" / "X 分鐘前" / "X 小時前" / "X 天前").
   */
  function formatAgo(seconds, lang = 'zh-TW') {
    const s = Math.max(0, Number(seconds) || 0);
    const code = resolveLang(lang);
    if (code === 'zh-TW' || !i18n) {
      if (s < 90) return '剛剛';
      if (s < 3600) return `${Math.floor(s / 60)} 分鐘前`;
      if (s < 86400) return `${Math.floor(s / 3600)} 小時前`;
      return `${Math.floor(s / 86400)} 天前`;
    }
    if (s < 90) return i18n.t(code, 'fmtJustNow');
    if (s < 3600) return i18n.t(code, 'fmtMinsAgo', { n: Math.floor(s / 60) });
    if (s < 86400) return i18n.t(code, 'fmtHoursAgo', { n: Math.floor(s / 3600) });
    return i18n.t(code, 'fmtDaysAgo', { n: Math.floor(s / 86400) });
  }

  /**
   * Format upcoming bedtime display label ("今晚 23:00" / "明天凌晨 00:00" / "明晚 23:00").
   */
  function formatNextBedtimeLabel(nextEpochMs, nowMs = Date.now(), lang = 'zh-TW') {
    const code = resolveLang(lang);
    if (typeof nextEpochMs !== 'number' || !Number.isFinite(nextEpochMs)) {
      return (code === 'zh-TW' || !i18n) ? '已關閉' : i18n.t(code, 'fmtNextBedOff');
    }
    const target = new Date(nextEpochMs);
    const now = new Date(nowMs);
    const hhmm = `${pad2(target.getHours())}:${pad2(target.getMinutes())}`;
    const sameDay =
      target.getFullYear() === now.getFullYear() &&
      target.getMonth() === now.getMonth() &&
      target.getDate() === now.getDate();

    const tomorrow = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1);
    const isTomorrow =
      target.getFullYear() === tomorrow.getFullYear() &&
      target.getMonth() === tomorrow.getMonth() &&
      target.getDate() === tomorrow.getDate();

    if (code === 'zh-TW' || !i18n) {
      if (sameDay) {
        return target.getHours() < 5 ? `今天凌晨 ${hhmm}` : `今晚 ${hhmm}`;
      }
      if (isTomorrow) {
        return target.getHours() < 5 ? `今晚（隔日凌晨 ${hhmm}）` : `明晚 ${hhmm}`;
      }
      return `週${WEEKDAYS_ZH[target.getDay()]} ${hhmm}`;
    }

    if (sameDay) {
      return i18n.t(code, target.getHours() < 5 ? 'fmtNextBedTodayEarly' : 'fmtNextBedTonight', { hhmm });
    }
    if (isTomorrow) {
      return i18n.t(code, target.getHours() < 5 ? 'fmtNextBedTomorrowEarly' : 'fmtNextBedTomorrow', { hhmm });
    }
    const weekdays = i18n.getWeekdays(code);
    const weekday = weekdays[target.getDay()] || WEEKDAYS_ZH[target.getDay()];
    return i18n.t(code, 'fmtNextBedWeekday', { weekday, hhmm });
  }

  const scheduleUtils = Object.freeze({
    pad2,
    clampNumber,
    clampOwlSize,
    parseHHMM,
    formatHHMM,
    formatLocalYMD,
    getLogicalDate,
    getDayKey,
    isWeekendNight,
    getBedtimeWindowForLogicalDate,
    isInBedtimeWindow,
    isInPreBedtimeWindow,
    getNextBedtimeEpoch,
    getNextPreBedtimeEpoch,
    getNextBreakEpoch,
    getEffectiveWindowPct,
    getWeekColorTier,
    tierToSpriteColor,
    hasWeekHalo,
    detectPlatformFromHost,
    resolveDisplayPlatform,
    formatClock,
    formatDuration,
    formatLongDuration,
    formatAmPm,
    formatWhen,
    formatResetCountdown,
    formatAgo,
    formatNextBedtimeLabel,
  });

  root.NightOwlShared = root.NightOwlShared || {};
  root.NightOwlShared.scheduleUtils = scheduleUtils;
  Object.assign(root.NightOwlShared, scheduleUtils);

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = scheduleUtils;
  }
})(typeof globalThis !== 'undefined' ? globalThis : self);
