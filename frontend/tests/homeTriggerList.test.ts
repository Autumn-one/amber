import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

import {
  filterVisibleTriggers,
  getVisibleRangeIndices,
} from '../src/views/home/triggerListState.ts'

const triggers = [
  {
    id: 'trigger-match',
    trigger: ':email',
    replace: 'name@example.com',
    label: 'Contact address',
    tags: ['Work'],
    tag_ids: ['tag-work'],
  },
  {
    id: 'tag-match',
    trigger: ':sig',
    replace: 'Regards',
    label: 'Signature',
    tags: ['工作邮件'],
    tag_ids: ['tag-mail'],
  },
  {
    id: 'other',
    trigger: ':date',
    replace: '2026-08-31',
    label: 'Today',
    tags: ['Utilities'],
    tag_ids: ['tag-work'],
  },
]

test('searches secondary aliases', () => {
  const rows = [{ trigger: ':one', triggers: [':one', ':second'] }]
  assert.deepEqual(filterVisibleTriggers(rows, 'SECOND', ''), rows)
})

test('filters triggers by the existing searchable fields', () => {
  assert.deepEqual(filterVisibleTriggers(triggers, ':EMAIL', ''), [triggers[0]])
  assert.deepEqual(filterVisibleTriggers(triggers, 'EXAMPLE.COM', ''), [triggers[0]])
  assert.deepEqual(filterVisibleTriggers(triggers, 'contact', ''), [triggers[0]])
})

test('matches tag names case-insensitively as promised by the search field', () => {
  assert.deepEqual(filterVisibleTriggers(triggers, '工作', ''), [triggers[1]])
  assert.deepEqual(filterVisibleTriggers(triggers, 'work', ''), [triggers[0]])
})

test('combines the selected tag id and keyword filters', () => {
  assert.deepEqual(filterVisibleTriggers(triggers, '', 'tag-work'), [triggers[0], triggers[2]])
  assert.deepEqual(filterVisibleTriggers(triggers, 'today', 'tag-work'), [triggers[2]])
  assert.deepEqual(filterVisibleTriggers(triggers, 'signature', 'tag-work'), [])
})

test('wires every Home visible-list refresh through the shared filter helper', () => {
  const homeSource = readFileSync(new URL('../src/views/Home.vue', import.meta.url), 'utf8')

  assert.match(homeSource, /function applyTriggerFilters\(\)/)
  assert.match(homeSource, /filterVisibleTriggers\(\s*state\.triggers,\s*state\.searchKeyword,\s*state\.selectedTagId,?\s*\)/)
  assert.doesNotMatch(homeSource, /state\.filteredTriggers\s*=\s*triggers/)
})

test('reloads Home data when the reused main window is shown', () => {
  const homeSource = readFileSync(new URL('../src/views/Home.vue', import.meta.url), 'utf8')

  assert.match(homeSource, /const MAIN_WINDOW_SHOWN_EVENT = 'amber:main-window-shown'/)
  assert.match(homeSource, /function refreshAfterMainWindowShown\(\)\s*{\s*void methods\.loadData\(\)\s*}/)
  assert.match(
    homeSource,
    /window\.addEventListener\(MAIN_WINDOW_SHOWN_EVENT, refreshAfterMainWindowShown\)/,
  )
  assert.match(
    homeSource,
    /window\.removeEventListener\(MAIN_WINDOW_SHOWN_EVENT, refreshAfterMainWindowShown\)/,
  )
})

test('returns only inclusive indices inside the visible trigger array', () => {
  assert.deepEqual(getVisibleRangeIndices(1, 3, 5), [1, 2, 3])
  assert.deepEqual(getVisibleRangeIndices(3, 1, 5), [1, 2, 3])
})

test('rejects stale or invalid shift-selection anchors', () => {
  const invalidRanges = [
    getVisibleRangeIndices(-1, 1, 5),
    getVisibleRangeIndices(1, -1, 5),
    getVisibleRangeIndices(5, 1, 5),
    getVisibleRangeIndices(1, 5, 5),
    getVisibleRangeIndices(1, 1, 5),
    getVisibleRangeIndices(0, 1, 0),
  ]

  for (const range of invalidRanges) assert.deepEqual(range, [])
})

test('uses bounded visible indices for Home shift selection', () => {
  const homeSource = readFileSync(new URL('../src/views/Home.vue', import.meta.url), 'utf8')

  assert.match(
    homeSource,
    /getVisibleRangeIndices\(\s*lastClickIndex,\s*currentIndex,\s*data\.length,?\s*\)/,
  )
  assert.doesNotMatch(homeSource, /toggleRowSelection\(data\[i\], true\)/)
})

test('matches output previews, extra search terms and source names', () => {
  const row = { html: '<b>送达</b>地址', markdown: '上海市', form_layout: '姓名 [[name]]',
    image_path: 'img/sign.png', file_name: 'work.yml', search_terms: ['邮件'] }
  for (const word of ['送达地址', '上海市', '姓名', 'sign.png','WORK.yml', '邮件']) {
    assert.deepEqual(filterVisibleTriggers([row],word,''),[row])
  }
})
