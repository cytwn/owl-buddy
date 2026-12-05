/**
 * Claude 貓頭鷹桌面版：chrome.* 介面替身（desktop shim）
 *
 * 擴充功能的 popup／options／螢幕保護頁原封不動沿用，這支檔案必須在每一頁「最前面」載入，
 * 把頁面實際用到的 chrome API 改成呼叫貓頭鷹程式內建的本機 HTTP 伺服器（app/owl_web.py）。
 *
 * 頁面實際用到的 chrome.*（2026-12-05 對上游 grep 過）：
 *   runtime.sendMessage（GET_STATE／UPDATE_SETTINGS／TRIGGER_ACTION）、runtime.getURL、runtime.openOptionsPage
 *   storage.local.get／set、storage.onChanged.addListener
 *   tabs.create
 *   permissions.contains／request／remove、permissions.onAdded／onRemoved.addListener
 *
 * 權杖：伺服器每次啟動產生一組隨機權杖，放在網址 ?token=… 帶進來；這裡讀出後放在 X-Owl-Token 標頭。
 * 除錯：網址加 ?debug=1，console.error／warn 也會送回 /api/log（未攔截的例外一律送回）。
 */
(function (root) {
  'use strict';

  const params = new URLSearchParams(location.search);
  let token = params.get('token') || '';
  try {
    // 重新整理時網址可能還在，但保險起見同一視窗內記住權杖
    if (token) sessionStorage.setItem('owlToken', token);
    else token = sessionStorage.getItem('owlToken') || '';
  } catch (_err) {
    // sessionStorage 不可用時只靠網址
  }
  const DEBUG = params.get('debug') === '1';
  const ORIGIN = location.origin;

  // ---------------------------------------------------------------------------
  // 與伺服器溝通
  // ---------------------------------------------------------------------------
  async function api(path, body) {
    const init = {
      method: body === undefined ? 'GET' : 'POST',
      headers: { 'X-Owl-Token': token },
      cache: 'no-store',
      credentials: 'omit',
    };
    if (body !== undefined) {
      init.headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(body);
    }
    const res = await fetch(`${ORIGIN}/api/${path}`, init);
    let data = null;
    try {
      data = await res.json();
    } catch (_err) {
      data = null;
    }
    if (!res.ok) {
      const msg = (data && data.error) || `HTTP ${res.status}`;
      throw new Error(`[owl-shim] /api/${path} 失敗：${msg}`);
    }
    return data;
  }

  // 送錯誤回伺服器（不能再用 console.error，避免無窮迴圈）
  let logBudget = 200;
  function sendLog(level, args) {
    if (logBudget <= 0 || !token) return;
    logBudget -= 1;
    let text;
    try {
      text = Array.from(args).map((a) => {
        if (a instanceof Error) return `${a.name}: ${a.message}\n${a.stack || ''}`;
        if (typeof a === 'object') {
          try { return JSON.stringify(a); } catch (_e) { return String(a); }
        }
        return String(a);
      }).join(' ');
    } catch (_err) {
      text = '(無法序列化的訊息)';
    }
    const page = location.pathname;
    try {
      fetch(`${ORIGIN}/api/log`, {
        method: 'POST',
        headers: { 'X-Owl-Token': token, 'Content-Type': 'application/json' },
        body: JSON.stringify({ level, page, message: text.slice(0, 4000) }),
        keepalive: true,
        credentials: 'omit',
      }).catch(() => {});
    } catch (_err) {
      // 忽略
    }
  }

  root.addEventListener('error', (ev) => {
    sendLog('error', [`${ev.message} @ ${ev.filename}:${ev.lineno}:${ev.colno}`, ev.error || '']);
  });
  root.addEventListener('unhandledrejection', (ev) => {
    sendLog('error', ['unhandledrejection', ev.reason]);
  });
  if (DEBUG) {
    for (const level of ['error', 'warn']) {
      const orig = console[level].bind(console);
      console[level] = (...args) => {
        sendLog(level, args);
        orig(...args);
      };
    }
    root.addEventListener('load', () => {
      sendLog('info', [`loaded ${location.pathname} inner=${root.innerWidth}x${root.innerHeight} dpr=${root.devicePixelRatio}`]);
    });
  }

  // ---------------------------------------------------------------------------
  // 簡易事件物件（仿 chrome.events.Event）
  // ---------------------------------------------------------------------------
  function makeEvent(onFirstListener) {
    const listeners = new Set();
    return {
      addListener(fn) {
        if (typeof fn !== 'function') return;
        const first = listeners.size === 0;
        listeners.add(fn);
        if (first && onFirstListener) onFirstListener();
      },
      removeListener(fn) { listeners.delete(fn); },
      hasListener(fn) { return listeners.has(fn); },
      hasListeners() { return listeners.size > 0; },
      _dispatch(...args) {
        for (const fn of Array.from(listeners)) {
          try {
            const r = fn(...args);
            if (r && typeof r.catch === 'function') r.catch((err) => sendLog('error', ['listener', err]));
          } catch (err) {
            sendLog('error', ['listener', err]);
          }
        }
      },
    };
  }

  // ---------------------------------------------------------------------------
  // storage.onChanged：每 1 秒輪詢 /api/state，settings／usage／runtime 有變就觸發
  // ---------------------------------------------------------------------------
  const STATE_KEYS = ['settings', 'usage', 'runtime'];
  let lastSnapshot = null; // { settings: '…json…', usage: …, runtime: … }
  let pollTimer = null;

  function snapshotOf(state) {
    const snap = {};
    for (const k of STATE_KEYS) snap[k] = JSON.stringify(state && state[k] !== undefined ? state[k] : null);
    return snap;
  }

  async function pollOnce() {
    let state;
    try {
      state = await api('state');
    } catch (_err) {
      return; // 伺服器暫時沒回應（例如貓頭鷹正在重開），下一輪再試
    }
    const snap = snapshotOf(state);
    if (lastSnapshot) {
      const changes = {};
      let any = false;
      for (const k of STATE_KEYS) {
        if (snap[k] !== lastSnapshot[k]) {
          changes[k] = { oldValue: JSON.parse(lastSnapshot[k]), newValue: state[k] };
          any = true;
        }
      }
      lastSnapshot = snap;
      if (any) storageOnChanged._dispatch(changes, 'local');
    } else {
      lastSnapshot = snap;
    }
  }

  function schedulePoll() {
    if (pollTimer) return;
    const tick = async () => {
      await pollOnce();
      // 視窗在背景（最小化）時放慢，省電
      const delay = document.visibilityState === 'hidden' ? 5000 : 1000;
      pollTimer = setTimeout(tick, delay);
    };
    pollTimer = setTimeout(tick, 1000);
    // 先取一次基準，避免第一輪把「初始狀態」誤判成變化
    void pollOnce();
  }

  const storageOnChanged = makeEvent(schedulePoll);

  // ---------------------------------------------------------------------------
  // runtime.sendMessage：對應 service worker 的三種訊息
  // ---------------------------------------------------------------------------
  async function sendMessage(message) {
    if (!message || typeof message !== 'object') return { ok: false, error: 'invalid_message' };
    switch (message.type) {
      case 'GET_STATE':
        return api('state');
      case 'UPDATE_SETTINGS':
        return api('update_settings', { patch: message.patch || message.settings || {} });
      case 'TRIGGER_ACTION':
        return api('trigger_action', { action: String(message.action || ''), payload: message.payload || {} });
      default:
        return { ok: false, error: `Unhandled message type: ${String(message.type)}` };
    }
  }

  // ---------------------------------------------------------------------------
  // storage.local：桌面版沒有獨立儲存區，讀寫都轉給貓頭鷹程式
  // ---------------------------------------------------------------------------
  const storageLocal = {
    async get(keys) {
      const state = await api('state');
      const out = {};
      let wanted;
      if (keys === null || keys === undefined) wanted = STATE_KEYS;
      else if (typeof keys === 'string') wanted = [keys];
      else if (Array.isArray(keys)) wanted = keys;
      else wanted = Object.keys(keys);
      for (const k of wanted) {
        if (state && state[k] !== undefined) out[k] = state[k];
        else if (keys && typeof keys === 'object' && !Array.isArray(keys) && keys[k] !== undefined) out[k] = keys[k];
      }
      return out;
    },
    async set(items) {
      // 擴充功能只在 service worker 沒回應時才直接寫 settings；桌面版改成送 UPDATE_SETTINGS
      if (items && items.settings && typeof items.settings === 'object') {
        await api('update_settings', { patch: items.settings });
      }
    },
    async remove() { /* 桌面版不支援，略過 */ },
    async clear() { /* 桌面版請改用 reset_all_data 動作 */ },
  };

  // ---------------------------------------------------------------------------
  // 權限：桌面版一律視為已授權
  // ---------------------------------------------------------------------------
  const permissions = {
    async contains() { return true; },
    async request() { return true; },
    async remove() { return true; },
    async getAll() { return { permissions: [], origins: ['https://*/*', 'http://*/*'] }; },
    onAdded: makeEvent(),
    onRemoved: makeEvent(),
  };

  // ---------------------------------------------------------------------------
  // 組合 chrome 物件
  // ---------------------------------------------------------------------------
  const chromeShim = {
    runtime: {
      id: 'claude-owl-desktop',
      lastError: undefined,
      sendMessage,
      getURL(relPath) {
        const clean = String(relPath || '').replace(/^\/+/, '');
        return `${ORIGIN}/${clean}`;
      },
      openOptionsPage() {
        return api('trigger_action', { action: 'open_options', payload: {} }).then(() => undefined);
      },
      onMessage: makeEvent(),
    },
    storage: {
      local: storageLocal,
      onChanged: storageOnChanged,
    },
    tabs: {
      async create(opts) {
        const url = opts && opts.url ? String(opts.url) : '';
        await api('open', { url });
        return { id: -1, url };
      },
    },
    permissions,
  };

  root.chrome = chromeShim;
  root.NightOwlDesktop = Object.freeze({ isDesktop: true, debug: DEBUG, api });

  // popup 和 Chrome 工具列彈窗一樣：失去焦點就自己關（網址有 autoclose=1 才啟用）
  if (params.get('autoclose') === '1' && !DEBUG) {
    const loadedAt = Date.now();
    root.addEventListener('blur', () => {
      if (Date.now() - loadedAt < 800) return; // 剛開啟時 Windows 可能還在搶焦點
      setTimeout(() => {
        if (!document.hasFocus()) {
          try { root.close(); } catch (_err) { /* 忽略 */ }
        }
      }, 150);
    });
  }
})(typeof globalThis !== 'undefined' ? globalThis : self);
