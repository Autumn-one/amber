<template>
  <div class="mc-page">
    <div class="mc-header">
      <div class="mc-header-left">
        <button class="mc-back-btn" @click="$router.push('/')">
          <i class="fas fa-arrow-left"></i>
        </button>
        <h1 class="mc-title">配置文件管理</h1>
      </div>
    </div>

    <div class="mc-content">
      <details class="mc-section" @toggle="preview">
        <summary class="mc-section-title" style="cursor:pointer">应用生效范围预览</summary>
        <select v-model="scopeFile" class="mc-input" @change="preview">
          <option value="">默认配置</option>
          <option v-for="app in appConfigs" :key="app.file_name" :value="app.file_name">{{ app.file_name }}　{{ app.filter_value }}</option>
        </select>
        <p class="mc-hint">按选中配置的窗口条件已匹配进行估算，仅显示 match 目录内的文件。复杂导入和系统过滤请以引擎为准。</p>
        <p v-if="scopeError" role="alert">{{ scopeError }}</p>
        <div v-for="(reason, name) in scope" :key="name">{{ name }}　·　{{ reason }}</div>
      </details>
      <!-- Match 文件列表 -->
      <div class="mc-section">
        <div class="mc-section-title"><i class="fas fa-file-alt"></i> Match 文件列表</div>
        <p class="mc-hint">每个 match 文件包含一组触发词。你可以为每个文件指定它在哪些应用中生效或不生效。</p>

        <div v-if="loading" class="mc-loading"><i class="fas fa-spinner fa-spin"></i> 加载中...</div>
        <div v-else-if="matchFiles.length === 0" class="mc-empty">
          <i class="fas fa-folder-open"></i>
          <p>match 目录下暂无文件</p>
        </div>
        <div v-else class="mc-file-list">
          <div v-for="f in matchFiles" :key="f.file_name" class="mc-file-card">
            <div class="mc-file-top">
              <span class="mc-file-name"><i class="fas fa-file-code"></i> {{ f.file_name }}</span>
              <span :class="['mc-tag', f.auto_loaded ? 'mc-tag-green' : 'mc-tag-gray']">
                {{ f.auto_loaded ? '自动加载' : '手动加载' }}
              </span>
            </div>
            <!-- 当前绑定规则 -->
            <div class="mc-file-bindings">
              <div v-if="getFileBindings(f.file_name).length === 0" class="mc-no-bindings">
                {{ f.auto_loaded ? '暂无直接绑定，默认按标准规则加载' : '暂无直接绑定，需通过包含规则或导入加载' }}
              </div>
              <div v-for="(b, i) in getFileBindings(f.file_name)" :key="i" class="mc-binding-chip">
                <i :class="b.mode === 'include' ? 'fas fa-plus-circle' : 'fas fa-minus-circle'"
                   :style="{color: b.mode === 'include' ? 'var(--success)' : 'var(--danger)'}"></i>
                <span class="mc-chip-app">{{ b.appName }}</span>
                <span class="mc-chip-detail">{{ b.filterLabel }}</span>
                <button class="mc-chip-remove" @click="removeBinding(f.file_name, b)" title="移除">
                  <i class="fas fa-times"></i>
                </button>
              </div>
            </div>
            <button class="mc-btn mc-btn-outline mc-btn-sm" @click="openAddBinding(f)">
              <i class="fas fa-plus"></i> 添加应用绑定
            </button>
          </div>
        </div>
      </div>

      <!-- 已有应用配置概览（折叠） -->
      <details class="mc-section">
        <summary class="mc-section-title" style="cursor:pointer;">
          <i class="fas fa-window-maximize"></i> 已有应用配置 ({{ appConfigs.length }})
        </summary>
        <p class="mc-hint">这些是 espanso config/ 目录下的应用配置文件，由上方的绑定操作自动管理。</p>
        <div v-if="appConfigs.length === 0" class="mc-empty-sm">暂无应用配置</div>
        <div v-else class="mc-app-list">
          <div v-for="cfg in appConfigs" :key="cfg.file_name" class="mc-app-row">
            <div class="mc-app-info">
              <span class="mc-app-name">{{ cfg.file_name.replace('.yml', '') }}</span>
              <span v-if="cfg.filter_type" class="mc-app-filter">
                <i :class="filterIcon(cfg.filter_type)"></i> {{ cfg.filter_value }}
              </span>
            </div>
            <div class="mc-app-actions">
              <button class="mc-icon-btn" @click="openEditAppConfig(cfg.file_name)" title="编辑"><i class="fas fa-edit"></i></button>
              <button class="mc-icon-btn mc-icon-btn-danger" @click="confirmDeleteAppConfig(cfg.file_name)" title="删除"><i class="fas fa-trash"></i></button>
            </div>
          </div>
        </div>
      </details>
    </div>

    <!-- 添加绑定弹窗 -->
    <div v-if="addBindingVisible" class="mc-overlay" @click.self="addBindingVisible = false">
      <div class="mc-modal">
        <div class="mc-modal-head">
          <span>为 {{ addBindingTarget?.file_name }} 添加应用绑定</span>
          <button class="mc-modal-close" @click="addBindingVisible = false"><i class="fas fa-times"></i></button>
        </div>
        <div class="mc-modal-body">
          <div class="mc-field">
            <label class="mc-label">绑定方式</label>
            <div class="mc-radios">
              <label><input type="radio" v-model="bindForm.mode" value="include" /> 额外加载（不会取消其他应用的标准加载）</label>
              <label><input type="radio" v-model="bindForm.mode" value="exclude" /> 排除（在该应用中不加载此文件）</label>
            </div>
          </div>
          <div class="mc-field">
            <label class="mc-label">目标应用</label>
            <div class="mc-radios" style="margin-bottom: 0.5rem;">
              <label><input type="radio" v-model="bindForm.appSource" value="existing" /> 选择已有应用</label>
              <label><input type="radio" v-model="bindForm.appSource" value="new" /> 新建应用</label>
            </div>
          </div>
          <!-- 选择已有应用 -->
          <div v-if="bindForm.appSource === 'existing'" class="mc-field">
            <select v-model="bindForm.selectedApp" class="mc-input">
              <option value="">请选择...</option>
              <option v-for="cfg in appConfigs" :key="cfg.file_name" :value="cfg.file_name">
                {{ cfg.file_name.replace('.yml', '') }}
                {{ cfg.filter_value ? '(' + cfg.filter_value + ')' : '' }}
              </option>
            </select>
          </div>
          <!-- 新建应用 -->
          <template v-if="bindForm.appSource === 'new'">
            <div class="mc-field">
              <label class="mc-label">匹配方式</label>
              <div class="mc-radios">
                <label><input type="radio" v-model="bindForm.filterType" value="title" /> 窗口标题</label>
                <label><input type="radio" v-model="bindForm.filterType" value="exec" /> 可执行文件</label>
                <label><input type="radio" v-model="bindForm.filterType" value="class" /> 窗口类</label>
              </div>
            </div>
            <div class="mc-field">
              <label class="mc-label">匹配值（正则）</label>
              <div style="display: flex; gap: 0.4rem;">
                <input v-model="bindForm.filterValue" class="mc-input" list="mc-bind-suggestions"
                  :placeholder="bindForm.filterType === 'title' ? '例如: Visual Studio Code' : bindForm.filterType === 'exec' ? '例如: code' : '例如: Chrome'" />
                <button type="button" class="mc-btn mc-btn-outline mc-btn-sm" @click="captureWindow('bind')" title="检测 Amber 之前活动的窗口">
                  <i class="fas fa-crosshairs"></i> 捕获
                </button>
              </div>
              <div v-if="capturedInfo" class="mc-captured">
                <i class="fas fa-info-circle"></i>
                {{ capturedInfo }}
              </div>
              <datalist id="mc-bind-suggestions">
                <option v-for="s in bindFilterSuggestions" :key="s" :value="s" />
              </datalist>
            </div>
          </template>
        </div>
        <div class="mc-modal-foot">
          <button class="mc-btn mc-btn-outline" @click="addBindingVisible = false">取消</button>
          <button class="mc-btn mc-btn-primary" @click="doAddBinding" :disabled="addBindingSaving">
            {{ addBindingSaving ? '保存中...' : '添加' }}
          </button>
        </div>
      </div>
    </div>

    <!-- 编辑应用配置弹窗 -->
    <div v-if="editDialogVisible" class="mc-overlay" @click.self="editDialogVisible = false">
      <div class="mc-modal mc-modal-lg">
        <div class="mc-modal-head">
          <span>编辑应用配置: {{ editConfigFileName.replace('.yml', '') }}</span>
          <button class="mc-modal-close" @click="editDialogVisible = false"><i class="fas fa-times"></i></button>
        </div>
        <div class="mc-modal-body">
          <div class="mc-field">
            <label class="mc-label">匹配方式</label>
            <div class="mc-radios">
              <label><input type="radio" v-model="editForm.filterType" value="title" /> 窗口标题</label>
              <label><input type="radio" v-model="editForm.filterType" value="exec" /> 可执行文件</label>
              <label><input type="radio" v-model="editForm.filterType" value="class" /> 窗口类</label>
            </div>
          </div>
          <div class="mc-field">
            <label class="mc-label">匹配值</label>
            <div style="display: flex; gap: 0.4rem;">
              <input v-model="editForm.filterValue" class="mc-input" />
              <button type="button" class="mc-btn mc-btn-outline mc-btn-sm" @click="captureWindow('edit')" title="检测 Amber 之前活动的窗口">
                <i class="fas fa-crosshairs"></i> 捕获
              </button>
            </div>
            <div v-if="capturedInfo" class="mc-captured">
              <i class="fas fa-info-circle"></i>
              {{ capturedInfo }}
            </div>
          </div>
          <div class="mc-field">
            <label class="mc-label">操作系统（可选）</label>
            <select v-model="editForm.filterOs" class="mc-input">
              <option value="">不限</option>
              <option value="windows">Windows</option>
              <option value="linux">Linux</option>
              <option value="macos">macOS</option>
            </select>
          </div>
          <div class="mc-field mc-field-inline">
            <label class="mc-label">启用</label>
            <label class="mc-switch">
              <input type="checkbox" v-model="editForm.enable" />
              <span class="mc-switch-slider"></span>
            </label>
          </div>
          <div class="mc-advanced-toggle" @click="editShowAdvanced = !editShowAdvanced">
            <i :class="['fas', editShowAdvanced ? 'fa-chevron-down' : 'fa-chevron-right']"></i> 高级选项
          </div>
          <div v-if="editShowAdvanced" class="mc-advanced">
            <div class="mc-field">
              <label class="mc-label">Backend</label>
              <select v-model="editForm.backend" class="mc-input">
                <option value="">默认</option>
                <option value="clipboard">Clipboard</option>
                <option value="inject">Inject</option>
                <option value="auto">Auto</option>
              </select>
            </div>
            <div class="mc-field">
              <label class="mc-label">Paste Shortcut</label>
              <input v-model="editForm.pasteShortcut" class="mc-input" placeholder="例如: CTRL+V（组合键需大写，+ 连接）" />
            </div>
            <div class="mc-field-row">
              <div class="mc-field"><label class="mc-label">Inject Delay (ms)</label><input v-model.number="editForm.injectDelay" class="mc-input" type="number" /></div>
              <div class="mc-field"><label class="mc-label">Key Delay (ms)</label><input v-model.number="editForm.keyDelay" class="mc-input" type="number" /></div>
            </div>
            <div class="mc-field-row">
              <div class="mc-field"><label class="mc-label">Clipboard Threshold</label><input v-model.number="editForm.clipboardThreshold" class="mc-input" type="number" /></div>
              <div class="mc-field"><label class="mc-label">Pre Paste Delay (ms)</label><input v-model.number="editForm.prePasteDelay" class="mc-input" type="number" /></div>
            </div>
            <div class="mc-field mc-field-inline">
              <label class="mc-label" style="margin: 0;">加载标准 Match 文件（use_standard_includes）</label>
              <label class="mc-switch">
                <input type="checkbox" :checked="editForm.useStandardIncludes !== false" @change="editForm.useStandardIncludes = ($event.target as HTMLInputElement).checked" />
                <span class="mc-switch-slider"></span>
              </label>
            </div>
            <p class="mc-hint" style="margin: 0.25rem 0 0.5rem;">关闭后此应用配置不再加载 match/ 目录下自动加载的文件，仅加载下方 include 规则（配合 _ 前缀文件实现"仅特定应用生效"）。</p>
            <div class="mc-field">
              <label class="mc-label">Includes（与标准加载及 extra_includes 合并，每行一条 glob/路径，相对 config 目录）</label>
              <textarea v-model="editForm.includesText" class="mc-input" rows="2" placeholder="例如: ../match/_private.yml"></textarea>
            </div>
            <div class="mc-field">
              <label class="mc-label">Excludes（与 extra_excludes 合并排除，每行一条 glob/路径）</label>
              <textarea v-model="editForm.excludesText" class="mc-input" rows="2" placeholder="例如: ../match/packages/all-emojis/*"></textarea>
            </div>
          </div>
        </div>
        <div class="mc-modal-foot">
          <button class="mc-btn mc-btn-outline" @click="editDialogVisible = false">取消</button>
          <button class="mc-btn mc-btn-primary" @click="doSaveEdit" :disabled="editSaving">{{ editSaving ? '保存中...' : '保存' }}</button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { api, type MatchFileInfo, type AppConfig, type AppConfigDetail } from '../utils/api'
