import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

import {
  hydrateFormFieldTemporaryValues,
  hydrateVariableTemporaryFields,
} from '../src/views/home/formTemporaryFields.ts'

test('hydrates variable multiline editors from canonical parameter arrays', () => {
  const variables = [
    {
      name: 'random_value',
      type: 'random',
      depends_on: ['source'],
      custom: { preserved: true },
      params: { choices: ['first', 'second'], custom_param: 42 },
    },
    { name: 'choice_value', type: 'choice', params: { values: ['one', 'two'] } },
    { name: 'script_value', type: 'script', params: { args: ['python', '-c', 'print(1)'] } },
  ]

  hydrateVariableTemporaryFields(variables)

  assert.equal(variables[0].params._choicesText, 'first\nsecond')
  assert.equal(variables[1].params._valuesText, 'one\ntwo')
  assert.equal(variables[2].params._argsText, 'python\n-c\nprint(1)')
  assert.deepEqual(variables[0].params.choices, ['first', 'second'])
  assert.deepEqual(variables[0].depends_on, ['source'])
  assert.deepEqual(variables[0].custom, { preserved: true })
  assert.equal(variables[0].params.custom_param, 42)
})

test('hydrates form field values without changing canonical or unknown fields', () => {
  const formFields = {
    recipient: {
      type: 'choice',
      values: ['Alice', 'Bob'],
      default: 'Alice',
      custom_field: { preserved: true },
    },
    note: { multiline: true },
  }

  hydrateFormFieldTemporaryValues(formFields)

  assert.equal(formFields.recipient._valuesText, 'Alice\nBob')
  assert.deepEqual(formFields.recipient.values, ['Alice', 'Bob'])
  assert.equal(formFields.recipient.default, 'Alice')
  assert.deepEqual(formFields.recipient.custom_field, { preserved: true })
  assert.equal('_valuesText' in formFields.note, false)
})

test('leaves existing temporary text alone when no canonical array exists', () => {
  const variables = [{ params: { _choicesText: 'draft' } }]
  const formFields = { choice: { _valuesText: 'draft' } }

  hydrateVariableTemporaryFields(variables)
  hydrateFormFieldTemporaryValues(formFields)

  assert.equal(variables[0].params._choicesText, 'draft')
  assert.equal(formFields.choice._valuesText, 'draft')
})

test('wires temporary-field hydration into both existing-variable editors', () => {
  const triggerFormSource = readFileSync(
    new URL('../src/views/home/TriggerFormModal.vue', import.meta.url),
    'utf8',
  )
  const globalVarsSource = readFileSync(
    new URL('../src/views/home/GlobalVarsModal.vue', import.meta.url),
    'utf8',
  )

  assert.match(triggerFormSource, /hydrateVariableTemporaryFields\(form\.vars\)/)
  assert.match(triggerFormSource, /hydrateFormFieldTemporaryValues\(form\.form_fields\)/)
  assert.match(triggerFormSource, /v\._dependsOnText = Array\.isArray\(v\.depends_on\)/)
  assert.match(globalVarsSource, /hydrateVariableTemporaryFields\(nextVars\)/)
})
