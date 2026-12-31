<template>
  <div class="settings-section general">
    <h2 class="section-title">通用设置</h2>
    <h3>界面</h3>
    <section>
      <div class="setting-item">
        <div class="setting-label">
          <label id="theme-title">应用主题</label>
          <span class="setting-desc">完整模式的代码配色可在「编辑器」中设置</span>
        </div>
        <div class="theme-options" role="radiogroup" aria-labelledby="theme-title">
          <label v-for="theme in themes" :key="theme.id" :class="{ selected: state.settings.theme === theme.id }">
            <input type="radio" name="theme" :value="theme.id" :checked="state.settings.theme === theme.id"
              :disabled="!settingsReady || saving.theme" @change="applyThemeChange(theme.id)">
            <i aria-hidden="true" :class="theme.icon"></i>{{ theme.label }}
          </label>
        </div>
      </div>
      <div class="setting-item">
        <div class="setting-label"><label for="language">界面语言</label></div>
        <select id="language" v-model="state.settings.language" class="form-select">
          <option value="zh-CN">简体中文</option>
          <option value="en-US">English</option>
        </select>
      </div>
    </section>

    <h3>启动与退出</h3>
    <section>
      <div class="setting-item">
        <div class="setting-label">
          <label for="autostart">开机自动启动</label>
          <span class="setting-desc">登录 Windows 后自动运行 Amber</span>
        </div>
        <div class="setting-control">
          <label class="switch">
            <input
              type="checkbox"
              id="autostart"
              :checked="state.settings.autoStart"
              :disabled="!settingsReady || saving.autoStart"
              @change="changeAutoStart"
            >
            <span class="slider"></span>
          </label>
        </div>
      </div>

      <div class="setting-item">
        <div class="setting-label">
          <label for="show-on-startup">启动时显示主窗口</label>
          <span class="setting-desc">关闭后，Amber 启动时仅在系统托盘显示</span>
        </div>
        <div class="setting-control">
          <label class="switch">
            <input
              type="checkbox"
              id="show-on-startup"
              :checked="state.settings.showOnStartup"
              :disabled="!settingsReady || saving.showOnStartup"
              @change="changeShowOnStartup"
            >
            <span class="slider"></span>
          </label>
        </div>
      </div>

      <div class="setting-item">
        <div class="setting-label">
          <label for="close-action">关闭主窗口时</label>
          <span class="setting-desc">托盘菜单中的「退出」始终会完全退出 Amber</span>
        </div>
        <div class="setting-control">
          <select id="close-action" v-model="state.settings.close_action" @change="saveCloseAction" class="form-select">
            <option value="minimize_to_tray">最小化到系统托盘</option>
            <option value="exit">直接退出程序</option>
          </select>
        </div>
      </div>

      <div class="setting-item">
        <div class="setting-label">
          <label for="stop-engine">退出时停止 Espanso</label>
          <span class="setting-desc">关闭后，退出 Amber 仍可使用文本扩展</span>
        </div>
        <div class="setting-control">
          <label class="switch">
            <input id="stop-engine" type="checkbox" v-model="state.settings.stop_engine_on_exit" @change="saveStopEngineOnExit">
            <span class="slider"></span>
          </label>
        </div>
      </div>
    </section>
  </div>
</template>

<script setup lang="ts">
import { reactive, onMounted, ref } from 'vue'
import { api } from '../../utils/api'
import { setTheme, type ThemeMode } from '../../utils/theme'
import { ElMessage } from 'element-plus'
import { persistBooleanSetting } from './settingPersistence'
import './settings-shared.css'

const themes = [
  { id: 'light', label: '浅色', icon: 'far fa-sun' },
  { id: 'dark', label: '深色', icon: 'far fa-moon' },
  { id: 'auto', label: '跟随系统', icon: 'fas fa-desktop' },
] as const

const state = reactive({
  settings: {
    theme: 'light' as ThemeMode,
    language: 'zh-CN',
    autoStart: false,
    showOnStartup: true,
    close_action: 'minimize_to_tray' as 'minimize_to_tray' | 'exit',
    stop_engine_on_exit: true,
  }
})

const saving = reactive({
  theme: false,
  autoStart: false,
  showOnStartup: false,
})

const settingsReady = ref(false)

