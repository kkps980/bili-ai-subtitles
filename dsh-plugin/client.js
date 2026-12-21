/* DSH Client plugin: a visual settings page for the Video Content Extractor. */
window.__ModuleLoader__.load({
  id: 'dsh-video-content-extractor',
  factory(require) {
    const React = require('react')
    const h = React.createElement
    const { useState, useEffect, useRef } = React

    const NS = 'videoExtractor'
    const API_BASE = '/plugins/video-content-extractor/api'

    const zh = {
      nav: '视频提取器',
      title: '视频内容提取器',
      subtitle: '把视频链接提取成可追溯的原始内容档案：逐字稿、全部接口返回弹幕、关键帧与 OCR。不做摘要。',
      local: '本地运行',
      urlLabel: '视频链接',
      urlPlaceholder: '粘贴单个视频链接，例如 https://www.bilibili.com/video/BV.../?p=1',
      submit: '开始提取',
      submitting: '正在提交…',
      inputEmpty: '请先粘贴一个视频链接。',
      language: '语音识别语言',
      languageZh: '中文',
      languageAuto: '自动检测',
      languageEn: 'English',
      languageJa: '日本語',
      languageKo: '한국어',
      optionsLabel: '选项',
      includeVisual: '画面关键帧 + 屏幕 OCR',
      includeDanmaku: '全部B站弹幕（接口返回的每一条）',
      keepMedia: '保留原始音视频流',
      advanced: '画面选项',
      videoHeight: '视频流高度上限',
      height720: '720p（默认）',
      height1080: '1080p',
      maxFrames: '最多关键帧',
      queue: '排队中',
      running: '正在提取',
      done: '已完成',
      error: '失败',
      cancelled: '已取消',
      currentTask: '当前任务',
      noTasks: '还没有任务。在上方粘贴视频链接开始。',
      recentTasks: '最近任务',
      loading: '加载中…',
      progress: '进度',
      elapsed: '已用时',
      stage: '阶段',
      status: '状态',
      resultTitle: '提取完成（未生成摘要）',
      cues: '短字幕',
      lowConfidence: '低置信段',
      keyframes: '关键帧',
      screenSegments: 'OCR 屏幕段',
      danmakuSaved: '已保存弹幕',
      danmakuDeclared: '分P接口声明',
      openFolder: '打开输出文件夹',
      openingFolder: '正在打开…',
      openRequested: '已请求在文件管理器中打开输出文件夹。',
      copiedPath: '路径已复制',
      copyPath: '复制输出路径',
      openFailed: '无法打开输出文件夹',
      outputNote: '原始档案保存在这个目录；下面只预览文本或图片，不会把全文塞进对话。',
      preview: '内容预览',
      tabTimeline: '时间线',
      tabTranscript: '逐字稿',
      tabDanmaku: '弹幕',
      tabScreenText: '屏幕文字',
      tabContact: '关键帧总览',
      previewLoading: '正在读取内容…',
      previewFailed: '无法读取预览文件',
      logs: '运行日志',
      showLogs: '查看运行日志',
      noLogs: '等待提取器输出…',
      cancel: '取消任务',
      cancelling: '正在取消…',
      statusUnavailable: '无法连接插件的本地界面接口。请确认插件已启用并刷新页面。',
      lowConfidenceNote: '⚠ 表示低置信度，建议回看原视频核对。',
      disclaimer: '弹幕受B站接口上限影响时会如实记录差额；画面与 OCR 是抽样，不是逐帧视频。',
      warnings: '提示',
      submitFailed: '提交失败',
      copyFailed: '复制失败',
      taskExpired: '任务不存在或已过期（DSH 重启后历史任务会清空）。',
    }

    const en = {
      nav: 'Video extractor',
      title: 'Video content extractor',
      subtitle: 'Turn a video link into a traceable raw content pack: transcript, every API-returned danmaku, keyframes and OCR. No summary.',
      local: 'Runs locally',
      urlLabel: 'Video URL',
      urlPlaceholder: 'Paste one video URL, e.g. https://www.bilibili.com/video/BV.../?p=1',
      submit: 'Start extraction',
      submitting: 'Submitting…',
      inputEmpty: 'Paste a video URL first.',
      language: 'Speech language',
      languageZh: 'Chinese',
      languageAuto: 'Auto detect',
      languageEn: 'English',
      languageJa: 'Japanese',
      languageKo: 'Korean',
      optionsLabel: 'Options',
      includeVisual: 'Visual keyframes + screen OCR',
      includeDanmaku: 'All Bilibili danmaku returned by the API',
      keepMedia: 'Keep original audio/video streams',
      advanced: 'Video options',
      videoHeight: 'Video stream height limit',
      height720: '720p (default)',
      height1080: '1080p',
      maxFrames: 'Max keyframes',
      queue: 'Queued',
      running: 'Running',
      done: 'Done',
      error: 'Failed',
      cancelled: 'Cancelled',
      currentTask: 'Current task',
      noTasks: 'No tasks yet. Paste a video link above to start.',
      recentTasks: 'Recent tasks',
      loading: 'Loading…',
      progress: 'Progress',
      elapsed: 'Elapsed',
      stage: 'Stage',
      status: 'Status',
      resultTitle: 'Extraction complete (no summary generated)',
      cues: 'Short cues',
      lowConfidence: 'Low-confidence segments',
      keyframes: 'Keyframes',
      screenSegments: 'OCR screen segments',
      danmakuSaved: 'Danmaku saved',
      danmakuDeclared: 'Declared for this part',
      openFolder: 'Open output folder',
      openingFolder: 'Opening…',
      openRequested: 'Asked the file manager to open the output folder.',
      copiedPath: 'Path copied',
      copyPath: 'Copy output path',
      openFailed: 'Could not open the output folder',
      outputNote: 'Raw artifacts stay in this directory; only text or images are previewed below. The full text is not sent into the chat.',
      preview: 'Content preview',
      tabTimeline: 'Timeline',
      tabTranscript: 'Transcript',
      tabDanmaku: 'Danmaku',
      tabScreenText: 'Screen text',
      tabContact: 'Keyframe overview',
      previewLoading: 'Loading content…',
      previewFailed: 'Could not load the preview',
      logs: 'Run log',
      showLogs: 'Show run log',
      noLogs: 'Waiting for extractor output…',
      cancel: 'Cancel task',
      cancelling: 'Cancelling…',
      statusUnavailable: 'Cannot reach the plugin local API. Make sure the plugin is enabled and reload the page.',
      lowConfidenceNote: '⚠ marks low-confidence ASR output; check those moments in the original video.',
      disclaimer: 'Bilibili may cap anonymous danmaku on popular videos; the manifest records the gap. Keyframes and OCR are sampled, not a frame-by-frame video.',
      warnings: 'Notices',
      submitFailed: 'Submit failed',
      copyFailed: 'Copy failed',
      taskExpired: 'This task does not exist or has expired (history clears when DSH restarts).',
    }

    const CSS = `
.ve-page { display:flex; flex-direction:column; gap:16px; width:100%; max-width:920px; margin:0 auto; padding:4px 2px 36px; box-sizing:border-box; color:var(--dsw-alias-label-primary); font-size:13px; line-height:1.55; }
.ve-page * { box-sizing:border-box; }
.ve-hero { display:flex; align-items:flex-start; gap:12px; }
.ve-logo { width:42px; height:42px; border-radius:12px; flex:none; display:flex; align-items:center; justify-content:center; color:var(--dsw-alias-brand-primary); background:var(--dsw-alias-bg-layer-1); border:1px solid var(--dsw-alias-border-l1); }
.ve-hero-copy { flex:1 1 0; min-width:0; }
.ve-h1 { margin:0; font-size:20px; line-height:1.3; font-weight:650; letter-spacing:.01em; }
.ve-sub { margin:5px 0 0; color:var(--dsw-alias-label-secondary); }
.ve-tag { display:inline-block; margin-left:6px; padding:1px 7px; border:1px solid var(--dsw-alias-border-l1); border-radius:999px; color:var(--dsw-alias-label-secondary); font-size:10px; font-weight:500; vertical-align:2px; white-space:nowrap; }
.ve-card { background:var(--dsw-alias-bg-layer-1); border:1px solid var(--dsw-alias-border-l1); border-radius:12px; padding:16px; }
.ve-card-title { margin:0 0 10px; font-size:14px; font-weight:650; }
.ve-label { display:block; margin-bottom:6px; font-weight:600; }
.ve-input-row { display:flex; align-items:stretch; gap:8px; flex-wrap:wrap; }
.ve-input, .ve-select, .ve-number { background:var(--dsw-alias-bg-base); color:var(--dsw-alias-label-primary); border:1px solid var(--dsw-alias-border-l2); border-radius:8px; font:inherit; outline:none; }
.ve-input { flex:1 1 280px; min-width:0; padding:9px 11px; }
.ve-select { padding:6px 8px; }
.ve-number { width:76px; padding:6px 8px; }
.ve-input:focus, .ve-select:focus, .ve-number:focus { border-color:var(--dsw-alias-brand-primary); }
.ve-btn { display:inline-flex; align-items:center; justify-content:center; gap:6px; padding:8px 14px; border-radius:8px; border:1px solid var(--dsw-alias-border-l2); background:var(--dsw-alias-bg-layer-2); color:var(--dsw-alias-label-primary); font:inherit; font-weight:600; cursor:pointer; white-space:nowrap; }
.ve-btn:hover:not(:disabled) { border-color:var(--dsw-alias-brand-primary); }
.ve-btn:disabled { opacity:.55; cursor:not-allowed; }
.ve-btn-primary { background:var(--dsw-alias-brand-primary); border-color:var(--dsw-alias-brand-primary); color:var(--dsw-alias-bg-base); }
.ve-btn-small { padding:5px 10px; font-size:12px; font-weight:500; }
.ve-options { display:flex; flex-wrap:wrap; align-items:center; gap:10px 20px; margin-top:14px; padding-top:12px; border-top:1px solid var(--dsw-alias-border-l1); }
.ve-option-title { color:var(--dsw-alias-label-secondary); }
.ve-check { display:inline-flex; align-items:center; gap:6px; cursor:pointer; user-select:none; }
.ve-check input { width:15px; height:15px; margin:0; accent-color:var(--dsw-alias-brand-primary); cursor:pointer; }
.ve-select-inline { display:inline-flex; align-items:center; gap:6px; color:var(--dsw-alias-label-secondary); }
.ve-advanced { margin-top:10px; color:var(--dsw-alias-label-secondary); }
.ve-advanced summary { cursor:pointer; width:max-content; user-select:none; }
.ve-advanced-row { display:flex; flex-wrap:wrap; gap:14px 24px; margin-top:10px; }
.ve-error { color:var(--dsw-alias-state-error-primary); overflow-wrap:anywhere; }
.ve-hint { color:var(--dsw-alias-label-secondary); font-size:11.5px; }
.ve-status-list { display:flex; flex-direction:column; gap:12px; }
.ve-job-card { padding:14px 16px; border:1px solid var(--dsw-alias-border-l1); border-radius:12px; background:var(--dsw-alias-bg-layer-1); }
.ve-job-head { display:flex; align-items:center; gap:8px; flex-wrap:wrap; }
.ve-job-title { flex:1 1 200px; min-width:0; font-weight:600; overflow-wrap:anywhere; }
.ve-badge { display:inline-flex; align-items:center; gap:5px; padding:2px 8px; border-radius:999px; font-size:11px; font-weight:600; border:1px solid var(--dsw-alias-border-l1); color:var(--dsw-alias-label-secondary); white-space:nowrap; }
.ve-dot { width:7px; height:7px; border-radius:50%; background:var(--dsw-alias-state-idle-primary); flex:none; }
.ve-badge[data-state="running"] { color:var(--dsw-alias-brand-primary); border-color:var(--dsw-alias-brand-primary); }
.ve-badge[data-state="running"] .ve-dot { background:var(--dsw-alias-brand-primary); }
.ve-badge[data-state="queued"] .ve-dot { background:var(--dsw-alias-state-warn-primary); }
.ve-badge[data-state="done"] { color:var(--dsw-alias-state-success-primary); }
.ve-badge[data-state="done"] .ve-dot { background:var(--dsw-alias-state-success-primary); }
.ve-badge[data-state="error"] { color:var(--dsw-alias-state-error-primary); border-color:var(--dsw-alias-state-error-primary); }
.ve-badge[data-state="error"] .ve-dot { background:var(--dsw-alias-state-error-primary); }
.ve-progress-track { height:8px; margin-top:10px; border-radius:999px; background:var(--dsw-alias-bg-layer-2); overflow:hidden; }
.ve-progress-bar { height:100%; border-radius:999px; background:var(--dsw-alias-brand-primary); transition:width .35s ease; }
.ve-progress-meta { display:flex; flex-wrap:wrap; gap:6px 16px; margin-top:8px; color:var(--dsw-alias-label-secondary); font-size:12px; }
.ve-job-url { margin-top:4px; color:var(--dsw-alias-label-secondary); font-size:12px; overflow-wrap:anywhere; }
.ve-log { margin:10px 0 0; max-height:190px; overflow:auto; padding:10px 12px; border:1px solid var(--dsw-alias-border-l1); border-radius:8px; background:var(--dsw-alias-bg-base); color:var(--dsw-alias-label-secondary); font:11.5px/1.65 ui-monospace, SFMono-Regular, Consolas, "Liberation Mono", monospace; white-space:pre-wrap; overflow-wrap:anywhere; }
.ve-logs-details { margin-top:10px; color:var(--dsw-alias-label-secondary); }
.ve-logs-details summary { cursor:pointer; width:max-content; user-select:none; }
.ve-stats { display:grid; grid-template-columns:repeat(auto-fit, minmax(126px, 1fr)); gap:8px; margin-top:12px; }
.ve-stat { padding:10px 12px; border:1px solid var(--dsw-alias-border-l1); border-radius:10px; background:var(--dsw-alias-bg-layer-2); min-width:0; }
.ve-stat b { display:block; font-size:20px; line-height:1.25; font-variant-numeric:tabular-nums; }
.ve-stat span { display:block; margin-top:2px; color:var(--dsw-alias-label-secondary); font-size:11.5px; overflow-wrap:anywhere; }
.ve-warnings { margin:12px 0 0; padding:9px 12px; border:1px solid var(--dsw-alias-border-l1); border-radius:8px; color:var(--dsw-alias-label-secondary); }
.ve-warnings strong { color:var(--dsw-alias-label-primary); }
.ve-warnings ul { margin:4px 0 0; padding-left:20px; }
.ve-output-row { display:flex; flex-wrap:wrap; align-items:center; gap:8px; margin-top:12px; }
.ve-path { flex:1 1 260px; min-width:0; padding:6px 9px; border-radius:7px; border:1px solid var(--dsw-alias-border-l1); background:var(--dsw-alias-bg-base); color:var(--dsw-alias-label-secondary); font:11.5px/1.5 ui-monospace, SFMono-Regular, Consolas, monospace; overflow-wrap:anywhere; }
.ve-preview { margin-top:14px; border:1px solid var(--dsw-alias-border-l1); border-radius:10px; background:var(--dsw-alias-bg-base); overflow:hidden; }
.ve-tabs { display:flex; flex-wrap:wrap; gap:4px; padding:7px; border-bottom:1px solid var(--dsw-alias-border-l1); background:var(--dsw-alias-bg-layer-2); }
.ve-tab { padding:5px 10px; border:1px solid transparent; border-radius:6px; background:transparent; color:var(--dsw-alias-label-secondary); font:inherit; font-size:12px; cursor:pointer; }
.ve-tab:hover { color:var(--dsw-alias-label-primary); }
.ve-tab[data-active="true"] { background:var(--dsw-alias-bg-base); border-color:var(--dsw-alias-border-l1); color:var(--dsw-alias-label-primary); font-weight:600; }
.ve-preview-body { padding:12px 14px; }
.ve-preview-body pre { margin:0; max-height:470px; overflow:auto; color:var(--dsw-alias-label-primary); font:12px/1.65 ui-monospace, SFMono-Regular, Consolas, "Liberation Mono", monospace; white-space:pre-wrap; overflow-wrap:anywhere; }
.ve-preview-body img { display:block; max-width:100%; height:auto; margin:0 auto; border-radius:6px; }
.ve-empty { color:var(--dsw-alias-label-secondary); padding:14px 2px; }
.ve-history { display:flex; flex-direction:column; gap:4px; }
.ve-history-item { display:flex; align-items:center; gap:10px; width:100%; padding:8px 10px; border:1px solid transparent; border-radius:8px; background:transparent; color:inherit; font:inherit; text-align:left; cursor:pointer; }
.ve-history-item:hover { background:var(--dsw-alias-bg-layer-2); }
.ve-history-item[data-active="true"] { background:var(--dsw-alias-bg-layer-2); border-color:var(--dsw-alias-border-l2); }
.ve-history-text { flex:1 1 0; min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.ve-history-count { color:var(--dsw-alias-label-secondary); font-size:11px; white-space:nowrap; }
.ve-btn-ghost { background:transparent; }
.ve-note { color:var(--dsw-alias-label-secondary); font-size:11.5px; margin:0; }
.ve-visually-hidden { position:absolute; width:1px; height:1px; margin:-1px; padding:0; overflow:hidden; clip:rect(0 0 0 0); white-space:nowrap; border:0; }
.ve-btn:focus-visible, .ve-input:focus-visible, .ve-select:focus-visible, .ve-number:focus-visible, .ve-tab:focus-visible, .ve-history-item:focus-visible, .ve-check input:focus-visible, summary:focus-visible { outline:2px solid var(--dsw-alias-brand-primary); outline-offset:2px; }
@media (max-width: 560px) {
  .ve-card { padding:13px; }
  .ve-h1 { font-size:18px; }
  .ve-btn-primary { flex:1 1 100%; }
  .ve-options { align-items:flex-start; }
}
`

    function Icon({ size = 22 }) {
      return h('svg', { viewBox: '0 0 36 36', width: size, height: size, fill: 'none', 'aria-hidden': true },
        h('rect', { x: 4.5, y: 6.5, width: 27, height: 23, rx: 6, stroke: 'currentColor', strokeWidth: 2.4 }),
        h('path', { d: 'M15 12.8L23.2 18L15 23.2V12.8Z', fill: 'currentColor' }),
        h('path', { d: 'M9.5 24.8H21', stroke: 'currentColor', strokeWidth: 2.2, strokeLinecap: 'round', opacity: 0.55 }),
        h('path', { d: 'M9.5 11.2H18', stroke: 'currentColor', strokeWidth: 2.2, strokeLinecap: 'round', opacity: 0.55 }),
      )
    }

    function formatClock(seconds) {
      const s = Math.max(0, Math.floor(Number(seconds) || 0))
      const hours = Math.floor(s / 3600)
      const minutes = Math.floor((s % 3600) / 60)
      const secs = s % 60
      return hours > 0
        ? `${hours}:${String(minutes).padStart(2, '0')}:${String(secs).padStart(2, '0')}`
        : `${String(minutes).padStart(2, '0')}:${String(secs).padStart(2, '0')}`
    }

    function stateKey(state) {
      if (state === 'queued') return 'queue'
      if (state === 'running') return 'running'
      if (state === 'done') return 'done'
      if (state === 'error') return 'error'
      if (state === 'cancelled') return 'cancelled'
      return 'queue'
    }

    async function readJson(path, init) {
      let response
      try {
        response = await fetch(API_BASE + path, init)
      } catch (error) {
        throw new Error(error && error.message ? error.message : String(error))
      }
      const text = await response.text()
      let data = null
      try { data = text ? JSON.parse(text) : null } catch { /* non-JSON error body */ }
      if (!response.ok) {
        const error = new Error((data && data.error) || `HTTP ${response.status}`)
        error.status = response.status
        throw error
      }
      return data
    }

    function artifactTabs(t) {
      return [
        { path: 'timeline.md', label: t('tabTimeline'), kind: 'text' },
        { path: 'transcript.md', label: t('tabTranscript'), kind: 'text' },
        { path: 'danmaku.md', label: t('tabDanmaku'), kind: 'text' },
        { path: 'screen-text.md', label: t('tabScreenText'), kind: 'text' },
        { path: 'frames/contact_sheet.jpg', label: t('tabContact'), kind: 'image' },
      ]
    }

    function JobBadge({ state, t }) {
      return h('span', { className: 've-badge', 'data-state': state },
        h('span', { className: 've-dot', 'aria-hidden': true }),
        t(stateKey(state)),
      )
    }

    function Stat({ value, label }) {
      return h('div', { className: 've-stat' }, h('b', null, value), h('span', null, label))
    }

    function Preview({ job, tabs, t }) {
      const [selected, setSelected] = useState('timeline.md')
      const [text, setText] = useState('')
      const [loading, setLoading] = useState(false)
      const [error, setError] = useState('')
      const [imageError, setImageError] = useState(false)
      useEffect(() => { setSelected('timeline.md'); setText(''); setError(''); setImageError(false) }, [job.id])
      const active = tabs.find((tab) => tab.path === selected) || tabs[0]
      const activeIndex = Math.max(0, tabs.findIndex((tab) => tab.path === active.path))
      useEffect(() => { setImageError(false) }, [active.path])
      useEffect(() => {
        if (job.state !== 'done' || active.kind !== 'text') { setLoading(false); setError(''); return undefined }
        let cancelled = false
        setLoading(true)
        setError('')
        fetch(`${API_BASE}/jobs/${encodeURIComponent(job.id)}/file?path=${encodeURIComponent(active.path)}`)
          .then(async (response) => {
            if (!response.ok) {
              let message = `HTTP ${response.status}`
              try { const body = await response.json(); if (body && body.error) message = body.error } catch { /* ignore */ }
              throw new Error(message)
            }
            return response.text()
          })
          .then((value) => { if (!cancelled) setText(value) })
          .catch((err) => { if (!cancelled) { setError(err && err.message ? err.message : String(err)); setText('') } })
          .finally(() => { if (!cancelled) setLoading(false) })
        return () => { cancelled = true }
      }, [job.id, job.state, active.path])
      const imageUrl = `${API_BASE}/jobs/${encodeURIComponent(job.id)}/file?path=${encodeURIComponent(active.path)}`
      return h('div', { className: 've-preview' },
        h('div', { className: 've-tabs', role: 'tablist', 'aria-label': t('preview') },
          tabs.map((tab, index) => h('button', {
            key: tab.path,
            id: `ve-tab-${job.id}-${index}`,
            type: 'button',
            role: 'tab',
            'aria-selected': selected === tab.path,
            'aria-controls': `ve-tabpanel-${job.id}`,
            className: 've-tab',
            'data-active': String(selected === tab.path),
            onClick: () => setSelected(tab.path),
          }, tab.label)),
        ),
        h('div', { id: `ve-tabpanel-${job.id}`, className: 've-preview-body', role: 'tabpanel', 'aria-labelledby': `ve-tab-${job.id}-${activeIndex}` },
          loading ? h('div', { className: 've-empty' }, t('previewLoading'))
            : error ? h('div', { className: 've-error' }, `${t('previewFailed')}：${error}`)
              : active.kind === 'image'
                ? imageError
                  ? h('div', { className: 've-error' }, `${t('previewFailed')}：${t('tabContact')}`)
                  : h('img', { src: imageUrl, alt: t('tabContact'), onError: () => setImageError(true) })
                : h('pre', null, text || ' '),
        ),
      )
    }

    function Result({ job, t }) {
      const [copied, setCopied] = useState(false)
      const [openError, setOpenError] = useState('')
      const [copyError, setCopyError] = useState('')
      const [openMessage, setOpenMessage] = useState('')
      const [revealing, setRevealing] = useState(false)
      useEffect(() => { setCopied(false); setOpenError(''); setCopyError(''); setOpenMessage(''); setRevealing(false) }, [job.id])
      const result = job.result
      if (!result) return null
      const tabs = artifactTabs(t).filter((tab) => tab.kind !== 'image' || result.keyframes > 0)
      return h('div', { style: { marginTop: '12px' } },
        h('div', { className: 've-card-title', style: { marginBottom: '2px' } }, t('resultTitle')),
        h('div', { className: 've-job-url' }, result.title),
        h('div', { className: 've-stats' },
          h(Stat, { value: result.cues, label: t('cues') }),
          h(Stat, { value: result.keyframes, label: t('keyframes') }),
          h(Stat, { value: result.screenSegments, label: t('screenSegments') }),
          h(Stat, { value: result.danmakuUnique, label: t('danmakuSaved') }),
          h(Stat, { value: `${result.lowConfidenceSegments}`, label: t('lowConfidence') }),
          h(Stat, { value: result.danmakuApiReported, label: t('danmakuDeclared') }),
        ),
        result.lowConfidenceSegments > 0 ? h('p', { className: 've-hint', style: { margin: '8px 0 0' } }, t('lowConfidenceNote')) : null,
        result.warnings && result.warnings.length > 0 ? h('div', { className: 've-warnings', role: 'status' },
          h('strong', null, t('warnings')),
          h('ul', null, result.warnings.map((warning, index) => h('li', { key: index }, warning))),
        ) : null,
        h('div', { className: 've-output-row' },
          h('code', { className: 've-path' }, result.outputDir),
          h('button', {
            type: 'button', className: 've-btn ve-btn-small',
            onClick: () => {
              setCopyError('')
              setCopied(false)
              if (!navigator.clipboard) { setCopyError(t('copyFailed')); return }
              navigator.clipboard.writeText(result.outputDir).then(() => {
                setCopyError('')
                setCopied(true)
                window.setTimeout(() => setCopied(false), 1800)
              }).catch(() => setCopyError(t('copyFailed')))
            },
          }, copied ? t('copiedPath') : t('copyPath')),
          h('button', {
            type: 'button', className: 've-btn ve-btn-small', disabled: revealing,
            onClick: () => {
              setOpenError('')
              setOpenMessage('')
              setRevealing(true)
              readJson(`/jobs/${encodeURIComponent(job.id)}/reveal`, { method: 'POST' })
                .then(() => setOpenMessage(t('openRequested')))
                .catch((err) => setOpenError(err.message || t('openFailed')))
                .finally(() => setRevealing(false))
            },
          }, revealing ? t('openingFolder') : t('openFolder')),
        ),
        openError ? h('div', { className: 've-error', role: 'alert' }, openError) : null,
        copyError ? h('div', { className: 've-error', role: 'alert' }, copyError) : null,
        openMessage ? h('div', { className: 've-hint', role: 'status', style: { margin: '6px 0 0' } }, openMessage) : null,
        h('p', { className: 've-hint', style: { margin: '6px 0 0' } }, t('outputNote')),
        h(Preview, { job, tabs, t }),
      )
    }

    function JobCard({ job, t, onCancel, cancelBusy }) {
      const logRef = useRef(null)
      const result = job.result
      const active = job.state === 'queued' || job.state === 'running'
      const logs = job.logs || []
      const pendingCancel = cancelBusy || job.message === '正在取消…'
      const announcement = active
        ? `${job.stage || ''} ${Math.round(job.progress || 0)}%`
        : job.state === 'done' ? t('resultTitle') : job.state === 'error' ? t('error') : job.state === 'cancelled' ? t('cancelled') : ''
      useEffect(() => {
        const element = logRef.current
        if (active && element) element.scrollTop = element.scrollHeight
      }, [active, logs.length])
      return h('section', { className: 've-job-card' },
        h('div', { className: 've-visually-hidden', role: 'status', 'aria-live': 'polite' }, announcement),
        h('div', { className: 've-job-head' },
          h('span', { className: 've-job-title' }, result?.title || job.url),
          h(JobBadge, { state: job.state, t }),
        ),
        !result ? h('div', { className: 've-job-url' }, job.url) : null,
        active ? h(React.Fragment, null,
          h('div', { className: 've-progress-track', role: 'progressbar', 'aria-label': t('progress'), 'aria-valuemin': 0, 'aria-valuemax': 100, 'aria-valuenow': Math.round(job.progress || 0), 'aria-valuetext': `${Math.round(job.progress || 0)}% ${job.stage || ''}` },
            h('div', { className: 've-progress-bar', style: { width: `${Math.max(0, Math.min(100, Number(job.progress) || 0))}%` } }),
          ),
          h('div', { className: 've-progress-meta' },
            h('span', null, `${t('stage')}: ${job.stage || ''}`),
            h('span', null, `${t('progress')}: ${Math.round(job.progress || 0)}%`),
            h('span', null, `${t('elapsed')}: ${formatClock(job.elapsedSeconds)}`),
          ),
          job.message ? h('div', { className: 've-hint', style: { marginTop: '6px', overflowWrap: 'anywhere' } }, job.message) : null,
        ) : null,
        active ? h('div', { className: 've-output-row' },
          h('button', { type: 'button', className: 've-btn ve-btn-small ve-btn-ghost', disabled: pendingCancel, onClick: () => onCancel(job.id) }, pendingCancel ? t('cancelling') : t('cancel')),
        ) : null,
        job.state === 'cancelled' ? h('p', { className: 've-hint', style: { margin: '8px 0 0' } }, job.message || t('cancelled')) : null,
        job.state === 'error' ? h('div', { className: 've-error', role: 'alert', style: { marginTop: '10px', whiteSpace: 'pre-wrap' } }, job.error || job.message || t('error')) : null,
        result ? h(Result, { job, t }) : null,
        logs.length > 0 ? h('details', { className: 've-logs-details', open: active ? true : undefined },
          h('summary', null, active ? t('logs') : t('showLogs')),
          h('pre', { ref: logRef, className: 've-log', 'aria-label': t('logs') }, logs.map((entry) => entry.text).join('\n')),
        ) : active ? h('div', { className: 've-hint', style: { marginTop: '8px' } }, t('noLogs')) : null,
      )
    }
    function VideoExtractorPage(props) {
      const t = typeof props.t === 'function' ? props.t : (key) => key
      const [url, setUrl] = useState('')
      const [language, setLanguage] = useState('zh')
      const [includeVisual, setIncludeVisual] = useState(true)
      const [includeDanmaku, setIncludeDanmaku] = useState(true)
      const [keepMedia, setKeepMedia] = useState(true)
      const [videoHeight, setVideoHeight] = useState(720)
      const [maxFrames, setMaxFrames] = useState('60')
      const [jobs, setJobs] = useState([])
      const [currentId, setCurrentId] = useState(null)
      const [currentJob, setCurrentJob] = useState(null)
      const [formError, setFormError] = useState('')
      const [pollError, setPollError] = useState('')
      const [detailError, setDetailError] = useState('')
      const [actionError, setActionError] = useState('')
      const [loaded, setLoaded] = useState(false)
      const [submitting, setSubmitting] = useState(false)
      const [cancelBusy, setCancelBusy] = useState(false)
      const currentIdRef = useRef(null)
      useEffect(() => { currentIdRef.current = currentId }, [currentId])

      useEffect(() => {
        let stopped = false
        let timer = null
        async function tick() {
          try {
            let data
            try {
              data = await readJson('/jobs')
            } catch (error) {
              if (!stopped) setPollError(error.message || String(error))
              return
            }
            if (stopped) return
            const list = Array.isArray(data?.jobs) ? data.jobs : []
            setJobs(list)
            setPollError('')
            let id = currentIdRef.current
            if (!id && list.length > 0) {
              id = list[0].id
              currentIdRef.current = id
              setCurrentId(id)
            }
            if (id) {
              try {
                const detail = await readJson(`/jobs/${encodeURIComponent(id)}`)
                if (!stopped && currentIdRef.current === id) {
                  setCurrentJob(detail)
                  setDetailError('')
                }
              } catch (error) {
                if (!stopped && currentIdRef.current === id) {
                  if (error && error.status === 404) {
                    currentIdRef.current = null
                    setCurrentId(null)
                    setCurrentJob(null)
                    setDetailError(t('taskExpired'))
                  } else {
                    setDetailError(error.message || String(error))
                  }
                }
              }
            } else if (!stopped) {
              setCurrentJob(null)
            }
          } catch (error) {
            if (!stopped) setPollError(error.message || String(error))
          } finally {
            if (!stopped) {
              setLoaded(true)
              timer = window.setTimeout(tick, 1000)
            }
          }
        }
        tick()
        return () => { stopped = true; if (timer) window.clearTimeout(timer) }
      }, [])

      async function onSubmit(event) {
        event.preventDefault()
        const trimmed = url.trim()
        if (!trimmed) { setFormError(t('inputEmpty')); return }
        const framesForSubmit = Math.min(1000, Math.max(2, Math.floor(Number(maxFrames) || 60)))
        setSubmitting(true)
        setFormError('')
        setActionError('')
        try {
          const created = await readJson('/jobs', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              url: trimmed, language, includeVisual, includeOcr: true, includeDanmaku, keepMedia,
              videoHeight: Number(videoHeight), maxFrames: framesForSubmit,
            }),
          })
          currentIdRef.current = created.id
          setCurrentId(created.id)
          setCurrentJob(created)
          setLoaded(true)
          setDetailError('')
          setJobs((previous) => [created, ...previous.filter((job) => job.id !== created.id)])
        } catch (error) {
          setFormError(error.message || String(error))
        } finally {
          setSubmitting(false)
        }
      }

      async function onCancel(id) {
        setCancelBusy(true)
        setActionError('')
        try {
          const canceled = await readJson(`/jobs/${encodeURIComponent(id)}/cancel`, { method: 'POST' })
          if (currentIdRef.current === id) setCurrentJob(canceled)
        }
        catch (error) { setActionError(error.message || String(error)) }
        finally { setCancelBusy(false) }
      }

      async function selectJob(id) {
        currentIdRef.current = id
        setCurrentId(id)
        setActionError('')
        setDetailError('')
        try {
          const detail = await readJson(`/jobs/${encodeURIComponent(id)}`)
          if (currentIdRef.current === id) setCurrentJob(detail)
        } catch (error) {
          if (currentIdRef.current !== id) return
          if (error && error.status === 404) {
            currentIdRef.current = null
            setCurrentId(null)
            setCurrentJob(null)
            setDetailError(t('taskExpired'))
          } else {
            setDetailError(error.message || String(error))
          }
        }
      }

      const stateOf = (state) => t(stateKey(state))
      const recent = jobs.slice(0, 8)
      return h(React.Fragment, null,
        h('style', null, CSS),
        h('div', { className: 've-page' },
          h('div', { className: 've-hero' },
            h('div', { className: 've-logo' }, h(Icon, { size: 25 })),
            h('div', { className: 've-hero-copy' },
              h('h1', { className: 've-h1' }, t('title'), h('span', { className: 've-tag' }, t('local'))),
              h('p', { className: 've-sub' }, t('subtitle')),
            ),
          ),
          h('form', { className: 've-card', onSubmit, 'aria-label': t('title') },
            h('label', { className: 've-label', htmlFor: 've-url' }, t('urlLabel')),
            h('div', { className: 've-input-row' },
              h('input', {
                id: 've-url', className: 've-input', type: 'url', inputMode: 'url', autoComplete: 'off', spellCheck: false,
                placeholder: t('urlPlaceholder'), value: url, onChange: (event) => { setUrl(event.target.value); if (formError) setFormError('') },
                'aria-describedby': formError ? 've-form-error' : undefined,
              }),
              h('button', { type: 'submit', className: 've-btn ve-btn-primary', disabled: submitting }, submitting ? t('submitting') : t('submit')),
            ),
            formError ? h('div', { id: 've-form-error', className: 've-error', style: { marginTop: '8px' }, role: 'alert' }, formError) : null,
            h('div', { className: 've-options' },
              h('span', { className: 've-option-title' }, t('optionsLabel')),
              h('label', { className: 've-select-inline' },
                h('span', null, t('language')),
                h('select', { className: 've-select', value: language, onChange: (event) => setLanguage(event.target.value), 'aria-label': t('language') },
                  h('option', { value: 'zh' }, t('languageZh')),
                  h('option', { value: 'auto' }, t('languageAuto')),
                  h('option', { value: 'en' }, t('languageEn')),
                  h('option', { value: 'ja' }, t('languageJa')),
                  h('option', { value: 'ko' }, t('languageKo')),
                ),
              ),
              h('label', { className: 've-check' },
                h('input', { type: 'checkbox', checked: includeVisual, onChange: (event) => setIncludeVisual(event.target.checked) }),
                t('includeVisual'),
              ),
              h('label', { className: 've-check' },
                h('input', { type: 'checkbox', checked: includeDanmaku, onChange: (event) => setIncludeDanmaku(event.target.checked) }),
                t('includeDanmaku'),
              ),
              h('label', { className: 've-check' },
                h('input', { type: 'checkbox', checked: keepMedia, onChange: (event) => setKeepMedia(event.target.checked) }),
                t('keepMedia'),
              ),
            ),
            includeVisual ? h('details', { className: 've-advanced' },
              h('summary', null, t('advanced')),
              h('div', { className: 've-advanced-row' },
                h('label', { className: 've-select-inline' },
                  h('span', null, t('videoHeight')),
                  h('select', { className: 've-select', value: String(videoHeight), onChange: (event) => setVideoHeight(Number(event.target.value)) },
                    h('option', { value: '720' }, t('height720')),
                    h('option', { value: '1080' }, t('height1080')),
                  ),
                ),
                h('label', { className: 've-select-inline' },
                  h('span', null, t('maxFrames')),
                  h('input', {
                    className: 've-number', type: 'number', min: 2, max: 1000, step: 1, value: maxFrames,
                    onChange: (event) => setMaxFrames(event.target.value),
                    onBlur: () => setMaxFrames(String(Math.min(1000, Math.max(2, Math.floor(Number(maxFrames) || 60))))),
                  }),
                ),
              ),
            ) : null,
          ),
          pollError ? h('div', { className: 've-card ve-error', role: 'alert' }, `${t('statusUnavailable')} (${pollError})`) : null,
          detailError ? h('div', { className: 've-card ve-error', role: 'alert' }, detailError) : null,
          actionError ? h('div', { className: 've-card ve-error', role: 'alert' }, actionError) : null,
          h('div', { className: 've-status-list' },
            currentJob
              ? h(JobCard, { job: currentJob, t, onCancel, cancelBusy })
              : !loaded
                ? h('div', { className: 've-card ve-empty' }, t('loading'))
                : pollError || detailError
                  ? null
                  : h('div', { className: 've-card ve-empty' }, t('noTasks')),
          ),
          recent.length > 0 ? h('div', { className: 've-card' },
            h('h2', { className: 've-card-title' }, t('recentTasks')),
            h('div', { className: 've-history' },
              recent.map((job) => h('button', {
                key: job.id, type: 'button', className: 've-history-item', 'data-active': String(job.id === currentId),
                'aria-pressed': job.id === currentId, title: job.result?.title || job.url, onClick: () => selectJob(job.id),
              },
                h('span', { className: 've-dot', 'aria-hidden': true }),
                h('span', { className: 've-history-text' }, job.result?.title || job.url),
                h('span', { className: 've-history-count' }, `${stateOf(job.state)}${job.state === 'running' ? ` · ${Math.round(job.progress || 0)}%` : ''}`),
              )),
            ),
          ) : null,
          h('p', { className: 've-note' }, t('disclaimer')),
        ),
      )
    }

    return {
      inject: ['slots', 'locale'],
      apply(ctx) {
        const t = ctx.locale.bind(NS)
        ctx.effect(() => ctx.locale.register(NS, { zh, en }), 'video-extractor: locale')
        ctx.effect(() => ctx.slots.inject('settings.section', () => ctx.slots.register({
          name: 'settings.section',
          id: 'video-extractor',
          order: 35,
          label: () => t('nav'),
          locale: NS,
        }, VideoExtractorPage)), 'video-extractor: settings page')
      },
    }
  },
})
