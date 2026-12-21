(() => {
  'use strict'

  const form = document.getElementById('job-form')
  const urlInput = document.getElementById('video-url')
  const languageSelect = document.getElementById('language')
  const formError = document.getElementById('form-error')
  const cookieInput = document.getElementById('cookie-input')
  const submitButton = document.getElementById('submit-button')
  const jobPanel = document.getElementById('job-panel')
  const historyList = document.getElementById('history-list')
  const recentCount = document.getElementById('recent-count')
  const toast = document.getElementById('toast')
  const placeholderTemplate = jobPanel.firstElementChild.cloneNode(true)

  let jobs = []
  let currentId = null
  let currentDetail = null
  let lastRenderKey = ''
  let lastHistoryKey = ''
  let transcriptJobId = ''
  let transcriptText = null
  let transcriptError = ''
  let transcriptLoading = false
  let pollTimer = null
  let toastTimer = null

  const stateLabels = {
    queued: '排队中',
    running: '正在转写',
    done: '已完成',
    error: '失败',
    cancelled: '已取消',
  }

  function h(tag, attrs, ...children) {
    const node = document.createElement(tag)
    if (attrs) {
      for (const [key, value] of Object.entries(attrs)) {
        if (value === null || value === undefined || value === false) continue
        if (key === 'className') node.className = value
        else if (key === 'text') node.textContent = value
        else if (key === 'dataset') Object.assign(node.dataset, value)
        else if (value === true) node.setAttribute(key, '')
        else node.setAttribute(key, String(value))
      }
    }
    for (const child of children.flat()) {
      if (child === null || child === undefined || child === false) continue
      node.append(child instanceof Node ? child : document.createTextNode(String(child)))
    }
    return node
  }

  function formatClock(seconds) {
    const s = Math.max(0, Math.floor(Number(seconds) || 0))
    const hh = Math.floor(s / 3600)
    const mm = Math.floor((s % 3600) / 60)
    const ss = s % 60
    return hh > 0
      ? `${hh}:${String(mm).padStart(2, '0')}:${String(ss).padStart(2, '0')}`
      : `${String(mm).padStart(2, '0')}:${String(ss).padStart(2, '0')}`
  }

  function showToast(message) {
    toast.textContent = message
    toast.classList.add('show')
    window.clearTimeout(toastTimer)
    toastTimer = window.setTimeout(() => toast.classList.remove('show'), 2600)
  }

  async function copyText(value, successMessage) {
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(value)
        showToast(successMessage)
        return true
      }
    } catch { /* fall through to the legacy selection path */ }
    try {
      const holder = document.createElement('textarea')
      holder.value = value
      holder.setAttribute('readonly', '')
      holder.style.position = 'fixed'
      holder.style.left = '-10000px'
      document.body.append(holder)
      holder.select()
      const ok = document.execCommand('copy')
      holder.remove()
      if (ok) {
        showToast(successMessage)
        return true
      }
    } catch { /* ignore */ }
    showToast('复制失败，请手动选择文字或使用“下载 TXT”。')
    return false
  }

  async function readJson(path, options) {
    let response
    try {
      response = await fetch(path, options)
    } catch (error) {
      throw new Error(error && error.message ? error.message : String(error))
    }
    const text = await response.text()
    let data = null
    try { data = text ? JSON.parse(text) : null } catch { /* not JSON */ }
    if (!response.ok) {
      const error = new Error((data && data.error) || `HTTP ${response.status}`)
      error.status = response.status
      throw error
    }
    return data
  }

  function setFormError(message) {
    formError.textContent = message || ''
    formError.hidden = !message
  }

  function resetForJob(id) {
    currentId = id
    currentDetail = null
    lastRenderKey = ''
    lastHistoryKey = ''
    transcriptJobId = ''
    transcriptText = null
    transcriptError = ''
    transcriptLoading = false
  }

  function stateBadge(state) {
    return h('span', { className: 'badge', dataset: { state } },
      h('span', { className: 'dot', 'aria-hidden': 'true' }),
      stateLabels[state] || '排队中',
    )
  }

  function jobHeading(detail, kicker) {
    return h('div', { className: 'job-top' },
      h('div', { className: 'job-title-wrap' },
        h('div', { className: 'job-kicker', text: kicker }),
        h('h2', { className: 'job-title', text: detail.result?.title || detail.url }),
        h('div', { className: 'job-url', text: detail.url }),
      ),
      stateBadge(detail.state),
    )
  }

  function loadingCard() {
    return h('div', { className: 'card placeholder-card' },
      h('h2', { text: '正在读取任务…' }),
      h('p', { text: '请稍候。' }),
    )
  }

  function showPlaceholder() {
    jobPanel.replaceChildren(placeholderTemplate.cloneNode(true))
  }

  function renderConnectionIssue(message) {
    jobPanel.replaceChildren(h('div', { className: 'card error-card', role: 'alert' },
      h('h2', { text: '无法连接本地转写服务' }),
      h('pre', { text: `${message}\n\n请确认启动窗口还在运行，然后刷新此页面。` }),
    ))
  }

  function logDetails(detail) {
    const entries = Array.isArray(detail.logs) ? detail.logs : []
    if (!entries.length) return null
    return h('details', { className: 'log-details', open: detail.state === 'queued' || detail.state === 'running' ? true : undefined },
      h('summary', { text: detail.state === 'queued' || detail.state === 'running' ? '运行日志' : '查看运行日志' }),
      h('pre', { className: 'log-box', 'aria-label': '运行日志', text: entries.map((entry) => entry.text).join('\n') }),
    )
  }

  function renderActive(detail) {
    const active = detail.state === 'queued' || detail.state === 'running'
    const progress = Math.max(0, Math.min(100, Number(detail.progress) || 0))
    const cancel = h('button', { className: 'button button-small button-danger-soft', type: 'button', text: '取消任务' })
    cancel.addEventListener('click', async () => {
      cancel.disabled = true
      cancel.textContent = '正在取消…'
      try {
        const updated = await readJson(`/api/jobs/${encodeURIComponent(detail.id)}/cancel`, { method: 'POST' })
        if (currentId === detail.id) {
          currentDetail = updated
          maybeRender(updated)
        }
      } catch (error) {
        cancel.disabled = false
        cancel.textContent = '取消任务'
        showToast(error.message || String(error))
      }
    })
    jobPanel.replaceChildren(h('section', { className: 'card progress-card' },
      jobHeading(detail, detail.state === 'queued' ? '等待转写' : '正在转写'),
      h('div', { className: 'progress-box' },
        h('div', { className: 'stage-row' },
          h('span', { className: 'stage-label', text: detail.stage || '准备中' }),
          h('span', { className: 'stage-pct', text: `${Math.round(progress)}%` }),
        ),
        h('div', { className: 'progress-track', role: 'progressbar', 'aria-label': '转写进度', 'aria-valuemin': 0, 'aria-valuemax': 100, 'aria-valuenow': Math.round(progress), 'aria-valuetext': `${Math.round(progress)}% ${detail.stage || ''}` },
          h('div', { className: 'progress-fill', style: `width:${progress}%` }),
        ),
        h('div', { className: 'progress-meta' },
          h('span', {}, '阶段：', h('strong', { text: detail.stage || '准备中' })),
          h('span', null, `已用时 ${formatClock(detail.elapsedSeconds)}`),
        ),
        detail.message ? h('p', { className: 'job-message', text: detail.message }) : null,
        h('div', { className: 'job-actions' }, cancel),
        logDetails(detail),
      ),
    ))
    if (active) {
      const box = jobPanel.querySelector('.log-box')
      if (box) box.scrollTop = box.scrollHeight
    }
  }

  function renderError(detail, cancelled) {
    const cancel = cancelled ? null : h('button', { className: 'button button-small', type: 'button', text: '读取出错？查看日志' })
    if (cancel) cancel.addEventListener('click', () => {
      cancel.nextElementSibling?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
    })
    jobPanel.replaceChildren(h('section', { className: 'card job-card' },
      jobHeading(detail, cancelled ? '已取消' : '转写失败'),
      h('div', { className: 'error-card', role: 'alert', style: 'margin-top:16px' },
        h('h2', { text: cancelled ? '任务已取消' : '转写没有完成' }),
        h('pre', { text: cancelled ? (detail.message || '任务已取消。') : (detail.error || detail.message || '未知错误') }),
      ),
      logDetails(detail),
    ))
  }

  function transcriptBody(detail) {
    if (transcriptLoading || transcriptText === null) {
      if (transcriptError) {
        return h('div', { className: 'transcript-loading', role: 'alert', text: `文字稿读取失败：${transcriptError}` })
      }
      return h('div', { className: 'transcript-loading', text: '正在载入全文…' })
    }
    const lines = transcriptText.split(/\r?\n/).map((line) => line.trim()).filter(Boolean)
    if (!lines.length || (lines.length === 1 && lines[0] === '（没有识别出语音内容）')) {
      return h('p', { className: 'transcript-empty', text: '没有识别出语音内容。' })
    }
    return lines.map((line) => h('p', { className: 'transcript-paragraph', text: line }))
  }

  function renderDone(detail) {
    const result = detail.result
    const copyFull = h('button', { className: 'button button-small', type: 'button', text: '复制全文' })
    copyFull.addEventListener('click', async () => {
      if (typeof transcriptText !== 'string') return
      if (await copyText(transcriptText, '全文已复制，可以直接粘贴给 AI。')) {
        copyFull.textContent = '已复制'
        window.setTimeout(() => { copyFull.textContent = '复制全文' }, 1600)
      }
    })

    const download = h('a', {
      className: 'button button-small',
      href: `/api/jobs/${encodeURIComponent(detail.id)}/file?path=transcript.txt&download=1`,
      download: 'transcript.txt',
      text: '下载 TXT',
    })

    const saveButton = h('button', { className: 'button button-small button-save', type: 'button', text: '生成文字稿' })
    saveButton.addEventListener('click', async () => {
      saveButton.disabled = true
      saveButton.textContent = '正在生成…'
      try {
        const updated = await readJson(`/api/jobs/${encodeURIComponent(detail.id)}/save`, { method: 'POST' })
        if (currentId === detail.id) {
          currentDetail = updated
          maybeRender(updated)
        }
        showToast('文字稿已生成。')
      } catch (error) {
        saveButton.disabled = false
        saveButton.textContent = '生成文字稿'
        showToast(error.message || '生成文字稿失败。')
      }
    })

    let pathRow = null
    if (result.saved && result.outputDir) {
      const copyPath = h('button', { className: 'button button-small', type: 'button', text: '复制路径' })
      copyPath.addEventListener('click', async () => {
        if (await copyText(result.outputDir, '输出路径已复制。')) {
          copyPath.textContent = '已复制'
          window.setTimeout(() => { copyPath.textContent = '复制路径' }, 1600)
        }
      })

      const openFolder = h('button', { className: 'button button-small', type: 'button', text: '打开输出文件夹' })
      openFolder.addEventListener('click', async () => {
        openFolder.disabled = true
        openFolder.textContent = '正在打开…'
        try {
          await readJson(`/api/jobs/${encodeURIComponent(detail.id)}/reveal`, { method: 'POST' })
          showToast('已请求在文件管理器中打开输出文件夹。')
        } catch (error) {
          showToast(error.message || '无法打开输出文件夹。')
        } finally {
          openFolder.disabled = false
          openFolder.textContent = '打开输出文件夹'
        }
      })

      pathRow = h('div', { className: 'path-row' },
        h('span', { className: 'path-label', text: '输出目录（只含 TXT / SRT / VTT / 很小的 manifest.json；音视频不保留）' }),
        h('code', { className: 'path-code', text: result.outputDir }),
        copyPath,
        openFolder,
      )
    }

    const statValues = [
      [result.cues, '条字幕'],
      [result.characters, '个字符'],
      [formatClock(result.durationSeconds), '视频时长'],
      [result.lowConfidenceSegments, '低置信段', result.lowConfidenceSegments > 0],
    ]

    jobPanel.replaceChildren(h('section', { className: 'card job-card' },
      jobHeading(detail, '转写完成'),
      h('div', { className: 'stats' },
        statValues.map(([value, label, warn]) => h('div', { className: `stat${warn ? ' stat-warn' : ''}` },
          h('strong', { text: value }),
          h('span', { text: label }),
        )),
      ),
      result.lowConfidenceSegments > 0 ? h('p', { className: 'result-note warn', text: `有 ${result.lowConfidenceSegments} 段低置信内容；语音识别可能有错字，核对上下文或回听原视频会更可靠。` }) : h('p', { className: 'result-note', text: '语音识别结果仍可能有错字，重要内容建议核对上下文。' }),
      h('p', { className: 'result-note save-note' }, result.saved
        ? '文字稿文件已生成，文件很小，仅为纯文字/字幕/清单。'
        : '默认只在页面显示，不向磁盘写入文字稿。需要留档或发给别人时，再点“生成文字稿”。'),
      h('div', { className: 'transcript-frame' },
        h('div', { className: 'transcript-bar' },
          h('span', { className: 'transcript-label', text: result.saved ? '文字稿 · transcript.txt' : '文字稿 · 仅在页面中' }),
          h('div', { className: 'transcript-actions' }, copyFull, result.saved ? download : saveButton),
        ),
        h('div', { className: 'transcript-reader', 'aria-label': '文字稿全文', tabindex: '0' }, transcriptBody(detail)),
      ),
      pathRow,
      logDetails(detail),
    ))
  }
  function renderDetail(detail) {
    if (!detail) { showPlaceholder(); return }
    if (detail.state === 'queued' || detail.state === 'running') renderActive(detail)
    else if (detail.state === 'done' && detail.result) renderDone(detail)
    else if (detail.state === 'cancelled') renderError(detail, true)
    else renderError(detail, false)
  }

  function maybeRender(detail) {
    if (!detail) return
    const key = [
      detail.id, detail.state, detail.stage, detail.progress, detail.message,
      detail.error || '', detail.logs ? detail.logs.length : 0,
      detail.result ? `${detail.result.saved ? '1' : '0'}:${detail.result.outputDir || ''}` : '',
    ].join('|')
    if (key !== lastRenderKey) {
      lastRenderKey = key
      renderDetail(detail)
    }
  }

  async function ensureTranscript(detail) {
    if (!detail || detail.state !== 'done' || !detail.result) return
    if (transcriptJobId === detail.id) return
    transcriptJobId = detail.id
    transcriptText = null
    transcriptError = ''
    transcriptLoading = true
    if (currentDetail && currentDetail.id === detail.id) renderDetail(currentDetail)
    try {
      const response = await fetch(`/api/jobs/${encodeURIComponent(detail.id)}/file?path=transcript.txt`)
      if (!response.ok) {
        let message = `HTTP ${response.status}`
        try { const body = await response.json(); if (body && body.error) message = body.error } catch { /* ignore */ }
        throw new Error(message)
      }
      const value = await response.text()
      if (transcriptJobId !== detail.id) return
      transcriptText = value
      transcriptLoading = false
    } catch (error) {
      if (transcriptJobId !== detail.id) return
      transcriptError = error.message || String(error)
      transcriptLoading = false
    }
    if (currentDetail && currentDetail.id === detail.id) renderDetail(currentDetail)
  }

  function renderHistory() {
    const signature = [currentId || '', ...jobs.map((job) => `${job.id}:${job.state}:${job.progress || 0}:${job.result?.title || job.url}`)].join('|')
    if (signature === lastHistoryKey) return
    lastHistoryKey = signature
    recentCount.textContent = jobs.length ? String(jobs.length) : ''
    if (!jobs.length) {
      historyList.replaceChildren(h('p', { className: 'side-empty', text: '还没有转写记录。' }))
      return
    }
    historyList.replaceChildren(...jobs.slice(0, 8).map((job) => {
      const button = h('button', {
        type: 'button', className: `history-item${job.id === currentId ? ' active' : ''}`,
        'aria-current': job.id === currentId ? 'true' : undefined,
      },
        h('span', { className: 'history-dot', 'data-state': job.state, 'aria-hidden': 'true' }),
        h('span', { className: 'history-copy' },
          h('span', { className: 'history-title', text: job.result?.title || job.url }),
          h('span', { className: 'history-meta', text: `${stateLabels[job.state] || '排队中'}${job.state === 'running' ? ` · ${Math.round(job.progress || 0)}%` : ''}` }),
        ),
      )
      button.addEventListener('click', () => selectJob(job.id))
      return button
    }))
  }

  async function selectJob(id) {
    resetForJob(id)
    jobPanel.replaceChildren(loadingCard())
    renderHistory()
    try {
      const detail = await readJson(`/api/jobs/${encodeURIComponent(id)}`)
      if (currentId !== id) return
      currentDetail = detail
      maybeRender(detail)
      await ensureTranscript(detail)
    } catch (error) {
      if (currentId !== id) return
      showToast(error.message || String(error))
      showPlaceholder()
    }
  }

  async function refresh() {
    try {
      const data = await readJson('/api/jobs')
      jobs = Array.isArray(data?.jobs) ? data.jobs : []
      renderHistory()
      if (!currentId && jobs.length) {
        resetForJob(jobs[0].id)
      }
      if (currentId) {
        const id = currentId
        let detail
        try {
          detail = await readJson(`/api/jobs/${encodeURIComponent(id)}`)
        } catch (error) {
          if (error.status === 404) {
            currentId = null
            currentDetail = null
            lastRenderKey = ''
            showPlaceholder()
          } else {
            throw error
          }
        }
        if (detail && currentId === id) {
          currentDetail = detail
          maybeRender(detail)
          await ensureTranscript(detail)
        }
      } else if (!currentDetail) {
        // Keep the original placeholder from index.html.
      }
    } catch (error) {
      if (!currentDetail) renderConnectionIssue(error.message || String(error))
    } finally {
      pollTimer = window.setTimeout(refresh, 900)
    }
  }

  form.addEventListener('submit', async (event) => {
    event.preventDefault()
    const url = urlInput.value.trim()
    if (!url) {
      setFormError('请先粘贴一个视频链接。')
      urlInput.focus()
      return
    }
    let parsed
    try { parsed = new URL(url) } catch { parsed = null }
    if (!parsed || !['http:', 'https:'].includes(parsed.protocol)) {
      setFormError('请输入以 http:// 或 https:// 开头的完整视频链接。')
      urlInput.focus()
      return
    }
    setFormError('')
    submitButton.disabled = true
    submitButton.setAttribute('aria-busy', 'true')
    const label = submitButton.querySelector('.button-label')
    if (label) label.textContent = '正在提交…'
    try {
      const cookie = cookieInput ? cookieInput.value.trim() : ''
      const created = await readJson('/api/jobs', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url, language: languageSelect.value, ...(cookie ? { cookie } : {}) }),
      })
      resetForJob(created.id)
      currentDetail = created
      maybeRender(created)
      jobs = [created, ...jobs.filter((job) => job.id !== created.id)]
      lastHistoryKey = ''
      renderHistory()
      if (cookieInput) cookieInput.value = ''
      urlInput.blur()
    } catch (error) {
      setFormError(error.message || String(error))
    } finally {
      submitButton.disabled = false
      submitButton.removeAttribute('aria-busy')
      if (label) label.textContent = '开始转文字'
    }
  })

  urlInput.addEventListener('input', () => { if (!formError.hidden) setFormError('') })

  refresh()
})()
