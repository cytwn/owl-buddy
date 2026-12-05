/**
 * NightOwl Cinema-Grade Owl Screensaver
 * Four rotating art-directed nocturnal owl paintings with smooth Ken Burns camera drift,
 * live Canvas 2D atmospheric particle overlays (fireflies, golden stardust, snowfall, shooting stars),
 * and automatic upgrade slots for Gemini (Veo) looping MP4/WebM videos via assets/screensaver/videos.json.
 *
 * Strict MV3 CSP compliant: zero external requests, zero innerHTML, 100% offline.
 */
(function (root) {
  'use strict';

  const SCENES = [
    {
      id: 'moonlit',
      stem: 'scene-01-moonlit',
      shortKey: 'ssScene1Short',
      titleKey: 'ssScene1Title',
      subKey: 'ssScene1Sub',
      short: '月下守夜',
      title: '皎潔月下・枝頭守夜',
      subtitle: '滿月灑落古松枝頭，夜梟靜靜守護山谷星火',
      kbAnim: 'no-kb-moonlit',
    },
    {
      id: 'post',
      stem: 'scene-02-post',
      shortKey: 'ssScene2Short',
      titleKey: 'ssScene2Title',
      subKey: 'ssScene2Sub',
      short: '午夜送信',
      title: '午夜信使・展翅送信',
      subtitle: '雪白信使展翅銜著火漆封蠟信，越過月夜鐘樓與暖燈屋脊',
      kbAnim: 'no-kb-post',
    },
    {
      id: 'window',
      stem: 'scene-03-window',
      shortKey: 'ssScene3Short',
      titleKey: 'ssScene3Title',
      subKey: 'ssScene3Sub',
      short: '雪夜暖窗',
      title: '雪夜暖窗・書齋伴讀',
      subtitle: '拱形書窗外細雪紛飛，窗臺燭火與夜梟靜靜陪伴',
      kbAnim: 'no-kb-window',
    },
    {
      id: 'aurora',
      stem: 'scene-04-aurora',
      shortKey: 'ssScene4Short',
      titleKey: 'ssScene4Title',
      subKey: 'ssScene4Sub',
      short: '極光巡航',
      title: '星河極光・靜謐巡航',
      subtitle: '翠綠極光映照雪峰靜湖，振翅滑翔於靜謐北國夜空',
      kbAnim: 'no-kb-aurora',
    },
  ];

  const ROTATE_SEC = 22;
  const FONT_STACK = '"Microsoft JhengHei UI", "PingFang TC", "Noto Sans TC", system-ui, -apple-system, sans-serif';

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function clamp(v, lo, hi) {
    return v < lo ? lo : (v > hi ? hi : v);
  }

  function assetUrl(relPath) {
    if (typeof chrome !== 'undefined' && chrome.runtime && chrome.runtime.getURL) {
      return chrome.runtime.getURL(relPath);
    }
    if (typeof location !== 'undefined' && location.pathname && location.pathname.includes('/screensaver/')) {
      return `../${relPath}`;
    }
    return `/${relPath}`;
  }

  function seeded(seed) {
    let s = seed % 2147483647;
    if (s <= 0) s += 2147483646;
    return () => {
      s = (s * 16807) % 2147483647;
      return (s - 1) / 2147483646;
    };
  }

  const SCREENSAVER_CSS = `
    .no-screensaver {
      position: fixed;
      inset: 0;
      pointer-events: auto;
      z-index: 60;
      background: #050914;
      color: #f8fafc;
      overflow: hidden;
      opacity: 0;
      transition: opacity 0.45s cubic-bezier(0.22, 1, 0.36, 1);
      user-select: none;
      -webkit-user-select: none;
      font-family: ${FONT_STACK};
    }
    .no-screensaver.open {
      opacity: 1;
    }

    /* Full-bleed artwork slides with smooth 1.4s cross-fade */
    .no-ss-slides {
      position: absolute;
      inset: 0;
      overflow: hidden;
      cursor: pointer;
    }
    .no-ss-slide {
      position: absolute;
      inset: 0;
      opacity: 0;
      transition: opacity 1.45s cubic-bezier(0.32, 0, 0.24, 1);
      pointer-events: none;
      will-change: opacity;
    }
    .no-ss-slide.is-active {
      opacity: 1;
      z-index: 2;
    }
    .no-ss-media {
      position: absolute;
      inset: 0;
      width: 100%;
      height: 100%;
      object-fit: cover;
      object-position: center center;
      display: block;
      will-change: transform;
      transform: scale(1.03);
    }
    .no-ss-slide.is-active .no-ss-media.is-image {
      animation-duration: 24s;
      animation-timing-function: ease-in-out;
      animation-iteration-count: infinite;
      animation-direction: alternate;
    }
    .no-ss-slide.is-active .no-ss-media.no-kb-moonlit {
      animation-name: no-kb-moonlit;
    }
    .no-ss-slide.is-active .no-ss-media.no-kb-post {
      animation-name: no-kb-post;
    }
    .no-ss-slide.is-active .no-ss-media.no-kb-window {
      animation-name: no-kb-window;
    }
    .no-ss-slide.is-active .no-ss-media.no-kb-aurora {
      animation-name: no-kb-aurora;
    }

    @keyframes no-kb-moonlit {
      0%   { transform: scale(1.02) translate3d(0%, 0%, 0); }
      100% { transform: scale(1.095) translate3d(-1.4%, -0.8%, 0); }
    }
    @keyframes no-kb-post {
      0%   { transform: scale(1.04) translate3d(1.2%, 0.4%, 0); }
      100% { transform: scale(1.10) translate3d(-1.4%, -0.8%, 0); }
    }
    @keyframes no-kb-window {
      0%   { transform: scale(1.02) translate3d(-0.6%, 0.3%, 0); }
      100% { transform: scale(1.085) translate3d(0.8%, -0.6%, 0); }
    }
    @keyframes no-kb-aurora {
      0%   { transform: scale(1.03) translate3d(-1.0%, 0.5%, 0); }
      100% { transform: scale(1.095) translate3d(1.2%, -0.8%, 0); }
    }

    /* Live atmospheric particle canvas layered smoothly over artwork */
    .no-ss-fx-canvas {
      position: absolute;
      inset: 0;
      width: 100%;
      height: 100%;
      pointer-events: none;
      z-index: 4;
    }

    /* Subtle edge vignettes so upper-left clock & bottom dock read effortlessly */
    .no-ss-scrim {
      position: absolute;
      inset: 0;
      pointer-events: none;
      z-index: 5;
      background:
        radial-gradient(ellipse 42% 38% at 0% 0%, rgba(5, 9, 20, 0.56) 0%, rgba(5, 9, 20, 0) 100%),
        linear-gradient(to top, rgba(5, 9, 20, 0.42) 0%, rgba(5, 9, 20, 0) 20%);
    }

    /* Top-left Editorial Clock & Scene Caption */
    .no-ss-hud-top {
      position: absolute;
      top: 34px;
      left: 42px;
      pointer-events: none;
      z-index: 6;
      display: flex;
      flex-direction: column;
      gap: 6px;
      text-shadow: 0 3px 22px rgba(4, 8, 20, 0.78);
    }
    .no-ss-clock {
      font-size: clamp(46px, 5.4vw, 72px);
      font-weight: 200;
      letter-spacing: 0.04em;
      font-variant-numeric: tabular-nums;
      line-height: 1;
      color: rgba(248, 250, 252, 0.96);
    }
    .no-ss-date {
      font-size: 13.5px;
      font-weight: 500;
      letter-spacing: 0.08em;
      color: rgba(226, 232, 240, 0.88);
    }
    .no-ss-scene-caption {
      margin-top: 8px;
      display: inline-flex;
      flex-direction: column;
      gap: 3px;
      max-width: 360px;
    }
    .no-ss-scene-title-row {
      display: inline-flex;
      align-items: center;
      gap: 8px;
    }
    .no-ss-scene-title {
      font-size: 14px;
      font-weight: 700;
      letter-spacing: 0.06em;
      color: rgba(253, 230, 138, 0.96);
    }
    .no-ss-video-tag {
      display: none;
      padding: 1px 7px;
      border-radius: 999px;
      background: rgba(52, 211, 153, 0.22);
      border: 1px solid rgba(110, 231, 183, 0.45);
      color: #a7f3d0;
      font-size: 10px;
      font-weight: 700;
      letter-spacing: 0.04em;
    }
    .no-ss-video-tag.visible {
      display: inline-flex;
    }
    .no-ss-scene-sub {
      font-size: 12px;
      color: rgba(226, 232, 240, 0.8);
      line-height: 1.45;
    }
    .no-ss-progress-track {
      margin-top: 6px;
      width: 124px;
      height: 2px;
      border-radius: 999px;
      background: rgba(255, 255, 255, 0.18);
      overflow: hidden;
    }
    .no-ss-progress-bar {
      height: 100%;
      width: 0%;
      border-radius: 999px;
      background: linear-gradient(90deg, rgba(253, 230, 138, 0.6), rgba(253, 230, 138, 0.98));
    }
    .no-ss-display-badge {
      display: inline-flex;
      align-self: flex-start;
      margin-top: 6px;
      padding: 2px 10px;
      border-radius: 999px;
      background: rgba(15, 23, 42, 0.56);
      backdrop-filter: blur(8px);
      border: 1px solid rgba(253, 230, 138, 0.35);
      color: rgba(254, 243, 199, 0.94);
      font-size: 11px;
      font-weight: 600;
      letter-spacing: 0.04em;
    }

    /* Bottom Auto-Fading Floating Dock */
    .no-ss-dock {
      position: absolute;
      bottom: 24px;
      left: 50%;
      transform: translateX(-50%);
      display: flex;
      align-items: center;
      gap: 6px;
      padding: 6px 8px;
      border-radius: 999px;
      background: rgba(10, 16, 32, 0.64);
      backdrop-filter: blur(16px) saturate(1.35);
      -webkit-backdrop-filter: blur(16px) saturate(1.35);
      border: 1px solid rgba(255, 255, 255, 0.16);
      box-shadow: 0 12px 32px rgba(0, 0, 0, 0.45);
      z-index: 8;
      opacity: 0.94;
      transition: opacity 0.45s ease, background 0.2s ease;
    }
    .no-ss-dock.idle-dim {
      opacity: 0.32;
    }
    .no-ss-dock:hover {
      opacity: 1 !important;
      background: rgba(12, 20, 40, 0.84);
    }
    .no-ss-pill {
      border: 1px solid transparent;
      background: transparent;
      color: rgba(226, 232, 240, 0.86);
      border-radius: 999px;
      padding: 5px 11px;
      font-size: 12px;
      font-weight: 600;
      letter-spacing: 0.02em;
      cursor: pointer;
      white-space: nowrap;
      transition: background 0.16s ease, color 0.16s ease, border-color 0.16s ease;
    }
    .no-ss-pill:hover {
      background: rgba(255, 255, 255, 0.14);
      color: #ffffff;
    }
    .no-ss-pill.active {
      background: rgba(245, 184, 65, 0.24);
      border-color: rgba(253, 230, 138, 0.58);
      color: #fef3c7;
    }
    .no-ss-dock-sep {
      width: 1px;
      height: 16px;
      background: rgba(255, 255, 255, 0.18);
      margin: 0 2px;
    }
    .no-ss-pill.ghost {
      color: rgba(203, 213, 225, 0.82);
    }
    .no-ss-pill.exit {
      color: rgba(252, 165, 165, 0.94);
    }
    .no-ss-pill.exit:hover {
      background: rgba(239, 68, 68, 0.2);
      color: #fecaca;
    }

    @media (prefers-reduced-motion: reduce) {
      .no-ss-media.is-image {
        animation: none !important;
        transform: scale(1) !important;
      }
      .no-ss-slide {
        transition-duration: 0.2s !important;
      }
    }
  `;

  // ---------------------------------------------------------------------------
  // Live Ambient Atmospheric Particle Layer (Canvas 2D Overlay)
  // ---------------------------------------------------------------------------

  function createParticles() {
    const rand = seeded(20261204);
    const fireflies = [];
    for (let i = 0; i < 32; i++) {
      fireflies.push({
        bx: 0.06 + rand() * 0.88,
        by: 0.36 + rand() * 0.58,
        ax: 0.015 + rand() * 0.035,
        ay: 0.012 + rand() * 0.028,
        sp: 0.32 + rand() * 0.5,
        ph: rand() * Math.PI * 2,
        sz: 1.5 + rand() * 2.5,
      });
    }
    const snow = [];
    for (let i = 0; i < 90; i++) {
      const depth = 0.35 + rand() * 0.65;
      snow.push({
        x: rand(),
        y: rand(),
        depth,
        r: 1.0 + depth * 2.3,
        vy: 0.026 + depth * 0.052,
        vx: -0.008 - depth * 0.012,
        ph: rand() * Math.PI * 2,
        sp: 0.6 + rand() * 1.1,
      });
    }
    const stardust = [];
    for (let i = 0; i < 56; i++) {
      const depth = 0.3 + rand() * 0.7;
      stardust.push({
        x: rand(),
        y: rand(),
        depth,
        r: 1.0 + depth * 2.1,
        vx: 0.03 + depth * 0.055,
        vy: -0.006 + (rand() - 0.5) * 0.014,
        ph: rand() * Math.PI * 2,
        warm: rand() < 0.72,
      });
    }
    return { fireflies, snow, stardust };
  }

  function drawShootingStar(ctx, w, h, t, cycleSec, seedOffset) {
    const localT = (t + seedOffset) % cycleSec;
    const dur = 1.05;
    if (localT > dur) return;
    const p = localT / dur;
    const ep = 1 - Math.pow(1 - p, 2);
    const k = Math.floor((t + seedOffset) / cycleSec);
    const sx = w * (0.18 + ((k * 0.29) % 0.54));
    const sy = h * (0.06 + ((k * 0.11) % 0.16));
    const dx = w * 0.18;
    const dy = h * 0.095;
    const hx = sx + dx * ep;
    const hy = sy + dy * ep;
    const tailLen = 0.26 * Math.sin(p * Math.PI);
    const tx = hx - dx * tailLen;
    const ty = hy - dy * tailLen;
    const alpha = Math.sin(p * Math.PI) * 0.85;

    ctx.save();
    const grad = ctx.createLinearGradient(hx, hy, tx, ty);
    grad.addColorStop(0, `rgba(255, 252, 232, ${alpha})`);
    grad.addColorStop(0.4, `rgba(191, 219, 254, ${alpha * 0.45})`);
    grad.addColorStop(1, 'rgba(191, 219, 254, 0)');
    ctx.strokeStyle = grad;
    ctx.lineWidth = 2;
    ctx.lineCap = 'round';
    ctx.beginPath();
    ctx.moveTo(hx, hy);
    ctx.lineTo(tx, ty);
    ctx.stroke();
    ctx.fillStyle = `rgba(255, 255, 245, ${alpha})`;
    ctx.beginPath();
    ctx.arc(hx, hy, 2, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }

  function drawSceneFx(ctx, w, h, t, sceneIdx, pt) {
    ctx.clearRect(0, 0, w, h);

    if (sceneIdx === 0) {
      // Scene 0: Moonlit branch — drifting golden fireflies + occasional shooting star
      drawShootingStar(ctx, w, h, t, 9.5, 2.2);
      for (const f of pt.fireflies) {
        const fx = (f.bx + Math.sin(t * f.sp + f.ph) * f.ax) * w;
        const fy = (f.by + Math.cos(t * f.sp * 0.8 + f.ph) * f.ay) * h;
        const pulse = 0.22 + 0.78 * (0.5 + 0.5 * Math.sin(t * 1.9 + f.ph * 2));
        const g = ctx.createRadialGradient(fx, fy, 0, fx, fy, f.sz * 5.2);
        g.addColorStop(0, `rgba(254, 243, 199, ${pulse * 0.88})`);
        g.addColorStop(0.42, `rgba(245, 184, 65, ${pulse * 0.34})`);
        g.addColorStop(1, 'rgba(245, 184, 65, 0)');
        ctx.fillStyle = g;
        ctx.beginPath();
        ctx.arc(fx, fy, f.sz * 5.2, 0, Math.PI * 2);
        ctx.fill();
      }
      return;
    }

    if (sceneIdx === 1) {
      // Scene 1: Midnight Owl Post — glowing golden stardust drifting on the wind + shooting star
      drawShootingStar(ctx, w, h, t, 11.2, 4.5);
      for (const s of pt.stardust) {
        const fx = ((s.x + t * s.vx) % 1) * w;
        const fy = ((s.y + t * s.vy + 10) % 1) * h;
        const twinkle = 0.3 + 0.7 * (0.5 + 0.5 * Math.sin(t * 2.6 + s.ph));
        const g = ctx.createRadialGradient(fx, fy, 0, fx, fy, s.r * 3.8);
        if (s.warm) {
          g.addColorStop(0, `rgba(254, 243, 199, ${twinkle * 0.82})`);
          g.addColorStop(0.5, `rgba(245, 184, 65, ${twinkle * 0.28})`);
          g.addColorStop(1, 'rgba(245, 184, 65, 0)');
        } else {
          g.addColorStop(0, `rgba(224, 242, 254, ${twinkle * 0.65})`);
          g.addColorStop(1, 'rgba(147, 197, 253, 0)');
        }
        ctx.fillStyle = g;
        ctx.beginPath();
        ctx.arc(fx, fy, s.r * 3.8, 0, Math.PI * 2);
        ctx.fill();
      }
      return;
    }

    if (sceneIdx === 2) {
      // Scene 2: Snowy Study Window — gentle snow drifting on left window side + warm breathing candle glow on right
      const flicker = 0.85 + 0.15 * Math.sin(t * 5.8) + 0.08 * Math.sin(t * 11.3);
      const cx = w * 0.73;
      const cy = h * 0.72;
      const glow = ctx.createRadialGradient(cx, cy, 8, cx, cy, Math.min(w, h) * 0.34);
      glow.addColorStop(0, `rgba(255, 208, 120, ${0.18 * flicker})`);
      glow.addColorStop(0.5, `rgba(245, 158, 55, ${0.06 * flicker})`);
      glow.addColorStop(1, 'rgba(245, 158, 55, 0)');
      ctx.fillStyle = glow;
      ctx.fillRect(0, 0, w, h);

      ctx.save();
      for (const s of pt.snow) {
        const fx = ((s.x + t * s.vx + Math.sin(t * s.sp + s.ph) * 0.014 + 10) % 1) * w;
        const fy = ((s.y + t * s.vy) % 1) * h;
        // Concentrate snowfall softly over window pane region (left half)
        const paneFade = fx < w * 0.48 ? 0.82 : 0.18;
        ctx.globalAlpha = (0.22 + s.depth * 0.52) * paneFade;
        ctx.fillStyle = '#f1f5f9';
        ctx.beginPath();
        ctx.arc(fx, fy, s.r, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.restore();
      return;
    }

    // Scene 3: Aurora Starlight Flight — shimmering emerald/silver stardust + shooting star
    drawShootingStar(ctx, w, h, t, 10.0, 5.8);
    for (const s of pt.stardust) {
      const fx = ((s.x + t * s.vx * 0.45) % 1) * w;
      const fy = ((s.y + Math.sin(t * 0.8 + s.ph) * 0.012 + 10) % 1) * h;
      const twinkle = 0.25 + 0.75 * (0.5 + 0.5 * Math.sin(t * 2.1 + s.ph));
      const g = ctx.createRadialGradient(fx, fy, 0, fx, fy, s.r * 3.6);
      if (s.warm) {
        g.addColorStop(0, `rgba(167, 243, 208, ${twinkle * 0.72})`);
        g.addColorStop(0.5, `rgba(52, 211, 153, ${twinkle * 0.22})`);
        g.addColorStop(1, 'rgba(52, 211, 153, 0)');
      } else {
        g.addColorStop(0, `rgba(221, 214, 254, ${twinkle * 0.62})`);
        g.addColorStop(1, 'rgba(167, 139, 250, 0)');
      }
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.arc(fx, fy, s.r * 3.6, 0, Math.PI * 2);
      ctx.fill();
    }
  }

  // ---------------------------------------------------------------------------
  // Optional Video Manifest Loader (Zero 404 console errors)
  // ---------------------------------------------------------------------------

  let cachedVideoMap = null;
  async function loadVideoMap() {
    if (cachedVideoMap) return cachedVideoMap;
    try {
      const res = await fetch(assetUrl('assets/screensaver/videos.json'));
      if (res.ok) {
        const json = await res.json();
        if (json && json.videos && typeof json.videos === 'object') {
          cachedVideoMap = json.videos;
          return cachedVideoMap;
        }
      }
    } catch (_err) {
      // Fall back to illustrated paintings cleanly
    }
    cachedVideoMap = {};
    return cachedVideoMap;
  }

  // ---------------------------------------------------------------------------
  // Controller Factory
  // ---------------------------------------------------------------------------

  function createScreensaverController(stage, options = {}) {
    let overlay = null;
    let fxCanvas = null;
    let fxCtx = null;
    let rafId = null;
    let clockTimer = null;
    let keyHandler = null;
    let fsChangeHandler = null;
    let resizeHandler = null;
    let idleTimer = null;
    let savedHtmlOverflow = null;

    let currentIndex = 0;
    let sceneStartedAt = 0;
    let autoRotate = true;
    let particles = null;
    let styleInjected = false;

    function ensureStyles() {
      if (styleInjected) return;
      const rootNode = stage.getRootNode ? stage.getRootNode() : document;
      const target = (rootNode && rootNode.nodeType === 9)
        ? (rootNode.head || rootNode.body || rootNode.documentElement)
        : rootNode;
      if (target && target.appendChild) {
        const s = document.createElement('style');
        s.textContent = SCREENSAVER_CSS;
        target.appendChild(s);
      }
      styleInjected = true;
    }

    async function setFullscreenSafe(enable) {
      try {
        if (enable) {
          if (!document.fullscreenElement && document.documentElement.requestFullscreen) {
            await document.documentElement.requestFullscreen();
          }
        } else if (document.fullscreenElement && document.exitFullscreen) {
          await document.exitFullscreen();
        }
      } catch (_err) {
        // Keep full-viewport overlay cleanly if fullscreen is blocked
      }
    }

    function isOpen() {
      return Boolean(overlay);
    }

    function close() {
      if (rafId !== null) {
        cancelAnimationFrame(rafId);
        rafId = null;
      }
      if (clockTimer) {
        clearInterval(clockTimer);
        clockTimer = null;
      }
      if (idleTimer) {
        clearTimeout(idleTimer);
        idleTimer = null;
      }
      if (keyHandler) {
        window.removeEventListener('keydown', keyHandler, true);
        keyHandler = null;
      }
      if (fsChangeHandler) {
        document.removeEventListener('fullscreenchange', fsChangeHandler);
        fsChangeHandler = null;
      }
      if (resizeHandler) {
        window.removeEventListener('resize', resizeHandler);
        resizeHandler = null;
      }
      void setFullscreenSafe(false);
      if (savedHtmlOverflow !== null) {
        document.documentElement.style.overflow = savedHtmlOverflow;
        savedHtmlOverflow = null;
      }
      if (overlay) {
        overlay.classList.remove('open');
        overlay.remove();
        overlay = null;
        fxCanvas = null;
        fxCtx = null;
      }
      if (options.onClose) options.onClose();
    }

    function open(wantFullscreen = false, initialSceneIdx = 0, extraOpts = {}) {
      if (overlay) return;
      ensureStyles();
      if (!particles) particles = createParticles();

      const i18nApi = root.NightOwlI18n || (root.NightOwlShared && root.NightOwlShared.i18n) || null;
      const rawLang = (extraOpts && extraOpts.lang) || (options && options.lang) || 'zh-TW';
      const lang = (i18nApi && i18nApi.normalizeLang) ? i18nApi.normalizeLang(rawLang) : rawLang;
      const t = (key, params, fallback) => {
        if (i18nApi && i18nApi.t) return i18nApi.t(lang, key, params);
        return fallback !== undefined ? fallback : String(key);
      };

      const openedAt = performance.now();
      currentIndex = clamp(initialSceneIdx % SCENES.length, 0, SCENES.length - 1);
      sceneStartedAt = openedAt / 1000;
      autoRotate = true;

      overlay = el('div', 'no-screensaver');
      overlay.setAttribute('role', 'dialog');
      overlay.setAttribute('aria-label', t('screensaverPageTitle', null, 'NightOwl 貓頭鷹星空螢幕保護模式'));
      if (i18nApi && i18nApi.isRtl) {
        overlay.setAttribute('dir', i18nApi.isRtl(lang) ? 'rtl' : 'ltr');
      }

      // 1. Full-bleed artwork slides container
      const slidesWrap = el('div', 'no-ss-slides');
      const slideNodes = SCENES.map((sc, idx) => {
        const slide = el('div', `no-ss-slide${idx === currentIndex ? ' is-active' : ''}`);
        const img = document.createElement('img');
        img.className = `no-ss-media is-image ${sc.kbAnim}`;
        img.alt = t(sc.titleKey, null, sc.title);
        img.src = assetUrl(`assets/screensaver/${sc.stem}.webp`);
        img.decoding = 'async';
        slide.appendChild(img);
        slidesWrap.appendChild(slide);
        return { slide, img, video: null, hasVideo: false };
      });
      overlay.appendChild(slidesWrap);

      // 2. Live atmospheric particle canvas
      fxCanvas = document.createElement('canvas');
      fxCanvas.className = 'no-ss-fx-canvas';
      overlay.appendChild(fxCanvas);
      fxCtx = fxCanvas.getContext('2d');

      // 3. Subtle edge scrim
      overlay.appendChild(el('div', 'no-ss-scrim'));

      // 4. Top-left editorial HUD
      const hudTop = el('div', 'no-ss-hud-top');
      const clockEl = el('div', 'no-ss-clock');
      const dateEl = el('div', 'no-ss-date');
      const captionWrap = el('div', 'no-ss-scene-caption');
      const titleRow = el('div', 'no-ss-scene-title-row');
      const titleEl = el('div', 'no-ss-scene-title');
      const videoTag = el('span', 'no-ss-video-tag', t('ssVideoTag', null, 'AI 動畫短片'));
      titleRow.append(titleEl, videoTag);
      const subEl = el('div', 'no-ss-scene-sub');
      const progTrack = el('div', 'no-ss-progress-track');
      const progBar = el('div', 'no-ss-progress-bar');
      progTrack.appendChild(progBar);
      captionWrap.append(titleRow, subEl, progTrack);
      hudTop.append(clockEl, dateEl, captionWrap);
      if (extraOpts && extraOpts.displayBadge) {
        hudTop.appendChild(el('div', 'no-ss-display-badge', extraOpts.displayBadge));
      } else if (extraOpts && extraOpts.totalDisplays > 1) {
        hudTop.appendChild(el('div', 'no-ss-display-badge', t('ssMultiBadge', {
          num: extraOpts.displayNum || 1,
          total: extraOpts.totalDisplays,
        })));
      }
      overlay.appendChild(hudTop);

      // 5. Bottom floating scene switcher & controls dock
      const dock = el('div', 'no-ss-dock');
      dock.addEventListener('click', (e) => e.stopPropagation());

      const sceneBtns = SCENES.map((sc, idx) => {
        const btn = el('button', `no-ss-pill${idx === currentIndex ? ' active' : ''}`, t(sc.shortKey, null, sc.short));
        btn.type = 'button';
        btn.dataset.sceneIdx = String(idx);
        btn.addEventListener('click', (e) => {
          e.stopPropagation();
          switchToScene(idx, performance.now() / 1000);
        });
        dock.appendChild(btn);
        return btn;
      });

      dock.appendChild(el('span', 'no-ss-dock-sep'));

      const autoBtn = el('button', 'no-ss-pill ghost', t('ssAutoRotate', null, '自動輪播'));
      autoBtn.type = 'button';
      autoBtn.title = t('ssAutoRotateTitle', null, '切換自動輪播或鎖定目前畫面');
      autoBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        autoRotate = !autoRotate;
        autoBtn.textContent = autoRotate ? t('ssAutoRotate', null, '自動輪播') : t('ssLocked', null, '已鎖定此景');
        autoBtn.classList.toggle('active', !autoRotate);
        progTrack.style.opacity = autoRotate ? '1' : '0.25';
        sceneStartedAt = performance.now() / 1000;
      });
      dock.appendChild(autoBtn);

      const fsBtn = el(
        'button',
        'no-ss-pill ghost',
        document.fullscreenElement ? t('ssExitFullscreen', null, '退出全螢幕') : t('ssFullscreen', null, '全螢幕')
      );
      fsBtn.type = 'button';
      fsBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        void setFullscreenSafe(!document.fullscreenElement);
      });
      dock.appendChild(fsBtn);

      const exitBtn = el('button', 'no-ss-pill exit', t('ssExitEsc', null, '結束 (Esc)'));
      exitBtn.type = 'button';
      exitBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        close();
      });
      dock.appendChild(exitBtn);

      overlay.appendChild(dock);

      function syncSceneMeta() {
        const sc = SCENES[currentIndex];
        titleEl.textContent = t(sc.titleKey, null, sc.title);
        subEl.textContent = t(sc.subKey, null, sc.subtitle);
        videoTag.classList.toggle('visible', Boolean(slideNodes[currentIndex] && slideNodes[currentIndex].hasVideo));
        sceneBtns.forEach((b, idx) => b.classList.toggle('active', idx === currentIndex));
        slideNodes.forEach((node, idx) => {
          const active = idx === currentIndex;
          node.slide.classList.toggle('is-active', active);
          if (node.video) {
            if (active) {
              node.video.play().catch(() => {});
            } else {
              node.video.pause();
            }
          }
        });
      }

      function switchToScene(nextIdx, nowSec) {
        if (nextIdx === currentIndex) return;
        currentIndex = nextIdx;
        sceneStartedAt = nowSec;
        syncSceneMeta();
      }

      // Async upgrade: mount any user-provided Gemini Veo looping videos listed in videos.json
      void (async () => {
        const videoMap = await loadVideoMap();
        if (!overlay) return;
        for (let i = 0; i < SCENES.length; i++) {
          const fileName = videoMap[SCENES[i].stem];
          if (!fileName || typeof fileName !== 'string') continue;
          const vid = document.createElement('video');
          vid.className = 'no-ss-media';
          vid.src = assetUrl(`assets/screensaver/${fileName}`);
          vid.autoplay = true;
          vid.loop = true;
          vid.muted = true;
          vid.playsInline = true;
          vid.setAttribute('aria-hidden', 'true');
          vid.addEventListener('canplay', () => {
            if (!overlay) return;
            slideNodes[i].hasVideo = true;
            slideNodes[i].video = vid;
            if (!vid.parentNode) slideNodes[i].slide.appendChild(vid);
            slideNodes[i].img.style.opacity = '0';
            if (i === currentIndex) {
              vid.play().catch(() => {});
              videoTag.classList.add('visible');
            } else {
              vid.pause();
            }
          }, { once: true });
        }
      })();

      function updateClock() {
        const now = new Date();
        const hh = String(now.getHours()).padStart(2, '0');
        const mm = String(now.getMinutes()).padStart(2, '0');
        clockEl.textContent = `${hh}:${mm}`;
        const weekdays = (i18nApi && i18nApi.getWeekdays)
          ? i18nApi.getWeekdays(lang)
          : ['日', '一', '二', '三', '四', '五', '六'];
        const wd = weekdays[now.getDay()] || '';
        dateEl.textContent = (i18nApi && i18nApi.t)
          ? t('ssDateFmt', { month: now.getMonth() + 1, day: now.getDate(), weekday: wd })
          : `${now.getMonth() + 1} 月 ${now.getDate()} 日 週${wd}`;
      }

      function resizeCanvas() {
        if (!fxCanvas || !fxCtx) return;
        const dpr = Math.min(window.devicePixelRatio || 1, 2);
        const w = Math.max(320, window.innerWidth);
        const h = Math.max(240, window.innerHeight);
        fxCanvas.width = Math.round(w * dpr);
        fxCanvas.height = Math.round(h * dpr);
        fxCtx.setTransform(dpr, 0, 0, dpr, 0, 0);
      }

      function resetDockIdle() {
        dock.classList.remove('idle-dim');
        if (idleTimer) clearTimeout(idleTimer);
        idleTimer = setTimeout(() => {
          if (overlay) dock.classList.add('idle-dim');
        }, 3600);
      }

      overlay.addEventListener('mousemove', resetDockIdle);
      slidesWrap.addEventListener('click', () => {
        if (performance.now() - openedAt < 280) return;
        close();
      });

      fsChangeHandler = () => {
        fsBtn.textContent = document.fullscreenElement
          ? t('ssExitFullscreen', null, '退出全螢幕')
          : t('ssFullscreen', null, '全螢幕');
        resizeCanvas();
      };
      document.addEventListener('fullscreenchange', fsChangeHandler);

      resizeHandler = resizeCanvas;
      window.addEventListener('resize', resizeHandler);

      keyHandler = (e) => {
        if (e.key === 'Escape') {
          e.preventDefault();
          close();
        } else if (e.key === 'ArrowRight') {
          e.preventDefault();
          switchToScene((currentIndex + 1) % SCENES.length, performance.now() / 1000);
          resetDockIdle();
        } else if (e.key === 'ArrowLeft') {
          e.preventDefault();
          switchToScene((currentIndex + SCENES.length - 1) % SCENES.length, performance.now() / 1000);
          resetDockIdle();
        }
      };
      window.addEventListener('keydown', keyHandler, true);

      syncSceneMeta();
      updateClock();
      clockTimer = setInterval(updateClock, 1000);

      stage.appendChild(overlay);
      savedHtmlOverflow = document.documentElement.style.overflow;
      document.documentElement.style.overflow = 'hidden';
      resizeCanvas();
      resetDockIdle();

      requestAnimationFrame(() => {
        if (overlay) overlay.classList.add('open');
      });

      if (wantFullscreen) {
        void setFullscreenSafe(true);
      }

      const reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      const startSec = performance.now() / 1000;

      const step = (nowMs) => {
        if (!overlay || !fxCtx) return;
        const nowSec = nowMs / 1000;
        const animT = reduced ? 1.5 : (nowSec - startSec);
        const w = window.innerWidth;
        const h = window.innerHeight;

        if (autoRotate && !reduced) {
          const elapsed = nowSec - sceneStartedAt;
          progBar.style.width = `${clamp((elapsed / ROTATE_SEC) * 100, 0, 100).toFixed(1)}%`;
          if (elapsed >= ROTATE_SEC) {
            switchToScene((currentIndex + 1) % SCENES.length, nowSec);
          }
        } else {
          progBar.style.width = '100%';
        }

        if (!reduced) {
          drawSceneFx(fxCtx, w, h, animT, currentIndex, particles);
        } else {
          fxCtx.clearRect(0, 0, w, h);
        }

        rafId = requestAnimationFrame(step);
      };

      rafId = requestAnimationFrame(step);
    }

    return { open, close, isOpen };
  }

  root.NightOwlScreensaver = { createScreensaverController, SCENES };
})(typeof globalThis !== 'undefined' ? globalThis : self);
