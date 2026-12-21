/**
 * DSH Host plugin for the local Video Content Extractor.
 *
 * Exposes one model-facing tool, extract_video_content, to every session in
 * this profile. The actual extraction runs in the sibling bili-ai-subtitles
 * Python project (same machine); this module only validates arguments,
 * serializes CPU-heavy jobs, spawns the CLI, and summarizes its manifest.
 */
import { spawn } from 'node:child_process'
import { existsSync, realpathSync } from 'node:fs'
import { readFile } from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

export const name = 'video-content-extractor'
export const inject = ['tools']

const TOOL_NAME = 'extract_video_content'
const TOOL_TIMEOUT_MS = 2 * 60 * 60 * 1000
const OUTPUT_CAP = 400_000

let queueTail = Promise.resolve()

function abortError() {
  const error = new Error('视频内容提取已取消。')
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

/** Serialize jobs so two sessions do not run several CPU-heavy extractions at once. */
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
    '找不到视频提取项目（extract_video.py）。请把本插件放在 bili-ai-subtitles 仓库的 dsh-plugin 子目录，'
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
    '找不到视频提取器的 Python 环境。请先运行 bili-ai-subtitles/scripts/setup-backend.ps1 '
    + '和 scripts/setup-extractor.ps1，或在插件配置里设置 pythonPath。',
  )
}

function clampInteger(value, fallback, minimum, maximum) {
  if (!Number.isFinite(value)) return fallback
  return Math.min(maximum, Math.max(minimum, Math.floor(value)))
}

function buildCliArgs(args, projectDir) {
  const list = [path.join(projectDir, 'extract_video.py'), String(args.url).trim(), '--language', args.language || 'zh']
  if (args.includeVisual === false) list.push('--no-visual')
  else if (args.includeOcr === false) list.push('--no-ocr')
  if (args.includeDanmaku === false) list.push('--no-danmaku')
  if (args.keepMedia === false) list.push('--no-media')
  if (args.videoHeight !== undefined) list.push('--video-height', String(clampInteger(args.videoHeight, 720, 144, 2160)))
  if (args.maxFrames !== undefined) list.push('--max-frames', String(clampInteger(args.maxFrames, 60, 2, 1000)))
  if (args.outputDir) {
    if (args.outputDir.includes('\0')) throw new Error('outputDir 包含无效字符。')
    list.push('--out', path.resolve(projectDir, String(args.outputDir)))
  }
  return list
}

function appendCapped(current, chunk) {
  const next = current + chunk
  return next.length > OUTPUT_CAP ? next.slice(-OUTPUT_CAP) : next
}

