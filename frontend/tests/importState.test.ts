import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

import { getImportInputKey } from '../src/views/home/importState.ts'

test('changes the import identity when its source or value changes', () => {
  const fileA = getImportInputKey('file', '', ' C:/a.yml ')
  const fileB = getImportInputKey('file', '', 'C:/b.yml')
  const urlA = getImportInputKey('url', ' https://example.test/a.yml ', '')
  const urlB = getImportInputKey('url', 'https://example.test/b.yml', '')

  assert.equal(fileA, getImportInputKey('file', '', 'C:/a.yml'))
  assert.notEqual(fileA, fileB)
  assert.notEqual(fileA, urlA)
  assert.notEqual(urlA, urlB)
})

test('invalidates parsed imports on edits and guards asynchronous responses', () => {
  const source = readFileSync(
    new URL('../src/views/home/ImportExportModals.vue', import.meta.url),
    'utf8',
  )

  assert.match(source, /watch\(importInputKey,[\s\S]*?importParsed\.value = null/)
  assert.match(source, /requestId === parseRequestId && importInputKey\.value === inputKey/)
  assert.match(source, /importParsed\.value\.inputKey !== importInputKey\.value/)
  assert.match(source, /:disabled="!canImport \|\| importLoading"/)
  assert.match(source, /if \(requestId === parseRequestId\) importLoading\.value = false/)
})
