// Offline smoke test for the DSH plugin object without booting DSH.
// Run: node dsh-plugin/smoke-test.mjs
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { apply, __test } from './index.js'

const here = path.dirname(fileURLToPath(import.meta.url))
const pkg = JSON.parse(readFileSync(path.join(here, 'package.json'), 'utf8'))
assert.equal(pkg.name, 'dsh-video-content-extractor')
assert.equal(pkg.type, 'module')
assert.equal(pkg.dsh.bundle.patch, './cordis.patch.yml')
assert.equal(pkg.exports['./client'], './client.js')
assert.equal(pkg.dsh.client.platform, 'web')
assert.ok(pkg.files.includes('index.js') && pkg.files.includes('client.js') && pkg.files.includes('locale/*.json') && pkg.files.includes('icon.svg'))

let registered = null
let effectUsed = false
let registeredRoute = null
const fakeCtx = {
  effect(fn) {
    effectUsed = true
    const disposer = fn()
    assert.equal(typeof disposer, 'function')
  },
  tools: {
    register(tool) {
      registered = tool
      return () => {}
    },
  },
  webServer: {
    register(route) {
      registeredRoute = route
      return () => {}
    },
  },
}
apply(fakeCtx, {})
assert.ok(effectUsed, 'apply should use ctx.effect')
assert.equal(registered.name, __test.TOOL_NAME)
assert.equal(registeredRoute.path, __test.API_PREFIX)
assert.equal(registeredRoute.kind, 'prefix')
assert.equal(typeof registeredRoute.handler, 'function')
assert.equal(registered.host, 'independent')
assert.equal(typeof registered.execute, 'function')
assert.equal(registered.parameters.required[0], 'url')
assert.equal(registered.parameters.properties.includeDanmaku.default, true)
assert.equal(registered.parameters.properties.keepMedia.default, true)

const normalized = __test.normalizeOptions({ url: 'https://www.bilibili.com/video/BV1cK4y1L7Am/?p=64', keepMedia: false, includeOcr: false })
const args = __test.buildCliArgs(normalized, here + '/..')
assert.ok(args.includes('--no-media'))
assert.ok(args.includes('--no-ocr'))
assert.ok(args.includes('--language'))
assert.ok(args[0].endsWith('extract_video.py'))

const progressJob = { logs: [], warnings: [], progress: 0, stage: '', message: '' }
__test.interpretCliLine(progressJob, '  3/5 本地语音识别（faster-whisper，CPU）…\n')
__test.interpretCliLine(progressJob, '  识别进度 00:10 / 01:16\n')
assert.ok(progressJob.progress > 15 && progressJob.progress < 65)
assert.equal(progressJob.stage, '语音识别')
__test.interpretCliLine(progressJob, '  弹幕 10 条（去重后；分段 1/1）\n')
assert.equal(progressJob.progress, Math.max(progressJob.progress, 15))

const sample = __test.parseOutputDir('x\n  输出目录: E:\\dsh\\bili-ai-subtitles\\outputs\\p64\nfoo\n')
assert.equal(sample, path.resolve('E:\\dsh\\bili-ai-subtitles\\outputs\\p64'))

const sampleManifest = {
  source: { title: '演示视频' },
  transcript: { cueCount: 29, lowConfidenceSegmentCount: 5 },
  visuals: { keyframeCount: 8, screenSegmentCount: 3, ocrError: null },
  danmaku: { available: true, uniqueCount: 4, apiReportedCount: 4, apiCountShortfall: 0, warnings: [] },
}
const result = __test.summarizeManifest(sampleManifest, path.join(here, '..', 'outputs', 'p64'))
assert.equal(result.ok, true)
assert.equal(result.cues, 29)
assert.equal(result.keyframes, 8)
assert.equal(result.screenSegments, 3)
assert.equal(result.danmakuUnique, 4)
assert.equal(result.danmakuApiReported, 4)
assert.ok(Array.isArray(result.warnings))
assert.ok(registered.output.schema.required.every((key) => key in result))
assert.ok(registered.output.render({}, result)[0].text.includes('未生成摘要'))

// Client half: load the browser module factory against a tiny React/ctx stub.
let clientRegistration = null
globalThis.window = { __ModuleLoader__: { load(entry) { clientRegistration = entry } } }
await import('./client.js')
assert.equal(clientRegistration.id, 'dsh-video-content-extractor')
const fakeReact = {
  createElement() { return null }, useState() { return [null, () => {}] },
  useEffect() {}, useRef(value) { return { current: value } }, Fragment: Symbol('fragment'),
}
const clientModule = clientRegistration.factory((name) => {
  assert.equal(name, 'react')
  return fakeReact
})
assert.deepEqual(clientModule.inject, ['slots', 'locale'])
let section = null
let iconLike = null
let localeDictionaries = null
let clientEffectCount = 0
const fakeClientCtx = {
  effect(fn) { clientEffectCount += 1; const dispose = fn(); assert.equal(typeof dispose, 'function') },
  locale: {
    bind(namespace) { assert.equal(namespace, 'videoExtractor'); return (key) => key },
    register(namespace, dictionaries) { localeDictionaries = { namespace, ...dictionaries }; return () => {} },
  },
  slots: {
    inject(name, fn) {
      assert.equal(name, 'settings.section')
      return fn()
    },
    register(options, component) { section = { options, component }; iconLike = component; return () => {} },
  },
}
clientModule.apply(fakeClientCtx)
assert.equal(section.options.name, 'settings.section')
assert.equal(section.options.id, 'video-extractor')
assert.equal(typeof section.options.label, 'function')
assert.equal(section.options.label(), 'nav')
assert.equal(typeof section.component, 'function')
assert.ok(clientEffectCount >= 2)
assert.deepEqual(Object.keys(localeDictionaries.zh).sort(), Object.keys(localeDictionaries.en).sort())
assert.ok(localeDictionaries.zh.tabTimeline && localeDictionaries.en.tabTimeline)

console.log('DSH plugin smoke test OK')
console.log(JSON.stringify({ tool: registered.name, effectUsed, sampleOutput: result.outputDir, cues: result.cues, keyframes: result.keyframes, danmaku: result.danmakuUnique }))
