import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

import { resolveSettingsSection } from '../src/views/settings/settingsSection.ts'

const sections = [
  'general',
  'hotkeys',
  'editor',
  'backup',
  'sync',
  'espanso',
  'announcement',
  'about',
] as const

test('accepts every valid settings section from a route query', () => {
  for (const section of sections) {
    assert.equal(resolveSettingsSection(section, sections, 'general'), section)
  }
})

test('uses the supplied fallback for invalid route query values', () => {
  assert.equal(resolveSettingsSection('missing', sections, 'general'), 'general')
  assert.equal(resolveSettingsSection(undefined, sections, 'general'), 'general')
  assert.equal(resolveSettingsSection(['about'], sections, 'general'), 'general')
})

test('preserves a manual section when a later route query is invalid', () => {
  assert.equal(resolveSettingsSection('missing', sections, 'editor'), 'editor')
  assert.equal(resolveSettingsSection(null, sections, 'sync'), 'sync')
})

test('watches later settings section query changes without replacing manual clicks', () => {
  const settingsSource = readFileSync(new URL('../src/views/Settings.vue', import.meta.url), 'utf8')

  assert.match(settingsSource, /watch\(\s*\(\) => route\.query\.section,/)
  assert.match(
    settingsSource,
    /resolveSettingsSection\(\s*section,\s*settingsSectionIds,\s*activeCategory\.value,?\s*\)/,
  )
  assert.match(settingsSource, /@click="activeCategory = category\.id"/)
})