import { ElMessage, ElMessageBox } from 'element-plus'
import { confirmOnce } from '../utils/message'

const scopeFile = ref('')
const scope = ref<Record<string,string>>({})
const scopeError = ref('')
let request = 0
async function preview() {
  const id = ++request
  scope.value = {}
  scopeError.value = ''
  try {
    const result = await api.previewScope(scopeFile.value)
    if (id !== request) return
    if (result.success) scope.value = result.files || {}
    else scopeError.value = result.error || '无法预览'
  } catch { if (id === request) scopeError.value = '无法预览' }
}
async function saveBinding(file: string, values: Partial<AppConfigDetail>) {
  const result = await api.saveAppConfig(file, values)
  if (!result.success) throw new Error(result.error || '保存绑定失败')
}

const loading = ref(true)
const matchFiles = ref<MatchFileInfo[]>([])
const appConfigs = ref<AppConfig[]>([])
// Cache all app config details for binding display
const allAppDetails = ref<AppConfigDetail[]>([])

interface BindingInfo {
  appName: string       // config file name without .yml
  appFileName: string   // config file name with .yml
  filterLabel: string   // e.g. "窗口标题: Visual Studio Code"
  mode: 'include' | 'exclude'
}

function filterIcon(type: string) {
  switch (type) {
    case 'title': return 'fas fa-heading'
    case 'exec': return 'fas fa-terminal'
    case 'class': return 'fas fa-window-restore'
    default: return 'fas fa-filter'
  }
}

