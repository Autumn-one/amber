import assert from 'node:assert/strict'
import test from 'node:test'
import { handleEditorTab } from '../src/utils/editorTab.ts'

test('Tab indents plain text even when Emmet returns undefined or throws', () => {
  for (const text of ['<p>Hello world', '<div class=foo', '/* note */ color: red']) {
    for (const expand of [() => undefined, () => { throw Error('plugin failure') }]) {
      let value = text
      const cm = { somethingSelected: () => false, getMode: () => ({ name: 'htmlmixed' }),
        getValue: () => value, getOption: (key: string) => key === 'indentUnit' ? 2 : false,
        replaceSelection: (addition: string) => { value += addition } }
      handleEditorTab(cm, expand)
      assert.equal(value, text + '  ')
    }
  }
})

test('tracked expansion consumes Tab without adding indentation', () => {
  let value = 'div'
  const cm = { somethingSelected: () => false, getMode: () => ({ name: 'htmlmixed' }), getValue: () => value }
  handleEditorTab(cm, () => { value = '<div></div>' })
  assert.equal(value, '<div></div>')
})
