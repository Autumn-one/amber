import assert from 'node:assert/strict'
import test from 'node:test'
import { triggerUsageCount } from '../src/utils/triggerUsage.ts'

test('counts all unique aliases and distinguishes unavailable attribution from zero', () => {
  const stats = { ':one': { count: 2 }, ':two': { count: 3 } }
  assert.equal(triggerUsageCount({ trigger: ':one', triggers: [':one', ':two', ':one'] }, stats), 5)
  assert.equal(triggerUsageCount({ trigger: '.*', triggerMode: 'regex' }, stats), null)
  assert.equal(triggerUsageCount({ trigger: ':one', word: true }, stats), null)
  assert.equal(triggerUsageCount({ trigger: ':unused' }, stats), 0)
})