const filterTypeLabel: Record<string, string> = { title: '窗口标题', exec: '可执行文件', class: '窗口类' }

function getFileBindings(matchFileName: string): BindingInfo[] {
  const matchPath = `../match/${matchFileName}`
  const bindings: BindingInfo[] = []
  for (const ac of allAppDetails.value) {
    const appName = ac.file_name.replace('.yml', '')
    const label = ac.filter_type ? `${filterTypeLabel[ac.filter_type] || ac.filter_type}: ${ac.filter_value}` : ''
    if (ac.extra_includes.includes(matchPath)) {
      bindings.push({ appName, appFileName: ac.file_name, filterLabel: label, mode: 'include' })
    }
    if (ac.extra_excludes.includes(matchPath)) {
      bindings.push({ appName, appFileName: ac.file_name, filterLabel: label, mode: 'exclude' })
    }
  }
  return bindings
}

async function loadData() {
  loading.value = true
  try {
    const [matchRes, appRes] = await Promise.all([api.getMatchFileList(), api.getAppConfigs()])
    matchFiles.value = matchRes.success && matchRes.files ? matchRes.files : []
    appConfigs.value = appRes.success && appRes.configs ? appRes.configs : []
    // Load all details
    const details: AppConfigDetail[] = []
    for (const cfg of appConfigs.value) {
      try {
        const r = await api.getAppConfig(cfg.file_name)
        if (r.success && r.config) details.push(r.config)
      } catch { /* skip */ }
    }
    allAppDetails.value = details
    if (request) void preview()
  } catch (e: any) {
    ElMessage.error('加载失败: ' + (e.message || e))
  } finally {
    loading.value = false
  }
}

