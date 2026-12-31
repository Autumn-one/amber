import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

const source = readFileSync(
  new URL('../src/views/settings/SettingsSync.vue', import.meta.url),
  'utf8',
)

test('binds provider enable switches to the settings consumed by sync_all', () => {
  assert.match(source, /v-model="state\.gitSettings\.enabled" @change="saveGitSettings"/)
  assert.match(source, /v-model="state\.webdavSettings\.enabled" @change="saveWebdavSettings"/)
})

test('uses the unified scheduler settings for automatic synchronization', () => {
  assert.match(source, /v-model="state\.syncSettings\.auto_sync" @change="saveSyncSettings"/)
  assert.match(source, /v-model\.number="state\.syncSettings\.sync_interval" @change="saveSyncSettings"/)
  assert.match(source, /v-model="state\.syncSettings\.sync_on_change" @change="saveSyncSettings"/)
  assert.match(source, /api\.getSyncSettings\(\)/)
  assert.match(source, /api\.saveSyncSettings\(\{ \.\.\.state\.syncSettings \}\)/)
  assert.doesNotMatch(source, /state\.gitSettings\.auto_sync/)
  assert.doesNotMatch(source, /state\.webdavSettings\.auto_sync/)
})
