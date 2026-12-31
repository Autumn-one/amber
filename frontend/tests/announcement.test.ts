import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

import { ANNOUNCEMENT_CHANGED_EVENT, ANNOUNCEMENT_SEEN_DELAY_MS } from '../src/utils/announcement.ts'

const settingsSource = readFileSync(new URL('../src/views/Settings.vue', import.meta.url), 'utf8')
const announcementSource = readFileSync(new URL('../src/views/settings/SettingsAnnouncement.vue', import.meta.url), 'utf8')
const apiSource = readFileSync(new URL('../src/utils/api.ts', import.meta.url), 'utf8')

test('announcement tab is registered in the settings sidebar', () => {
  assert.match(settingsSource, /\{\s*id: 'announcement', name: '公告',/)
  assert.match(settingsSource, /<SettingsAnnouncement v-if="activeCategory === 'announcement'"/)
})

test('bell shows on the tab while has_new and clears after a 2s dwell', () => {
  assert.equal(ANNOUNCEMENT_SEEN_DELAY_MS, 2000)
  assert.match(settingsSource, /category\.id === 'announcement' && announcementHasNew/)
  assert.match(settingsSource, /menu-bell/)
  // 停留满 2 秒才标记已读；中途离开会取消计时
  assert.match(settingsSource, /setTimeout\(async \(\) => \{[\s\S]*?markAnnouncementSeen\(viewedHash\)[\s\S]*?\}, ANNOUNCEMENT_SEEN_DELAY_MS\)/)
  assert.match(settingsSource, /clearAnnouncementSeenTimer\(\)/)
  // 切走公告页时取消未完成的已读计时
  assert.match(settingsSource, /watch\(activeCategory, \(category\) => \{[\s\S]*?else \{[\s\S]*?clearAnnouncementSeenTimer\(\)/)
})

test('settings page listens for backend announcement push events', () => {
  assert.equal(ANNOUNCEMENT_CHANGED_EVENT, 'amber:announcement-changed')
  assert.match(settingsSource, /addEventListener\(ANNOUNCEMENT_CHANGED_EVENT, handleAnnouncementChanged\)/)
  assert.match(settingsSource, /removeEventListener\(ANNOUNCEMENT_CHANGED_EVENT, handleAnnouncementChanged\)/)
})

test('announcement view renders markdown and offers a manual refresh button', () => {
  assert.match(announcementSource, /renderMarkdown\(content\.value\)/)
  assert.match(announcementSource, /v-html="renderedHtml"/)
  assert.match(announcementSource, /class="announcement-refresh"/)
  assert.match(announcementSource, /refreshAnnouncement\(\)/)
  // 外部链接交给系统浏览器打开，避免 webview 被导航走
  assert.match(announcementSource, /openExternalUrl\(href\)/)
})

test('api bridge exposes the announcement endpoints', () => {
  assert.match(apiSource, /callApi<AmberAnnouncement>\('get_announcement'\)/)
  assert.match(apiSource, /callApi<AmberAnnouncement>\('refresh_announcement'\)/)
  assert.match(apiSource, /callApi<AmberAnnouncement>\('mark_announcement_seen', contentHash\)/)
  assert.match(apiSource, /callApi\('open_external_url', url\)/)
})
