import assert from 'node:assert/strict'
import test from 'node:test'

import {
  QQ_GROUP_NUMBER,
  TELEGRAM_CHANNEL_URL,
  YOUTUBE_CHANNEL_LABEL,
} from '../src/utils/community.ts'

test('keeps the published Amber community destinations exact', () => {
  assert.equal(QQ_GROUP_NUMBER, '111862811')
  assert.equal(TELEGRAM_CHANNEL_URL, 'https://t.me/+bnRpqZXuMmE2M2Y9')
  assert.equal(YOUTUBE_CHANNEL_LABEL, '油管同名频道')
})
