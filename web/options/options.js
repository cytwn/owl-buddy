(function () {
  'use strict';

  const Shared = globalThis.NightOwlShared || {};
  const I18n = globalThis.NightOwlI18n || {
    LANGUAGES: [{ code: 'zh-TW', name: '繁體中文', dir: 'ltr' }],
    normalizeLang: (code) => code || 'zh-TW',
    getLangMeta: () => ({ code: 'zh-TW', name: '繁體中文', dir: 'ltr' }),
    t: (_lang, key) => String(key),
    applyDom: () => {},
  };
  const ACTIONS = Shared.ACTIONS || {
    RESET_BREAK: 'reset_break',
    TEST_BEDTIME: 'test_bedtime',
    PLAY_HOOT: 'play_hoot',
    SYNC_ALL_SITES_SCRIPT: 'sync_all_sites_script',
    RESET_ALL_DATA: 'reset_all_data',
  };
  const MESSAGE_TYPES = Shared.MESSAGE_TYPES || {
    GET_STATE: 'GET_STATE',
    UPDATE_SETTINGS: 'UPDATE_SETTINGS',
    TRIGGER_ACTION: 'TRIGGER_ACTION',
  };
  const ALL_SITES_ORIGINS = Array.from(Shared.ALL_SITES_ORIGINS || ['https://*/*', 'http://*/*']);

  let currentState = null;
  let toastTimerId = null;
  let sizeSaveTimerId = null;
  let saveLabelTimerId = null;

  const els = {};

  function $(id) {
    return document.getElementById(id);
  }

  function getLang() {
    return I18n.normalizeLang(currentState?.settings?.language);
  }

  function t(lang, key, params) {
    return I18n.t(lang, key, params);
  }

  function populateLanguageSelect() {
    if (!els.optLangSelect) return;
    els.optLangSelect.textContent = '';
    for (const item of I18n.LANGUAGES || []) {
      const opt = document.createElement('option');
      opt.value = item.code;
      opt.textContent = item.name;
      els.optLangSelect.append(opt);
    }
  }

  function localizeSelectOptionTemplates(lang) {
    if (els.optSleepRepeat) {
      for (const opt of els.optSleepRepeat.options) {
        opt.textContent = t(lang, 'optEveryMin', { n: opt.value });
      }
    }
    if (els.optSleepSnooze) {
      for (const opt of els.optSleepSnooze.options) {
        opt.textContent = t(lang, 'optMinutesN', { n: opt.value });
      }
    }
    if (els.optSleepMaxSnoozes) {
      for (const opt of els.optSleepMaxSnoozes.options) {
        opt.textContent = Number(opt.value) < 0
          ? t(lang, 'optSnoozeUnlimited')
          : t(lang, 'optTimesN', { n: opt.value });
      }
    }
    if (els.optBreakInterval) {
      for (const opt of els.optBreakInterval.options) {
        opt.textContent = Number(opt.value) === 0
          ? t(lang, 'optBreakOff')
          : t(lang, 'optEveryMin', { n: opt.value });
      }
    }
  }

  function showToast(text, durationMs = 2600) {
    if (!els.optionsToast) return;
    els.optionsToast.textContent = text;
    els.optionsToast.hidden = false;
    if (toastTimerId) clearTimeout(toastTimerId);
    toastTimerId = setTimeout(() => {
      els.optionsToast.hidden = true;
    }, durationMs);
  }

  function flashSaved(key = 'optSaved') {
    if (!els.saveIndicatorText) return;
    els.saveIndicatorText.textContent = t(getLang(), key);
    if (saveLabelTimerId) clearTimeout(saveLabelTimerId);
    saveLabelTimerId = setTimeout(() => {
      els.saveIndicatorText.textContent = t(getLang(), 'optSaveDefault');
    }, 2400);
  }

  async function sendRuntimeMessage(message) {
    try {
      return await chrome.runtime.sendMessage(message);
    } catch (err) {
      console.warn('[NightOwl options] sendMessage failed:', err);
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

  async function updateSettings(patch, quiet = false) {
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
      if (!quiet) flashSaved();
      return res;
    }
    // Fallback direct storage write
    const latest = await loadState();
    const merged = Shared.sanitizeSettings ? Shared.sanitizeSettings(patch, latest.settings) : Object.assign({}, latest.settings, patch);
    await chrome.storage.local.set({ settings: merged });
    currentState = Object.assign({}, latest, { settings: merged });
    renderAll();
    if (!quiet) flashSaved();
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

  function getActiveSpriteColor(settings, usage, runtime) {
    const nowMs = Date.now();
    const activePlatform = Shared.resolveDisplayPlatform
      ? Shared.resolveDisplayPlatform('', settings, usage, runtime, nowMs)
      : 'claude';
    const snap = usage ? usage[activePlatform] : null;
    const weekPct = snap && Shared.getEffectiveWindowPct
      ? Shared.getEffectiveWindowPct(snap.sevenDay, nowMs)
      : null;
    const tier = Shared.getWeekColorTier ? Shared.getWeekColorTier(weekPct) : 'navy';
    return Shared.tierToSpriteColor ? Shared.tierToSpriteColor(tier) : 'navy';
  }

  function renderSleepSection(settings, lang) {
    const sleep = settings.sleep || {};
    els.optSleepEnabled.checked = Boolean(sleep.enabled);
    els.sleepFieldsWrap.classList.toggle('is-disabled', !sleep.enabled);

    els.optSleepBedtime.value = sleep.bedtime || '23:00';
    els.optSleepWeekendToggle.checked = Boolean(sleep.useWeekendSchedule);
    els.weekendBedtimeRow.hidden = !sleep.useWeekendSchedule;
    els.optSleepWeekendBedtime.value = sleep.weekendBedtime || '00:00';
    els.optSleepWaketime.value = sleep.wakeTime || '05:00';
    els.optSleepPreRemind.value = String(sleep.preRemindMin || 0);
    els.optSleepRepeat.value = String(sleep.repeatIntervalMin || 30);
    els.optSleepSnooze.value = String(sleep.snoozeMin || 15);
    els.optSleepMaxSnoozes.value = String(sleep.maxSnoozes !== undefined ? sleep.maxSnoozes : 2);

    // Real-time human-readable summary sentence
    if (!sleep.enabled) {
      els.sleepSummaryText.textContent = t(lang, 'optSleepSummaryOff');
      return;
    }

    const nowMs = Date.now();
    const nextEpoch = Shared.getNextBedtimeEpoch ? Shared.getNextBedtimeEpoch(nowMs, sleep) : null;
    const nextLabel = Shared.formatNextBedtimeLabel
      ? Shared.formatNextBedtimeLabel(nextEpoch, nowMs, lang)
      : (sleep.bedtime || '23:00');
    const repeatMin = sleep.repeatIntervalMin || 30;
    const snoozeMin = sleep.snoozeMin || 15;
    const maxSnoozes = Number(sleep.maxSnoozes);
    const maxSnoozeStr = maxSnoozes < 0
      ? t(lang, 'optSnoozeUnlimited')
      : (maxSnoozes === 0 ? t(lang, 'optSnoozeNone') : t(lang, 'optSnoozeMax', { n: maxSnoozes }));
    const preStr = Number(sleep.preRemindMin) > 0
      ? t(lang, 'optPreStr', { min: sleep.preRemindMin })
      : '';

    els.sleepSummaryText.textContent = t(lang, 'optSleepSummaryText', {
      next: nextLabel,
      pre: preStr,
      repeat: repeatMin,
      snooze: snoozeMin,
      max: maxSnoozeStr,
    });
  }

  function renderOwlPreview(sizePx, spriteColor = 'navy') {
    const clamped = Shared.clampOwlSize ? Shared.clampOwlSize(sizePx) : Math.max(72, Math.min(260, Number(sizePx) || 130));
    const scale = clamped / 130;

    els.optOwlSizeSlider.value = String(clamped);
    els.optOwlSizeNum.value = String(clamped);
    els.previewDimensionTag.textContent = `${clamped} × ${clamped} px`;

    els.previewOwlFigure.style.width = `${clamped}px`;
    els.previewOwlFigure.style.height = `${clamped}px`;

    // Scale mini badge & battery proportionally to match on-page renderer (2-letter CX / GM / CL)
    const badgeH = Math.max(17, Math.round(22 * scale));
    const badgeMinW = Math.max(24, Math.round(29 * scale));
    els.previewPlatBadge.style.minWidth = `${badgeMinW}px`;
    els.previewPlatBadge.style.width = 'auto';
    els.previewPlatBadge.style.height = `${badgeH}px`;
    els.previewPlatBadge.style.padding = `0 ${Math.max(4, Math.round(5 * scale))}px`;
    els.previewPlatBadge.style.fontSize = `${Math.max(8.5, Math.round(11 * scale))}px`;

    els.previewBatteryPill.style.fontSize = `${Math.max(9, Math.round(10.5 * scale))}px`;
    els.previewBatteryPill.style.padding = `${Math.max(1, Math.round(1 * scale))}px ${Math.max(4, Math.round(6 * scale))}px`;

    els.previewFootPill.style.fontSize = `${Math.max(9.5, Math.min(14, Math.round(11 * scale)))}px`;

    const imgUrl = chrome.runtime.getURL(`assets/owl/${spriteColor}/01_idle.webp`);
    if (els.previewOwlImg.dataset.src !== imgUrl) {
      els.previewOwlImg.dataset.src = imgUrl;
      els.previewOwlImg.src = imgUrl;
    }
    if (els.brandOwlImg.dataset.src !== imgUrl) {
      els.brandOwlImg.dataset.src = imgUrl;
      els.brandOwlImg.src = imgUrl;
    }

    for (const btn of els.presetBtns) {
      btn.classList.toggle('is-active', Number(btn.dataset.size) === clamped);
    }
  }

  function renderPlatformsSection(settings, lang) {
    els.optGeneralMode.value = settings.generalDisplayMode || 'auto';
    els.pinnedPlatformRow.hidden = settings.generalDisplayMode !== 'pinned';
    els.optPinnedPlatform.value = settings.pinnedPlatform || 'codex';

    // Platform Display Order list
    if (els.platformOrderList) {
      const order = (Array.isArray(settings.platformOrder) && settings.platformOrder.length === 3)
        ? settings.platformOrder
        : ['codex', 'gemini', 'claude'];
      const metaMap = Shared.PLATFORMS || {
        codex: { name: 'GPT / Codex', shortLabel: 'CX', color: '#10A37F' },
        gemini: { name: 'Gemini', shortLabel: 'GM', color: '#4285F4' },
        claude: { name: 'Claude', shortLabel: 'CL', color: '#D97757' },
      };
      els.platformOrderList.textContent = '';
      order.forEach((pid, idx) => {
        const meta = metaMap[pid] || { name: pid, shortLabel: pid[0].toUpperCase(), color: '#64748B' };
        const li = document.createElement('li');
        li.className = 'platform-order-item';

        const left = document.createElement('div');
        left.className = 'platform-order-left';
        const rank = document.createElement('span');
        rank.className = 'platform-order-rank';
        rank.textContent = `#${idx + 1}`;
        const badge = document.createElement('span');
        badge.className = 'platform-order-badge';
        badge.style.background = meta.color;
        badge.textContent = meta.shortLabel;
        const name = document.createElement('span');
        name.className = 'platform-order-name';
        name.textContent = meta.name;
        left.append(rank, badge, name);

        const btns = document.createElement('div');
        btns.className = 'platform-order-btns';
        const upBtn = document.createElement('button');
        upBtn.type = 'button';
        upBtn.className = 'order-step-btn';
        upBtn.dataset.orderPid = pid;
        upBtn.dataset.orderDir = '-1';
        upBtn.disabled = idx === 0;
        upBtn.textContent = t(lang, 'optMoveUp');

        const downBtn = document.createElement('button');
        downBtn.type = 'button';
        downBtn.className = 'order-step-btn';
        downBtn.dataset.orderPid = pid;
        downBtn.dataset.orderDir = '1';
        downBtn.disabled = idx === order.length - 1;
        downBtn.textContent = t(lang, 'optMoveDown');

        btns.append(upBtn, downBtn);
        li.append(left, btns);
        els.platformOrderList.append(li);
      });
    }

    // [桌面版] 「其他程式在前面時也顯示」（settings.alwaysShow）
    if (els.optAllSites) els.optAllSites.checked = Boolean(settings.alwaysShow);
    if (els.optAllSitesHelp) els.optAllSitesHelp.textContent = t(lang, 'desktopAlwaysShowDesc');

    // Hidden hosts list
    const hosts = Array.isArray(settings.hiddenHosts) ? settings.hiddenHosts : [];
    els.hiddenHostsList.textContent = '';
    els.hiddenHostsEmpty.hidden = hosts.length > 0;

    for (const host of hosts) {
      const li = document.createElement('li');
      li.className = 'hidden-host-chip';

      const nameSpan = document.createElement('span');
      nameSpan.textContent = host;

      const rmBtn = document.createElement('button');
      rmBtn.type = 'button';
      rmBtn.className = 'hidden-host-remove';
      rmBtn.dataset.host = host;
      rmBtn.textContent = t(lang, 'optRestoreHost');
      rmBtn.setAttribute('aria-label', t(lang, 'optRestoreHostAria', { host }));

      li.append(nameSpan, rmBtn);
      els.hiddenHostsList.append(li);
    }
  }

  function renderBreakAudioSection(settings) {
    els.optBreakInterval.value = String(settings.breakIntervalMin !== undefined ? settings.breakIntervalMin : 60);
    els.optSoundEnabled.checked = Boolean(settings.soundEnabled);
    const volPct = Math.round((Number(settings.soundVolume) || 0) * 100);
    els.optSoundVolume.value = String(volPct);
    els.optSoundVolumeReadout.textContent = `${volPct}%`;
    els.soundVolumeRow.style.opacity = settings.soundEnabled ? '1' : '0.55';
    if (els.optVoiceAutosend) els.optVoiceAutosend.checked = Boolean(settings.voiceAutosend); // [桌面版]
  }

  // [桌面版] 不需要網站權限；開關狀態直接對應 settings.alwaysShow
  async function syncAllSitesPermissionUi() {
    els.optAllSites.checked = Boolean(currentState?.settings?.alwaysShow);
    els.optAllSitesHelp.textContent = t(getLang(), 'desktopAlwaysShowDesc');
  }

  function renderAll() {
    if (!currentState) return;
    const { settings, usage, runtime } = currentState;
    const lang = I18n.normalizeLang(settings.language);
    const spriteColor = getActiveSpriteColor(settings, usage, runtime);

    I18n.applyDom(document, lang);
    document.title = t(lang, 'optionsPageTitle');
    localizeSelectOptionTemplates(lang);

    if (els.btnOptLangZh) els.btnOptLangZh.classList.toggle('is-active', lang === 'zh-TW');
    if (els.btnOptLangEn) els.btnOptLangEn.classList.toggle('is-active', lang === 'en');
    if (els.optLangSelect) els.optLangSelect.value = lang;

    renderSleepSection(settings, lang);
    renderOwlPreview(settings.owlSize, spriteColor);
    if (els.optEdgeAutoHide) {
      els.optEdgeAutoHide.checked = settings.edgeAutoHide !== false;
    }
    renderPlatformsSection(settings, lang);
    renderBreakAudioSection(settings);
  }

  function collectSleepPatch() {
    return {
      sleep: {
        enabled: els.optSleepEnabled.checked,
        bedtime: els.optSleepBedtime.value || '23:00',
        useWeekendSchedule: els.optSleepWeekendToggle.checked,
        weekendBedtime: els.optSleepWeekendBedtime.value || '00:00',
        wakeTime: els.optSleepWaketime.value || '05:00',
        preRemindMin: Number(els.optSleepPreRemind.value) || 0,
        repeatIntervalMin: Number(els.optSleepRepeat.value) || 30,
        snoozeMin: Number(els.optSleepSnooze.value) || 15,
        maxSnoozes: Number(els.optSleepMaxSnoozes.value),
      },
    };
  }

  function setupDialogLightDismissFallback(dialog) {
    if (!dialog || 'closedBy' in HTMLDialogElement.prototype) return;
    const isOutside = (e) => {
      const r = dialog.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    let pressedOutside = false;
    dialog.addEventListener('pointerdown', (e) => {
      pressedOutside = isOutside(e);
    });
    dialog.addEventListener('pointerup', (e) => {
      if (pressedOutside && isOutside(e)) {
        dialog.close('');
      }
    });
  }

  function setupSectionNavHighlight() {
    const navLinks = Array.from(document.querySelectorAll('.nav-link'));
    const sections = navLinks
      .map((link) => document.querySelector(link.getAttribute('href')))
      .filter(Boolean);

    if (!('IntersectionObserver' in window) || sections.length === 0) return;

    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (!entry.isIntersecting) continue;
          const id = `#${entry.target.id}`;
          for (const link of navLinks) {
            link.classList.toggle('is-active', link.getAttribute('href') === id);
          }
        }
      },
      { rootMargin: '-20% 0px -65% 0px', threshold: 0.01 }
    );

    for (const sec of sections) observer.observe(sec);
  }

  function bindEvents() {
    // Language switchers
    const switchLanguage = async (code) => {
      const norm = I18n.normalizeLang(code);
      await updateSettings({ language: norm });
      const meta = I18n.getLangMeta(norm);
      showToast(t(norm, 'langChangedToast', { name: meta.name }));
    };

    if (els.btnOptLangZh) {
      els.btnOptLangZh.addEventListener('click', () => switchLanguage('zh-TW'));
    }
    if (els.btnOptLangEn) {
      els.btnOptLangEn.addEventListener('click', () => switchLanguage('en'));
    }
    if (els.optLangSelect) {
      els.optLangSelect.addEventListener('change', (e) => {
        switchLanguage(e.currentTarget.value);
      });
    }

    // Section 1: Sleep schedule controls
    const sleepInputs = [
      els.optSleepEnabled,
      els.optSleepBedtime,
      els.optSleepWeekendToggle,
      els.optSleepWeekendBedtime,
      els.optSleepWaketime,
      els.optSleepPreRemind,
      els.optSleepRepeat,
      els.optSleepSnooze,
      els.optSleepMaxSnoozes,
    ];

    for (const input of sleepInputs) {
      input.addEventListener('change', async () => {
        await updateSettings(collectSleepPatch());
      });
    }

    if (els.btnOptScreensaver) {
      els.btnOptScreensaver.addEventListener('click', async () => {
        await triggerAction(ACTIONS.START_SCREENSAVER || 'start_screensaver');
        showToast(t(getLang(), 'optToastScreensaver'));
      });
    }

    els.btnPreviewBedtime.addEventListener('click', async () => {
      await triggerAction(ACTIONS.TEST_BEDTIME);
      showToast(t(getLang(), 'optToastPreviewBedtime'));
    });

    // Section 2: Owl size live preview & presets
    const handleLiveSize = (val) => {
      const clamped = Shared.clampOwlSize ? Shared.clampOwlSize(val) : Number(val);
      const color = currentState
        ? getActiveSpriteColor(currentState.settings, currentState.usage, currentState.runtime)
        : 'navy';
      renderOwlPreview(clamped, color);
      if (sizeSaveTimerId) clearTimeout(sizeSaveTimerId);
      sizeSaveTimerId = setTimeout(() => {
        updateSettings({ owlSize: clamped });
      }, 80);
    };

    els.optOwlSizeSlider.addEventListener('input', (e) => {
      handleLiveSize(e.currentTarget.value);
    });

    els.optOwlSizeSlider.addEventListener('change', async (e) => {
      if (sizeSaveTimerId) clearTimeout(sizeSaveTimerId);
      const clamped = Shared.clampOwlSize ? Shared.clampOwlSize(e.currentTarget.value) : Number(e.currentTarget.value);
      await updateSettings({ owlSize: clamped });
    });

    els.optOwlSizeNum.addEventListener('change', async (e) => {
      if (sizeSaveTimerId) clearTimeout(sizeSaveTimerId);
      const clamped = Shared.clampOwlSize ? Shared.clampOwlSize(e.currentTarget.value) : Number(e.currentTarget.value);
      await updateSettings({ owlSize: clamped });
    });

    for (const btn of els.presetBtns) {
      btn.addEventListener('click', async (e) => {
        if (sizeSaveTimerId) clearTimeout(sizeSaveTimerId);
        const sizeVal = Number(e.currentTarget.dataset.size);
        await updateSettings({ owlSize: sizeVal });
        showToast(t(getLang(), 'optToastSizeSet', { size: sizeVal }));
      });
    }

    els.btnResetSizePos.addEventListener('click', async () => {
      await updateSettings({ owlSize: 130, owlPos: null });
      showToast(t(getLang(), 'optToastResetSizePos'));
    });

    if (els.optEdgeAutoHide) {
      els.optEdgeAutoHide.addEventListener('change', async (e) => {
        const edgeAutoHide = e.currentTarget.checked;
        await updateSettings({ edgeAutoHide });
        showToast(t(getLang(), edgeAutoHide ? 'toastEdgeOn' : 'toastEdgeOff'));
      });
    }

    // Section 3: Platforms & Site rules
    if (els.platformOrderList) {
      els.platformOrderList.addEventListener('click', async (e) => {
        const btn = e.target.closest('[data-order-pid]');
        if (!btn) return;
        const pid = btn.dataset.orderPid;
        const dir = Number(btn.dataset.orderDir);
        const curOrder = Array.isArray(currentState?.settings?.platformOrder)
          ? currentState.settings.platformOrder.slice()
          : ['codex', 'gemini', 'claude'];
        const idx = curOrder.indexOf(pid);
        const nextIdx = idx + dir;
        if (idx >= 0 && nextIdx >= 0 && nextIdx < curOrder.length) {
          const tmp = curOrder[idx];
          curOrder[idx] = curOrder[nextIdx];
          curOrder[nextIdx] = tmp;
          await updateSettings({ platformOrder: curOrder });
          showToast(t(getLang(), 'optToastOrderUpdated'));
        }
      });
    }

    if (els.btnResetPlatformOrder) {
      els.btnResetPlatformOrder.addEventListener('click', async () => {
        await updateSettings({ platformOrder: ['codex', 'gemini', 'claude'] });
        showToast(t(getLang(), 'optToastOrderReset'));
      });
    }

    els.optGeneralMode.addEventListener('change', async (e) => {
      await updateSettings({ generalDisplayMode: e.currentTarget.value });
    });

    els.optPinnedPlatform.addEventListener('change', async (e) => {
      await updateSettings({ pinnedPlatform: e.currentTarget.value });
    });

    // [桌面版] 原「在所有 Chrome 網頁顯示」權限流程 → 「其他程式在前面時也顯示」（settings.alwaysShow）
    els.optAllSites.addEventListener('change', async (e) => {
      const alwaysShow = e.currentTarget.checked;
      await updateSettings({ alwaysShow });
      const lang = getLang();
      showToast(t(lang, alwaysShow ? 'desktopToastOn' : 'desktopToastOff', { name: t(lang, 'desktopAlwaysShow') }));
    });

    // [桌面版] 新增「說完話自動送出」（settings.voiceAutosend）
    if (els.optVoiceAutosend) {
      els.optVoiceAutosend.addEventListener('change', async (e) => {
        const voiceAutosend = e.currentTarget.checked;
        await updateSettings({ voiceAutosend });
        const lang = getLang();
        showToast(t(lang, voiceAutosend ? 'desktopToastOn' : 'desktopToastOff', { name: t(lang, 'desktopVoiceAutosend') }));
      });
    }

    els.hiddenHostsList.addEventListener('click', async (e) => {
      const rmBtn = e.target.closest('.hidden-host-remove');
      if (!rmBtn) return;
      const targetHost = rmBtn.dataset.host;
      if (!targetHost) return;
      const nextHosts = (currentState?.settings?.hiddenHosts || []).filter((h) => h !== targetHost);
      await updateSettings({ hiddenHosts: nextHosts });
      showToast(t(getLang(), 'optToastHostRestored', { host: targetHost }));
    });

    // Section 4: Break & Audio
    els.optBreakInterval.addEventListener('change', async (e) => {
      await updateSettings({ breakIntervalMin: Number(e.currentTarget.value) || 0 });
    });

    els.btnOptResetBreak.addEventListener('click', async () => {
      await triggerAction(ACTIONS.RESET_BREAK);
      showToast(t(getLang(), 'optToastBreakReset'));
    });

    els.optSoundEnabled.addEventListener('change', async (e) => {
      await updateSettings({ soundEnabled: e.currentTarget.checked });
    });

    els.optSoundVolume.addEventListener('input', (e) => {
      els.optSoundVolumeReadout.textContent = `${e.currentTarget.value}%`;
    });

    els.optSoundVolume.addEventListener('change', async (e) => {
      const vol = Number((Number(e.currentTarget.value) / 100).toFixed(2));
      await updateSettings({ soundVolume: vol });
    });

    els.btnTestHoot.addEventListener('click', async () => {
      await triggerAction(ACTIONS.PLAY_HOOT, { force: true });
      showToast(t(getLang(), 'optToastHootPlayed'));
    });

    // Section 5: Native <dialog> Reset Confirmation
    setupDialogLightDismissFallback(els.resetConfirmDialog);

    els.btnOpenResetDialog.addEventListener('click', () => {
      els.resetConfirmDialog.returnValue = '';
      els.resetConfirmDialog.showModal();
    });

    els.resetConfirmDialog.addEventListener('close', async () => {
      const choice = els.resetConfirmDialog.returnValue;
      els.resetConfirmDialog.returnValue = '';
      if (choice !== 'confirm') return;

      await triggerAction(ACTIONS.RESET_ALL_DATA);
      currentState = await loadState();
      renderAll();
      await syncAllSitesPermissionUi();
      showToast(t(getLang(), 'optToastDataReset'));
      flashSaved('optResetSaved');
    });

    // Keep synced when permissions or storage change in another tab/popup
    if (chrome.permissions?.onAdded) {
      chrome.permissions.onAdded.addListener(() => {
        syncAllSitesPermissionUi();
      });
    }
    if (chrome.permissions?.onRemoved) {
      chrome.permissions.onRemoved.addListener(() => {
        syncAllSitesPermissionUi();
      });
    }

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
    els.brandOwlImg = $('brand-owl-img');
    els.saveIndicatorText = $('save-indicator-text');
    els.optionsToast = $('options-toast');

    els.btnOptLangZh = $('btn-opt-lang-zh');
    els.btnOptLangEn = $('btn-opt-lang-en');
    els.optLangSelect = $('opt-lang-select');

    els.optSleepEnabled = $('opt-sleep-enabled');
    els.sleepSummaryText = $('sleep-summary-text');
    els.btnOptScreensaver = $('btn-opt-screensaver');
    els.btnPreviewBedtime = $('btn-preview-bedtime');
    els.sleepFieldsWrap = $('sleep-fields-wrap');
    els.optSleepBedtime = $('opt-sleep-bedtime');
    els.optSleepWeekendToggle = $('opt-sleep-weekend-toggle');
    els.weekendBedtimeRow = $('weekend-bedtime-row');
    els.optSleepWeekendBedtime = $('opt-sleep-weekend-bedtime');
    els.optSleepWaketime = $('opt-sleep-waketime');
    els.optSleepPreRemind = $('opt-sleep-preremind');
    els.optSleepRepeat = $('opt-sleep-repeat');
    els.optSleepSnooze = $('opt-sleep-snooze');
    els.optSleepMaxSnoozes = $('opt-sleep-max-snoozes');

    els.previewDimensionTag = $('preview-dimension-tag');
    els.previewOwlFigure = $('preview-owl-figure');
    els.previewOwlImg = $('preview-owl-img');
    els.previewPlatBadge = $('preview-plat-badge');
    els.previewBatteryPill = $('preview-battery-pill');
    els.previewFootPill = $('preview-foot-pill');
    els.optOwlSizeSlider = $('opt-owl-size-slider');
    els.optOwlSizeNum = $('opt-owl-size-num');
    els.presetBtns = Array.from(document.querySelectorAll('.preset-btn'));
    els.btnResetSizePos = $('btn-reset-size-pos');
    els.optEdgeAutoHide = $('opt-edge-autohide');

    els.platformOrderList = $('platform-order-list');
    els.btnResetPlatformOrder = $('btn-reset-platform-order');
    els.optGeneralMode = $('opt-general-mode');
    els.pinnedPlatformRow = $('pinned-platform-row');
    els.optPinnedPlatform = $('opt-pinned-platform');
    els.optAllSites = $('opt-always-show'); // [桌面版] 沿用變數名，元素改成 alwaysShow 開關
    els.optVoiceAutosend = $('opt-voice-autosend'); // [桌面版]
    els.optAllSitesHelp = $('opt-all-sites-help');
    els.hiddenHostsList = $('hidden-hosts-list');
    els.hiddenHostsEmpty = $('hidden-hosts-empty');

    els.optBreakInterval = $('opt-break-interval');
    els.btnOptResetBreak = $('btn-opt-reset-break');
    els.optSoundEnabled = $('opt-sound-enabled');
    els.soundVolumeRow = $('sound-volume-row');
    els.optSoundVolume = $('opt-sound-volume');
    els.optSoundVolumeReadout = $('opt-sound-volume-readout');
    els.btnTestHoot = $('btn-test-hoot');

    els.btnOpenResetDialog = $('btn-open-reset-dialog');
    els.resetConfirmDialog = $('reset-confirm-dialog');
  }

  async function init() {
    cacheElements();
    populateLanguageSelect();
    bindEvents();
    setupSectionNavHighlight();

    currentState = await loadState();
    renderAll();
    await syncAllSitesPermissionUi();
  }

  document.addEventListener('DOMContentLoaded', init);
})();
