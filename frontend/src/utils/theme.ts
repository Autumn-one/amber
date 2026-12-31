/**
 * 主题管理工具
 * 支持 light / dark / auto（跟随系统）
 */

export type ThemeMode = 'light' | 'dark' | 'auto'

let currentMode: ThemeMode = 'light'

/**
 * 应用主题到 document
 */
function applyTheme(mode: ThemeMode) {
  currentMode = mode
  let resolved: 'light' | 'dark' = 'light'

  if (mode === 'auto') {
    resolved = window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
  } else {
    resolved = mode
  }

  if (resolved === 'dark') {
    document.documentElement.setAttribute('data-theme', 'dark')
  } else {
    document.documentElement.removeAttribute('data-theme')
  }
}

/**
 * 初始化主题（从后端读取设置）
 */
export async function initTheme() {
  try {
    if ((window as any).pywebview?.api) {
      const result = await (window as any).pywebview.api.get_app_settings()
      if (result?.success && result.settings?.theme) {
        applyTheme(result.settings.theme as ThemeMode)
        return
      }
    }
  } catch (e) {
    console.warn('读取主题设置失败:', e)
  }
  applyTheme('light')
}

/**
 * 切换主题
 */
export function setTheme(mode: ThemeMode) {
  applyTheme(mode)
}

/**
 * 监听系统主题变化（auto 模式下）
 */
export function watchSystemTheme() {
  window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => {
    if (currentMode === 'auto') {
      applyTheme('auto')
    }
  })
}