async function applyThemeChange(theme: ThemeMode) {
  const previous = state.settings.theme
  saving.theme = true
  state.settings.theme = theme
  setTheme(theme)
  try {
    const result = await api.updateAppSettings({ theme })
    if (!result.success) throw new Error(result.error || '保存主题设置失败')
  } catch (error) {
    state.settings.theme = previous
    setTheme(previous)
    ElMessage.error(error instanceof Error ? error.message : '保存主题设置失败')
  } finally {
    saving.theme = false
  }
}

async function loadSettings() {
  try {
    const result = await api.getAppSettings()
    if (result.success && result.settings) {
      Object.assign(state.settings, result.settings)
      if (state.settings.close_action !== 'exit') {
        state.settings.close_action = 'minimize_to_tray'
      }
    }
  } catch (error) {
    console.error('加载应用设置失败:', error)
  }
}

async function loadAutostartStatus() {
  try {
    const result = await api.getAutostartStatus()
    if (result.success && result.enabled !== undefined) {
      state.settings.autoStart = result.enabled
    }
  } catch (error) {
    console.error('加载开机自启动状态失败:', error)
  }
}

async function loadShowOnStartup() {
  try {
    const result = await api.getShowOnStartup()
    if (result.success && result.show_on_startup !== undefined) {
      state.settings.showOnStartup = result.show_on_startup
    }
  } catch (error) {
    console.error('加载启动显示设置失败:', error)
  }
}

async function saveCloseAction() {
  try {
    const result = await api.updateAppSettings({ close_action: state.settings.close_action })
    if (result.success) {
      ElMessage.success('关闭行为已保存')
    } else {
      ElMessage.error(result.error || '保存失败')
    }
  } catch (error) {
    console.error('保存关闭行为失败:', error)
    ElMessage.error('保存失败')
  }
}

async function saveStopEngineOnExit() {
  try {
    await api.updateAppSettings({ stop_engine_on_exit: state.settings.stop_engine_on_exit })
  } catch (error) {
    console.error('保存退出设置失败:', error)
  }
}

async function changeAutoStart(event: Event) {
  if (!settingsReady.value || saving.autoStart) return
  const previousValue = state.settings.autoStart
  const newValue = (event.target as HTMLInputElement).checked
  state.settings.autoStart = newValue
  saving.autoStart = true
  try {
    const result = await persistBooleanSetting(previousValue, newValue, value => api.setAutostart(value))
    state.settings.autoStart = result.value
    if (result.success) {
      ElMessage.success(result.message || '设置成功')
    } else {
      ElMessage.error(result.error || '设置失败')
    }
  } finally {
    saving.autoStart = false
  }
}

async function changeShowOnStartup(event: Event) {
  if (!settingsReady.value || saving.showOnStartup) return
  const previousValue = state.settings.showOnStartup
  const newValue = (event.target as HTMLInputElement).checked
  state.settings.showOnStartup = newValue
  saving.showOnStartup = true
  try {
    const result = await persistBooleanSetting(previousValue, newValue, value => api.setShowOnStartup(value))
    state.settings.showOnStartup = result.value
    if (result.success) {
      ElMessage.success(result.message || '设置成功')
    } else {
      ElMessage.error(result.error || '设置失败')
    }
  } finally {
    saving.showOnStartup = false
  }
}

onMounted(async () => {
  try { await waitForApi() } catch {}
  await loadSettings()
  await loadAutostartStatus()
  await loadShowOnStartup()
  settingsReady.value = true
})
</script>

<style scoped>
h3 { color: var(--text-secondary); font-weight: 600; font-size: 14px; margin: 20px 0 10px; }
section {
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 0 20px;
}
.theme-options {
  display: flex;
  padding: 3px;
  gap: 3px;
  background: var(--bg-hover);
  border-radius: 8px;
}
.theme-options label {
  height: 32px;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 7px;
  padding: 0 14px;
  border-radius: 6px;
  color: var(--text-secondary);
  white-space: nowrap;
  cursor: pointer;
}
.theme-options input { position: absolute; opacity: 0; pointer-events: none; }
.theme-options label:hover { color: var(--primary); }
.theme-options label:has(:focus-visible) { outline: 2px solid var(--primary); }
.theme-options .selected {
  color: var(--primary);
  background: var(--bg-card);
  box-shadow: 0 1px 3px rgb(0 0 0 / 10%);
  font-weight: 600;
}
@media (max-width: 900px) {
  section { padding: 0 14px; }
  .theme-options label { padding: 0 10px; }
}
@media (max-height: 650px) {
  h3 { margin: 12px 0 7px; }
  .general .setting-item { padding-block: 10px; }
}
</style>
