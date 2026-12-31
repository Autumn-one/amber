import assert from 'node:assert/strict'
import test from 'node:test'

import {
  MANUAL_UPDATE_CHECK_POLL_INTERVAL_MS,
  MANUAL_UPDATE_CHECK_TIMEOUT_MS,
  waitForManualUpdateCheck,
} from '../src/utils/manualUpdateCheck.ts'

test('waits for a fresh completed manual update check', async () => {
  const statuses = [
    { success: true, stage: 'up_to_date' as const, last_checked_at: 'old' },
    { success: true, stage: 'checking' as const, last_checked_at: 'old' },
    {
      success: true,
      stage: 'up_to_date' as const,
      last_checked_at: 'new',
      message: '已是最新版本',
    },
  ]
  const waits: number[] = []

  const result = await waitForManualUpdateCheck({
    previousCheckedAt: 'old',
    readStatus: async () => statuses.shift()!,
    wait: async milliseconds => { waits.push(milliseconds) },
  })

  assert.equal(result?.last_checked_at, 'new')
  assert.equal(result?.stage, 'up_to_date')
  assert.deepEqual(waits, [
    MANUAL_UPDATE_CHECK_POLL_INTERVAL_MS,
    MANUAL_UPDATE_CHECK_POLL_INTERVAL_MS,
  ])
})

test('accepts a fresh check result while a download remains active', async () => {
  const result = await waitForManualUpdateCheck({
    previousCheckedAt: 'old',
    readStatus: async () => ({
      success: true,
      stage: 'downloading',
      last_checked_at: 'new',
      update_available: true,
    }),
  })

  assert.equal(result?.stage, 'downloading')
})

test('bounds a stalled manual update check', async () => {
  let currentTime = 0
  let reads = 0

  await assert.rejects(
    waitForManualUpdateCheck({
      previousCheckedAt: 'old',
      readStatus: async () => {
        reads++
        return { success: true, stage: 'checking', last_checked_at: 'old' }
      },
      wait: async milliseconds => { currentTime += milliseconds },
      now: () => currentTime,
      timeoutMs: MANUAL_UPDATE_CHECK_POLL_INTERVAL_MS * 2,
    }),
    /检查更新超时/,
  )

  assert.equal(reads, 3)
  assert.equal(MANUAL_UPDATE_CHECK_TIMEOUT_MS, 75_000)
})

test('stops local polling when the About view is disposed', async () => {
  let cancelled = false
  let reads = 0

  const result = await waitForManualUpdateCheck({
    readStatus: async () => {
      reads++
      return { success: true, stage: 'checking' }
    },
    wait: async () => { cancelled = true },
    isCancelled: () => cancelled,
  })

  assert.equal(result, null)
  assert.equal(reads, 1)
})
