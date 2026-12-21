/*
 * B站 AI 字幕 — content script.
 *
 * The page is a SPA: switching episodes / parts only changes location and swaps
 * video elements. We therefore derive a canonical video identity from
 * location on every tick, cancel the old part's job on change, and start a new
 * one for the new part. No page reload is ever needed.
 */
(() => {
  'use strict';
  if (window.__biliAiSubtitlesLoaded) return;
  window.__biliAiSubtitlesLoaded = true;

  const HOST_ID = 'bili-ai-subtitles-host';
  const DEFAULTS = Object.freeze({ autoStart: true, language: 'zh', fontScale: 100 });
  const ALLOWED_LANGUAGES = ['auto', 'zh', 'en', 'ja', 'ko'];
  const ACTIVE_STATES = ['queued', 'running'];
  const TICK_MS = 400;
  const POLL_MS = 600;

  const state = {
    settings: { ...DEFAULTS },
    videoKey: null,
    canonicalUrl: null,
    jobId: null,
    snapshot: null,
    cues: [],
    epoch: 0,
    pollTimer: null,
    pollFailures: 0,
    autoPending: false,
    stopped: false,
    attached: false,
    host: null,
    els: {},
    mainVideo: null,
    lastGeometryKey: '',
    lastPillText: '',
    lastPillTone: '',
    lastSubtitle: null,
    panelHtmlKey: '',
    cacheNotice: '',
  };

  // ------------------------------------------------------------------ helpers
  function sendMessage(message) {
    return new Promise((resolve) => {
      try {
        chrome.runtime.sendMessage(message, (response) => {
          const error = chrome.runtime.lastError;
          if (error) {
            resolve({
              ok: false,
              error: { code: 'extension_error', message: error.message || '扩展后台暂时不可用' },
            });
            return;
          }
          resolve(
            response || {
              ok: false,
              error: { code: 'extension_error', message: '扩展后台没有返回结果' },
            },
          );
        });
      } catch (err) {
        resolve({
          ok: false,
          error: { code: 'extension_error', message: err && err.message ? err.message : String(err) },
        });
      }
    });
  }

  async function api(action, payload = {}) {
    return sendMessage({ type: 'BILI_AI_API', action, payload });
  }

  function clock(seconds) {
    const s = Math.max(0, Math.floor(Number(seconds) || 0));
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    const r = s % 60;
    return h > 0
      ? `${h}:${String(m).padStart(2, '0')}:${String(r).padStart(2, '0')}`
      : `${String(m).padStart(2, '0')}:${String(r).padStart(2, '0')}`;
  }

  function activeJob() {
    return Boolean(state.snapshot && ACTIVE_STATES.includes(state.snapshot.state));
  }

  // ------------------------------------------------------------- video identity
  function parseVideoRef() {
    let url;
    try {
      url = new URL(window.location.href);
    } catch {
      return null;
    }
    if (!/(^|\.)bilibili\.com$/i.test(url.hostname)) return null;
    if (!/^\/video\//.test(url.pathname)) return null;
    const match = url.pathname.match(/\/video\/(BV[0-9A-Za-z]{10}|av\d+)/i);
    if (!match) return null;
    let id = match[1];
    if (/^av\d+$/i.test(id)) id = 'av' + id.slice(2);
    const rawPage = Number(url.searchParams.get('p') || '1');
    const page = Number.isFinite(rawPage) && rawPage >= 1 ? Math.floor(rawPage) : 1;
    return {
      key: `${id}:p${page}`,
      url: `https://www.bilibili.com/video/${id}/?p=${page}`,
      id,
      page,
    };
  }

  function findMainVideo() {
    let best = null;
    let bestArea = 0;
    for (const video of document.querySelectorAll('video')) {
      const rect = video.getBoundingClientRect();
      if (rect.width < 180 || rect.height < 100) continue;
      if (rect.right <= 0 || rect.bottom <= 0 || rect.left >= window.innerWidth || rect.top >= window.innerHeight) continue;
      let style;
      try {
        style = window.getComputedStyle(video);
      } catch {
        continue;
      }
      if (style.display === 'none' || style.visibility === 'hidden' || Number(style.opacity) === 0) continue;
      const area = rect.width * rect.height;
      if (area > bestArea) {
        bestArea = area;
        best = video;
      }
    }
    return best;
  }

  // -------------------------------------------------------------------- shadow UI
  const SHADOW_CSS = `
    :host { all: initial; }
    *, *::before, *::after { box-sizing: border-box; }
    #layer { position: absolute; inset: 0; overflow: hidden; pointer-events: none;
      font-family: "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", "Segoe UI", sans-serif; }
    #subtitle-wrap { position: absolute; display: none; justify-content: center; pointer-events: none;
      transform: translateY(-100%); z-index: 2; }
    #subtitle-wrap.visible { display: flex; }
    #subtitle { display: inline-block; max-width: 90%; padding: .22em .58em .28em; border-radius: .34em;
      color: #fff; background: rgba(0, 0, 0, .56); text-align: center; font-weight: 700; line-height: 1.36;
      letter-spacing: .015em; white-space: pre-wrap; overflow-wrap: anywhere;
      text-shadow: 0 .06em .1em rgba(0,0,0,.98), 0 0 .1em rgba(0,0,0,.95), 0 0 .28em rgba(0,0,0,.72);
      -webkit-font-smoothing: antialiased; }
    #pill { position: absolute; display: flex; gap: 6px; align-items: center; pointer-events: auto; z-index: 5; }
    #pill-btn { display: inline-flex; align-items: center; gap: 6px; margin: 0; padding: 6px 11px 6px 9px;
      border: 1px solid rgba(255,255,255,.24); border-radius: 999px; background: rgba(17, 20, 28, .80);
      color: #fff; font: 600 12px/18px "Microsoft YaHei", "Segoe UI", sans-serif; cursor: pointer;
      box-shadow: 0 2px 10px rgba(0,0,0,.28); backdrop-filter: blur(8px); -webkit-backdrop-filter: blur(8px);
      white-space: nowrap; user-select: none; transition: background .15s ease, transform .15s ease; }
    #pill-btn:hover { background: rgba(28, 34, 48, .94); }
    #pill-btn:active { transform: scale(.97); }
    #dot { width: 8px; height: 8px; flex: none; border-radius: 50%; background: #97a2b4; }
    #pill[data-tone="ok"] #dot { background: #4ade80; }
    #pill[data-tone="busy"] #dot { background: #7dd3fc; animation: bili-ai-pulse 1.15s ease-in-out infinite; }
    #pill[data-tone="warn"] #dot { background: #fbbf24; }
    #pill[data-tone="error"] #dot { background: #fb7185; }
    @keyframes bili-ai-pulse { 0%,100% { opacity: 1; transform: scale(1); } 50% { opacity: .4; transform: scale(.82); } }
    #panel { position: absolute; display: none; width: 292px; max-width: calc(100% - 16px); padding: 12px 12px 10px;
      border: 1px solid rgba(255,255,255,.13); border-radius: 12px; background: rgba(24, 27, 36, .96);
      color: #f3f5f8; box-shadow: 0 10px 34px rgba(0,0,0,.42); pointer-events: auto; z-index: 6;
      backdrop-filter: blur(14px); -webkit-backdrop-filter: blur(14px);
      font: 13px/1.5 "Microsoft YaHei", "Segoe UI", sans-serif; }
    #panel.open { display: block; }
    .head { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 6px; }
    .title { font-size: 13px; font-weight: 700; color: #fff; letter-spacing: .02em; }
    .tag { display: inline-block; margin-left: 6px; padding: 1px 6px; border-radius: 5px; font-size: 10px; font-weight: 600;
      color: #a5f3fc; background: rgba(34, 211, 238, .12); vertical-align: 1px; }
    #close { margin: 0; border: 0; background: transparent; color: #9ca3af; cursor: pointer; font-size: 18px; line-height: 1;
      padding: 0 2px; border-radius: 4px; }
    #close:hover { color: #fff; }
    #panel-msg { color: #e5e7eb; overflow-wrap: anywhere; }
    #progress { margin: 9px 0 2px; height: 4px; border-radius: 4px; overflow: hidden; background: rgba(255,255,255,.12); }
    #progress.hidden { display: none; }
    #progress-bar { width: 0%; height: 100%; border-radius: 4px; background: linear-gradient(90deg,#38bdf8,#22d3ee); transition: width .35s linear; }
    #panel-hint { margin-top: 7px; color: #fcd34d; font-size: 12px; line-height: 1.5; overflow-wrap: anywhere; }
    #panel-hint:empty { display: none; }
    #panel-meta { margin-top: 6px; color: #9ca3af; font-size: 11px; }
    .cache-notice { margin-top: 7px; color: #86efac; font-size: 11px; line-height: 1.5; overflow-wrap: anywhere; }
    .cache-notice[hidden] { display: none; }
    .actions { display: flex; gap: 8px; margin-top: 10px; }
    .actions button { flex: 1 1 0; min-height: 30px; padding: 5px 8px; border-radius: 7px; cursor: pointer;
      font: 600 12px/18px "Microsoft YaHei", "Segoe UI", sans-serif; transition: filter .15s ease; }
    .actions button:hover { filter: brightness(1.15); }
    .primary { border: 0; background: #0ea5e9; color: #fff; }
    .primary[data-action="cancel"] { background: #3f4655; }
    .secondary { border: 1px solid rgba(255,255,255,.18); background: transparent; color: #e5e7eb; }
    .note { margin-top: 8px; color: #6b7280; font-size: 10px; line-height: 1.45; }
  `;

  function createUi() {
    if (state.attached && state.host && state.host.isConnected) return;
    const previous = document.getElementById(HOST_ID);
    if (previous) previous.remove();
    const host = document.createElement('div');
    host.id = HOST_ID;
    host.style.cssText =
      'all: initial !important; position: fixed !important; left: 0 !important; top: 0 !important; ' +
      'width: 100% !important; height: 100% !important; margin: 0 !important; padding: 0 !important; ' +
      'border: 0 !important; pointer-events: none !important; z-index: 2147483646 !important; display: none;';
    const shadow = host.attachShadow({ mode: 'open' });
    shadow.innerHTML = `
      <style>${SHADOW_CSS}</style>
      <div id="layer">
        <div id="subtitle-wrap" aria-live="off"><div id="subtitle"></div></div>
        <div id="pill" data-tone="idle">
          <button id="pill-btn" type="button" title="B站 AI 字幕（本地识别）"><span id="dot"></span><span id="pill-text">AI 字幕</span></button>
        </div>
        <div id="panel" role="dialog" aria-label="B站 AI 字幕">
          <div class="head"><div class="title">B站 AI 字幕 <span class="tag">本地</span></div><button id="close" type="button" aria-label="关闭">×</button></div>
          <div id="panel-msg">准备就绪</div>
          <div id="progress" class="hidden"><div id="progress-bar"></div></div>
          <div id="panel-meta"></div>
          <div id="panel-hint"></div>
          <div class="actions"><button id="primary" class="primary" type="button">开始生成</button><button id="options" class="secondary" type="button">设置</button><button id="clear-cache" class="secondary" type="button" title="清除全部本地字幕缓存">清除缓存</button></div>
          <div id="cache-notice" class="cache-notice" hidden></div>
          <div class="note">只在本机识别音轨，不上传音频。切换分P或视频会自动开始，无需刷新。</div>
        </div>
      </div>`;
    const $ = (selector) => shadow.querySelector(selector);
    state.els = {
      layer: $('#layer'),
      subtitleWrap: $('#subtitle-wrap'),
      subtitle: $('#subtitle'),
      pill: $('#pill'),
      pillBtn: $('#pill-btn'),
      pillText: $('#pill-text'),
      panel: $('#panel'),
      panelMsg: $('#panel-msg'),
      progress: $('#progress'),
      progressBar: $('#progress-bar'),
      panelHint: $('#panel-hint'),
      panelMeta: $('#panel-meta'),
      primary: $('#primary'),
      close: $('#close'),
      options: $('#options'),
      clearCache: $('#clear-cache'),
      cacheNotice: $('#cache-notice'),
    };
    const { els } = state;
    els.pillBtn.addEventListener('click', (event) => {
      event.preventDefault();
      event.stopPropagation();
      state.panelOpen = !state.panelOpen;
      renderUi(true);
    });
    els.close.addEventListener('click', (event) => {
      event.stopPropagation();
      state.panelOpen = false;
      renderUi(true);
    });
    els.options.addEventListener('click', (event) => {
      event.stopPropagation();
      sendMessage({ type: 'BILI_AI_OPEN_OPTIONS' });
    });
    els.clearCache.addEventListener('click', async (event) => {
      event.stopPropagation();
      if (!window.confirm('清除全部本地字幕缓存？当前已经显示的字幕不受影响，但下次打开视频需要重新识别。')) return;
      els.clearCache.disabled = true;
      const response = await api('clearCache');
      els.clearCache.disabled = false;
      if (!response.ok) {
        state.cacheNotice = `清除缓存失败：${(response.error && response.error.message) || '未知错误'}`;
        renderUi(true);
        return;
      }
      const cleared = response.data || {};
      const removed = Number(cleared.removed) || 0;
      const megabytes = Math.max(0, Number(cleared.freedBytes) || 0) / (1024 * 1024);
      state.cacheNotice = removed > 0
        ? `已清除 ${removed} 个字幕缓存文件（${megabytes < 0.01 ? '<0.01' : megabytes.toFixed(2)} MB）。当前显示的字幕仍可用，下次打开视频会重新识别。`
        : '没有可清除的字幕缓存。';
      renderUi(true);
      window.setTimeout(() => {
        state.cacheNotice = '';
        renderUi(true);
      }, 8000);
    });
    els.primary.addEventListener('click', (event) => {
      event.stopPropagation();
      const action = els.primary.dataset.action || 'start';
      if (action === 'cancel') {
        void stopGeneration();
      } else {
        void startGeneration({ force: action === 'restart' });
      }
    });
    els.panel.addEventListener('click', (event) => event.stopPropagation());
    els.panel.addEventListener('pointerdown', (event) => event.stopPropagation());
    document.addEventListener(
      'click',
      () => {
        if (state.panelOpen) {
          state.panelOpen = false;
          renderUi(true);
        }
      },
      true,
    );
    state.host = host;
    state.attached = true;
    state.lastGeometryKey = '';
    state.lastPillText = '';
    state.lastSubtitle = null;
    state.panelHtmlKey = '';
    state.panelOpen = false;
    document.body.appendChild(host);
  }

  function hostParent() {
    const fs = document.fullscreenElement;
    if (fs && fs.tagName !== 'VIDEO') {
      return { parent: fs, nativeVideoFullscreen: false };
    }
    return { parent: document.body, nativeVideoFullscreen: Boolean(fs && fs.tagName === 'VIDEO') };
  }

  function ensureHostParent() {
    if (!state.host) return;
    const target = hostParent();
    state.nativeVideoFullscreen = target.nativeVideoFullscreen;
    if (!target.nativeVideoFullscreen && state.host.parentNode !== target.parent) {
      target.parent.appendChild(state.host);
    }
  }

  // --------------------------------------------------------------- generation flow
  function setLocalError(error) {
    const clean = {
      code: (error && error.code) || 'unknown',
      message: (error && error.message) || '生成字幕失败',
      hint: (error && error.hint) || '',
    };
    state.jobId = null;
    state.cues = [];
    state.snapshot = {
      state: 'error',
      stage: 'error',
      progress: 0,
      message: clean.message,
      cues: [],
      error: clean,
      transcribedUntil: 0,
      duration: 0,
    };
    renderUi();
  }

  function applySnapshot(snapshot) {
    if (!snapshot || typeof snapshot !== 'object') return;
    state.snapshot = snapshot;
    state.jobId = snapshot.id || state.jobId;
    state.cues = Array.isArray(snapshot.cues) ? snapshot.cues : [];
    state.pollFailures = 0;
    state.stopped = false;
    renderUi();
  }

  function schedulePoll(jobId, epoch, delay = POLL_MS) {
    clearTimeout(state.pollTimer);
    state.pollTimer = setTimeout(async () => {
      if (epoch !== state.epoch || jobId !== state.jobId) return;
      const response = await api('getJob', { jobId });
      if (epoch !== state.epoch || jobId !== state.jobId) return;
      if (!response.ok) {
        const code = response.error && response.error.code;
        state.pollFailures += 1;
        if (code !== 'http_404' && state.pollFailures < 4) {
          schedulePoll(jobId, epoch, 900);
          return;
        }
        setLocalError({
          code: code || 'poll_failed',
          message: code === 'http_404' ? '字幕任务不存在（本地服务可能重启过）' : '本地字幕服务连接中断',
          hint: '请确认后端窗口仍在运行，然后点“重试”。',
        });
        return;
      }
      const snapshot = response.data;
      applySnapshot(snapshot);
      if (ACTIVE_STATES.includes(snapshot.state)) schedulePoll(jobId, epoch);
    }, delay);
  }

  async function startGeneration({ force = false } = {}) {
    if (!state.videoKey || !state.canonicalUrl) return;
    if (activeJob()) return;
    const epoch = ++state.epoch;
    clearTimeout(state.pollTimer);
    state.jobId = null;
    state.cues = [];
    state.autoPending = false;
    state.stopped = false;
    state.snapshot = {
      state: 'queued',
      stage: 'starting',
      progress: 0,
      message: '正在连接本地字幕服务…',
      cues: [],
      transcribedUntil: 0,
      duration: 0,
    };
    renderUi();
    const response = await api('createJob', {
      url: state.canonicalUrl,
      language: state.settings.language,
      force: Boolean(force),
    });
    if (epoch !== state.epoch) return;
    if (!response.ok) {
      const error = response.error || {};
      let hint = '';
      if (error.code === 'backend_unreachable' || error.code === 'timeout') {
        hint = '请先双击运行项目目录里的 start-backend.bat，等窗口显示 Application startup complete，再点“重试”。';
      }
      setLocalError({
        code: error.code || 'create_failed',
        message: error.message || '无法创建字幕任务',
        hint: hint || error.hint || '',
      });
      return;
    }
    const snapshot = response.data;
    applySnapshot(snapshot);
    if (ACTIVE_STATES.includes(snapshot.state)) schedulePoll(snapshot.id, epoch, 320);
  }

  async function cancelJobQuietly(jobId) {
    if (!jobId) return;
    try {
      await api('cancelJob', { jobId });
    } catch {
      // The backend may already have finished or been restarted.
    }
  }

  async function stopGeneration() {
    const oldId = state.jobId;
    const wasActive = activeJob();
    ++state.epoch;
    clearTimeout(state.pollTimer);
    state.autoPending = false;
    state.stopped = true;
    state.jobId = null;
    state.snapshot = null;
    state.cues = [];
    if (wasActive && oldId) await cancelJobQuietly(oldId);
    renderUi();
  }

  function switchVideo(ref) {
    const oldId = state.jobId;
    const wasActive = activeJob();
    ++state.epoch;
    clearTimeout(state.pollTimer);
    if (wasActive && oldId) void cancelJobQuietly(oldId);
    state.videoKey = ref.key;
    state.canonicalUrl = ref.url;
    state.jobId = null;
    state.snapshot = null;
    state.cues = [];
    state.autoPending = true;
    state.stopped = false;
    state.pollFailures = 0;
    state.lastGeometryKey = '';
    state.lastSubtitle = null;
    renderUi();
  }

  function leaveVideo() {
    if (state.videoKey === null && !state.jobId) return;
    const oldId = state.jobId;
    const wasActive = activeJob();
    ++state.epoch;
    clearTimeout(state.pollTimer);
    state.videoKey = null;
    state.canonicalUrl = null;
    state.jobId = null;
    state.snapshot = null;
    state.cues = [];
    state.autoPending = false;
    state.stopped = false;
    if (wasActive && oldId) void cancelJobQuietly(oldId);
    if (state.host) state.host.style.display = 'none';
    renderUi();
  }

  function maybeAutoStart() {
    if (!state.videoKey) return;
    if (!state.autoPending || !state.settings.autoStart) return;
    if (document.visibilityState !== 'visible') return;
    if (activeJob()) return;
    void startGeneration();
  }

  // -------------------------------------------------------------------------- UI
  const PILL_LABELS = {
    done: 'AI 字幕 ✓',
  };

  function buildPanelView() {
    const snapshot = state.snapshot;
    if (!snapshot) {
      return {
        message: state.stopped ? '已停止生成字幕。' : '这个视频尚未开始生成字幕。',
        hint: '',
        meta: '',
        progress: null,
        pill: 'AI 字幕',
        tone: 'idle',
        action: 'start',
        button: '开始生成',
      };
    }
    if (snapshot.state === 'queued' || snapshot.state === 'running') {
      const stage = snapshot.stage || '';
      let pill = 'AI 字幕';
      if (stage === 'transcribing') pill = `AI 字幕 · 已到 ${clock(snapshot.transcribedUntil)}`;
      else if (stage !== 'starting') pill = `AI 字幕 · ${Math.round(Number(snapshot.progress) || 0)}%`;
      return {
        message: snapshot.message || '正在生成字幕…',
        hint: '',
        meta: snapshot.cues && snapshot.cues.length ? `已生成 ${snapshot.cues.length} 条字幕` : '',
        progress: Math.max(0, Math.min(100, Number(snapshot.progress) || 0)),
        pill,
        tone: 'busy',
        action: 'cancel',
        button: '停止生成',
      };
    }
    if (snapshot.state === 'done') {
      const empty = !snapshot.cues || snapshot.cues.length === 0;
      return {
        message: snapshot.message || '字幕已就绪',
        hint: empty ? '可能是纯音乐、静音，或识别语言选错了；可以点“重新生成”再试。' : '',
        meta: snapshot.cached ? '来自本地缓存' : `本地识别 · ${snapshot.cues ? snapshot.cues.length : 0} 条`,
        progress: null,
        pill: empty ? 'AI 字幕 · 无语音' : PILL_LABELS.done,
        tone: empty ? 'warn' : 'ok',
        action: 'restart',
        button: '重新生成',
      };
    }
    if (snapshot.state === 'error') {
      const error = snapshot.error || {};
      return {
        message: error.message || snapshot.message || '生成字幕失败',
        hint: error.hint || '',
        meta: '',
        progress: null,
        pill: 'AI 字幕 ⚠',
        tone: 'error',
        action: 'start',
        button: '重试',
      };
    }
    if (snapshot.state === 'cancelled') {
      return {
        message: '已取消生成。',
        hint: '',
        meta: '',
        progress: null,
        pill: 'AI 字幕',
        tone: 'idle',
        action: 'start',
        button: '开始生成',
      };
    }
    return {
      message: snapshot.message || '准备就绪',
      hint: '',
      meta: '',
      progress: null,
      pill: 'AI 字幕',
      tone: 'idle',
      action: 'start',
      button: '开始生成',
    };
  }

  function renderUi(force = false) {
    if (!state.attached) return;
    const { els } = state;
    const view = buildPanelView();

    if (els.pillText.textContent !== view.pill) els.pillText.textContent = view.pill;
    if (els.pill.dataset.tone !== view.tone) els.pill.dataset.tone = view.tone;

    const panelKey = JSON.stringify([
      view.message,
      view.hint,
      view.meta,
      view.progress,
      view.action,
      view.button,
      state.cacheNotice,
      state.panelOpen,
      state.settings.fontScale,
    ]);
    if (force || panelKey !== state.panelHtmlKey) {
      state.panelHtmlKey = panelKey;
      els.panelMsg.textContent = view.message || '';
      els.panelHint.textContent = view.hint || '';
      els.panelMeta.textContent = view.meta || '';
      els.cacheNotice.textContent = state.cacheNotice || '';
      els.cacheNotice.hidden = !state.cacheNotice;
      const hasProgress = view.progress !== null;
      els.progress.classList.toggle('hidden', !hasProgress);
      els.progressBar.style.width = hasProgress ? `${Math.max(0, Math.min(100, view.progress))}%` : '0%';
      els.primary.textContent = view.button;
      els.primary.dataset.action = view.action;
      els.primary.classList.toggle('primary', view.action !== 'cancel');
      els.primary.classList.toggle('secondary', view.action === 'cancel');
      els.panel.classList.toggle('open', Boolean(state.panelOpen));
    }
  }

  function chooseCue(timeSeconds) {
    const cues = state.cues;
    let lo = 0;
    let hi = cues.length - 1;
    let candidate = -1;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      if (Number(cues[mid].start) <= timeSeconds) {
        candidate = mid;
        lo = mid + 1;
      } else {
        hi = mid - 1;
      }
    }
    for (let index = candidate; index >= 0 && index >= candidate - 2; index -= 1) {
      const cue = cues[index];
      const start = Number(cue.start);
      const end = Number(cue.end);
      if (timeSeconds >= start && timeSeconds < end) return { index, text: String(cue.text || '') };
    }
    return { index: -1, text: '' };
  }

  function updateGeometry(video, hostRect) {
    const rect = video.getBoundingClientRect();
    if (rect.width < 20 || rect.height < 20) {
      state.els.subtitleWrap.classList.remove('visible');
      return;
    }
    const scale = Math.max(60, Math.min(200, Number(state.settings.fontScale) || 100)) / 100;
    const fontSize = Math.round(Math.max(21, Math.min(47, rect.height * 0.047)) * scale);
    const offsetX = rect.left - hostRect.left;
    const offsetY = rect.top - hostRect.top;
    const geometryKey = [
      Math.round(offsetX),
      Math.round(offsetY),
      Math.round(rect.width),
      Math.round(rect.height),
      Math.round(hostRect.width),
      Math.round(hostRect.height),
      fontSize,
      state.panelOpen ? 1 : 0,
    ].join('|');
    if (geometryKey === state.lastGeometryKey) return;
    state.lastGeometryKey = geometryKey;
    const { els } = state;
    const rightInset = hostRect.width - (offsetX + rect.width) + 12;
    const subtitleY = offsetY + rect.height * 0.895;
    els.subtitleWrap.style.left = `${offsetX}px`;
    els.subtitleWrap.style.top = `${subtitleY}px`;
    els.subtitleWrap.style.width = `${rect.width}px`;
    els.subtitle.style.fontSize = `${fontSize}px`;
    els.pill.style.top = `${offsetY + 10}px`;
    els.pill.style.right = `${Math.max(8, rightInset)}px`;
    els.panel.style.top = `${offsetY + 46}px`;
    els.panel.style.right = `${Math.max(8, rightInset)}px`;
  }

  function updateSubtitle(video) {
    let text = '';
    if (state.cues.length && !state.nativeVideoFullscreen) {
      const found = chooseCue(Number(video.currentTime) || 0);
      text = found.text.trim();
    }
    if (state.lastSubtitle === text) return;
    state.lastSubtitle = text;
    const { els } = state;
    if (!text) {
      els.subtitleWrap.classList.remove('visible');
      els.subtitle.textContent = '';
      return;
    }
    els.subtitle.textContent = text;
    els.subtitleWrap.classList.add('visible');
  }

  function frame() {
    try {
      if (state.host && state.mainVideo && state.videoKey) {
        ensureHostParent();
        const hostRect = state.host.getBoundingClientRect();
        updateGeometry(state.mainVideo, hostRect);
        updateSubtitle(state.mainVideo);
      }
    } catch (err) {
      // Never let a cosmetic overlay error affect the Bilibili page.
      console.warn('[Bili AI Subtitles] overlay frame error', err);
    }
    window.requestAnimationFrame(frame);
  }

  // ------------------------------------------------------------------------- tick
  function tick() {
    const ref = parseVideoRef();
    if (!ref) {
      leaveVideo();
      state.mainVideo = null;
      return;
    }
    if (ref.key !== state.videoKey) {
      switchVideo(ref);
    }
    const video = findMainVideo();
    state.mainVideo = video;
    if (!state.attached && document.body) createUi();
    if (!state.host) return;
    if (video) {
      state.host.style.display = 'block';
      ensureHostParent();
      if (state.cues.length || state.snapshot || state.autoPending) renderUi();
    } else {
      state.host.style.display = 'none';
    }
    maybeAutoStart();
  }

  // ----------------------------------------------------------------------- startup
  async function loadSettings() {
    try {
      const stored = await new Promise((resolve) => {
        chrome.storage.local.get(DEFAULTS, (value) => resolve(value || {}));
      });
      state.settings.autoStart = stored.autoStart !== false;
      state.settings.language = ALLOWED_LANGUAGES.includes(stored.language) ? stored.language : DEFAULTS.language;
      const numericScale = Number(stored.fontScale);
      state.settings.fontScale = Number.isFinite(numericScale) ? Math.max(70, Math.min(160, numericScale)) : DEFAULTS.fontScale;
    } catch {
      state.settings = { ...DEFAULTS };
    }
  }

  chrome.storage.onChanged.addListener((changes, areaName) => {
    if (areaName !== 'local') return;
    const previousLanguage = state.settings.language;
    if (changes.autoStart) state.settings.autoStart = changes.autoStart.newValue !== false;
    if (changes.language) {
      state.settings.language = ALLOWED_LANGUAGES.includes(changes.language.newValue)
        ? changes.language.newValue
        : DEFAULTS.language;
    }
    if (changes.fontScale) {
      const numericScale = Number(changes.fontScale.newValue);
      state.settings.fontScale = Number.isFinite(numericScale) ? Math.max(70, Math.min(160, numericScale)) : DEFAULTS.fontScale;
    }
    if (previousLanguage !== state.settings.language && state.videoKey) {
      const oldId = state.jobId;
      const wasActive = activeJob();
      ++state.epoch;
      clearTimeout(state.pollTimer);
      if (wasActive && oldId) void cancelJobQuietly(oldId);
      state.jobId = null;
      state.snapshot = null;
      state.cues = [];
      state.stopped = false;
      state.autoPending = state.settings.autoStart;
      state.lastSubtitle = null;
      renderUi();
    }
    if (state.autoPending && state.settings.autoStart) maybeAutoStart();
    state.lastGeometryKey = '';
    renderUi(true);
  });

  chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
    if (message && message.type === 'BILI_AI_GET_PAGE_STATE') {
      const view = buildPanelView();
      sendResponse({
        ok: true,
        state: {
          videoKey: state.videoKey,
          status: state.snapshot ? state.snapshot.state : 'idle',
          message: view.message,
          progress: view.progress,
          pill: view.pill,
          tone: view.tone,
          cueCount: state.cues.length,
          hasVideo: Boolean(state.mainVideo),
        },
      });
      return false;
    }
    return false;
  });

  document.addEventListener('fullscreenchange', () => {
    state.lastGeometryKey = '';
    ensureHostParent();
  });

  (async () => {
    await loadSettings();
    try {
      if (document.body) createUi();
    } catch (err) {
      console.warn('[Bili AI Subtitles] failed to create overlay', err);
    }
    tick();
    window.setInterval(tick, TICK_MS);
    window.requestAnimationFrame(frame);
  })();
})();
