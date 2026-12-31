import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

const homeSource = readFileSync(new URL('../src/views/Home.vue', import.meta.url), 'utf8')

test('keeps the More menu inside the viewport-clipped Home tree', () => {
  const dropdownTag = homeSource.match(/<el-dropdown\b([^>]*)>/)

  assert.ok(dropdownTag)
  assert.match(dropdownTag[1], /trigger="click"/)
  assert.match(dropdownTag[1], /placement="bottom-end"/)
  assert.match(dropdownTag[1], /:teleported="false"/)
})

test('keeps window scrolling disabled while the trigger list remains scrollable', () => {
  const homeRule = homeSource.match(/\.home\s*\{([^}]*)\}/)
  const tableWrapperRule = homeSource.match(/\.table-wrapper\s*\{([^}]*)\}/)

  assert.ok(homeRule)
  assert.match(homeRule[1], /height:\s*100vh/)
  assert.match(homeRule[1], /overflow:\s*hidden/)

  assert.ok(tableWrapperRule)
  assert.match(tableWrapperRule[1], /overflow-y:\s*auto/)
  assert.match(tableWrapperRule[1], /min-height:\s*0/)
})
