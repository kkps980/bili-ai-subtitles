/* Service worker: the only part of the extension that talks to the local backend. */
'use strict';

const API_BASE = 'http://127.0.0.1:8765';
const HEALTH_TIMEOUT_MS = 4500;
const DEFAULT_TIMEOUT_MS = 15000;

async function apiRequest(path, options = {}) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), options.timeoutMs || DEFAULT_TIMEOUT_MS);
  try {
    const response = await fetch(`${API_BASE}${path}`, {
      method: options.method || 'GET',
      headers: options.body ? { 'Content-Type': 'application/json' } : undefined,
      body: options.body ? JSON.stringify(options.body) : undefined,
      signal: controller.signal,
      cache: 'no-store',
      credentials: 'omit',
    });
    const text = await response.text();
    let data = null;
    if (text) {
      try {
        data = JSON.parse(text);
      } catch {
        data = text;
      }
    }
    if (!response.ok) {
      const detail = data && typeof data === 'object' ? data.detail || data.message : '';
      return {
        ok: false,
        error: {
          code: `http_${response.status}`,
          message: String(detail || `本地字幕服务返回 HTTP ${response.status}`),
        },
      };
    }
    return { ok: true, data };
  } catch (error) {
    const aborted = error && error.name === 'AbortError';
    return {
      ok: false,
      error: {
        code: aborted ? 'timeout' : 'backend_unreachable',
        message: aborted ? '本地字幕服务响应超时' : '无法连接本地字幕服务',
      },
    };
  } finally {
    clearTimeout(timeout);
  }
}

async function handleApi(action, payload = {}) {
  switch (action) {
    case 'health':
      return apiRequest('/api/health', { timeoutMs: HEALTH_TIMEOUT_MS });
    case 'createJob': {
      const body = {
        url: String(payload.url || ''),
        language: typeof payload.language === 'string' ? payload.language : undefined,
        force: Boolean(payload.force),
      };
      return apiRequest('/api/jobs', { method: 'POST', body });
    }
    case 'getJob': {
      const jobId = encodeURIComponent(String(payload.jobId || ''));
      return apiRequest(`/api/jobs/${jobId}`, { timeoutMs: HEALTH_TIMEOUT_MS });
    }
    case 'cacheInfo':
      return apiRequest('/api/cache', { timeoutMs: HEALTH_TIMEOUT_MS });
    case 'clearCache':
      return apiRequest('/api/cache/clear', { method: 'POST', timeoutMs: HEALTH_TIMEOUT_MS });
    case 'cancelJob': {
      const jobId = encodeURIComponent(String(payload.jobId || ''));
      return apiRequest(`/api/jobs/${jobId}/cancel`, { method: 'POST', timeoutMs: HEALTH_TIMEOUT_MS });
    }
    default:
      return { ok: false, error: { code: 'bad_request', message: `未知操作：${action}` } };
  }
}

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (message && message.type === 'BILI_AI_API') {
    handleApi(message.action, message.payload || {}).then(sendResponse).catch((error) => {
      sendResponse({
        ok: false,
        error: { code: 'extension_error', message: error && error.message ? error.message : String(error) },
      });
    });
    return true;
  }
  if (message && message.type === 'BILI_AI_OPEN_OPTIONS') {
    chrome.runtime.openOptionsPage();
    sendResponse({ ok: true });
    return false;
  }
  return false;
});
