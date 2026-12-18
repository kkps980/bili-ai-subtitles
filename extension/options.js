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
  return new Promise((resolve) => chrome.storage.local.get(DEFAULTS, (value) => resolve(value || DEFAULTS)));
}

function setStored(value) {
  return new Promise((resolve) => chrome.storage.local.set(value, resolve));
}

async function refreshHealth() {
  const button = $('checkServer');
  button.disabled = true;
  const result = await sendRuntime({ type: 'BILI_AI_API', action: 'health', payload: {} });
  button.disabled = false;
  const notice = $('serverNotice');
  const dot = $('serverDot');
  if (!result || !result.ok) {
    dot.className = 'dot error';
    $('serverText').textContent = '未连接本地字幕服务';
    $('serverDetail').textContent = '请先双击项目目录里的 start-backend.bat，然后点右上角 ↻ 重试。';
    notice.hidden = false;
    notice.textContent = '启动窗口显示“Application startup complete”后再试。如果端口被其他程序占用，可以修改 BILI_ASR_PORT 后同步修改扩展的 background.js 与 manifest.json。';
    return;
  }
  const health = result.data || {};
  if (health.modelLoaded) {
    dot.className = `dot ${health.busy ? 'busy' : 'ok'}`;
    $('serverText').textContent = health.busy ? '已连接 · 正在识别视频' : '已连接 · 语音模型已就绪';
    $('serverDetail').textContent = `${health.model || 'Whisper'} · ${health.threads || '?'} 个 CPU 线程${health.modelLoadSeconds ? ' · 模型加载 ' + health.modelLoadSeconds + ' 秒' : ''}`;
    notice.hidden = true;
  } else {
    dot.className = `dot ${health.prewarmError ? 'error' : 'busy'}`;
    $('serverText').textContent = health.prewarmError ? '已连接，但模型加载失败' : '已连接 · 正在加载语音模型…';
    $('serverDetail').textContent = health.prewarmError || '首次启动通常需要几秒。';
    notice.hidden = !health.prewarmError;
    notice.textContent = health.prewarmError || '';
  }
  if (health.version) $('version').textContent = health.version;
}

async function init() {
  const stored = await getStored();
  $('autoStart').checked = stored.autoStart !== false;
  $('language').value = ['auto', 'zh', 'en', 'ja', 'ko'].includes(stored.language) ? stored.language : DEFAULTS.language;
  const scale = Number.isFinite(Number(stored.fontScale)) ? Math.max(70, Math.min(160, Number(stored.fontScale))) : 100;
  $('fontScale').value = String(scale);
  $('fontScaleValue').textContent = `${scale}%`;

  $('autoStart').addEventListener('change', (event) => void setStored({ autoStart: event.target.checked }));
  $('language').addEventListener('change', (event) => void setStored({ language: event.target.value }));
  $('fontScale').addEventListener('input', (event) => {
    const value = Number(event.target.value);
    $('fontScaleValue').textContent = `${value}%`;
    void setStored({ fontScale: value });
  });
  $('checkServer').addEventListener('click', () => void refreshHealth());

  await refreshHealth();
  window.setInterval(() => void refreshHealth(), 5000);
}

void init();
