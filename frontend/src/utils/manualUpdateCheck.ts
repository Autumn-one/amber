import type { AmberUpdateStatus } from './api'

export const MANUAL_UPDATE_CHECK_POLL_INTERVAL_MS = 350
export const MANUAL_UPDATE_CHECK_TIMEOUT_MS = 75_000

interface WaitForManualUpdateCheckOptions {
  previousCheckedAt?: string
  readStatus: () => Promise<AmberUpdateStatus>
  wait?: (milliseconds: number) => Promise<void>
  now?: () => number
  isCancelled?: () => boolean
  pollIntervalMs?: number
  timeoutMs?: number
}

function delay(milliseconds: number): Promise<void> {
  return new Promise(resolve => setTimeout(resolve, milliseconds))
}

export async function waitForManualUpdateCheck({
  previousCheckedAt,
  readStatus,
  wait = delay,
  now = Date.now,
  isCancelled = () => false,
  pollIntervalMs = MANUAL_UPDATE_CHECK_POLL_INTERVAL_MS,
  timeoutMs = MANUAL_UPDATE_CHECK_TIMEOUT_MS,
}: WaitForManualUpdateCheckOptions): Promise<AmberUpdateStatus | null> {
  const deadline = now() + timeoutMs

  while (true) {
    if (isCancelled()) return null

    const status = await readStatus()
    if (!status.success) throw new Error(status.error || '无法读取更新状态')

    const completed = !!status.last_checked_at
      && status.last_checked_at !== previousCheckedAt
      && status.stage !== 'checking'
    if (completed) return status

    if (now() >= deadline) throw new Error('检查更新超时，请稍后重试')
    await wait(pollIntervalMs)
  }
}