// === Add binding ===
const addBindingVisible = ref(false)
const addBindingTarget = ref<MatchFileInfo | null>(null)
const addBindingSaving = ref(false)
const bindForm = ref({
  mode: 'include' as 'include' | 'exclude',
  appSource: 'existing' as 'existing' | 'new',
  selectedApp: '',
  filterType: 'title',
  filterValue: '',
})

const bindFilterSuggestions = computed(() => {
  const ft = bindForm.value.filterType
  const vals = new Set<string>()
  for (const ac of allAppDetails.value) {
    if (ac.filter_type === ft && ac.filter_value) vals.add(ac.filter_value)
  }
  return Array.from(vals)
})

function openAddBinding(f: MatchFileInfo) {
  if (addBindingSaving.value) return
  addBindingTarget.value = f
  bindForm.value = { mode: 'include', appSource: appConfigs.value.length > 0 ? 'existing' : 'new', selectedApp: '', filterType: 'title', filterValue: '' }
  addBindingVisible.value = true
}

async function doAddBinding() {
  if (!addBindingTarget.value) return
  addBindingSaving.value = true
  const matchPath = `../match/${addBindingTarget.value.file_name}`
  const { mode, filterType } = bindForm.value
  let initial: Partial<AppConfigDetail> = {}
  try {
    let targetFileName: string
    if (bindForm.value.appSource === 'existing') {
      if (!bindForm.value.selectedApp) { ElMessage.warning('请选择一个应用'); addBindingSaving.value = false; return }
      targetFileName = bindForm.value.selectedApp
    } else {
      const filterVal = bindForm.value.filterValue.trim()
      if (!filterVal) { ElMessage.warning('请输入匹配值'); addBindingSaving.value = false; return }
      // Auto-generate file name from filter value: sanitize to safe chars
      const safeName = filterVal.replace(/[^a-zA-Z0-9_\-\u4e00-\u9fff]/g, '_').replace(/_+/g, '_').substring(0, 50).replace(/_$/, '')
      const name = safeName || 'app_config'
      targetFileName = name.endsWith('.yml') ? name : name + '.yml'
      // Check if this config already exists
      const existing = allAppDetails.value.find(a => a.file_name === targetFileName)
      if (existing) throw new Error('应用文件名已存在，请选择已有应用或更换匹配值')
      const createRes = await api.createAppConfig(name)
      if (!createRes.success) throw new Error(createRes.error || '创建应用配置失败')
      initial = { filter_type: filterType, filter_value: filterVal, enable: true }
    }
    // Now add the binding
    const acRes = await api.getAppConfig(targetFileName)
    if (!acRes.success || !acRes.config) { ElMessage.error('读取应用配置失败'); addBindingSaving.value = false; return }
    const ac = acRes.config
    let includes = [...ac.extra_includes]
    let excludes = [...ac.extra_excludes]
    includes = includes.filter(p => p !== matchPath)
    excludes = excludes.filter(p => p !== matchPath)
    if (mode === 'include') includes.push(matchPath)
    else excludes.push(matchPath)
    await saveBinding(targetFileName, { ...initial, revision: ac.revision, extra_includes: includes, extra_excludes: excludes })
    ElMessage.success('绑定已添加')
    addBindingVisible.value = false
    showRestartHint()
    await loadData()
  } catch (e: any) {
    ElMessage.error('操作失败: ' + (e.message || e))
  } finally {
    addBindingSaving.value = false
  }
}

