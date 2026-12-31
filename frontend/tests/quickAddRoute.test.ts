import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

import {
  QUICK_ADD_ROUTE,
  restoreQuickAddRoute,
} from '../src/utils/quickAddRoute.ts'

test('restores a reused quick-add window from its stale setup route', async () => {
  const replacements: string[] = []

  const restored = await restoreQuickAddRoute('/setup', path => {
    replacements.push(path)
  })

  assert.equal(restored, true)
  assert.deepEqual(replacements, [QUICK_ADD_ROUTE])
})

test('does not navigate when the quick-add window is already on its target route', async () => {
  let replacements = 0

  const restored = await restoreQuickAddRoute(QUICK_ADD_ROUTE, () => {
    replacements += 1
  })

  assert.equal(restored, false)
  assert.equal(replacements, 0)
})

test('mounts quick-add before onboarding while preserving its route recovery fallback', () => {
  const appSource = readFileSync(new URL('../src/App.vue', import.meta.url), 'utf8')
  const routerSource = readFileSync(new URL('../src/router/router.ts', import.meta.url), 'utf8')

  assert.match(
    appSource,
    /restoreQuickAddRoute\(\s*router\.currentRoute\.value\.path,\s*path => router\.replace\(path\),?\s*\)/,
  )
  assert.match(appSource, /window\.addEventListener\(QUICK_ADD_SHOWN_EVENT, handleQuickAddShown\)/)
  assert.match(appSource, /window\.removeEventListener\(QUICK_ADD_SHOWN_EVENT, handleQuickAddShown\)/)
  assert.match(routerSource, /engineOptionalPaths[^\n]*['"]\/quick-add['"]/)
})
