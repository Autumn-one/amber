import type { AmberReleaseMessage, AmberUpdateStatus } from './api'

export const RELEASE_MESSAGE_SEEN_SETTING = 'release_message_seen_id'

export const UPDATE_PROMPT_OPTIONS = {
  type: 'info',
  confirmButtonText: '立即更新',
  showClose: false,
  showCancelButton: false,
  showConfirmButton: true,
  closeOnClickModal: false,
  closeOnPressEscape: false,
  closeOnHashChange: false,
} as const

export const UPDATE_RETRY_OPTIONS = {
  ...UPDATE_PROMPT_OPTIONS,
  type: 'error',
  confirmButtonText: '重试更新',
} as const

export type RequestedUpdateAction = 'idle' | 'start' | 'waiting' | 'install' | 'retry' | 'stale'

const STAGE_LABELS: Record<string, string> = {
  disabled: '未配置更新源',
  idle: '等待检查',
  checking: '正在检查',
  up_to_date: '已是最新版本',
  available: '发现新版本',
  downloading: '正在下载',
  verifying: '正在校验',
  ready: '可以安装',
  installing: '正在安装',
  error: '更新失败',
}

export function updateStageLabel(stage?: string): string {
  return STAGE_LABELS[stage || ''] || '等待检查'
}

export function formatUpdateBytes(value?: number): string {
  const bytes = Math.max(0, Number(value || 0))
  if (bytes >= 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(1)} MB`
  if (bytes >= 1024) return `${(bytes / 1024).toFixed(0)} KB`
  return `${bytes} B`
}

export function shouldShowReleaseMessage(
  seenId: string | null,
  message?: AmberReleaseMessage | null,
): boolean {
  return !!message?.id && message.id !== seenId
}

export function releaseMessageSeenId(settings?: Record<string, unknown>): string | null {
  const value = settings?.[RELEASE_MESSAGE_SEEN_SETTING]
  return typeof value === 'string' && value.length <= 128 ? value : null
}

export function releaseMessageSeenPatch(messageId: string): Record<string, string> {
  return { [RELEASE_MESSAGE_SEEN_SETTING]: messageId }
}

export function shouldPromptForUpdate(
  promptedVersion: string | null,
  status: AmberUpdateStatus,
): boolean {
  const stage = status.stage || ''
  const promptable = ['available', 'downloading', 'verifying', 'ready'].includes(stage)
  const readyPackageValid = stage !== 'ready'
    || (status.package_version === status.latest?.version && !!status.installer_path)
  return !!status.update_available
    && !!status.latest?.version
    && promptable
    && readyPackageValid
    && status.latest.version !== promptedVersion
}

export function requestedUpdateAction(
  requestedVersion: string | null,
  status: AmberUpdateStatus,
): RequestedUpdateAction {
  if (!requestedVersion) return 'idle'
  if (!status.latest?.version) return 'waiting'
  if (status.latest.version !== requestedVersion) return 'stale'
  if (status.stage === 'ready') return 'install'
  if (status.stage === 'error') return 'retry'
  if (['downloading', 'verifying', 'installing'].includes(status.stage || '')) {
    return 'waiting'
  }
  return 'start'
}
