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

function formatBytes(value) {
  const bytes = Math.max(0, Number(value) || 0);
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function formatCacheTime(seconds) {
  const value = Number(seconds);
  if (!Number.isFinite(value)) return '—';
  return new Date(value * 1000).toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });
}

async function refreshCache() {
  const result = await sendRuntime({ type: 'BILI_AI_API', action: 'cacheInfo', payload: {} });
  const summary = $('cacheSummary');
  const policy = $('cachePolicy');
  if (!result || !result.ok) {
    summary.textContent = '暂时无法读取本地缓存信息，请确认本地字幕服务已经启动。';
    policy.textContent = '缓存策略需要连接本地字幕服务后查看。';
    return;
  }
  const data = result.data || {};
  summary.textContent = data.count > 0
    ? `现有 ${data.count} 个字幕缓存（约 ${formatBytes(data.bytes)}）；最近写入 ${formatCacheTime(data.newestAt)}，最早 ${formatCacheTime(data.oldestAt)}。`
    : '当前没有字幕缓存。';
  const ttl = Number(data.ttlDays) || 0;
  policy.textContent = `${ttl > 0 ? `超过 ${ttl} 天自动过期` : '不按时间过期'}；最多保留 ${data.maxFiles} 个、${formatBytes(data.maxBytes)}，超出时先清理最旧的。缓存只包含字幕文字、标题和时间轴，不含音频或视频。`;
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
  $('checkServer').addEventListener('click', () => {
    void refreshHealth();
    void refreshCache();
  });
  $('refreshCache').addEventListener('click', () => void refreshCache());
  $('clearCache').addEventListener('click', async () => {
    if (!window.confirm('清除全部本地字幕缓存？已经显示在播放器里的字幕不受影响，但下次打开视频需要重新识别。')) return;
    const button = $('clearCache');
    const notice = $('cacheNotice');
    button.disabled = true;
    notice.textContent = '正在清除…';
    const result = await sendRuntime({ type: 'BILI_AI_API', action: 'clearCache', payload: {} });
    button.disabled = false;
    if (!result || !result.ok) {
      notice.textContent = `清除失败：${(result && result.error && result.error.message) || '本地字幕服务没有响应'}`;
      return;
    }
    const data = result.data || {};
    notice.textContent = `已清除 ${Number(data.removed) || 0} 个缓存文件，释放 ${formatBytes(data.freedBytes)}。`;
    await refreshCache();
  });

  await Promise.all([refreshHealth(), refreshCache()]);
  window.setInterval(() => void refreshHealth(), 5000);
}

void init();
