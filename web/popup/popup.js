(function () {
  'use strict';

  const Shared = globalThis.NightOwlShared || {};
  const I18n = globalThis.NightOwlI18n || Shared.i18n || null;
  const ACTIONS = Shared.ACTIONS || {
    RESET_BREAK: 'reset_break',
    SNOOZE_BREAK: 'snooze_break',
    DISMISS_EVENT: 'dismiss_event',
    BEDTIME_SLEEP: 'bedtime_sleep',
    BEDTIME_SNOOZE: 'bedtime_snooze',
    TEST_FLIGHT: 'test_flight',
    START_SCREENSAVER: 'start_screensaver',
    SHOW_SUMMARY: 'show_summary',
    TOGGLE_DND: 'toggle_dnd',
    ADD_TIMER: 'add_timer',
    CANCEL_TIMER: 'cancel_timer',
    SYNC_ALL_SITES_SCRIPT: 'sync_all_sites_script',
    REQUEST_REFRESH: 'request_refresh',
  };
  const MESSAGE_TYPES = Shared.MESSAGE_TYPES || {
    GET_STATE: 'GET_STATE',
    UPDATE_SETTINGS: 'UPDATE_SETTINGS',
    TRIGGER_ACTION: 'TRIGGER_ACTION',
  };
  const ALL_SITES_ORIGINS = Array.from(Shared.ALL_SITES_ORIGINS || ['https://*/*', 'http://*/*']);
  const QUALITY_KEYS = {
    exact_api: 'qExactApi',
    dom_sync: 'qDomSync',
    unavailable: 'qUnavailable',
    manual: 'qManual',
  };
  const SVG_NS = 'http://www.w3.org/2000/svg';

  let currentState = null;
  let reorderMode = false;
  let hasAllSitesPerm = false;
  let toastTimerId = null;
  let sizeCommitTimerId = null;
  let tickTimerId = null;

  const els = {};

  function $(id) {
    return document.getElementById(id);
  }

  function currentLang() {
    const raw = currentState?.settings?.language;
    return I18n ? I18n.normalizeLang(raw) : (raw || 'zh-TW');
  }

  function t(lang, key, params) {
    if (I18n && typeof I18n.t === 'function') {
      return I18n.t(lang, key, params);
    }
    return String(key);
  }

  function createVolumeIconSvg(muted) {
    const svg = document.createElementNS(SVG_NS, 'svg');
    svg.setAttribute('class', 'ui-icon');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('width', '15');
    svg.setAttribute('height', '15');
    svg.setAttribute('fill', 'none');
    svg.setAttribute('stroke', 'currentColor');
    svg.setAttribute('stroke-width', '1.85');
    svg.setAttribute('stroke-linecap', 'round');
    svg.setAttribute('stroke-linejoin', 'round');
    svg.setAttribute('aria-hidden', 'true');

    const poly = document.createElementNS(SVG_NS, 'polygon');
    poly.setAttribute('points', '11 5 6 9 2 9 2 15 6 15 11 19 11 5');
    svg.appendChild(poly);

    if (muted) {
      const l1 = document.createElementNS(SVG_NS, 'line');
      l1.setAttribute('x1', '22');
      l1.setAttribute('y1', '9');
      l1.setAttribute('x2', '16');
      l1.setAttribute('y2', '15');
      const l2 = document.createElementNS(SVG_NS, 'line');
      l2.setAttribute('x1', '16');
      l2.setAttribute('y1', '9');
      l2.setAttribute('x2', '22');
      l2.setAttribute('y2', '15');
      svg.append(l1, l2);
    } else {
      const p1 = document.createElementNS(SVG_NS, 'path');
      p1.setAttribute('d', 'M15.54 8.46a5 5 0 0 1 0 7.07');
      const p2 = document.createElementNS(SVG_NS, 'path');
      p2.setAttribute('d', 'M19.07 4.93a10 10 0 0 1 0 14.14');
      svg.append(p1, p2);
    }
    return svg;
  }

  function populateLangSelect() {
    if (!els.popupLangSelect || !I18n || !Array.isArray(I18n.LANGUAGES)) return;
    els.popupLangSelect.textContent = '';
    for (const item of I18n.LANGUAGES) {
      const opt = document.createElement('option');
      opt.value = item.code;
      opt.textContent = item.name;
      els.popupLangSelect.appendChild(opt);
    }
  }

  function showToast(text, durationMs = 2200) {
    if (!els.toastBar) return;
    els.toastBar.textContent = text;
    els.toastBar.hidden = false;
    if (toastTimerId) clearTimeout(toastTimerId);
    toastTimerId = setTimeout(() => {
      els.toastBar.hidden = true;
    }, durationMs);
  }

  async function sendRuntimeMessage(message) {
    try {
      return await chrome.runtime.sendMessage(message);
    } catch (err) {
      console.warn('[NightOwl popup] sendMessage failed:', err);
      return null;
    }
  }

  async function loadState() {
    const res = await sendRuntimeMessage({ type: MESSAGE_TYPES.GET_STATE });
    if (res && res.settings && res.runtime) {
      return {
        settings: Shared.sanitizeSettings ? Shared.sanitizeSettings(res.settings) : res.settings,
        usage: Shared.sanitizeUsage ? Shared.sanitizeUsage(res.usage) : (res.usage || {}),
        runtime: Shared.sanitizeRuntime
          ? Shared.sanitizeRuntime(res.runtime, Date.now(), res.settings.sleep?.wakeTime)
          : res.runtime,
      };
    }
    if (Shared.readFullState) {
      return await Shared.readFullState(chrome.storage.local);
    }
    return {
      settings: Shared.createDefaultSettings ? Shared.createDefaultSettings() : {},
      usage: Shared.createDefaultUsage ? Shared.createDefaultUsage() : {},
      runtime: Shared.createDefaultRuntime ? Shared.createDefaultRuntime() : {},
    };
  }

  async function updateSettings(patch) {
    const res = await sendRuntimeMessage({
      type: MESSAGE_TYPES.UPDATE_SETTINGS,
      patch,
      settings: patch,
    });
    if (res && res.settings) {
      currentState = Object.assign({}, currentState, {
        settings: Shared.sanitizeSettings ? Shared.sanitizeSettings(res.settings) : res.settings,
      });
      if (res.runtime) currentState.runtime = res.runtime;
      renderAll();
      return res;
    }
    // Fallback direct storage write if SW wasn't reachable
    const latest = await loadState();
    const merged = Shared.sanitizeSettings ? Shared.sanitizeSettings(patch, latest.settings) : Object.assign({}, latest.settings, patch);
    await chrome.storage.local.set({ settings: merged });
    currentState = Object.assign({}, latest, { settings: merged });
    renderAll();
    return { ok: true, settings: merged };
  }

  async function triggerAction(action, payload = {}) {
    const res = await sendRuntimeMessage({
      type: MESSAGE_TYPES.TRIGGER_ACTION,
      action,
      payload,
      ...payload,
    });
    if (res && res.state) {
      currentState = res.state;
      renderAll();
    } else if (res && (res.settings || res.runtime)) {
      currentState = Object.assign({}, currentState, {
        settings: res.settings || currentState?.settings,
        usage: res.usage || currentState?.usage,
        runtime: res.runtime || currentState?.runtime,
      });
      renderAll();
    }
    return res;
  }

  function formatCompactCountdown(msRemaining) {
    const totalSec = Math.max(0, Math.floor(msRemaining / 1000));
    const h = Math.floor(totalSec / 3600);
    const m = Math.floor((totalSec % 3600) / 60);
    const s = totalSec % 60;
    const pad = (n) => String(n).padStart(2, '0');
    if (h > 0) return `${h}:${pad(m)}:${pad(s)}`;
    return `${pad(m)}:${pad(s)}`;
  }

  function formatShortReset(resetsAtMs, nowMs, lang) {
    if (typeof resetsAtMs !== 'number' || !Number.isFinite(resetsAtMs)) return '';
    const diffSec = (resetsAtMs - nowMs) / 1000;
    if (diffSec <= 0) return t(lang, 'fmtResetShortNow');
    const totalMin = Math.round(diffSec / 60);
    const d = Math.floor(totalMin / 1440);
    const h = Math.floor((totalMin % 1440) / 60);
    const m = totalMin % 60;
    if (d > 0) return t(lang, 'fmtResetShortDH', { d, h });
    if (h > 0 && m > 0) return t(lang, 'fmtResetShortHM', { h, m });
    if (h > 0) return t(lang, 'fmtResetShortH', { h });
    return t(lang, 'fmtResetShortM', { m: Math.max(1, m) });
  }

  function isBedtimeCurrentlyActive(settings, runtime, nowMs) {
    if (!settings || !settings.enabled || !settings.sleep || !settings.sleep.enabled) return false;
    if (runtime?.activeEvent?.kind === 'bedtime') return true;
    if (!Shared.isInBedtimeWindow || !Shared.isInBedtimeWindow(nowMs, settings.sleep)) return false;
    const dayKey = Shared.getDayKey ? Shared.getDayKey(nowMs, settings.sleep.wakeTime) : '';
    const bs = runtime?.bedtimeState || {};
    if (bs.dismissedDayKey === dayKey) return false;
    if (typeof bs.snoozeUntil === 'number' && bs.snoozeUntil > nowMs) return false;
    return true;
  }

  function renderHeader(settings, usage, runtime, nowMs, lang) {
    const activePlatform = Shared.resolveDisplayPlatform
      ? Shared.resolveDisplayPlatform('', settings, usage, runtime, nowMs)
      : 'claude';
    const activeSnap = usage ? usage[activePlatform] : null;
    const weekPct = activeSnap && Shared.getEffectiveWindowPct
      ? Shared.getEffectiveWindowPct(activeSnap.sevenDay, nowMs)
      : null;

    const tier = Shared.getWeekColorTier ? Shared.getWeekColorTier(weekPct) : 'navy';
    let spriteColor = Shared.tierToSpriteColor ? Shared.tierToSpriteColor(tier) : 'navy';
    if (!settings.enabled) spriteColor = 'gray';

    const bedtimeActive = isBedtimeCurrentlyActive(settings, runtime, nowMs);

    let pose = '01_idle';
    if (bedtimeActive) {
      pose = '08_bedtime_v2';
    } else if (settings.dnd) {
      pose = '07_sleep';
    }

    const imgUrl = chrome.runtime.getURL(`assets/owl/${spriteColor}/${pose}.webp`);
    if (els.owlPreviewImg.dataset.src !== imgUrl) {
      els.owlPreviewImg.dataset.src = imgUrl;
      els.owlPreviewImg.src = imgUrl;
    }
    els.owlPreviewImg.alt = t(lang, 'brandTitle');

    const showHalo = settings.enabled && Shared.hasWeekHalo && Shared.hasWeekHalo(weekPct);
    els.owlAvatarWrap.classList.toggle('has-halo', Boolean(showHalo));

    if (!settings.enabled) {
      els.statusBadge.textContent = t(lang, 'statusDisabled');
      els.statusBadge.dataset.state = 'disabled';
    } else if (bedtimeActive) {
      els.statusBadge.textContent = t(lang, 'statusBedtime');
      els.statusBadge.dataset.state = 'bedtime';
    } else if (settings.dnd) {
      els.statusBadge.textContent = t(lang, 'statusDnd');
      els.statusBadge.dataset.state = 'dnd';
    } else {
      els.statusBadge.textContent = t(lang, 'statusNormal');
      els.statusBadge.dataset.state = 'normal';
    }

    // Header subtitle: honest active focus time (AI-only vs all-sites) & away breaks
    const stats = (runtime && runtime.dailyStats) || {};
    const pSec = stats.platformSec || { codex: 0, gemini: 0, claude: 0 };
    const aiSec = (pSec.codex || 0) + (pSec.gemini || 0) + (pSec.claude || 0);
    const totalSec = aiSec + (stats.generalSec || 0);
    const awayCount = (runtime && runtime.awayBreaksToday) || 0;
    const focusLabel = t(lang, settings.allSitesEnabled ? 'headerFocusActive' : 'headerFocusAI');
    const shownSec = settings.allSitesEnabled ? totalSec : aiSec;
    const durText = Shared.formatDuration
      ? Shared.formatDuration(shownSec, lang)
      : t(lang, 'fmtDurM', { m: 0 });
    els.headerSubtitle.textContent = t(lang, 'headerSubtitle', {
      label: focusLabel,
      dur: durText,
      away: awayCount,
    });

    // Quick mute button state
    if (els.btnHeaderMute) {
      const isMuted = settings.soundEnabled === false;
      els.btnHeaderMute.classList.toggle('is-muted', isMuted);
      els.btnHeaderMute.setAttribute('aria-pressed', String(isMuted));
      const muteTip = t(lang, isMuted ? 'headerUnmuteTitle' : 'headerMuteTitle');
      els.btnHeaderMute.title = muteTip;
      els.btnHeaderMute.setAttribute('aria-label', muteTip);
      if (els.btnHeaderMute.dataset.muted !== String(isMuted)) {
        els.btnHeaderMute.dataset.muted = String(isMuted);
        els.btnHeaderMute.textContent = '';
        els.btnHeaderMute.appendChild(createVolumeIconSvg(isMuted));
      }
    }

    // DND button state
    els.btnDnd.setAttribute('aria-pressed', String(Boolean(settings.dnd)));
    const dndText = t(lang, settings.dnd ? 'dndActive' : 'dndLabel');
    els.btnDndLabel.textContent = dndText;
    els.btnDnd.title = dndText;
  }

  function renderSleepStrip(settings, runtime, nowMs, lang) {
    const sleep = settings.sleep || {};
    els.toggleSleepEnabled.checked = Boolean(sleep.enabled);

    const bedtimeActive = isBedtimeCurrentlyActive(settings, runtime, nowMs);
    els.sleepStrip.classList.toggle('is-active-bedtime', bedtimeActive);

    if (!sleep.enabled) {
      els.sleepNextText.textContent = t(lang, 'sleepDisabled');
      els.sleepMetaText.textContent = t(lang, 'sleepDisabledMeta');
    } else if (bedtimeActive) {
      const ev = runtime?.activeEvent?.kind === 'bedtime' ? runtime.activeEvent : null;
      const bedStr = ev?.bedtimeStr || sleep.bedtime || '23:00';
      els.sleepNextText.textContent = t(lang, 'sleepReached', { time: bedStr });
      els.sleepMetaText.textContent = t(lang, 'sleepReachedMeta');
    } else {
      const nextEpoch = Shared.getNextBedtimeEpoch
        ? Shared.getNextBedtimeEpoch(nowMs, sleep)
        : null;
      const label = Shared.formatNextBedtimeLabel
        ? Shared.formatNextBedtimeLabel(nextEpoch, nowMs, lang)
        : `${sleep.bedtime || '23:00'}`;
      els.sleepNextText.textContent = t(lang, 'sleepNext', { label });
      const repeatMin = sleep.repeatIntervalMin || 30;
      const snoozeMin = sleep.snoozeMin || 15;
      els.sleepMetaText.textContent = t(lang, 'sleepMeta', { repeat: repeatMin, snooze: snoozeMin });
    }

    // Active bedtime fallback controls (critical for chrome:// tabs)
    if (bedtimeActive) {
      const ev = runtime?.activeEvent?.kind === 'bedtime' ? runtime.activeEvent : null;
      const snoozeMin = ev?.snoozeMin || sleep.snoozeMin || 15;
      const maxSnoozes = Number(sleep.maxSnoozes);
      const snoozeCount = runtime?.bedtimeState?.snoozeCount || 0;
      const canSnooze = ev ? Boolean(ev.canSnooze) : (maxSnoozes < 0 || snoozeCount < maxSnoozes);

      els.bedtimeActiveMsg.textContent = t(lang, ev?.isPreview ? 'bedtimePreviewMsg' : 'bedtimeActiveMsg');
      els.btnBedtimeSleep.textContent = t(lang, 'btnBedtimeSleep');
      els.btnBedtimeSnooze.textContent = t(lang, 'btnBedtimeSnooze', { min: snoozeMin });
      els.btnBedtimeSnooze.hidden = !canSnooze;
      els.bedtimeActiveBar.hidden = false;
      els.otherEventBar.hidden = true;
      return;
    }

    els.bedtimeActiveBar.hidden = true;

    // Show non-bedtime active event fallback if any
    const ev = runtime?.activeEvent;
    if (ev && ev.kind && ev.kind !== 'bedtime') {
      els.otherEventBar.hidden = false;
      els.btnEventSecondary.hidden = true;
      els.btnEventPrimary.dataset.action = ACTIONS.DISMISS_EVENT;
      els.btnEventPrimary.textContent = t(lang, 'btnGotIt');

      if (ev.kind === 'break') {
        els.otherEventMsg.textContent = t(lang, 'breakMsg', { min: ev.intervalMin || 60 });
        els.btnEventPrimary.textContent = t(lang, 'btnBreakOk');
        els.btnEventPrimary.dataset.action = ACTIONS.RESET_BREAK;
        els.btnEventSecondary.textContent = t(lang, 'btnBreakSnooze');
        els.btnEventSecondary.dataset.action = ACTIONS.SNOOZE_BREAK;
        els.btnEventSecondary.hidden = false;
      } else if (ev.kind === 'timer') {
        const noteText = ev.note ? (lang.startsWith('zh') ? `「${ev.note}」` : `"${ev.note}"`) : '';
        els.otherEventMsg.textContent = t(lang, 'timerFiredMsg', { note: noteText });
      } else if (ev.kind === 'pre_bedtime') {
        els.otherEventMsg.textContent = t(lang, 'preBedtimeMsg', {
          min: ev.preRemindMin || 15,
          time: ev.bedtimeStr || '',
        });
      } else if (ev.kind === 'week_level') {
        const platName = Shared.PLATFORMS?.[ev.platform]?.name || ev.platform;
        els.otherEventMsg.textContent = t(lang, 'weekLevelMsg', {
          plat: platName,
          pct: Math.round(ev.pct || ev.level),
        });
      } else if (ev.kind === 'five_reset') {
        const platName = Shared.PLATFORMS?.[ev.platform]?.name || ev.platform;
        els.otherEventMsg.textContent = t(lang, 'fiveResetMsg', { plat: platName });
      } else if (ev.kind === 'summary') {
        els.otherEventMsg.textContent = ev.text || t(lang, 'summaryUpdatedMsg');
      } else {
        els.otherEventBar.hidden = true;
      }
    } else {
      els.otherEventBar.hidden = true;
    }
  }

  function renderPlatformCards(settings, usage, runtime, nowMs, lang) {
    const activePlatform = Shared.resolveDisplayPlatform
      ? Shared.resolveDisplayPlatform('', settings, usage, runtime, nowMs)
      : 'codex';

    const orderedPlatforms = (settings && Array.isArray(settings.platformOrder) && settings.platformOrder.length === 3)
      ? settings.platformOrder
      : ['codex', 'gemini', 'claude'];
    orderedPlatforms.forEach((pid, idx) => {
      const card = $(`card-${pid}`);
      if (!card) return;
      els.platformGrid.appendChild(card);
      card.classList.toggle('is-active-platform', activePlatform === pid);

      const orderBar = card.querySelector('[data-role="order-bar"]');
      if (orderBar) {
        orderBar.hidden = !reorderMode;
        const rankTag = orderBar.querySelector('[data-role="rank-tag"]');
        if (rankTag) rankTag.textContent = `#${idx + 1}`;
        const prevBtn = orderBar.querySelector('[data-move-dir="-1"]');
        const nextBtn = orderBar.querySelector('[data-move-dir="1"]');
        if (prevBtn) prevBtn.disabled = idx === 0;
        if (nextBtn) nextBtn.disabled = idx === orderedPlatforms.length - 1;
      }

      const snap = usage ? usage[pid] : null;
      const freshnessEl = card.querySelector('[data-role="freshness"]');
      const fiveFillEl = card.querySelector('[data-role="five-fill"]');
      const fiveValEl = card.querySelector('[data-role="five-val"]');
      const weekFillEl = card.querySelector('[data-role="week-fill"]');
      const weekValEl = card.querySelector('[data-role="week-val"]');
      const tierDotEl = card.querySelector('[data-role="tier-dot"]');
      const resetTextEl = card.querySelector('[data-role="reset-text"]');

      const quality = snap?.quality || 'unavailable';
      freshnessEl.dataset.quality = quality;
      freshnessEl.textContent = t(lang, QUALITY_KEYS[quality] || 'qUnavailable');

      const fiveUsed = snap && Shared.getEffectiveWindowPct
        ? Shared.getEffectiveWindowPct(snap.fiveHour, nowMs)
        : null;
      if (fiveUsed !== null) {
        const rem = Math.max(0, Math.min(100, Math.round(100 - fiveUsed)));
        fiveFillEl.style.width = `${rem}%`;
        fiveFillEl.classList.toggle('is-critical', rem <= 10);
        fiveFillEl.classList.toggle('is-low', rem > 10 && rem <= 25);
        fiveValEl.textContent = `${rem}%`;
      } else {
        fiveFillEl.style.width = '0%';
        fiveFillEl.classList.remove('is-critical', 'is-low');
        fiveValEl.textContent = '?';
      }

      const weekUsed = snap && Shared.getEffectiveWindowPct
        ? Shared.getEffectiveWindowPct(snap.sevenDay, nowMs)
        : null;
      if (weekUsed !== null) {
        const wk = Math.max(0, Math.min(100, Math.round(weekUsed)));
        const tier = Shared.getWeekColorTier ? Shared.getWeekColorTier(wk) : 'navy';
        weekFillEl.style.width = `${wk}%`;
        weekFillEl.dataset.tier = tier;
        tierDotEl.dataset.tier = tier;
        weekValEl.textContent = `${wk}%`;
      } else {
        weekFillEl.style.width = '0%';
        weekFillEl.dataset.tier = 'gray';
        tierDotEl.dataset.tier = 'gray';
        weekValEl.textContent = '?';
      }

      const fiveReset = formatShortReset(snap?.fiveHour?.resetsAt, nowMs, lang);
      const weekReset = formatShortReset(snap?.sevenDay?.resetsAt, nowMs, lang);
      if (fiveReset) {
        resetTextEl.textContent = `5h ${fiveReset}`;
      } else if (weekReset) {
        resetTextEl.textContent = `7d ${weekReset}`;
      } else if (snap && snap.updatedAt && quality !== 'unavailable') {
        const ago = Shared.formatAgo
          ? Shared.formatAgo((nowMs - snap.updatedAt) / 1000, lang)
          : t(lang, 'justSynced');
        resetTextEl.textContent = t(lang, 'updatedAt', { ago });
      } else {
        resetTextEl.textContent = t(lang, pid === 'gemini' ? 'cardGeminiToSync' : 'cardOpenToSync');
      }
    });
  }

  function renderOwlSize(owlSize) {
    const clamped = Shared.clampOwlSize ? Shared.clampOwlSize(owlSize) : Math.max(72, Math.min(260, Number(owlSize) || 130));
    els.sliderOwlSize.value = String(clamped);
    els.owlSizeReadout.textContent = `${clamped}px`;

    for (const btn of els.sizePresetBtns) {
      const preset = Number(btn.dataset.sizePreset);
      btn.classList.toggle('is-active', preset === clamped);
    }
  }

  function renderTimers(runtime, nowMs, lang) {
    const timers = Array.isArray(runtime?.timers) ? runtime.timers : [];
    els.timerList.textContent = '';

    for (const item of timers.slice(0, 3)) {
      const li = document.createElement('li');
      li.className = 'timer-item';

      const left = document.createElement('div');
      left.className = 'timer-item-left';

      const countdown = document.createElement('span');
      countdown.className = 'timer-countdown';
      const remainMs = Math.max(0, item.at - nowMs);
      countdown.textContent = `⏰ ${formatCompactCountdown(remainMs)}`;

      const note = document.createElement('span');
      note.className = 'timer-note-text';
      const targetDate = new Date(item.at);
      const hhmm = `${String(targetDate.getHours()).padStart(2, '0')}:${String(targetDate.getMinutes()).padStart(2, '0')}`;
      note.textContent = item.note ? `${item.note} (${hhmm})` : t(lang, 'timerTarget', { hhmm });

      left.append(countdown, note);

      const cancelBtn = document.createElement('button');
      cancelBtn.type = 'button';
      cancelBtn.className = 'timer-cancel-btn';
      cancelBtn.dataset.timerId = item.id;
      cancelBtn.setAttribute('aria-label', t(lang, 'cancelTimerAria', { label: item.note || hhmm }));
      cancelBtn.textContent = '✕';

      li.append(left, cancelBtn);
      els.timerList.append(li);
    }
  }

  // [桌面版] 這一列改成「其他程式在前面時也顯示」（settings.alwaysShow），說明文字固定一句
  function updateAllSitesDesc(lang) {
    if (!els.allSitesDesc) return;
    els.allSitesDesc.textContent = t(lang, 'desktopAlwaysShowDesc');
  }

  // [桌面版] 不需要網站權限；開關狀態直接對應 settings.alwaysShow
  async function syncAllSitesPermissionUi() {
    hasAllSitesPerm = true;
    if (els.toggleAllSites) els.toggleAllSites.checked = Boolean(currentState?.settings?.alwaysShow);
    updateAllSitesDesc(currentLang());
  }

  function renderAll() {
    if (!currentState) return;
    const nowMs = Date.now();
    const { settings, usage, runtime } = currentState;
    const lang = I18n ? I18n.normalizeLang(settings.language) : 'zh-TW';

    if (I18n && typeof I18n.applyDom === 'function') {
      I18n.applyDom(document, lang);
    }
    document.title = t(lang, 'popupTitle');

    if (els.btnLangZh) {
      const isZh = lang === 'zh-TW';
      els.btnLangZh.classList.toggle('is-active', isZh);
      els.btnLangZh.setAttribute('aria-pressed', String(isZh));
    }
    if (els.btnLangEn) {
      const isEn = lang === 'en';
      els.btnLangEn.classList.toggle('is-active', isEn);
      els.btnLangEn.setAttribute('aria-pressed', String(isEn));
    }
    if (els.popupLangSelect) {
      els.popupLangSelect.value = lang;
    }

    renderHeader(settings, usage, runtime, nowMs, lang);
    renderSleepStrip(settings, runtime, nowMs, lang);
    renderPlatformCards(settings, usage, runtime, nowMs, lang);
    if (els.btnReorderLabel) {
      els.btnReorderLabel.textContent = t(lang, reorderMode ? 'btnReorderDone' : 'btnReorder');
    }
    if (els.btnReorderPlatforms) {
      els.btnReorderPlatforms.title = t(lang, reorderMode ? 'btnReorderDone' : 'btnReorder');
    }
    renderOwlSize(settings.owlSize);
    els.toggleOwlEnabled.checked = Boolean(settings.enabled);
    if (els.toggleEdgeAutoHide) {
      els.toggleEdgeAutoHide.checked = settings.edgeAutoHide !== false;
    }
    updateAllSitesDesc(lang);
    // [桌面版] 兩個桌面開關
    if (els.toggleAllSites) els.toggleAllSites.checked = Boolean(settings.alwaysShow);
    if (els.toggleVoiceAutosend) els.toggleVoiceAutosend.checked = Boolean(settings.voiceAutosend);
    renderTimers(runtime, nowMs, lang);
  }

  function parseTimerInput(rawValue, nowMs) {
    const trimmed = String(rawValue || '').trim();
    if (!trimmed) return null;

    // Format 1: HH:mm (24h clock)
    const hhmmMatch = /^(\d{1,2}):(\d{2})$/.exec(trimmed);
    if (hhmmMatch) {
      const h = Number(hhmmMatch[1]);
      const m = Number(hhmmMatch[2]);
      if (h < 0 || h > 23 || m < 0 || m > 59) return null;
      const d = new Date(nowMs);
      const target = new Date(d.getFullYear(), d.getMonth(), d.getDate(), h, m, 0, 0);
      if (target.getTime() <= nowMs) {
        target.setDate(target.getDate() + 1);
      }
      return target.getTime();
    }

    // Format 2: positive minutes (e.g. 25, 1.5)
    const minutes = Number(trimmed);
    if (Number.isFinite(minutes) && minutes > 0 && minutes <= 720) {
      return nowMs + Math.round(minutes * 60 * 1000);
    }
    return null;
  }

  function bindEvents() {
    const changeLanguage = async (code) => {
      const norm = I18n ? I18n.normalizeLang(code) : code;
      await updateSettings({ language: norm });
      const meta = I18n && I18n.getLangMeta ? I18n.getLangMeta(norm) : { name: norm };
      showToast(t(norm, 'langChangedToast', { name: meta.name }));
    };

    if (els.btnLangZh) {
      els.btnLangZh.addEventListener('click', () => changeLanguage('zh-TW'));
    }
    if (els.btnLangEn) {
      els.btnLangEn.addEventListener('click', () => changeLanguage('en'));
    }
    if (els.popupLangSelect) {
      els.popupLangSelect.addEventListener('change', (e) => {
        changeLanguage(e.currentTarget.value);
      });
    }

    if (els.btnHeaderMute) {
      els.btnHeaderMute.addEventListener('click', async () => {
        const currentlyEnabled = currentState?.settings?.soundEnabled !== false;
        const nextEnabled = !currentlyEnabled;
        await updateSettings({ soundEnabled: nextEnabled });
        showToast(t(currentLang(), nextEnabled ? 'toastUnmuted' : 'toastMuted'));
      });
    }

    els.btnOpenOptions.addEventListener('click', () => {
      chrome.runtime.openOptionsPage();
    });

    els.btnEditSleep.addEventListener('click', () => {
      chrome.runtime.openOptionsPage();
    });

    els.btnDnd.addEventListener('click', async () => {
      await triggerAction(ACTIONS.TOGGLE_DND);
      const isDnd = Boolean(currentState?.settings?.dnd);
      showToast(t(currentLang(), isDnd ? 'toastDndOn' : 'toastDndOff'));
    });

    els.toggleSleepEnabled.addEventListener('change', async (e) => {
      const checked = e.currentTarget.checked;
      const nextSleep = Object.assign({}, currentState?.settings?.sleep || {}, { enabled: checked });
      await updateSettings({ sleep: nextSleep });
      showToast(t(currentLang(), checked ? 'toastSleepOn' : 'toastSleepOff'));
    });

    els.btnBedtimeSleep.addEventListener('click', async () => {
      await triggerAction(ACTIONS.BEDTIME_SLEEP);
      showToast(t(currentLang(), 'toastGoodnight'));
    });

    els.btnBedtimeSnooze.addEventListener('click', async () => {
      const res = await triggerAction(ACTIONS.BEDTIME_SNOOZE);
      const lang = currentLang();
      if (res && res.ok === false) {
        showToast(t(lang, 'toastBedtimeMaxSnooze'));
      } else {
        const min = currentState?.settings?.sleep?.snoozeMin || 15;
        showToast(t(lang, 'toastBedtimeSnoozed', { min }));
      }
    });

    els.btnEventPrimary.addEventListener('click', async (e) => {
      const action = e.currentTarget.dataset.action || ACTIONS.DISMISS_EVENT;
      await triggerAction(action);
      if (action === ACTIONS.RESET_BREAK) {
        showToast(t(currentLang(), 'toastBreakReset'));
      }
    });

    els.btnEventSecondary.addEventListener('click', async (e) => {
      const action = e.currentTarget.dataset.action || ACTIONS.SNOOZE_BREAK;
      await triggerAction(action);
      showToast(t(currentLang(), 'toastBreakSnoozed10'));
    });

    els.btnRefreshUsage.addEventListener('click', async () => {
      els.btnRefreshUsage.disabled = true;
      try {
        await triggerAction(ACTIONS.REQUEST_REFRESH);
        showToast(t(currentLang(), 'toastRefreshSent'));
      } finally {
        setTimeout(() => {
          els.btnRefreshUsage.disabled = false;
        }, 600);
      }
    });

    // Toggle platform reorder mode
    if (els.btnReorderPlatforms) {
      els.btnReorderPlatforms.addEventListener('click', () => {
        reorderMode = !reorderMode;
        els.btnReorderPlatforms.setAttribute('aria-pressed', String(reorderMode));
        renderAll();
      });
    }

    // Platform quick open links + reorder move buttons
    els.platformGrid.addEventListener('click', async (e) => {
      const moveBtn = e.target.closest('[data-move-dir]');
      if (moveBtn) {
        const pid = moveBtn.dataset.platformId;
        const dir = Number(moveBtn.dataset.moveDir);
        const curOrder = Array.isArray(currentState?.settings?.platformOrder)
          ? currentState.settings.platformOrder.slice()
          : ['codex', 'gemini', 'claude'];
        const idx = curOrder.indexOf(pid);
        const targetIdx = idx + dir;
        if (idx >= 0 && targetIdx >= 0 && targetIdx < curOrder.length) {
          const tmp = curOrder[idx];
          curOrder[idx] = curOrder[targetIdx];
          curOrder[targetIdx] = tmp;
          await updateSettings({ platformOrder: curOrder });
          showToast(t(currentLang(), 'toastOrderUpdated'));
        }
        return;
      }
      const linkBtn = e.target.closest('[data-open-url]');
      if (!linkBtn) return;
      const url = linkBtn.dataset.openUrl;
      if (url) {
        await chrome.tabs.create({ url });
      }
    });

    // Owl size live slider + presets
    const commitOwlSize = (sizeVal) => {
      const clamped = Shared.clampOwlSize ? Shared.clampOwlSize(sizeVal) : Number(sizeVal);
      renderOwlSize(clamped);
      if (sizeCommitTimerId) clearTimeout(sizeCommitTimerId);
      sizeCommitTimerId = setTimeout(() => {
        updateSettings({ owlSize: clamped });
      }, 60);
    };

    els.sliderOwlSize.addEventListener('input', (e) => {
      commitOwlSize(e.currentTarget.value);
    });

    els.sliderOwlSize.addEventListener('change', async (e) => {
      if (sizeCommitTimerId) clearTimeout(sizeCommitTimerId);
      const clamped = Shared.clampOwlSize ? Shared.clampOwlSize(e.currentTarget.value) : Number(e.currentTarget.value);
      await updateSettings({ owlSize: clamped });
    });

    for (const btn of els.sizePresetBtns) {
      btn.addEventListener('click', async (e) => {
        const sizeVal = Number(e.currentTarget.dataset.sizePreset);
        if (sizeCommitTimerId) clearTimeout(sizeCommitTimerId);
        renderOwlSize(sizeVal);
        await updateSettings({ owlSize: sizeVal });
      });
    }

    // Global Owl On/Off
    els.toggleOwlEnabled.addEventListener('change', async (e) => {
      const enabled = e.currentTarget.checked;
      await updateSettings({ enabled });
      showToast(t(currentLang(), enabled ? 'toastOwlOn' : 'toastOwlOff'));
    });

    // Edge Auto-Hide toggle
    if (els.toggleEdgeAutoHide) {
      els.toggleEdgeAutoHide.addEventListener('change', async (e) => {
        const edgeAutoHide = e.currentTarget.checked;
        await updateSettings({ edgeAutoHide });
        showToast(t(currentLang(), edgeAutoHide ? 'toastEdgeOn' : 'toastEdgeOff'));
      });
    }

    // [桌面版] 原「在所有 Chrome 網頁顯示」權限流程 → 「其他程式在前面時也顯示」（settings.alwaysShow）
    els.toggleAllSites.addEventListener('change', async (e) => {
      const alwaysShow = e.currentTarget.checked;
      await updateSettings({ alwaysShow });
      const lang = currentLang();
      showToast(t(lang, alwaysShow ? 'desktopToastOn' : 'desktopToastOff', { name: t(lang, 'desktopAlwaysShow') }));
    });

    // [桌面版] 新增「說完話自動送出」（settings.voiceAutosend）
    if (els.toggleVoiceAutosend) {
      els.toggleVoiceAutosend.addEventListener('change', async (e) => {
        const voiceAutosend = e.currentTarget.checked;
        await updateSettings({ voiceAutosend });
        const lang = currentLang();
        showToast(t(lang, voiceAutosend ? 'desktopToastOn' : 'desktopToastOff', { name: t(lang, 'desktopVoiceAutosend') }));
      });
    }

    // Quick Action Tiles
    els.btnResetBreak.addEventListener('click', async () => {
      await triggerAction(ACTIONS.RESET_BREAK);
      showToast(t(currentLang(), 'toastBreakReset'));
    });

    els.btnTestFlight.addEventListener('click', async () => {
      await triggerAction(ACTIONS.TEST_FLIGHT);
      showToast(t(currentLang(), 'toastFlightStarted'));
    });

    els.btnDailySummary.addEventListener('click', async () => {
      const res = await triggerAction(ACTIONS.SHOW_SUMMARY);
      const summaryText = res?.summary?.text || currentState?.runtime?.activeEvent?.text;
      showToast(summaryText || t(currentLang(), 'summaryUpdatedMsg'), 3200);
    });

    const launchScreensaver = async () => {
      await triggerAction(ACTIONS.START_SCREENSAVER);
      showToast(t(currentLang(), 'toastScreensaverStarted'));
    };

    if (els.btnScreensaver) {
      els.btnScreensaver.addEventListener('click', launchScreensaver);
    }
    if (els.btnHeaderScreensaver) {
      els.btnHeaderScreensaver.addEventListener('click', launchScreensaver);
    }

    // One-click timer presets (5m / 15m / 25m Pomodoro / 45m)
    for (const btn of els.timerPresetBtns) {
      btn.addEventListener('click', async (e) => {
        const minutes = Number(e.currentTarget.dataset.timerMin);
        if (!Number.isFinite(minutes) || minutes <= 0) return;
        const langAtClick = currentLang();
        const label = btn.textContent.trim();
        const customNote = els.timerNote.value.trim();
        const noteKey = e.currentTarget.dataset.noteKey;
        const fallbackNote = noteKey ? t(langAtClick, noteKey) : e.currentTarget.dataset.timerNote;
        const note = customNote || fallbackNote || t(langAtClick, 'owlDefaultTimerNote');
        const targetMs = Date.now() + minutes * 60 * 1000;
        const res = await triggerAction(ACTIONS.ADD_TIMER, {
          at: targetMs,
          note,
          isPomodoro: minutes === 25,
        });
        if (res && res.ok === false) {
          showToast(t(currentLang(), res.reason === 'max_timers_reached' ? 'toastMaxTimers' : 'toastTimerFailed'));
          return;
        }
        els.timerNote.value = '';
        showToast(t(currentLang(), 'toastTimerStarted', { label }));
      });
    }

    // Quick Custom Timer form
    els.timerForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const nowMs = Date.now();
      const targetMs = parseTimerInput(els.timerInput.value, nowMs);
      if (!targetMs) {
        showToast(t(currentLang(), 'toastTimerInvalid'));
        els.timerInput.focus();
        return;
      }
      const note = els.timerNote.value.trim();
      const res = await triggerAction(ACTIONS.ADD_TIMER, { at: targetMs, note });
      if (res && res.ok === false) {
        if (res.reason === 'max_timers_reached') {
          showToast(t(currentLang(), 'toastMaxTimers'));
        } else {
          showToast(t(currentLang(), 'toastTimerFailed'));
        }
        return;
      }
      els.timerInput.value = '';
      els.timerNote.value = '';
      showToast(t(currentLang(), 'toastTimerAdded'));
    });

    // Cancel individual timer
    els.timerList.addEventListener('click', async (e) => {
      const cancelBtn = e.target.closest('.timer-cancel-btn');
      if (!cancelBtn) return;
      const timerId = cancelBtn.dataset.timerId;
      if (!timerId) return;
      await triggerAction(ACTIONS.CANCEL_TIMER, { timerId });
      showToast(t(currentLang(), 'toastTimerCancelled'));
    });

    // Cross-context live sync via chrome.storage.onChanged
    chrome.storage.onChanged.addListener(async (changes, areaName) => {
      if (areaName !== 'local') return;
      if (!changes.settings && !changes.usage && !changes.runtime) return;
      currentState = await loadState();
      renderAll();
      if (changes.settings) {
        await syncAllSitesPermissionUi();
      }
    });
  }

  function cacheElements() {
    els.owlAvatarWrap = $('owl-avatar-wrap');
    els.owlPreviewImg = $('owl-preview-img');
    els.statusBadge = $('status-badge');
    els.headerSubtitle = $('header-subtitle');
    els.btnHeaderScreensaver = $('btn-header-screensaver');
    els.btnHeaderMute = $('btn-header-mute');
    els.btnDnd = $('btn-dnd');
    els.btnDndLabel = $('btn-dnd-label');
    els.btnOpenOptions = $('btn-open-options');
    els.btnLangZh = $('btn-lang-zh');
    els.btnLangEn = $('btn-lang-en');
    els.popupLangSelect = $('popup-lang-select');

    els.sleepStrip = $('sleep-strip');
    els.sleepNextText = $('sleep-next-text');
    els.sleepMetaText = $('sleep-meta-text');
    els.btnEditSleep = $('btn-edit-sleep');
    els.toggleSleepEnabled = $('toggle-sleep-enabled');
    els.bedtimeActiveBar = $('bedtime-active-bar');
    els.bedtimeActiveMsg = $('bedtime-active-msg');
    els.btnBedtimeSleep = $('btn-bedtime-sleep');
    els.btnBedtimeSnooze = $('btn-bedtime-snooze');
    els.otherEventBar = $('other-event-bar');
    els.otherEventMsg = $('other-event-msg');
    els.btnEventPrimary = $('btn-event-primary');
    els.btnEventSecondary = $('btn-event-secondary');

    els.btnReorderPlatforms = $('btn-reorder-platforms');
    els.btnReorderLabel = $('btn-reorder-label');
    els.btnRefreshUsage = $('btn-refresh-usage');
    els.platformGrid = $('platform-grid');

    els.sliderOwlSize = $('slider-owl-size');
    els.owlSizeReadout = $('owl-size-readout');
    els.sizePresetBtns = Array.from(document.querySelectorAll('[data-size-preset]'));

    els.toggleOwlEnabled = $('toggle-owl-enabled');
    els.toggleEdgeAutoHide = $('toggle-edge-autohide');
    els.toggleAllSites = $('toggle-always-show'); // [桌面版] 沿用變數名，元素改成 alwaysShow 開關
    els.toggleVoiceAutosend = $('toggle-voice-autosend'); // [桌面版]
    els.allSitesDesc = $('all-sites-desc');
    els.btnResetBreak = $('btn-reset-break');
    els.btnTestFlight = $('btn-test-flight');
    els.btnDailySummary = $('btn-daily-summary');
    els.btnScreensaver = $('btn-screensaver');

    els.timerPresetBtns = Array.from(document.querySelectorAll('[data-timer-min]'));
    els.timerForm = $('timer-form');
    els.timerInput = $('timer-input');
    els.timerNote = $('timer-note');
    els.timerList = $('timer-list');
    els.toastBar = $('toast-bar');
  }

  async function init() {
    cacheElements();
    populateLangSelect();
    bindEvents();

    currentState = await loadState();
    renderAll();
    await syncAllSitesPermissionUi();

    // 1-second lightweight UI ticker for active timers
    tickTimerId = setInterval(() => {
      if (!currentState) return;
      const nowMs = Date.now();
      const hasTimers = Array.isArray(currentState.runtime?.timers) && currentState.runtime.timers.length > 0;
      if (hasTimers) renderTimers(currentState.runtime, nowMs, currentLang());
    }, 1000);

    window.addEventListener('unload', () => {
      if (tickTimerId) clearInterval(tickTimerId);
    });
  }

  document.addEventListener('DOMContentLoaded', init);
})();
