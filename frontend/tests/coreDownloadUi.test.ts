import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

const settingsSource = readFileSync(
  new URL('../src/views/settings/SettingsEspanso.vue', import.meta.url),
  'utf8',
)
const setupSource = readFileSync(
  new URL('../src/views/EspansoSetup.vue', import.meta.url),
  'utf8',
)

test('keeps core download mirrors out of the user interface', () => {
  assert.doesNotMatch(settingsSource, /下载镜像|downloadMirrors|getCoreDownloadSettings|saveCoreDownloadSettings/)
  assert.doesNotMatch(setupSource, /下载源|openDownloadSettings/)
})
