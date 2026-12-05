(function (root) {
  'use strict';

  const STORAGE_KEYS = Object.freeze({
    SETTINGS: 'settings',
    USAGE: 'usage',
    RUNTIME: 'runtime',
  });

  const OWL_COLORS = Object.freeze(['navy', 'orange', 'red', 'gray']);

  const OWL_POSES = Object.freeze([
    '01_idle',
    '04_tired',
    '05_fly_up',
    '05_fly_down',
    '06_hoot',
    '07_sleep',
    '08_bedtime_v2',
    '09_blink',
    '10_energy_full',
    '13_alarm',
    '14_fly_glide',
    '15_fly_front',
    '16_fly_flare',
  ]);

  const OWL_SIZE = Object.freeze({
    MIN: 72,
    MAX: 260,
    DEFAULT: 130,
    STEP: 2,
    PRESETS: Object.freeze({
      SMALL: 96,
      STANDARD: 130,
      LARGE: 176,
      XLARGE: 220,
    }),
  });

  const PLATFORMS = Object.freeze({
    claude: Object.freeze({
      id: 'claude',
      name: 'Claude',
      shortLabel: 'CL',
      color: '#D97757',
      hosts: Object.freeze(['claude.ai']),
      url: 'https://claude.ai/',
    }),
    codex: Object.freeze({
      id: 'codex',
      name: 'GPT / Codex',
      shortLabel: 'CX',
      color: '#10A37F',
      hosts: Object.freeze(['chatgpt.com']),
      url: 'https://chatgpt.com/codex',
    }),
    gemini: Object.freeze({
      id: 'gemini',
      name: 'Gemini',
      shortLabel: 'GM',
      color: '#4285F4',
      hosts: Object.freeze(['gemini.google.com']),
      url: 'https://gemini.google.com/',
    }),
  });

  const PLATFORM_ORDER = Object.freeze(['codex', 'gemini', 'claude']);

  const AI_HOST_PATTERNS = Object.freeze([
    'https://claude.ai/*',
    'https://chatgpt.com/*',
    'https://gemini.google.com/*',
  ]);

  const TIMER_PRESETS = Object.freeze([
    Object.freeze({ minutes: 5, label: '5 分', defaultNote: '5 分鐘提醒' }),
    Object.freeze({ minutes: 15, label: '15 分', defaultNote: '15 分鐘提醒' }),
    Object.freeze({ minutes: 25, label: '25 分 🍅', defaultNote: '番茄鐘專注' }),
    Object.freeze({ minutes: 45, label: '45 分', defaultNote: '45 分鐘提醒' }),
  ]);

  const ALL_SITES_ORIGINS = Object.freeze(['https://*/*', 'http://*/*']);

  const CONTENT_SCRIPT_FILES = Object.freeze([
    'shared/i18n.js',
    'shared/constants.js',
    'shared/schedule-utils.js',
    'content/owl-flight.js',
    'content/adapters/claude.js',
    'content/adapters/codex.js',
    'content/adapters/gemini.js',
    'content/owl-screensaver.js',
    'content/owl-renderer.js',
    'content/owl-host.js',
  ]);

  const ALL_SITES_SCRIPT_ID = 'owl-all-sites';

  const ALARMS = Object.freeze({
    TICK: 'nightowl-tick',
    BEDTIME: 'nightowl-bedtime',
    BREAK: 'nightowl-break',
    TIMER_PREFIX: 'nightowl-timer-',
  });

  const THRESHOLDS = Object.freeze({
    WEEK_ORANGE: 40,
    WEEK_RED: 70,
    WEEK_HALO: 95,
    WEEK_ALERTS: Object.freeze([70, 95]),
    BATTERY_LOW: 10,
    IDLE_BREAK_SEC: 300,
    BREAK_SNOOZE_MIN: 10,
    BREAK_LATE_SEC: 120,
    RESET_FRESH_SEC: 600,
    MAX_TIMERS: 3,
    TIMER_LABEL_WINDOW_SEC: 600,
  });

  const MESSAGE_TYPES = Object.freeze({
    GET_STATE: 'GET_STATE',
    UPDATE_SETTINGS: 'UPDATE_SETTINGS',
    USAGE_REPORT: 'USAGE_REPORT',
    PING_ACTIVITY: 'PING_ACTIVITY',
    TRIGGER_ACTION: 'TRIGGER_ACTION',
    REQUEST_REFRESH: 'REQUEST_REFRESH',
    TRIGGER_FLIGHT_LOCAL: 'TRIGGER_FLIGHT_LOCAL',
    START_SCREENSAVER: 'START_SCREENSAVER',
    OFFSCREEN_PLAY_HOOT: 'OFFSCREEN_PLAY_HOOT',
  });

  const ACTIONS = Object.freeze({
    RESET_BREAK: 'reset_break',
    SNOOZE_BREAK: 'snooze_break',
    DISMISS_EVENT: 'dismiss_event',
    BEDTIME_SLEEP: 'bedtime_sleep',
    BEDTIME_SNOOZE: 'bedtime_snooze',
    TEST_BEDTIME: 'test_bedtime',
    TEST_FLIGHT: 'test_flight',
    START_SCREENSAVER: 'start_screensaver',
    CLOSE_SCREENSAVER: 'close_screensaver',
    SHOW_SUMMARY: 'show_summary',
    TOGGLE_DND: 'toggle_dnd',
    ADD_TIMER: 'add_timer',
    CANCEL_TIMER: 'cancel_timer',
    PLAY_HOOT: 'play_hoot',
    SYNC_ALL_SITES_SCRIPT: 'sync_all_sites_script',
    RESET_ALL_DATA: 'reset_all_data',
    REQUEST_REFRESH: 'request_refresh',
    OPEN_OPTIONS: 'open_options',
  });

  const QUALITY_LABELS = Object.freeze({
    exact_api: '實測',
    dom_sync: '頁面同步',
    unavailable: '待同步',
    manual: '桌面模式',
  });

  const constants = Object.freeze({
    STORAGE_KEYS,
    OWL_COLORS,
    OWL_POSES,
    OWL_SIZE,
    PLATFORMS,
    PLATFORM_ORDER,
    AI_HOST_PATTERNS,
    TIMER_PRESETS,
    ALL_SITES_ORIGINS,
    CONTENT_SCRIPT_FILES,
    ALL_SITES_SCRIPT_ID,
    ALARMS,
    THRESHOLDS,
    MESSAGE_TYPES,
    ACTIONS,
    QUALITY_LABELS,
  });

  root.NightOwlShared = root.NightOwlShared || {};
  root.NightOwlShared.constants = constants;
  Object.assign(root.NightOwlShared, constants);

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = constants;
  }
})(typeof globalThis !== 'undefined' ? globalThis : self);
