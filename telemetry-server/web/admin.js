(() => {
  const pageSize = 50
  const state = { offset: 0, total: 0, loading: false }
  const elements = {
    totalDevices: document.getElementById('total-devices'),
    activeDevices: document.getElementById('active-devices'),
    machine: document.getElementById('machine-filter'),
    rows: document.getElementById('device-rows'),
    empty: document.getElementById('empty-state'),
    count: document.getElementById('result-count'),
    previous: document.getElementById('previous-page'),
    next: document.getElementById('next-page'),
    page: document.getElementById('page-label'),
    error: document.getElementById('error-banner'),
    refresh: document.getElementById('refresh-button'),
    clear: document.getElementById('clear-filters'),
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
    const days = Math.floor(value / 86400)
    const hours = Math.floor((value % 86400) / 3600)
    const minutes = Math.floor((value % 3600) / 60)
    const remaining = value % 60
    if (days) return `${days}天 ${hours}时`
    if (hours) return `${hours}时 ${minutes}分`
    if (minutes) return `${minutes}分 ${remaining}秒`
    return `${remaining}秒`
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

  function statusCell(device) {
    const element = document.createElement('td')
    const status = document.createElement('span')
    status.className = `status status-${device.exit_kind}`
    status.textContent = exitLabels[device.exit_kind] || device.exit_kind
    element.append(status)
    if (device.exit_time_estimated) {
      const estimated = document.createElement('span')
      estimated.className = 'estimated'
      estimated.textContent = '估算'
      element.append(estimated)
    }
    return element
  }

  function deviceLink(device, text, className = '') {
    const link = document.createElement('a')
    link.href = `/admin/device?machine=${encodeURIComponent(device.machine_code)}`
    link.textContent = text
    if (className) link.className = className
    return link
  }

  function renderRows(page) {
    const fragment = document.createDocumentFragment()
    for (const device of page.devices || []) {
      const row = document.createElement('tr')
      if (device.exit_kind === 'active') row.className = 'active-device-row'

      const machine = document.createElement('td')
      const machineCode = deviceLink(device, shortMachineCode(device.machine_code), 'machine-link')
      machineCode.title = device.machine_code
      machine.append(machineCode)
      row.append(machine)
      row.append(cell(device.version || '-'))
      row.append(statusCell(device))
      row.append(cell(formatDuration(device.total_runtime_seconds), 'numeric-cell'))

      const action = document.createElement('td')
      action.className = 'action-cell'
      action.append(deviceLink(device, '查看历史', 'row-action'))
      row.append(action)
      fragment.append(row)
    }
    elements.rows.replaceChildren(fragment)
    elements.empty.textContent = elements.machine.value.trim() ? '没有符合条件的设备' : '暂无设备'
    elements.empty.hidden = (page.devices || []).length !== 0
  }

  function renderOverview(overview) {
    elements.totalDevices.textContent = overview.unique_machines
    elements.activeDevices.textContent = overview.active_devices
  }

  function queryString() {
    const query = new URLSearchParams({ limit: pageSize, offset: state.offset })
    if (elements.machine.value.trim()) query.set('machine', elements.machine.value.trim())
    return query.toString()
  }

  async function load() {
    if (state.loading) return
    state.loading = true
    elements.refresh.disabled = true
    try {
      const [overview, page] = await Promise.all([
        requestJSON('/admin/api/overview'),
        requestJSON(`/admin/api/devices?${queryString()}`),
      ])
      renderOverview(overview)
      renderRows(page)
      state.total = page.total
      elements.count.textContent = `共 ${page.total} 台`
      const pageNumber = Math.floor(state.offset / pageSize) + 1
      const totalPages = Math.max(1, Math.ceil(page.total / pageSize))
      elements.page.textContent = `第 ${pageNumber} / ${totalPages} 页`
      elements.previous.disabled = state.offset === 0
      elements.next.disabled = state.offset + pageSize >= page.total
    } catch (error) {
      showError(error.message || '设备加载失败')
    } finally {
      state.loading = false
      elements.refresh.disabled = false
    }
  }

  let searchTimer
  elements.machine.addEventListener('input', () => {
    window.clearTimeout(searchTimer)
    searchTimer = window.setTimeout(() => { state.offset = 0; load() }, 300)
  })
  elements.clear.addEventListener('click', () => {
    elements.machine.value = ''
    state.offset = 0
    load()
  })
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
