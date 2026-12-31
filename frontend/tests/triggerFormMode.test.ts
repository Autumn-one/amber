import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

import {
  isSimpleTriggerFormCompatible,
  isSimpleSaveShortcut,
  normalizeMultipleTriggers,
  resolveTriggerFormViewMode,
  StandaloneControlGesture,
  type ControlGestureEvent,
} from '../src/views/home/triggerFormMode.ts'

function simpleForm(overrides: Record<string, unknown> = {}) {
  return {
    triggerMode: 'single',
    outputType: 'replace',
    vars: [],
    tag_ids: [],
    search_terms: [],
    form_fields: {},
    label: '',
    comment: '',
    uppercase_style: '',
    force_mode: '',
    filter_title: '',
    filter_exec: '',
    filter_class: '',
    mode: 'text/plain',
    paragraph: false,
    word: false,
    left_word: false,
    right_word: false,
    propagate_case: false,
    ...overrides,
  }
}

function controlEvent(
  type: 'down' | 'up',
  overrides: Partial<ControlGestureEvent> = {},
): ControlGestureEvent {
  return {
    key: 'Control',
    code: 'ControlLeft',
    repeat: false,
    ctrlKey: type === 'down',
    shiftKey: false,
    altKey: false,
    metaKey: false,
    ...overrides,
  }
}

test('allows simple mode only for plain single-trigger forms', () => {
  assert.equal(isSimpleTriggerFormCompatible(simpleForm()), true)
  assert.equal(isSimpleTriggerFormCompatible(simpleForm({ force_mode: 'clipboard' })), true)
  assert.equal(isSimpleTriggerFormCompatible(simpleForm({ force_mode: 'keys' })), true)
  assert.equal(isSimpleTriggerFormCompatible(simpleForm({ force_mode: 'unsupported' })), false)

  const advancedCases = [
    { triggerMode: 'multiple' },
    { triggerMode: 'regex' },
    { outputType: 'html' },
    { vars: [{ name: 'date' }] },
    { tag_ids: ['tag-1'] },
    { label: 'Description' },
    { word: true },
    { filter_exec: 'code.exe' },
    { mode: 'markdown' },
  ]
  for (const advanced of advancedCases) {
    assert.equal(isSimpleTriggerFormCompatible(simpleForm(advanced)), false)
  }
})

test('keeps the preference for compatible forms and forces advanced forms full', () => {
  assert.equal(resolveTriggerFormViewMode('simple', simpleForm()), 'simple')
  assert.equal(resolveTriggerFormViewMode('full', simpleForm()), 'full')
  assert.equal(resolveTriggerFormViewMode('simple', simpleForm({ vars: [{}] })), 'full')
})

test('toggles only after a standalone Control press and release', () => {
  const gesture = new StandaloneControlGesture()
  gesture.keydown(controlEvent('down'), true)
  assert.equal(gesture.keyup(controlEvent('up'), true), true)

  gesture.keydown(controlEvent('down'), false)
  assert.equal(gesture.keyup(controlEvent('up'), false), false)
})

test('does not toggle when Control participates in a chord or focus is lost', () => {
  const gesture = new StandaloneControlGesture()

  gesture.keydown(controlEvent('down'), true)
  gesture.keydown(controlEvent('down', { key: 'Enter', code: 'Enter', ctrlKey: true }), true)
  assert.equal(gesture.keyup(controlEvent('up'), true), false)

  gesture.keydown(controlEvent('down'), true)
  gesture.cancel()
  assert.equal(gesture.keyup(controlEvent('up'), true), false)

  gesture.keydown(controlEvent('down'), true)
  gesture.keydown(controlEvent('down', { code: 'ControlRight' }), true)
  assert.equal(gesture.keyup(controlEvent('up'), true), false)
})

test('recognizes only an unmodified Ctrl+Enter save shortcut', () => {
  const base = { key: 'Enter', ctrlKey: true, shiftKey: false, altKey: false, metaKey: false }
  assert.equal(isSimpleSaveShortcut(base), true)
  assert.equal(isSimpleSaveShortcut({ ...base, ctrlKey: false }), false)
  assert.equal(isSimpleSaveShortcut({ ...base, shiftKey: true }), false)
  assert.equal(isSimpleSaveShortcut({ ...base, altKey: true }), false)
  assert.equal(isSimpleSaveShortcut({ ...base, metaKey: true }), false)
  assert.equal(isSimpleSaveShortcut({ ...base, key: 'Tab' }), false)
})

