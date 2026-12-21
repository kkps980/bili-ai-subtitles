/**
 * DSH Host plugin for the local Video Content Extractor.
 *
 * Two callers share one job manager:
 *   - the model-facing tool `extract_video_content` (synchronous tool result)
 *   - the authenticated local HTTP API used by the plugin's settings-page GUI
 *
 * Actual extraction happens in the sibling bili-ai-subtitles Python project.
 * This module validates arguments, queues CPU-heavy jobs serially, spawns the
 * CLI, tracks progress/logs for the GUI, and summarizes the resulting manifest.
 */
import { spawn } from 'node:child_process'
import { randomUUID } from 'node:crypto'
import { existsSync, realpathSync } from 'node:fs'
import { readFile, stat } from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

export const name = 'video-content-extractor'
export const inject = ['tools', 'webServer']

const TOOL_NAME = 'extract_video_content'
const API_PREFIX = '/plugins/video-content-extractor/api'
const TOOL_TIMEOUT_MS = 2 * 60 * 60 * 1000
const OUTPUT_CAP = 400_000
const MAX_LOGS = 160
const MAX_BODY_BYTES = 64 * 1024
const MAX_ARTIFACT_BYTES = 25 * 1024 * 1024
const ARTIFACT_EXTENSIONS = new Set(['.txt', '.srt', '.vtt', '.json'])
const LANGUAGES = ['zh', 'auto', 'en', 'ja', 'ko']

let queueTail = Promise.resolve()

function abortError(message = '视频转文字已取消。') {
  const error = new Error(message)
  error.name = 'AbortError'
  return error
}

function waitForTurn(previous, signal) {
  if (!signal) return previous
  if (signal.aborted) return Promise.reject(abortError())
  return new Promise((resolve, reject) => {
    const onAbort = () => {
      signal.removeEventListener('abort', onAbort)
      reject(abortError())
    }
    signal.addEventListener('abort', onAbort, { once: true })
    previous.then(
      () => {
        signal.removeEventListener('abort', onAbort)
        resolve()
      },
      () => {
        signal.removeEventListener('abort', onAbort)
        resolve()
      },
    )
  })
}

/** Serialize jobs so two sessions/UI actions do not run several CPU-heavy extractions at once. */
async function runSerialized(task, signal) {
  const previous = queueTail
  let release
  const gate = new Promise((resolve) => { release = resolve })
  queueTail = previous.then(() => gate, () => gate)
  try {
    await waitForTurn(previous, signal)
    if (signal?.aborted) throw abortError()
    return await task()
  } finally {
    release()
  }
}

