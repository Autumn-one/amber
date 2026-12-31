import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

import {
  formatUpdateBytes,
  releaseMessageSeenId,
  releaseMessageSeenPatch,
  requestedUpdateAction,
  shouldPromptForUpdate,
  shouldShowReleaseMessage,
  UPDATE_PROMPT_OPTIONS,
  UPDATE_RETRY_OPTIONS,
  updateStageLabel,
} from '../src/utils/updateUi.ts'

test('maps updater stages to stable labels', () => {
  assert.equal(updateStageLabel('checking'), '正在检查')
  assert.equal(updateStageLabel('ready'), '可以安装')
  assert.equal(updateStageLabel('unknown'), '等待检查')
})

test('formats update progress bytes', () => {
  assert.equal(formatUpdateBytes(1024), '1 KB')
  assert.equal(formatUpdateBytes(5 * 1024 * 1024), '5.0 MB')
})

test('deduplicates release messages and update prompts', () => {
  const message = {
    id: 'message-2', title: 'Notice', body: 'Body', level: 'info' as const,
    published_at: '', expires_at: '',
  }
  assert.equal(shouldShowReleaseMessage('message-1', message), true)
  assert.equal(shouldShowReleaseMessage('message-2', message), false)

  const status = {
    success: true,
    update_available: true,
    stage: 'ready' as const,
    package_version: '0.2.0',
    installer_path: 'C:\\Amber\\updates\\setup.exe',
    latest: {
      version: '0.2.0', tag: 'v0.2.0', name: '', notes: '', published_at: '',
      installer: { name: 'setup.exe', url: '', sha256: '', size: 1 },
    },
  }
  assert.equal(shouldPromptForUpdate('0.1.0', status), true)
  assert.equal(shouldPromptForUpdate('0.2.0', status), false)
  assert.equal(shouldPromptForUpdate('0.1.0', { ...status, stage: 'available' }), true)
  assert.equal(shouldPromptForUpdate('0.1.0', { ...status, stage: 'downloading' }), true)
  assert.equal(shouldPromptForUpdate('0.1.0', { ...status, stage: 'verifying' }), true)
  assert.equal(shouldPromptForUpdate('0.1.0', { ...status, package_version: '0.1.9' }), false)
  assert.equal(shouldPromptForUpdate('0.1.0', { ...status, installer_path: '' }), false)
})

test('persists release message identity through app settings', () => {
  assert.equal(releaseMessageSeenId(), null)
  assert.equal(releaseMessageSeenId({ release_message_seen_id: 42 }), null)
  assert.equal(
    releaseMessageSeenId({ release_message_seen_id: 'message-2' }),
    'message-2',
  )
  assert.deepEqual(releaseMessageSeenPatch('message-3'), {
    release_message_seen_id: 'message-3',
  })
})

test('uses a single non-dismissible action for detected updates', () => {
  assert.deepEqual(UPDATE_PROMPT_OPTIONS, {
    type: 'info',
    confirmButtonText: '立即更新',
    showClose: false,
    showCancelButton: false,
    showConfirmButton: true,
    closeOnClickModal: false,
    closeOnPressEscape: false,
    closeOnHashChange: false,
  })
  assert.equal('cancelButtonText' in UPDATE_PROMPT_OPTIONS, false)
  assert.equal(UPDATE_RETRY_OPTIONS.confirmButtonText, '重试更新')

  const appSource = readFileSync(new URL('../src/App.vue', import.meta.url), 'utf8')
  assert.doesNotMatch(appSource, /ElMessageBox\.confirm/)
  assert.doesNotMatch(appSource, /前往更新|稍后|强制更新|必须更新|不可跳过/)
  assert.match(appSource, /api\.startAppUpdateDownload\(\)/)
  assert.match(appSource, /api\.installAppUpdate\(\)/)
  assert.match(appSource, /api\.showAppUpdateWindow\(\)/)
})

test('all install entry points show progress before launching the installer', () => {
  const appSource = readFileSync(new URL('../src/App.vue', import.meta.url), 'utf8')
  const aboutSource = readFileSync(
    new URL('../src/views/settings/SettingsAbout.vue', import.meta.url),
    'utf8',
  )
  assert.ok(appSource.indexOf('await showUpdateProgress()') < appSource.indexOf('api.installAppUpdate()'))
  assert.ok(
    aboutSource.indexOf('api.showAppUpdateWindow()')
      < aboutSource.indexOf('api.installAppUpdate()'),
  )
})

test('dedicated update window renders progress and retry state', () => {
  const source = readFileSync(new URL('../src/views/UpdateStatus.vue', import.meta.url), 'utf8')
  assert.match(source, /<el-progress/)
  assert.match(source, /formatUpdateBytes\(status\.downloaded\)/)
  assert.match(source, /api\.getAppUpdateStatus\(\)/)
  assert.match(source, /api\.startAppUpdateDownload\(\)/)
  assert.match(source, /visibilitychange/)
  assert.match(source, /refreshPromise/)
  assert.doesNotMatch(source, /amber:update-shown/)
  assert.match(source, /重试更新/)
})

test('advances a requested update from download to installation', () => {
  const base = {
    success: true,
    latest: {
      version: '0.2.0', tag: 'v0.2.0', name: '', notes: '', published_at: '',
      installer: { name: 'setup.exe', url: '', sha256: '', size: 1 },
    },
  }
  assert.equal(requestedUpdateAction(null, { ...base, stage: 'available' }), 'idle')
  assert.equal(requestedUpdateAction('0.2.0', { ...base, stage: 'available' }), 'start')
  assert.equal(requestedUpdateAction('0.2.0', { ...base, stage: 'downloading' }), 'waiting')
  assert.equal(requestedUpdateAction('0.2.0', { ...base, stage: 'ready' }), 'install')
  assert.equal(requestedUpdateAction('0.2.0', { ...base, stage: 'error' }), 'retry')
  assert.equal(requestedUpdateAction('0.1.9', { ...base, stage: 'available' }), 'stale')
})
