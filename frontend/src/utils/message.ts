import { ElMessage, ElMessageBox } from 'element-plus'
import type { ElMessageBoxOptions, MessageParams } from 'element-plus'

const MESSAGE_DEFAULTS = {
  grouping: true,
  duration: 3000,
  max: 3,
}

const activeConfirmKeys = new Set<string>()

function normalizeOptions(options: MessageParams): MessageParams {
  if (typeof options === 'string') {
    return { ...MESSAGE_DEFAULTS, message: options }
  }
  return { ...MESSAGE_DEFAULTS, ...options }
}

/**
 * 全局配置 ElMessage：相同内容合并计数、限制同时显示数量，避免浮窗提醒刷屏。
 * 在 main.ts 启动时调用一次即可，之后各处的 ElMessage.success 等自动生效。
 */
export function setupAppMessage() {
  const types = ['success', 'warning', 'info', 'error'] as const
  for (const type of types) {
    const original = ElMessage[type].bind(ElMessage)
    ElMessage[type] = ((options?: MessageParams) => {
      return original(normalizeOptions(options ?? ''))
    }) as typeof ElMessage[typeof type]
  }
}

/**
 * 同类确认框只显示一个，避免连续触发时叠多个弹窗。
 */
export function confirmOnce(
  key: string,
  message: string,
  title: string,
  options?: ElMessageBoxOptions,
): ReturnType<typeof ElMessageBox.confirm> {
  if (activeConfirmKeys.has(key)) {
    return Promise.reject('duplicate')
  }
  activeConfirmKeys.add(key)
  return ElMessageBox.confirm(message, title, options).finally(() => {
    activeConfirmKeys.delete(key)
  })
}