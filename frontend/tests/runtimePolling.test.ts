import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

const appSource = readFileSync(
  new URL('../src/App.vue', import.meta.url),
  'utf8',
)
const aboutSource = readFileSync(
  new URL('../src/views/settings/SettingsAbout.vue', import.meta.url),
  'utf8',
)

test('reads the global release state every five minutes', () => {
  assert.match(appSource, /const RELEASE_STATE_POLL_INTERVAL_MS = 5 \* 60 \* 1000/)
  assert.match(
    appSource,
    /setInterval\(pollReleaseState, RELEASE_STATE_POLL_INTERVAL_MS\)/,
  )
})

test('relies on the backend startup check without queueing a duplicate', () => {
  assert.doesNotMatch(appSource, /api\.checkAppUpdate\(\)/)
  assert.match(appSource, /await pollReleaseState\(\)/)
})

test('reads release state immediately when a verified update becomes ready', () => {
  assert.match(appSource, /const UPDATE_READY_EVENT = 'amber:update-ready'/)
  assert.match(appSource, /addEventListener\(UPDATE_READY_EVENT, handleUpdateReady\)/)
  assert.match(appSource, /removeEventListener\(UPDATE_READY_EVENT, handleUpdateReady\)/)
  assert.match(appSource, /await pollReleaseState\(\)/)
})

test('reads release state as soon as an update is detected', () => {
  assert.match(appSource, /const UPDATE_AVAILABLE_EVENT = 'amber:update-available'/)
  assert.match(appSource, /addEventListener\(UPDATE_AVAILABLE_EVENT, handleUpdateReady\)/)
  assert.match(appSource, /removeEventListener\(UPDATE_AVAILABLE_EVENT, handleUpdateReady\)/)
})

test('uses bounded local polling only for a manual About-page check', () => {
  assert.doesNotMatch(aboutSource, /setInterval/)
  assert.doesNotMatch(aboutSource, /updateStatusTimer/)
  assert.match(aboutSource, /waitForManualUpdateCheck/)
  assert.match(aboutSource, /previousCheckedAt/)
  assert.match(aboutSource, /readStatus: readUpdateStatus/)
  assert.match(aboutSource, /isCancelled: \(\) => disposed/)
})
