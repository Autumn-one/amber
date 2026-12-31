(() => {
  const pageSize = 50
  const state = { offset: 0, total: 0, loading: false }
  const machineCode = new URLSearchParams(window.location.search).get('machine') || ''
  const elements = {
    code: document.getElementById('device-code'),
    rows: document.getElementById('session-rows'),
    empty: document.getElementById('empty-state'),
    count: document.getElementById('result-count'),
    previous: document.getElementById('previous-page'),
    next: document.getElementById('next-page'),
    page: document.getElementById('page-label'),
    error: document.getElementById('error-banner'),
    refresh: document.getElementById('refresh-button'),
  }

  const exitLabels = {
    active: '运行中',
    normal: '正常退出',
    user_exit: '用户退出',
    window_close: '窗口关闭',
    system_shutdown: '系统关机',
    task_manager: '任务管理器',
    app_update: '安装更新',
    runtime_error: '运行错误',
    replaced_by_new_instance: '实例替换',
    previous_run_interrupted: '异常中断',
    heartbeat_timeout: '心跳超时',
  }

  function showError(message) {
    elements.error.textContent = message
    elements.error.hidden = false
    window.setTimeout(() => { elements.error.hidden = true }, 5000)
  }

  async function requestJSON(url) {
    const response = await fetch(url, { credentials: 'same-origin', cache: 'no-store' })
    if (response.status === 401) {
      window.location.assign('/admin/login')
      throw new Error('登录已过期')
    }
    if (!response.ok) throw new Error(`请求失败 (${response.status})`)
    return response.json()
  }

  function formatDuration(seconds) {
    const value = Math.max(0, Math.round(Number(seconds) || 0))
    const hours = Math.floor(value / 3600)
    const minutes = Math.floor((value % 3600) / 60)
    const remaining = value % 60
    if (hours) return `${hours}时 ${minutes}分`
    if (minutes) return `${minutes}分 ${remaining}秒`
    return `${remaining}秒`
  }

  function formatTimestamp(value) {
    if (!value) return '-'
    const date = new Date(value)
    if (Number.isNaN(date.getTime())) return value
    return new Intl.DateTimeFormat('zh-CN', {
      year: 'numeric', month: '2-digit', day: '2-digit',
      hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false,
    }).format(date)
  }

  function shortMachineCode(value) {
    if (!value || value.length < 20) return value || '-'
    return `${value.slice(0, 12)}...${value.slice(-6)}`
  }

  function cell(text, className = '') {
    const element = document.createElement('td')
    element.textContent = text
    if (className) element.className = className
    return element
  }

  function renderRows(page) {
    const fragment = document.createDocumentFragment()
    for (const session of page.sessions || []) {
      const row = document.createElement('tr')
      row.append(cell(session.version || '-'))
      row.append(cell(formatTimestamp(session.opened_at)))
      row.append(cell(formatTimestamp(session.exited_at)))
      row.append(cell(formatDuration(session.runtime_seconds), 'numeric-cell'))

      const statusCell = document.createElement('td')
      const status = document.createElement('span')
      status.className = `status status-${session.exit_kind}`
      status.textContent = exitLabels[session.exit_kind] || session.exit_kind
      statusCell.append(status)
      if (session.exit_time_estimated) {
        const estimated = document.createElement('span')
        estimated.className = 'estimated'
        estimated.textContent = '估算'
        statusCell.append(estimated)
      }
      row.append(statusCell)
      fragment.append(row)
    }
    elements.rows.replaceChildren(fragment)
    elements.empty.hidden = (page.sessions || []).length !== 0
  }

  async function load() {
    if (state.loading) return
    state.loading = true
    elements.refresh.disabled = true
    const query = new URLSearchParams({
      machine: machineCode,
      exact_machine: '1',
      limit: pageSize,
      offset: state.offset,
    })
    try {
      const page = await requestJSON(`/admin/api/sessions?${query}`)
      renderRows(page)
      state.total = page.total
      elements.count.textContent = `共 ${page.total} 条`
      const pageNumber = Math.floor(state.offset / pageSize) + 1
      const totalPages = Math.max(1, Math.ceil(page.total / pageSize))
      elements.page.textContent = `第 ${pageNumber} / ${totalPages} 页`
      elements.previous.disabled = state.offset === 0
      elements.next.disabled = state.offset + pageSize >= page.total
    } catch (error) {
      showError(error.message || '历史记录加载失败')
    } finally {
      state.loading = false
      elements.refresh.disabled = false
    }
  }

  if (!/^am1_[0-9a-f]{64}$/.test(machineCode)) {
    elements.code.textContent = '无效设备'
    elements.count.textContent = '无法加载'
    elements.refresh.disabled = true
    showError('设备机器码无效')
    return
  }

  elements.code.textContent = machineCode
  elements.code.title = machineCode
  document.title = `${shortMachineCode(machineCode)} - Amber 遥测`
  elements.refresh.addEventListener('click', load)
  elements.previous.addEventListener('click', () => {
    state.offset = Math.max(0, state.offset - pageSize)
    load()
  })
  elements.next.addEventListener('click', () => {
    if (state.offset + pageSize < state.total) state.offset += pageSize
    load()
  })

  load()
  window.setInterval(load, 30000)
})()
