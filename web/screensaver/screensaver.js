/**
 * NightOwl Standalone Multi-Monitor Fullscreen Screensaver Page.
 * Each connected display receives its own fullscreen window; closing or pressing Esc
 * on ANY monitor notifies the background service worker to dismiss ALL screensaver windows together.
 */
(function () {
  'use strict';

  const stage = document.getElementById('screensaver-stage');
  const api = globalThis.NightOwlScreensaver;
  const Shared = globalThis.NightOwlShared || {};
  const I18n = globalThis.NightOwlI18n || Shared.i18n || null;
  if (!stage || !api || !api.createScreensaverController) return;

  const params = new URLSearchParams(location.search);
  const sceneIdx = Math.max(0, Number.parseInt(params.get('scene') || '0', 10) || 0);
  const displayNum = Math.max(1, Number.parseInt(params.get('display') || '1', 10) || 1);
  const totalDisplays = Math.max(1, Number.parseInt(params.get('total') || '1', 10) || 1);

  let closing = false;
  async function closeAllDisplays() {
    if (closing) return;
    closing = true;
    try {
      if (typeof chrome !== 'undefined' && chrome.runtime && chrome.runtime.sendMessage) {
        await chrome.runtime.sendMessage({
          type: (Shared.MESSAGE_TYPES && Shared.MESSAGE_TYPES.TRIGGER_ACTION) || 'TRIGGER_ACTION',
          action: (Shared.ACTIONS && Shared.ACTIONS.CLOSE_SCREENSAVER) || 'close_screensaver',
        });
      }
    } catch (_err) {
      // Fall back to direct window close
    }
    try {
      window.close();
    } catch (_err) {
      // Ignore
    }
  }

  async function init() {
    let rawLang = 'zh-TW';
    try {
      if (typeof chrome !== 'undefined' && chrome.storage && chrome.storage.local) {
        const res = await chrome.storage.local.get(['settings']);
        if (res && res.settings && res.settings.language) {
          rawLang = res.settings.language;
        }
      }
    } catch (_err) {
      // Fall back to default zh-TW
    }

    const lang = I18n && I18n.normalizeLang ? I18n.normalizeLang(rawLang) : rawLang;
    if (document.documentElement) {
      document.documentElement.lang = lang;
      if (I18n && I18n.isRtl) {
        document.documentElement.dir = I18n.isRtl(lang) ? 'rtl' : 'ltr';
      }
    }
    if (I18n && I18n.t) {
      document.title = I18n.t(lang, 'screensaverPageTitle');
    }

    const displayBadge = totalDisplays > 1
      ? (I18n && I18n.t
        ? I18n.t(lang, 'ssMultiBadge', { num: displayNum, total: totalDisplays })
        : `螢幕 ${displayNum} / ${totalDisplays} · 多螢幕同步守護中（按 Esc 全部解除）`)
      : '';

    const ctrl = api.createScreensaverController(stage, {
      onClose: () => {
        void closeAllDisplays();
      },
    });

    ctrl.open(false, sceneIdx, {
      lang,
      displayBadge,
      isStandaloneWindow: true,
    });
  }

  void init();
})();