function candidateProjectDirs(config) {
  const candidates = []
  if (config && typeof config.projectDir === 'string' && config.projectDir.trim()) {
    candidates.push(config.projectDir.trim())
  }
  if (process.env.BILI_AI_SUBTITLES_DIR) candidates.push(process.env.BILI_AI_SUBTITLES_DIR)
  try {
    const realModule = realpathSync(fileURLToPath(import.meta.url))
    candidates.push(path.resolve(path.dirname(realModule), '..'))
  } catch {
    // Fall through to the lexical URL path.
  }
  try {
    candidates.push(path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..'))
  } catch {
    // No usable import.meta.url.
  }
  return [...new Set(candidates.filter((item) => typeof item === 'string' && item.length > 0))]
}

function resolveProjectDir(config) {
  for (const candidate of candidateProjectDirs(config)) {
    const dir = path.resolve(candidate)
    if (existsSync(path.join(dir, 'extract_video.py')) && existsSync(path.join(dir, 'backend'))) {
      return dir
    }
  }
  throw new Error(
    '找不到视频转文字项目（extract_video.py）。请把本插件放在 bili-ai-subtitles 仓库的 dsh-plugin 子目录，'
    + '在插件配置里设置 projectDir，或设置环境变量 BILI_AI_SUBTITLES_DIR。',
  )
}

function resolvePython(projectDir, config) {
  const candidates = []
  if (config && typeof config.pythonPath === 'string' && config.pythonPath.trim()) {
    candidates.push(config.pythonPath.trim())
  }
  if (process.env.BILI_AI_PYTHON) candidates.push(process.env.BILI_AI_PYTHON)
  candidates.push(path.join(projectDir, 'backend', '.venv', 'Scripts', 'python.exe'))
  candidates.push(path.join(projectDir, 'backend', '.venv', 'bin', 'python'))
  for (const candidate of candidates) {
    const file = path.isAbsolute(candidate) ? candidate : path.resolve(projectDir, candidate)
    if (existsSync(file)) return file
  }
  throw new Error(
    '找不到视频转文字工具的 Python 环境。请先运行 bili-ai-subtitles/scripts/setup-backend.ps1，'
    + '或在插件配置里设置 pythonPath。',
  )
}

function normalizeOptions(input) {
  if (!input || typeof input !== 'object') throw new Error('请求参数必须是对象。')
  const url = typeof input.url === 'string' ? input.url.trim() : ''
  if (!url || url.length > 2048) throw new Error('请填写不超过 2048 个字符的视频链接。')
  const language = LANGUAGES.includes(input.language) ? input.language : 'zh'
  return { url, language }
}

function buildCliArgs(options, projectDir) {
  return [path.join(projectDir, 'extract_video.py'), options.url, '--language', options.language]
}

function appendCapped(current, chunk) {
  const next = current + chunk
  return next.length > OUTPUT_CAP ? next.slice(-OUTPUT_CAP) : next
}

function runProcess(python, cliArgs, cwd, signal, hooks = {}) {
  return new Promise((resolve, reject) => {
    let child
    let stdout = ''
    let stderr = ''
    let settled = false
    const finish = (fn, value) => {
      if (settled) return
      settled = true
      fn(value)
    }
    try {
      child = spawn(python, cliArgs, {
        cwd,
        env: {
          ...process.env,
          PYTHONUTF8: '1',
          PYTHONIOENCODING: 'utf-8',
        },
        windowsHide: true,
        signal,
      })
    } catch (error) {
      reject(error?.name === 'AbortError' || signal?.aborted ? abortError() : error)
      return
    }
    child.stdout?.setEncoding('utf8')
    child.stderr?.setEncoding('utf8')
    child.stdout?.on('data', (chunk) => {
      stdout = appendCapped(stdout, chunk)
      hooks.onStdout?.(chunk)
    })
    child.stderr?.on('data', (chunk) => {
      stderr = appendCapped(stderr, chunk)
      hooks.onStderr?.(chunk)
    })
    child.on('error', (error) => {
      if (signal?.aborted || error?.name === 'AbortError') finish(reject, abortError())
      else finish(reject, error)
    })
    child.on('close', (code) => {
      hooks.onFlush?.()
      if (code === 0) {
        finish(resolve, { stdout, stderr })
      } else if (signal?.aborted) {
        finish(reject, abortError())
      } else {
        const detail = (stderr.trim() || stdout.trim() || `退出码 ${code}`).slice(-3000)
        finish(reject, new Error(`视频转文字失败：${detail}`))
      }
    })
  })
}

function parseOutputDir(stdout) {
  let found = null
  for (const line of stdout.split(/\r?\n/)) {
    const match = line.match(/^\s*输出目录:\s*(.+?)\s*$/u)
    if (match) found = match[1].trim()
  }
  if (!found) throw new Error('转写命令已结束，但输出里没有“输出目录”。')
  return path.resolve(found)
}

function summarizeManifest(manifest, outputDir) {
  const transcript = manifest.transcript || {}
  return {
    ok: true,
    title: String(manifest.source?.title || ''),
    outputDir,
    transcript: path.join(outputDir, 'transcript.txt'),
    subtitles: path.join(outputDir, 'transcript.srt'),
    vtt: path.join(outputDir, 'transcript.vtt'),
    manifest: path.join(outputDir, 'manifest.json'),
    cues: Number(transcript.cueCount || 0),
    characters: Number(transcript.characterCount || 0),
    lowConfidenceSegments: Number(transcript.lowConfidenceSegmentCount || 0),
    durationSeconds: Number(manifest.source?.duration || transcript.duration || 0),
    language: String(transcript.languageDetected || ''),
  }
}

/** Update a job's human-readable stage/progress estimate from CLI stdout lines. */
function interpretCliLine(job, rawLine) {
  const line = rawLine.replace(/\r/g, '').trim()
  if (!line || /^[-=]{5,}$/.test(line)) return
  job.logs.push({ at: Date.now(), text: line.slice(0, 2000) })
  if (job.logs.length > MAX_LOGS) job.logs.splice(0, job.logs.length - MAX_LOGS)
  job.message = line.slice(0, 500)
  const advance = (percent, stage) => {
    job.progress = Math.max(job.progress, Math.max(0, Math.min(99, percent)))
    if (stage) job.stage = stage
  }
  let match
  if ((match = line.match(/^(\d)\/4\s+(.+)$/u))) {
    const step = Number(match[1])
    const labels = { 1: '读取视频信息', 2: '下载临时音轨', 3: '语音转写', 4: '写入文字稿' }
    job.stage = labels[step] || match[2]
    const base = { 1: 1, 2: 5, 3: 15, 4: 97 }[step] || 0
    job.progress = Math.max(job.progress, base)
    return
  }
  if (line.includes('正在加载语音模型')) return advance(15, '加载语音模型')
  if ((match = line.match(/下载音轨\s+(\d+)%/u))) return advance(5 + 10 * Number(match[1]) / 100, '下载音轨')
  if ((match = line.match(/识别进度\s+(\d+):(\d+)\s*\/\s*(\d+):(\d+)/u))) {
    const done = Number(match[1]) * 60 + Number(match[2])
    const total = Number(match[3]) * 60 + Number(match[4])
    return advance(15 + 80 * (total > 0 ? Math.min(1, done / total) : 0), '语音转写')
  }
  if (line.includes('语音转写完成')) return advance(95, '转写完成')
  if (line.includes('写入文字稿')) return advance(97, '写入文字稿')
  if (line.includes('转写完成')) return advance(99, '完成')
  if (line.startsWith('[提示]') || line.startsWith('[警告]')) {
    job.warnings.push(line.slice(0, 1000))
    if (job.warnings.length > 20) job.warnings.shift()
  }
}

function lineFeeder(callback) {
  let buffer = ''
  return {
    feed(chunk) {
      buffer += chunk
      let index
      while ((index = buffer.indexOf('\n')) >= 0) {
        const line = buffer.slice(0, index)
        buffer = buffer.slice(index + 1)
        callback(line)
      }
    },
    flush() {
      if (buffer.trim()) callback(buffer)
      buffer = ''
    },
  }
}

function snapshotJob(job, { includeLogs = true } = {}) {
  const snapshot = {
    id: job.id,
    state: job.state,
    stage: job.stage,
    progress: Math.round(job.progress * 10) / 10,
    message: job.message,
    url: job.options.url,
    options: {
      language: job.options.language,
    },
    createdAt: job.createdAt,
    startedAt: job.startedAt,
    finishedAt: job.finishedAt,
    elapsedSeconds: Math.round((((job.finishedAt || Date.now()) - job.createdAt) / 1000) * 10) / 10,
    result: job.result,
    error: job.error,
    outputDir: job.outputDir,
  }
  if (includeLogs) snapshot.logs = job.logs
  return snapshot
}

class ExtractorJobManager {
  constructor(config) {
    this.config = config || {}
    this.jobs = new Map()
    this.order = []
  }

  start(rawOptions) {
    const options = normalizeOptions(rawOptions)
    const job = {
      id: randomUUID(),
      state: 'queued',
      stage: '排队中',
      progress: 0,
      message: '已加入队列，等待执行…',
      options,
      logs: [],
      warnings: [],
      createdAt: Date.now(),
      startedAt: null,
      finishedAt: null,
      result: null,
      error: null,
      outputDir: null,
      controller: new AbortController(),
      done: null,
    }
    let resolveDone
    job.done = new Promise((resolve) => { resolveDone = resolve })
    this.jobs.set(job.id, job)
    this.order.push(job.id)
    this._prune()
    runSerialized(() => this._run(job), job.controller.signal).then(
      () => undefined,
      (error) => {
        if (job.state !== 'done' && job.state !== 'error' && job.state !== 'cancelled') {
          this._markFailure(job, error)
        }
      },
    ).finally(() => {
      if (!job.finishedAt) job.finishedAt = Date.now()
      resolveDone(snapshotJob(job))
    })
    return job
  }

  async _run(job) {
    if (job.controller.signal.aborted) throw abortError()
    const projectDir = resolveProjectDir(this.config)
    const python = resolvePython(projectDir, this.config)
    const cliArgs = buildCliArgs(job.options, projectDir)
    job.state = 'running'
    job.startedAt = Date.now()
    job.stage = '启动中'
    job.message = '正在启动本地提取器…'
    const outFeeder = lineFeeder((line) => interpretCliLine(job, line))
    const errFeeder = lineFeeder((line) => interpretCliLine(job, line))
    let result
    try {
      const { stdout } = await runProcess(python, cliArgs, projectDir, job.controller.signal, {
        onStdout: (chunk) => outFeeder.feed(chunk),
        onStderr: (chunk) => errFeeder.feed(chunk),
        onFlush: () => { outFeeder.flush(); errFeeder.flush() },
      })
      const outputDir = parseOutputDir(stdout)
      const manifestPath = path.join(outputDir, 'manifest.json')
      let manifest
      try {
        manifest = JSON.parse(await readFile(manifestPath, 'utf8'))
      } catch (error) {
        throw new Error(`转写完成，但无法读取输出清单 ${manifestPath}：${error.message}`)
      }
      result = summarizeManifest(manifest, outputDir)
      job.outputDir = outputDir
      job.result = result
      job.state = 'done'
      job.stage = '完成'
      job.progress = 100
      job.message = '转写完成'
      job.finishedAt = Date.now()
      return result
    } catch (error) {
      this._markFailure(job, error)
      return null
    }
  }

  _markFailure(job, error) {
    if (job.controller.signal.aborted || error?.name === 'AbortError') {
      job.state = 'cancelled'
      job.stage = '已取消'
      job.message = '任务已取消。'
      job.error = 'cancelled'
    } else {
      job.state = 'error'
      job.stage = '失败'
      const message = error?.message ? String(error.message) : '视频转文字失败。'
      job.error = message.slice(-3000)
      job.message = job.error.split('\n')[0].slice(0, 500)
    }
    job.finishedAt = Date.now()
  }

  _prune() {
    while (this.order.length > 50) {
      const id = this.order.find((candidate) => {
        const j = this.jobs.get(candidate)
        return j && !['queued', 'running'].includes(j.state)
      })
      if (!id) break
      this.order = this.order.filter((candidate) => candidate !== id)
      this.jobs.delete(id)
    }
  }

  getRuntime(id) {
    return this.jobs.get(id) || null
  }

  snapshot(id) {
    const job = this.jobs.get(id)
    return job ? snapshotJob(job) : null
  }

  list() {
    return this.order
      .map((id) => this.jobs.get(id))
      .filter(Boolean)
      .sort((a, b) => b.createdAt - a.createdAt)
      .slice(0, 24)
      .map((job) => snapshotJob(job, { includeLogs: false }))
  }

  cancel(id) {
    const job = this.jobs.get(id)
    if (!job) return null
    if (job.state === 'queued' || job.state === 'running') {
      job.message = '正在取消…'
      job.controller.abort()
    }
    return snapshotJob(job)
  }

  dispose() {
    for (const job of this.jobs.values()) {
      if (job.state === 'queued' || job.state === 'running') job.controller.abort()
    }
  }
}

// --------------------------------------------------------------------- HTTP ---

class HttpError extends Error {
  constructor(status, message) {
    super(message)
    this.status = status
  }
}

function sendJson(res, status, payload) {
  if (res.writableEnded) return
  const body = JSON.stringify(payload)
  res.writeHead(status, {
    'Content-Type': 'application/json; charset=utf-8',
    'Content-Length': Buffer.byteLength(body),
    'Cache-Control': 'no-store',
    'X-Content-Type-Options': 'nosniff',
  })
  res.end(body)
}

function readJsonBody(req) {
  return new Promise((resolve, reject) => {
    const chunks = []
    let size = 0
    let done = false
    const fail = (error) => { if (!done) { done = true; reject(error) } }
    req.on('data', (chunk) => {
      if (done) return
      size += chunk.length
      if (size > MAX_BODY_BYTES) {
        fail(new HttpError(413, '请求体过大（上限 64KB）。'))
        req.resume()
        return
      }
      chunks.push(chunk)
    })
    req.on('error', (error) => fail(new HttpError(400, `读取请求失败：${error.message}`)))
    req.on('end', () => {
      if (done) return
      try {
        const text = Buffer.concat(chunks).toString('utf8')
        const parsed = text ? JSON.parse(text) : {}
        done = true
        resolve(parsed)
      } catch {
        fail(new HttpError(400, '请求体不是有效的 JSON。'))
      }
    })
  })
}

async function serveArtifact(res, job, relativePath) {
  if (job.state !== 'done' || !job.outputDir) throw new HttpError(409, '任务尚未完成。')
  const requested = String(relativePath || '').replace(/\\/g, '/')
  if (!requested || requested.includes('\0') || path.isAbsolute(requested) || requested.startsWith('/')) {
    throw new HttpError(400, '缺少或非法的文件路径。')
  }
  const normalized = path.posix.normalize(requested)
  if (normalized.startsWith('..') || normalized.startsWith('media/') || normalized === 'media') {
    throw new HttpError(403, '该文件不允许在预览中读取。')
  }
  const extension = path.posix.extname(normalized).toLowerCase()
  if (!ARTIFACT_EXTENSIONS.has(extension)) throw new HttpError(403, '该文件类型不支持预览。')
  const root = path.resolve(job.outputDir)
  const target = path.resolve(root, normalized)
  if (!target.startsWith(root + path.sep)) throw new HttpError(400, '非法文件路径。')
  let info
  try {
    info = await stat(target)
  } catch {
    throw new HttpError(404, '找不到请求的文件。')
  }
  if (!info.isFile()) throw new HttpError(404, '找不到请求的文件。')
  if (info.size > MAX_ARTIFACT_BYTES) throw new HttpError(413, '文件过大，无法在页面内预览。')
  const data = await readFile(target)
  const types = {
    '.md': 'text/markdown; charset=utf-8', '.txt': 'text/plain; charset=utf-8',
    '.json': 'application/json; charset=utf-8', '.srt': 'text/plain; charset=utf-8',
    '.vtt': 'text/vtt; charset=utf-8', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
    '.png': 'image/png', '.webp': 'image/webp',
  }
  res.writeHead(200, {
    'Content-Type': types[extension] || 'application/octet-stream',
    'Content-Length': data.length,
    'Cache-Control': 'no-store',
    'X-Content-Type-Options': 'nosniff',
  })
  res.end(data)
}

function revealDirectory(dir) {
  return new Promise((resolve, reject) => {
    let child
    let settled = false
    try {
      child = process.platform === 'win32'
        ? spawn('explorer.exe', [dir], { detached: true, stdio: 'ignore', windowsHide: true })
        : spawn(process.platform === 'darwin' ? 'open' : 'xdg-open', [dir], { detached: true, stdio: 'ignore' })
    } catch (error) {
      reject(error)
      return
    }
    child.once('error', (error) => {
      if (settled) return
      settled = true
      reject(error)
    })
    child.once('spawn', () => {
      if (settled) return
      settled = true
      child.unref()
      resolve()
    })
  })
}

function createApiHandler(jobs) {
  return async (req, res) => {
    try {
      const requestUrl = new URL(req.url || '/', 'http://127.0.0.1')
      let sub = requestUrl.pathname
      if (!sub.startsWith(API_PREFIX)) throw new HttpError(404, '未找到接口。')
      sub = sub.slice(API_PREFIX.length).replace(/\/+$/, '') || ''
      const method = req.method || 'GET'
      if (method === 'GET' && sub === '/jobs') {
        return sendJson(res, 200, { jobs: jobs.list() })
      }
      if (method === 'POST' && sub === '/jobs') {
        const body = await readJsonBody(req)
        let job
        try {
          job = jobs.start(body)
        } catch (error) {
          throw new HttpError(400, error.message || '参数无效。')
        }
        return sendJson(res, 202, snapshotJob(job))
      }
      const match = sub.match(/^\/jobs\/([A-Za-z0-9-]+)(?:\/(cancel|file|reveal))?$/)
      if (!match) throw new HttpError(404, '未找到接口。')
      const id = match[1]
      const action = match[2] || ''
      const job = jobs.getRuntime(id)
      if (!job) throw new HttpError(404, '找不到这个任务（可能已过期或 DSH 已重启）。')
      if (method === 'GET' && action === '') return sendJson(res, 200, snapshotJob(job))
      if (method === 'POST' && action === 'cancel') return sendJson(res, 200, snapshotJob(jobs.cancel(id) ? job : job))
      if (method === 'GET' && action === 'file') return await serveArtifact(res, job, requestUrl.searchParams.get('path'))
      if (method === 'POST' && action === 'reveal') {
        if (job.state !== 'done' || !job.outputDir) throw new HttpError(409, '任务尚未完成。')
        if (!existsSync(job.outputDir)) throw new HttpError(404, '输出目录不存在。')
        await revealDirectory(job.outputDir)
        return sendJson(res, 200, { ok: true })
      }
      throw new HttpError(405, '不支持的请求方法。')
    } catch (error) {
      const status = error instanceof HttpError ? error.status : 500
      try {
        sendJson(res, status, { error: error?.message || '内部错误' })
      } catch {
        res.destroy()
      }
    }
  }
}

// --------------------------------------------------------------- tool schema ---

function outputSchema() {
  return {
    type: 'object',
    additionalProperties: false,
    required: [
      'ok', 'title', 'outputDir', 'transcript', 'subtitles', 'vtt', 'manifest',
      'cues', 'characters', 'lowConfidenceSegments', 'durationSeconds', 'language',
    ],
    properties: {
      ok: { type: 'boolean' },
      title: { type: 'string' },
      outputDir: { type: 'string' },
      transcript: { type: 'string' },
      subtitles: { type: 'string' },
      vtt: { type: 'string' },
      manifest: { type: 'string' },
      cues: { type: 'integer' },
      characters: { type: 'integer' },
      lowConfidenceSegments: { type: 'integer' },
      durationSeconds: { type: 'number' },
      language: { type: 'string' },
    },
  }
}

function parameterSchema() {
  return {
    type: 'object',
    additionalProperties: false,
    required: ['url'],
    properties: {
      url: {
        type: 'string',
        description: '单个视频链接。B站普通视频可用 ?p= 选择分P；不要传播放列表。',
      },
      language: {
        type: 'string',
        enum: ['zh', 'auto', 'en', 'ja', 'ko'],
        default: 'zh',
        description: '语音识别语言，默认 zh（中文）。外语视频可设 auto 或对应语言。',
      },
    },
  }
}

function makeTool(jobs) {
  return {
    name: TOOL_NAME,
    host: 'independent',
    description:
      '把一个视频链接转为可读的本地文字稿（不做摘要，不保存音频、视频、图片或弹幕）。'
      + '下载音轨只用于本地 faster-whisper 语音识别，识别后立即删除；'
      + '输出目录只写 transcript.txt（纯文字，适合直接阅读或粘贴给 AI）、transcript.srt、transcript.vtt 和一个很小的 manifest.json。'
      + '调用会等待转写完成，CPU 通常需要几十秒到数分钟；完成后返回输出目录、文字稿路径与计数。'
      + '用户也可以用同一个插件的“设置 → 视频转文字”图形页面做同样的事。'
      + '只支持单个视频链接；直播、播放列表、付费或受 DRM 限制的内容不支持。',
    parameters: parameterSchema(),
    output: {
      schema: outputSchema(),
      render(_args, value) {
        const lines = [
          `已把视频转成文字稿（未生成摘要，未保存音视频）：${value.title}`,
          `输出目录：${value.outputDir}`,
          `- ${value.cues} 条字幕，${value.characters} 个字符，低置信 ${value.lowConfidenceSegments} 段`,
          `纯文字稿：${value.transcript}`,
          `字幕文件：${value.subtitles}；${value.vtt}`,
          `清单：${value.manifest}`,
        ]
        if (value.lowConfidenceSegments > 0) lines.push('提示：有低置信段，建议核对文字稿或回看原视频。')
        return [{ type: 'text', text: lines.join('\n') }]
      },
    },
    timeoutMs: TOOL_TIMEOUT_MS,
    isConcurrencySafe() { return false },
    async execute(args, exec) {
      let job
      try {
        job = jobs.start(args)
      } catch (error) {
        throw new Error(error?.message || '视频转文字失败。')
      }
      const onAbort = () => { jobs.cancel(job.id) }
      if (exec?.signal) {
        if (exec.signal.aborted) onAbort()
        else exec.signal.addEventListener('abort', onAbort, { once: true })
      }
      try {
        const finished = await job.done
        if (finished.state === 'done' && finished.result) return finished.result
        if (finished.state === 'cancelled') throw abortError()
        throw new Error(finished.error || '视频转文字失败。')
      } finally {
        exec?.signal?.removeEventListener('abort', onAbort)
      }
    },
  }
}

export function apply(ctx, config = {}) {
  const jobs = new ExtractorJobManager(config)
  const tool = makeTool(jobs)
  const registerApi = () => ctx.webServer.register({
    kind: 'prefix',
    path: API_PREFIX,
    handler: createApiHandler(jobs),
  })
  if (typeof ctx.effect === 'function') {
    ctx.effect(() => ctx.tools.register(tool))
    ctx.effect(registerApi)
    ctx.effect(() => () => jobs.dispose())
  } else {
    ctx.tools.register(tool)
    registerApi()
  }
}

// Exported for a small offline smoke test without booting DSH.
export const __test = {
  buildCliArgs, normalizeOptions, summarizeManifest, parseOutputDir, interpretCliLine,
  snapshotJob, parameterSchema, outputSchema, outputSchemaHas, TOOL_NAME, API_PREFIX,
  ExtractorJobManager, createApiHandler,
}

function outputSchemaHas(value, key) {
  return Boolean(value && Object.prototype.hasOwnProperty.call(value, key))
}
