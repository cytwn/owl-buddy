/**
 * Claude 貓頭鷹桌面版：設定欄位補充（在 shared/storage-schema.js 之後載入）
 *
 * 上游的 sanitizeSettings 只認得擴充功能自己的欄位，會把桌面版新增的欄位丟掉；
 * popup／options 每次拿到狀態都會先 sanitize，所以這裡包一層，讓桌面版欄位原樣保留。
 * 不改 storage-schema.js 本體，方便日後對照上游。
 */
(function (root) {
  'use strict';

  const Shared = root.NightOwlShared;
  if (!Shared || typeof Shared.sanitizeSettings !== 'function') return;

  // 桌面版新增的布林設定與預設值（真正的預設值以貓頭鷹程式回傳為準，這裡只在拿不到時補位）
  const DESKTOP_BOOL_DEFAULTS = Object.freeze({
    alwaysShow: false,      // 其他程式在前面時也顯示
    voiceAutosend: false,   // 說完話自動送出
  });

  const upstreamSanitize = Shared.sanitizeSettings;
  const upstreamDefaults = Shared.createDefaultSettings;

  function pickDesktopFields(input, current) {
    const out = {};
    for (const [key, def] of Object.entries(DESKTOP_BOOL_DEFAULTS)) {
      if (input && typeof input === 'object' && input[key] !== undefined) out[key] = Boolean(input[key]);
      else if (current && typeof current === 'object' && current[key] !== undefined) out[key] = Boolean(current[key]);
      else out[key] = def;
    }
    return out;
  }

  function sanitizeSettings(input, current) {
    const base = upstreamSanitize(input, current);
    return Object.assign(base, pickDesktopFields(input, current));
  }

  function createDefaultSettings() {
    return Object.assign(upstreamDefaults(), DESKTOP_BOOL_DEFAULTS);
  }

  Shared.sanitizeSettings = sanitizeSettings;
  Shared.createDefaultSettings = createDefaultSettings;
  Shared.DESKTOP_BOOL_DEFAULTS = DESKTOP_BOOL_DEFAULTS;
})(typeof globalThis !== 'undefined' ? globalThis : self);