async function removeBinding(matchFileName: string, b: BindingInfo) {
  const matchPath = `../match/${matchFileName}`
  try {
    const acRes = await api.getAppConfig(b.appFileName)
    if (!acRes.success || !acRes.config) throw new Error(acRes.error || '读取应用配置失败')
    const ac = acRes.config
    const includes = ac.extra_includes.filter((p: string) => p !== matchPath)
    const excludes = ac.extra_excludes.filter((p: string) => p !== matchPath)
    await saveBinding(b.appFileName, { revision: ac.revision, extra_includes: includes, extra_excludes: excludes })
    ElMessage.success('绑定已移除')
    showRestartHint()
    await loadData()
  } catch (e: any) {
    ElMessage.error('移除失败: ' + (e.message || e))
  }
}

// === Edit app config ===
const editDialogVisible = ref(false)
const editConfigFileName = ref('')
const editRevision = ref('')
let editRequest = 0
const editSaving = ref(false)
const editShowAdvanced = ref(false)
const capturedInfo = ref('')
const editForm = ref({ filterType: 'title', filterValue: '', filterOs: '', enable: true, backend: '', pasteShortcut: '', injectDelay: null as number|null, keyDelay: null as number|null, clipboardThreshold: null as number|null, prePasteDelay: null as number|null, useStandardIncludes: true, includesText: '', excludesText: '' })