function runProcess(python, cliArgs, cwd, signal) {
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
    child.stdout?.on('data', (chunk) => { stdout = appendCapped(stdout, chunk) })
    child.stderr?.on('data', (chunk) => { stderr = appendCapped(stderr, chunk) })
    child.on('error', (error) => {
      if (signal?.aborted || error?.name === 'AbortError') finish(reject, abortError())
      else finish(reject, error)
    })
    child.on('close', (code) => {
      if (code === 0) {
        finish(resolve, { stdout, stderr })
      } else if (signal?.aborted) {
        finish(reject, abortError())
      } else {
        const detail = (stderr.trim() || stdout.trim() || `退出码 ${code}`).slice(-3000)
        finish(reject, new Error(`视频内容提取失败：${detail}`))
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
  if (!found) throw new Error('提取命令已结束，但输出里没有“输出目录”。')
  return path.resolve(found)
}

function summarizeManifest(manifest, outputDir) {
  const transcript = manifest.transcript || {}
  const visuals = manifest.visuals || {}
  const danmaku = manifest.danmaku || {}
  const warnings = []
  if (visuals.ocrError) warnings.push(String(visuals.ocrError))
  for (const warning of danmaku.warnings || []) warnings.push(String(warning))
  if (danmaku.error && !danmaku.skipped) warnings.push(`弹幕未获取：${danmaku.error}`)
  const shortfall = Number(danmaku.apiCountShortfall)
  if (danmaku.available && Number.isFinite(shortfall) && shortfall > 0) {
    warnings.push(`B站弹幕接口只返回了 ${danmaku.uniqueCount} 条，而当前分P接口声明 ${danmaku.apiReportedCount} 条（差额 ${shortfall}：常见于匿名请求上限、历史池或已删除弹幕）。`)
  }
  return {
    ok: true,
    title: String(manifest.source?.title || ''),
    outputDir,
    timeline: path.join(outputDir, 'timeline.md'),
    transcript: path.join(outputDir, 'transcript.md'),
    danmaku: path.join(outputDir, 'danmaku.md'),
    readme: path.join(outputDir, 'README.md'),
    manifest: path.join(outputDir, 'manifest.json'),
    cues: Number(transcript.cueCount || 0),
    lowConfidenceSegments: Number(transcript.lowConfidenceSegmentCount || 0),
    keyframes: Number(visuals.keyframeCount || 0),
    screenSegments: Number(visuals.screenSegmentCount || 0),
    danmakuUnique: Number(danmaku.uniqueCount || 0),
    danmakuApiReported: Number(danmaku.apiReportedCount || 0),
    warnings: warnings.slice(0, 20),
  }
}

function outputSchema() {
  return {
    type: 'object',
    additionalProperties: false,
    required: [
      'ok', 'title', 'outputDir', 'timeline', 'transcript', 'danmaku', 'readme', 'manifest',
      'cues', 'lowConfidenceSegments', 'keyframes', 'screenSegments', 'danmakuUnique',
      'danmakuApiReported', 'warnings',
    ],
    properties: {
      ok: { type: 'boolean' },
      title: { type: 'string' },
      outputDir: { type: 'string' },
      timeline: { type: 'string' },
      transcript: { type: 'string' },
      danmaku: { type: 'string' },
      readme: { type: 'string' },
      manifest: { type: 'string' },
      cues: { type: 'integer' },
      lowConfidenceSegments: { type: 'integer' },
      keyframes: { type: 'integer' },
      screenSegments: { type: 'integer' },
      danmakuUnique: { type: 'integer' },
      danmakuApiReported: { type: 'integer' },
      warnings: { type: 'array', items: { type: 'string' } },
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
      includeVisual: {
        type: 'boolean',
        default: true,
        description: '是否下载视频流、提取关键帧并做 OCR。false 会更快，只做语音转写和弹幕（--no-visual）。',
      },
      includeOcr: {
        type: 'boolean',
        default: true,
        description: '画面提取时是否做屏幕 OCR。false 仍保留关键帧截图但跳过 OCR（--no-ocr）。',
      },
      includeDanmaku: {
        type: 'boolean',
        default: true,
        description: 'B站普通视频是否抓取接口返回的全部弹幕原文与原始 protobuf（--no-danmaku 跳过）。',
      },
      keepMedia: {
        type: 'boolean',
        default: true,
        description: '是否保留下载的原始音视频流到输出包的 media/（false 相当于 --no-media，省空间）。',
      },
      videoHeight: {
        type: 'integer',
        default: 720,
        description: '下载/保留视频流的高度上限，默认 720（p）；小字教程可试 1080。',
      },
      maxFrames: {
        type: 'integer',
        default: 60,
        description: '最多保留的关键帧数，默认 60。',
      },
      outputDir: {
        type: 'string',
        description: '可选输出目录（绝对路径，或相对 bili-ai-subtitles 项目根目录）；必须不存在或为空。默认写到项目 outputs/<视频ID>/，已存在时自动加后缀。',
      },
    },
  }
}

async function executeExtract(args, exec) {
  const projectDir = resolveProjectDir(args.__config || {})
  const python = resolvePython(projectDir, args.__config || {})
  const cliArgs = buildCliArgs(args, projectDir)
  const { stdout } = await runProcess(python, cliArgs, projectDir, exec?.signal)
  const outputDir = parseOutputDir(stdout)
  const manifestPath = path.join(outputDir, 'manifest.json')
  let manifest
  try {
    manifest = JSON.parse(await readFile(manifestPath, 'utf8'))
  } catch (error) {
    throw new Error(`提取完成，但无法读取输出清单 ${manifestPath}：${error.message}`)
  }
  return summarizeManifest(manifest, outputDir)
}

function makeTool(config) {
  return {
    name: TOOL_NAME,
    host: 'independent',
    description:
      '把一个视频链接提取成本地“原始内容档案”，不做摘要。保留完整带时间戳语音转写（含词级置信度）、'
      + '关键帧截图与屏幕 OCR、B站接口返回的全部弹幕原文及原始 protobuf、元数据，并默认保留下载的原始音视频流。'
      + '适合用户想完整拿走视频内容、保留上下文或后续自行分析时使用；不想丢弹幕和画面文字就优先用这个工具。'
      + '调用会等待提取完成，CPU 识别通常需要几十秒到数分钟；完成后返回输出目录与关键文件路径。'
      + '只支持单个视频链接；直播、播放列表、付费或受 DRM 限制的内容不支持。弹幕受B站接口上限影响时会如实报告差额。',
    parameters: parameterSchema(),
    output: {
      schema: outputSchema(),
      render(_args, value) {
        const lines = [
          `已生成视频内容档案（未生成摘要）：${value.title}`,
          `输出目录：${value.outputDir}`,
          `- 语音：${value.cues} 条短字幕；低置信 ${value.lowConfidenceSegments} 段`,
          `- 画面：${value.keyframes} 张关键帧；${value.screenSegments} 个 OCR 屏幕段`,
          `- B站弹幕：${value.danmakuUnique} 条已保存（当前分P接口声明 ${value.danmakuApiReported} 条）`,
          `主要文件：timeline=${value.timeline}`,
          `其他入口：readme=${value.readme}；transcript=${value.transcript}；danmaku=${value.danmaku}；manifest=${value.manifest}`,
        ]
        if (value.warnings.length) {
          lines.push('提示：')
          for (const warning of value.warnings) lines.push(`- ${warning}`)
        }
        return [{ type: 'text', text: lines.join('\n') }]
      },
    },
    timeoutMs: TOOL_TIMEOUT_MS,
    isConcurrencySafe() { return false },
    async execute(args, exec) {
      const normalized = { ...args, __config: config }
      return runSerialized(() => executeExtract(normalized, exec), exec?.signal)
    },
  }
}

export function apply(ctx, config = {}) {
  const tool = makeTool(config)
  if (typeof ctx.effect === 'function') {
    ctx.effect(() => ctx.tools.register(tool))
  } else {
    ctx.tools.register(tool)
  }
}

// Exported for a small offline smoke test without booting DSH.
export const __test = { buildCliArgs, summarizeManifest, parseOutputDir, parameterSchema, outputSchema, TOOL_NAME }
