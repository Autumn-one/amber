import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

import {
  advanceTriggerToOutput,
  shouldAdvanceTriggerToOutput,
  type TriggerAdvanceEvent,
} from '../src/utils/triggerFocus.ts'

function keyboardEvent(
  key: string,
  overrides: Partial<TriggerAdvanceEvent> = {},
) {
  let prevented = false
  const event: TriggerAdvanceEvent = {
    key,
    shiftKey: false,
    ctrlKey: false,
    altKey: false,
    metaKey: false,
    isComposing: false,
    preventDefault: () => { prevented = true },
    ...overrides,
  }
  return { event, wasPrevented: () => prevented }
}

test('advances Enter and Tab from a trigger field to the output field', async () => {
  for (const key of ['Enter', 'Tab']) {
    const { event, wasPrevented } = keyboardEvent(key)
    let focused = false

    assert.equal(await advanceTriggerToOutput(event, () => { focused = true }), true)
    assert.equal(wasPrevented(), true)
    assert.equal(focused, true)
  }
})

test('preserves modified shortcuts, reverse Tab, and IME composition', async () => {
  const cases = [
    keyboardEvent('Tab', { shiftKey: true }),
    keyboardEvent('Enter', { ctrlKey: true }),
    keyboardEvent('Enter', { altKey: true }),
    keyboardEvent('Enter', { metaKey: true }),
    keyboardEvent('Enter', { isComposing: true }),
    keyboardEvent('Escape'),
  ]

  for (const { event, wasPrevented } of cases) {
    let focused = false
    assert.equal(shouldAdvanceTriggerToOutput(event), false)
    assert.equal(await advanceTriggerToOutput(event, () => { focused = true }), false)
    assert.equal(wasPrevented(), false)
    assert.equal(focused, false)
  }
})

test('wires all trigger modes in new, edit, and quick-add forms', () => {
  const modalSource = readFileSync(
    new URL('../src/views/home/TriggerFormModal.vue', import.meta.url),
    'utf8',
  )
  const quickAddSource = readFileSync(
    new URL('../src/views/QuickAdd.vue', import.meta.url),
    'utf8',
  )

  assert.equal(modalSource.split('@keydown="handleTriggerKeydown"').length - 1, 3)
  assert.equal(quickAddSource.split('@keydown="handleTriggerKeydown"').length - 1, 3)
  assert.match(modalSource, /ref="outputEditor"/)
  assert.match(modalSource, /ref="imageOutputInput"/)
  assert.match(quickAddSource, /ref="outputEditor"/)
  assert.match(quickAddSource, /ref="imageOutputInput"/)
})
