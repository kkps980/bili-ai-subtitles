'use strict';

const DEFAULTS = { autoStart: true, language: 'zh', fontScale: 100 };
const $ = (id) => document.getElementById(id);

function sendRuntime(message) {
  return new Promise((resolve) => {
    try {
      chrome.runtime.sendMessage(message, (response) => {
        const error = chrome.runtime.lastError;
        if (error) {
          resolve({ ok: false, error: { code: 'extension_error', message: error.message || '扩展后台不可用' } });
        } else {
          resolve(response || { ok: false, error: { code: 'extension_error', message: '没有收到后台响应' } });
        }
      });
    } catch (error) {
      resolve({ ok: false, error: { code: 'extension_error', message: error.message } });
    }
  });
}

function getStored() {
  return new Promise((resolve) => {
    chrome.storage.local.get(DEFAULTS, (value) => resolve(value || DEFAULTS));
  });
}

function setStored(value) {
  return new Promise((resolve) => chrome.storage.local.set(value, resolve));
}

function setDot(element, tone) {
  element.className = `dot${tone ? ' ' + tone : ''}`;
}

async function refreshHealth() {
  const refresh = $('refresh');
  refresh.disabled = true;
  refresh.style.opacity = '0.55';
  const notice = $('serverNotice');
  const result = await sendRuntime({ type: 'BILI_AI_API', action: 'health', payload: {} });
  refresh.disabled = false;
  refresh.style.opacity = '';
  if (!result || !result.ok) {
    setDot($('serverDot'), 'error');
    $('serverText').textContent = '未连接本地字幕服务';
    $('serverDetail').textContent = '请先运行项目目录里的 start-backend.bat，然后点右上角 ↻ 重试。';
    notice.hidden = false;
    notice.textContent = '没有后端时，扩展无法识别视频。打开 B站后如果看到“无法连接”，先启动 start-backend.bat 再点重试。';
    return;
  }
  const health = result.data || {};
  if (health.modelLoaded) {
    setDot($('serverDot'), health.busy ? 'busy' : 'ok');
    $('serverText').textContent = health.busy ? '已连接 · 正在识别视频' : '已连接 · 语音模型已就绪';
    $('serverDetail').textContent = `${health.model || 'Whisper'} · ${health.threads || '?'} 个 CPU 线程${health.modelLoadSeconds ? ' · 加载 ' + health.modelLoadSeconds + 's' : ''}`;
    notice.hidden = true;
  } else {
    setDot($('serverDot'), health.prewarmError ? 'error' : 'busy');
    $('serverText').textContent = health.prewarmError ? '已连接，但模型加载失败' : '已连接 · 正在加载语音模型…';
    $('serverDetail').textContent = health.prewarmError || '首次启动通常需要几秒，加载后即可生成字幕。';
    notice.hidden = !health.prewarmError;
    notice.textContent = health.prewarmError || '';
  }
}

function showPageState(pageState) {
  const dot = $('pageDot');
  const text = $('pageText');
  const detail = $('pageDetail');
  const progress = $('pageProgress');
  const active = ['queued', 'running'].includes(pageState.status);
  progress.classList.toggle('hidden', !active);
  if (active) {
    progress.firstElementChild.style.width = `${Math.max(0, Math.min(100, Number(pageState.progress) || 0))}%`;
  }
  if (pageState.status === 'queued' || pageState.status === 'running') {
    setDot(dot, 'busy');
    text.textContent = pageState.message || '正在生成字幕…';
    detail.textContent = pageState.cueCount > 0 ? `已生成 ${pageState.cueCount} 条，屏幕上会同步显示最新识别结果` : '本地识别只读取音轨，不上传音频';
  } else if (pageState.status === 'done') {
    setDot(dot, 'ok');
    text.textContent = pageState.cueCount > 0 ? '字幕已就绪' : '没有识别到语音';
    detail.textContent = pageState.cueCount > 0 ? `${pageState.cueCount} 条字幕 · 跟随播放、暂停、拖动与倍速` : '可以尝试换一个识别语言后重新生成';
  } else if (pageState.status === 'error') {
    setDot(dot, 'error');
    text.textContent = pageState.message || '生成字幕失败';
    detail.textContent = '可在播放器里的字幕面板查看原因并重试。';
  } else if (pageState.status === 'cancelled') {
    setDot(dot, '');
    text.textContent = '已停止生成';
    detail.textContent = '点击播放器右上角的“AI 字幕”可以重新生成。';
  } else {
    setDot(dot, '');
    text.textContent = pageState.status === 'idle' && pageState.hasVideo ? '等待自动开始…' : (pageState.message || '尚未开始生成字幕');
    detail.textContent = '在B站视频里展开右上角的“AI 字幕”面板，可手动开始或停止。';
  }
}

async function refreshPageState() {
  let tab;
  try {
    [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  } catch {
    [tab] = [];
  }
  if (!tab || !tab.url || !/^https:\/\/www\.bilibili\.com\/video\//.test(tab.url)) {
    setDot($('pageDot'), '');
    $('pageText').textContent = '请先打开B站视频页';
    $('pageDetail').textContent = '只支持 www.bilibili.com/video/ 下的普通视频和分P';
    $('pageProgress').classList.add('hidden');
    return;
  }
  let response = null;
  try {
    response = await chrome.tabs.sendMessage(tab.id, { type: 'BILI_AI_GET_PAGE_STATE' });
  } catch {
    response = null;
  }
  if (!response || !response.ok) {
    setDot($('pageDot'), 'warn');
    $('pageText').textContent = '页面脚本尚未就绪';
    $('pageDetail').textContent = '请刷新一次B站页面，让刚加载的扩展连接上当前标签页。';
    $('pageProgress').classList.add('hidden');
    return;
  }
  showPageState(response.state || {});
}

async function init() {
  const stored = await getStored();
  $('autoStart').checked = stored.autoStart !== false;
  $('language').value = ['auto', 'zh', 'en', 'ja', 'ko'].includes(stored.language) ? stored.language : DEFAULTS.language;
  const scale = Number.isFinite(Number(stored.fontScale)) ? Math.max(70, Math.min(160, Number(stored.fontScale))) : 100;
  $('fontScale').value = String(scale);
  $('fontScaleValue').textContent = `${scale}%`;

  $('autoStart').addEventListener('change', (event) => {
    void setStored({ autoStart: event.target.checked });
  });
  $('language').addEventListener('change', (event) => {
    void setStored({ language: event.target.value });
  });
  $('fontScale').addEventListener('input', (event) => {
    const value = Number(event.target.value);
    $('fontScaleValue').textContent = `${value}%`;
    void setStored({ fontScale: value });
  });
  $('openOptions').addEventListener('click', () => chrome.runtime.openOptionsPage());
  $('refresh').addEventListener('click', () => {
    void refreshHealth();
    void refreshPageState();
  });

  await Promise.all([refreshHealth(), refreshPageState()]);
  window.setInterval(() => { void refreshPageState(); }, 900);
}

void init();
