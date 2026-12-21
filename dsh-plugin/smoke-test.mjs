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
assert.ok(pkg.files.includes('index.js') && pkg.files.includes('locale/*.json') && pkg.files.includes('icon.svg'))

let registered = null
let effectUsed = false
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
}
apply(fakeCtx, {})
assert.ok(effectUsed, 'apply should use ctx.effect')
assert.equal(registered.name, __test.TOOL_NAME)
assert.equal(registered.host, 'independent')
assert.equal(typeof registered.execute, 'function')
assert.equal(registered.parameters.required[0], 'url')
assert.equal(registered.parameters.properties.includeDanmaku.default, true)
assert.equal(registered.parameters.properties.keepMedia.default, true)

const args = __test.buildCliArgs({ url: 'https://www.bilibili.com/video/BV1cK4y1L7Am/?p=64', keepMedia: false, includeOcr: false }, here + '/..')
assert.ok(args.includes('--no-media'))
assert.ok(args.includes('--no-ocr'))
assert.ok(args.includes('--language'))
assert.ok(args[0].endsWith('extract_video.py'))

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

console.log('DSH plugin smoke test OK')
console.log(JSON.stringify({ tool: registered.name, effectUsed, sampleOutput: result.outputDir, cues: result.cues, keyframes: result.keyframes, danmaku: result.danmakuUnique }))
