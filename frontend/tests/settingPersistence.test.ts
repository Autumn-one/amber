import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

import { persistBooleanSetting } from '../src/views/settings/settingPersistence.ts'

test('keeps successful boolean setting changes', async () => {
  const calls: boolean[] = []
  const result = await persistBooleanSetting(false, true, async value => {
    calls.push(value)
    return { success: true, message: 'saved' }
  })

  assert.deepEqual(calls, [true])
  assert.equal(result.success, true)
  assert.equal(result.value, true)
})

test('restores the previous value after one failed request', async () => {
  const calls: boolean[] = []
  const result = await persistBooleanSetting(true, false, async value => {
    calls.push(value)
    return { success: false, error: 'failed' }
  })

  assert.deepEqual(calls, [false])
  assert.equal(result.success, false)
  assert.equal(result.value, true)
})

test('restores the previous value when saving rejects', async () => {
  let calls = 0
  const result = await persistBooleanSetting(false, true, async () => {
    calls += 1
    throw new Error('unavailable')
  })

  assert.equal(calls, 1)
  assert.equal(result.success, false)
  assert.equal(result.value, false)
})

test('consecutive failures never persist rollback values', async () => {
  for (const setting of ['autostart', 'show_on_startup']) {
    let currentValue = false
    const calls: boolean[] = []

    for (let attempt = 0; attempt < 3; attempt += 1) {
      const result = await persistBooleanSetting(currentValue, true, async value => {
        calls.push(value)
        return { success: false, error: `${setting} failed` }
      })
      currentValue = result.value
    }

    assert.equal(currentValue, false, setting)
    assert.deepEqual(calls, [true, true, true], setting)
  }
})

test('wires both general setting toggles to event-driven saves', () => {
  const source = readFileSync(
    new URL('../src/views/settings/SettingsGeneral.vue', import.meta.url),
    'utf8',
  )

  assert.doesNotMatch(source, /watch\(\(\) => state\.settings\.(autoStart|showOnStartup)/)
  assert.match(source, /@change="changeAutoStart"/)
  assert.match(source, /@change="changeShowOnStartup"/)
  assert.match(source, /api\.setAutostart\(value\)/)
  assert.match(source, /api\.setShowOnStartup\(value\)/)
})