function escapeRegex(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

async function captureWindow(target: 'bind' | 'edit') {
  try {
    const info = await api.detectPreviousWindow()
    if (!info.success) {
      ElMessage.error(info.error || '窗口检测失败')
      return
    }
    let value = ''
    if (target === 'bind') {
      if (bindForm.value.filterType === 'title') value = escapeRegex(info.title || '')
      else if (bindForm.value.filterType === 'exec') value = escapeRegex(info.exe_name || '')
      else value = escapeRegex(info.class || '')
      bindForm.value.filterValue = value
    } else {
      if (editForm.value.filterType === 'title') value = escapeRegex(info.title || '')
      else if (editForm.value.filterType === 'exec') value = escapeRegex(info.exe_name || '')
      else value = escapeRegex(info.class || '')
      editForm.value.filterValue = value
    }
    capturedInfo.value = `已捕获「${info.title || info.exe_name || info.class || '未知窗口'}」：标题 "${info.title || ''}" / 类 "${info.class || ''}" / 进程 "${info.exe_name || ''}"，可按需修改`
  } catch (e: any) {
    ElMessage.error('窗口检测失败: ' + (e.message || e))
  }
}

async function openEditAppConfig(fileName: string) {
  if (editSaving.value) return
  const requestId = ++editRequest
  editShowAdvanced.value = false
  capturedInfo.value = ''
  const res = await api.getAppConfig(fileName)
  if (requestId !== editRequest) return
  if (res.success && res.config) {
    editConfigFileName.value = fileName
    editRevision.value = res.config.revision
    const c = res.config
    editForm.value = {
      filterType: c.filter_type || 'title', filterValue: c.filter_value || '', filterOs: c.filter_os || '',
      enable: c.enable, backend: c.backend || '', pasteShortcut: c.paste_shortcut || '',
      injectDelay: c.inject_delay, keyDelay: c.key_delay, clipboardThreshold: c.clipboard_threshold, prePasteDelay: c.pre_paste_delay,
      useStandardIncludes: c.use_standard_includes !== false,
      includesText: (c.includes || []).join('\n'),
      excludesText: (c.excludes || []).join('\n'),
    }
    editDialogVisible.value = true
  } else { ElMessage.error(res.error || '加载失败') }
}

async function doSaveEdit() {
  editSaving.value = true
  try {
    const includes = editForm.value.includesText.split('\n').map(s => s.trim()).filter(Boolean)
    const excludes = editForm.value.excludesText.split('\n').map(s => s.trim()).filter(Boolean)
    const res = await api.saveAppConfig(editConfigFileName.value, {
      revision: editRevision.value,
      filter_type: editForm.value.filterType, filter_value: editForm.value.filterValue, filter_os: editForm.value.filterOs,
      enable: editForm.value.enable, backend: editForm.value.backend, paste_shortcut: editForm.value.pasteShortcut,
      inject_delay: editForm.value.injectDelay, key_delay: editForm.value.keyDelay,
      clipboard_threshold: editForm.value.clipboardThreshold, pre_paste_delay: editForm.value.prePasteDelay,
      use_standard_includes: editForm.value.useStandardIncludes,
      includes, excludes,
    })
    if (res.success) { ElMessage.success('已保存'); editDialogVisible.value = false; showRestartHint(); await loadData() }
    else ElMessage.error(res.error || '保存失败')
  } catch (e: any) { ElMessage.error('保存失败') } finally { editSaving.value = false }
}

async function confirmDeleteAppConfig(fileName: string) {
  try {
    await ElMessageBox.confirm(`删除 "${fileName.replace('.yml', '')}" 应用配置？`, '确认', { confirmButtonText: '删除', cancelButtonText: '取消', type: 'warning' })
    const res = await api.deleteAppConfig(fileName)
    if (res.success) { ElMessage.success('已删除'); await loadData() }
    else ElMessage.error(res.error || '删除失败')
  } catch { /* cancelled */ }
}

function showRestartHint() {
  confirmOnce(
    'restart-espanso-hint',
    '配置已保存，需要重启 espanso 使配置生效。',
    '重启提示',
    { confirmButtonText: '立即重启', cancelButtonText: '稍后', type: 'info' },
  )
    .then(async () => { try { const r = await api.restartEspanso(); if (r.success) ElMessage.success('已重启'); else ElMessage.error(r.error || '重启失败') } catch { ElMessage.error('重启失败') } })
    .catch(() => {})
}

onMounted(() => { loadData() })
</script>

<style scoped>
.mc-page { height: 100vh; display: flex; flex-direction: column; background: var(--bg-main); }
.mc-header { display: flex; align-items: center; justify-content: space-between; padding: 0.75rem 1rem; background: var(--bg-card); border-bottom: 1px solid var(--border); }
.mc-header-left { display: flex; align-items: center; gap: 0.75rem; }
.mc-back-btn { width: 32px; height: 32px; display: flex; align-items: center; justify-content: center; border-radius: 6px; border: 1px solid var(--border); background: transparent; color: var(--text-secondary); cursor: pointer; }
.mc-back-btn:hover { border-color: var(--primary); color: var(--primary); }
.mc-title { font-size: 1.1rem; font-weight: 600; color: var(--text-main); margin: 0; }
.mc-content { flex: 1; overflow-y: auto; padding: 1rem; display: flex; flex-direction: column; gap: 1rem; }
.mc-section { background: var(--bg-card); border-radius: 8px; border: 1px solid var(--border); padding: 0.75rem; }
.mc-section-title { font-size: 0.9rem; font-weight: 600; color: var(--text-main); margin-bottom: 0.5rem; display: flex; align-items: center; gap: 0.5rem; }
.mc-section-title i { color: var(--primary); }
.mc-hint { font-size: 0.75rem; color: var(--text-light); margin: 0 0 0.75rem; line-height: 1.5; }
.mc-loading, .mc-empty, .mc-empty-sm { text-align: center; padding: 1.5rem; color: var(--text-light); font-size: 0.85rem; }
.mc-empty i { font-size: 1.5rem; margin-bottom: 0.5rem; display: block; }
.mc-file-list { display: flex; flex-direction: column; gap: 0.75rem; }
.mc-file-card { border: 1px solid var(--border); border-radius: 8px; padding: 0.75rem; transition: border-color 0.15s; }
.mc-file-card:hover { border-color: var(--primary); }
.mc-file-top { display: flex; align-items: center; gap: 0.5rem; margin-bottom: 0.5rem; }
.mc-file-name { font-size: 0.85rem; font-weight: 600; color: var(--text-main); }
.mc-file-name i { color: var(--primary); margin-right: 0.25rem; }
.mc-tag { font-size: 0.65rem; padding: 0.1rem 0.4rem; border-radius: 50px; font-weight: 500; }
.mc-tag-green { background: var(--success-light); color: var(--success); }
.mc-tag-gray { background: rgba(156,163,175,0.15); color: var(--text-secondary); }
.mc-file-bindings { margin-bottom: 0.5rem; display: flex; flex-wrap: wrap; gap: 0.35rem; }
.mc-no-bindings { font-size: 0.75rem; color: var(--text-light); font-style: italic; padding: 0.25rem 0; }
.mc-binding-chip { display: inline-flex; align-items: center; gap: 0.3rem; padding: 0.2rem 0.5rem; background: var(--bg-main); border: 1px solid var(--border); border-radius: 50px; font-size: 0.72rem; }
.mc-chip-app { font-weight: 600; color: var(--text-main); }
.mc-chip-detail { color: var(--text-secondary); }
.mc-chip-remove { background: none; border: none; cursor: pointer; color: var(--text-light); padding: 0 2px; font-size: 0.65rem; }
.mc-chip-remove:hover { color: var(--danger); }
.mc-app-list { display: flex; flex-direction: column; gap: 0.4rem; }
.mc-app-row { display: flex; align-items: center; justify-content: space-between; padding: 0.4rem 0.6rem; border-radius: 6px; border: 1px solid var(--border); }
.mc-app-row:hover { border-color: var(--primary); }
.mc-app-info { display: flex; align-items: center; gap: 0.5rem; flex: 1; }
.mc-app-name { font-size: 0.8rem; font-weight: 500; color: var(--text-main); }
.mc-app-filter { font-size: 0.72rem; color: var(--text-secondary); }
.mc-app-actions { display: flex; gap: 0.25rem; }
.mc-icon-btn { width: 26px; height: 26px; display: flex; align-items: center; justify-content: center; border-radius: 6px; border: none; background: transparent; color: var(--text-secondary); cursor: pointer; }
.mc-icon-btn:hover { background: var(--primary-light); color: var(--primary); }
.mc-icon-btn-danger:hover { background: var(--danger-light); color: var(--danger); }
.mc-btn { display: inline-flex; align-items: center; gap: 0.35rem; padding: 0.4rem 0.75rem; border-radius: 6px; font-size: 0.78rem; font-weight: 500; cursor: pointer; border: none; transition: all 0.15s; }
.mc-btn-primary { background: var(--accent); color: var(--accent-ink); }
.mc-btn-primary:hover { background: var(--accent-hover); }
.mc-btn-primary:disabled { background: var(--text-light); cursor: not-allowed; }
.mc-btn-outline { background: transparent; border: 1px solid var(--border); color: var(--text-secondary); }
.mc-btn-outline:hover { border-color: var(--primary); color: var(--primary); }
.mc-btn-sm { padding: 0.25rem 0.5rem; font-size: 0.72rem; }
.mc-overlay { position: fixed; top: 0; left: 0; right: 0; bottom: 0; background: rgba(0,0,0,0.5); display: flex; align-items: center; justify-content: center; z-index: 1000; }
.mc-modal { background: var(--bg-card); border-radius: 12px; width: 90%; max-width: 500px; max-height: 80vh; display: flex; flex-direction: column; box-shadow: 0 20px 25px rgba(0,0,0,0.15); }
.mc-modal-lg { max-width: 560px; }
.mc-modal-head { display: flex; align-items: center; justify-content: space-between; padding: 0.75rem 1rem; border-bottom: 1px solid var(--border); font-size: 0.9rem; font-weight: 600; }
.mc-modal-close { width: 28px; height: 28px; display: flex; align-items: center; justify-content: center; border-radius: 6px; border: none; background: transparent; color: var(--text-light); cursor: pointer; }
.mc-modal-close:hover { background: var(--danger-light); color: var(--danger); }
.mc-modal-body { flex: 1; overflow-y: auto; padding: 1rem; }
.mc-modal-foot { display: flex; justify-content: flex-end; gap: 0.5rem; padding: 0.75rem 1rem; border-top: 1px solid var(--border); }
.mc-field { margin-bottom: 0.75rem; }
.mc-field-inline { display: flex; align-items: center; gap: 0.75rem; }
.mc-field-row { display: flex; gap: 0.75rem; }
.mc-field-row .mc-field { flex: 1; }
.mc-label { display: block; margin-bottom: 0.3rem; font-size: 0.78rem; font-weight: 500; color: var(--text-main); }
.mc-input { width: 100%; padding: 0.4rem 0.6rem; border: 1px solid var(--border); border-radius: 6px; font-size: 0.78rem; background: var(--bg-card); color: var(--text-main); outline: none; box-sizing: border-box; }
.mc-input:focus { border-color: var(--primary); }
.mc-radios { display: flex; flex-wrap: wrap; gap: 0.75rem; }
.mc-radios label { display: inline-flex; align-items: center; gap: 0.25rem; font-size: 0.78rem; color: var(--text-secondary); cursor: pointer; }
.mc-captured { margin-top: 0.35rem; font-size: 0.72rem; color: var(--text-secondary); background: var(--primary-light); border-radius: 6px; padding: 0.35rem 0.5rem; line-height: 1.5; word-break: break-all; }
.mc-switch { position: relative; display: inline-block; width: 36px; height: 20px; }
.mc-switch input { opacity: 0; width: 0; height: 0; }
.mc-switch-slider { position: absolute; cursor: pointer; top: 0; left: 0; right: 0; bottom: 0; background: var(--text-light); border-radius: 20px; transition: 0.2s; }
.mc-switch-slider::before { content: ''; position: absolute; height: 16px; width: 16px; left: 2px; bottom: 2px; background: white; border-radius: 50%; transition: 0.2s; }
.mc-switch input:checked + .mc-switch-slider { background: var(--primary); }
.mc-switch input:checked + .mc-switch-slider::before { transform: translateX(16px); }
.mc-advanced-toggle { display: flex; align-items: center; gap: 0.35rem; font-size: 0.78rem; color: var(--text-secondary); cursor: pointer; margin: 0.5rem 0; font-weight: 500; }
.mc-advanced-toggle:hover { color: var(--primary); }
.mc-advanced { border-top: 1px solid var(--border); padding-top: 0.75rem; margin-top: 0.25rem; }
</style>