test('rejects empty multiple triggers and removes blank entries before saving', () => {
  assert.deepEqual(normalizeMultipleTriggers(undefined), [])
  assert.deepEqual(normalizeMultipleTriggers([]), [])
  assert.deepEqual(normalizeMultipleTriggers(['', '   ']), [])
  assert.deepEqual(
    normalizeMultipleTriggers([':one', '', '  ', ':two']),
    [':one', ':two'],
  )

  const modalSource = readFileSync(
    new URL('../src/views/home/TriggerFormModal.vue', import.meta.url),
    'utf8',
  )
  const quickAddSource = readFileSync(
    new URL('../src/views/QuickAdd.vue', import.meta.url),
    'utf8',
  )
  for (const source of [modalSource, quickAddSource]) {
    assert.match(source, /normalizeMultipleTriggers/)
    assert.match(source, /triggers:[\s\S]*?normalizeMultipleTriggers/)
  }
})

test('wires simple/full mode and minimal editor chrome into both trigger surfaces', () => {
  const modalSource = readFileSync(
    new URL('../src/views/home/TriggerFormModal.vue', import.meta.url),
    'utf8',
  )
  const quickAddSource = readFileSync(
    new URL('../src/views/QuickAdd.vue', import.meta.url),
    'utf8',
  )
  const editorSource = readFileSync(
    new URL('../src/components/CodeMirrorEditor.vue', import.meta.url),
    'utf8',
  )

  for (const source of [modalSource, quickAddSource]) {
    assert.match(source, /class="form-view-toggle"/)
    assert.match(source, /:show-toolbar="isFullMode"/)
    assert.match(source, /:hide-line-numbers="isSimpleMode"/)
    assert.match(source, /:submit-on-ctrl-enter="isSimpleMode"/)
    assert.match(source, /StandaloneControlGesture/)
    assert.equal(source.match(/data-testid="trigger-output-mode"/g)?.length, 1)
    assert.match(source, /aria-label="上屏方式"/)
    assert.match(source, /value=""> 自动/)
    assert.match(source, /value="clipboard"> 剪贴板/)
    assert.match(source, /value="keys"> 按键输入/)
  }
  assert.match(editorSource, /hideLineNumbers\?: boolean/)
  assert.match(editorSource, /submitOnCtrlEnter\?: boolean/)
  assert.match(editorSource, /!props\.hideLineNumbers && !!editorSettings\.lineNumbers/)
  assert.match(editorSource, /props\.hideLineNumbers \? \[\] : \['CodeMirror-linenumbers', 'CodeMirror-foldgutter'\]/)
  assert.match(editorSource, /props\.submitOnCtrlEnter \? \{ 'Ctrl-Enter': emitSubmit \} : \{\}/)
})

test('resets every quick-add form field from the same defaults used at startup', () => {
  const quickAddSource = readFileSync(
    new URL('../src/views/QuickAdd.vue', import.meta.url),
    'utf8',
  )
  const defaultsMatch = quickAddSource.match(
    /function createDefaultQuickAddForm\(\) \{\s*return \{([\s\S]*?)\n  \}\n\}/,
  )

  assert.ok(defaultsMatch, 'quick-add defaults factory should exist')
  assert.match(quickAddSource, /form: createDefaultQuickAddForm\(\)/)
  assert.match(
    quickAddSource,
    /resetForm\(\) \{\s*Object\.assign\(state\.form, createDefaultQuickAddForm\(\)\)\s*\}/,
  )

  const defaults = defaultsMatch[1]
  const expectedDefaults = [
    "triggerMode: 'single'",
    "trigger: ''",
    'triggers: []',
    "regex: ''",
    "outputType: 'replace'",
    "replace: ''",
    "html: ''",
    "markdown: ''",
    "image_path: ''",
    "form_layout: ''",
    'form_fields: {}',
    'paragraph: false',
    'vars: []',
    "label: ''",
    'word: false',
    'left_word: false',
    'right_word: false',
    'propagate_case: false',
    "uppercase_style: ''",
    "force_mode: ''",
    "mode: 'text/plain'",
    'tag_ids: []',
  ]
  for (const expected of expectedDefaults) {
    assert.ok(defaults.includes(expected), `missing quick-add default: ${expected}`)
  }
})
