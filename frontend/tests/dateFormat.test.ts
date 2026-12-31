import assert from 'node:assert/strict'
import test from 'node:test'

import { fromStrftime, toStrftime } from '../src/utils/dateFormat.ts'

test('converts standard date tokens greedily', () => {
  assert.equal(toStrftime('YYYY-MM-DD HH:mm:ss A'), '%Y-%m-%d %H:%M:%S %p')
  assert.equal(fromStrftime('%Y-%m-%d %H:%M:%S %p'), 'YYYY-MM-DD HH:mm:ss A')
})

test('preserves bracketed English literals', () => {
  assert.equal(toStrftime('[Today is ]YYYY-MM-DD'), 'Today is %Y-%m-%d')
  assert.equal(fromStrftime('Today is %Y-%m-%d'), '[Today is ]YYYY-MM-DD')
})

test('round trips literals containing percent signs', () => {
  const strftime = 'Progress 100%% at %H:%M'
  const friendly = fromStrftime(strftime)
  assert.equal(friendly, '[Progress 100% at ]HH:mm')
  assert.equal(toStrftime(friendly), strftime)
})

test('leaves unknown strftime directives intact', () => {
  assert.equal(fromStrftime('%Y %Q'), 'YYYY %Q')
})
