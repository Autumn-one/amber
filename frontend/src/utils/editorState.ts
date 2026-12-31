/**
 * 简单的应用状态管理
 * 用于在不同页面间共享编辑器设置等全局配置
 * 支持跨窗口同步（通过 localStorage 事件）
 */
import { reactive } from 'vue'
import { api } from './api'

const EDITOR_SETTINGS_KEY = 'amber_editor_settings'
const SETTINGS_VERSION_KEY = 'amber_settings_version'

// 编辑器设置状态
export const editorSettings = reactive({
  theme: 'monokai',
  fontSize: 14,
  fontFamily: 'Consolas, Monaco, Courier New, monospace',
  tabSize: 4,
  insertSpaces: true,
  lineNumbers: true,
  wordWrap: true,
  cursorBlinking: 'blink',
  cursorStyle: 'line',
  renderWhitespace: 'none',
  minimap: false,
  bracketPairColorization: true,
  autoClosingBrackets: 'always',
  autoClosingQuotes: 'always',
  formatOnSave: false,
  rulers: [],
})

// 内部标志，防止循环更新
let _isUpdatingFromStorage = false
let _settingsVersion = 0

function sanitizeSettings(value: unknown): Partial<typeof editorSettings> {
  if (!value || typeof value !== 'object') return {}
  const source = value as Record<string, unknown>
  const result: Record<string, unknown> = {}
  for (const key of Object.keys(editorSettings)) {
    const incoming = source[key]
    const current = (editorSettings as any)[key]
    if (Array.isArray(current)) {
      if (Array.isArray(incoming)) result[key] = incoming
    } else if (typeof incoming === typeof current) {
      result[key] = incoming
    }
  }
  return result as Partial<typeof editorSettings>
}

// 加载编辑器设置
export async function loadEditorSettings() {
  try {
    const result = await api.getEditorSettings()
    if (result.success && result.settings) {
      Object.assign(editorSettings, sanitizeSettings(result.settings))
      // 同步到 localStorage（用于跨窗口通信）
      _syncToLocalStorage()
    }
  } catch (error) {
    console.error('加载编辑器设置失败:', error)
  }
}

// 保存编辑器设置
export async function saveEditorSettings() {
  try {
    const result = await api.saveEditorSettings(editorSettings)
    if (!result.success) {
      console.error('保存编辑器设置失败:', result.error)
    } else {
      // 保存成功后同步到 localStorage，通知其他窗口
      _syncToLocalStorage()
    }
    return result
  } catch (error) {
    console.error('保存编辑器设置失败:', error)
    return { success: false, error: String(error) }
  }
}

// 更新单个编辑器设置项
export async function updateEditorSetting(key: keyof typeof editorSettings, value: any) {
  (editorSettings as any)[key] = value
  return await saveEditorSettings()
}

// 同步设置到 localStorage
function _syncToLocalStorage() {
  try {
    localStorage.setItem(EDITOR_SETTINGS_KEY, JSON.stringify(editorSettings))
    // 更新版本号以触发 storage 事件
    localStorage.setItem(SETTINGS_VERSION_KEY, `${Date.now()}:${++_settingsVersion}`)
  } catch (error) {
    console.error('同步设置到 localStorage 失败:', error)
  }
}

// 从 localStorage 加载设置
function _loadFromLocalStorage() {
  try {
    const stored = localStorage.getItem(EDITOR_SETTINGS_KEY)
    if (stored) {
      const settings = sanitizeSettings(JSON.parse(stored))
      _isUpdatingFromStorage = true
      Object.assign(editorSettings, settings)
      _isUpdatingFromStorage = false
      return true
    }
  } catch (error) {
    console.error('从 localStorage 加载设置失败:', error)
  }
  return false
}

// 初始化跨窗口同步监听
export function initCrossWindowSync() {
  // 监听 storage 事件（当其他窗口修改 localStorage 时触发）
  window.addEventListener('storage', (event) => {
    if (event.key === SETTINGS_VERSION_KEY && !_isUpdatingFromStorage) {
      console.log('[跨窗口同步] 检测到其他窗口的设置变更')
      _loadFromLocalStorage()
    }
  })

  // 初始加载时也检查 localStorage
  _loadFromLocalStorage()
}
