import test from 'node:test'
import assert from 'node:assert/strict'
import { simulate, templates } from '../src/views/home/simulate.ts'

test('simulates template variables and dates without executing external actions', () => {
  const date = {...templates[0], vars:[{name:'today',type:'date',params:{format:'%Y-%m-%d',tz:'UTC'}}]}
  assert.equal(simulate(date,':today',{},0).text,'1970-01-01')
  assert.equal(simulate(templates[2],':quote',{clip:'示例'}).text,'「示例」')
  assert.match(simulate(templates[3],':reply',{name:'张三'}).text,/张三/)
  const shell = {trigger:':test',replace:'{{value}}',vars:[{type:'shell',name:'value'}]}
  assert.equal(simulate(shell,':test',{value:'模拟'}).text,'模拟')
  assert.throws(()=>simulate(shell,':other',{}))
})
test('supports regex named captures and aliases', () => {
  assert.equal(simulate({triggerMode:'regex',regex:'(?P<num>[0-9]+)',replace:'{{num}}'},'123',{}).text,'123')
  assert.equal(simulate({triggerMode:'multiple',triggers:['a','b'],replace:'ok'},'b',{}).text,'ok')
})
