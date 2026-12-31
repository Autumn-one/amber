import assert from 'node:assert/strict'
import test from 'node:test'
import { JSDOM } from 'jsdom'
import { marked } from 'marked'

const dom = new JSDOM('')
Object.assign(globalThis, { window: dom.window })
const { sanitizeHtml } = await import('../src/utils/sanitizeHtml.ts')

test('untrusted markdown cannot retain scripts, handlers or executable links', () => {
  const html = sanitizeHtml(marked.parse(`
<img src=x onerror="window.pywebview.api.quit_app()">
<a href="javascript:alert(1)">unsafe</a>
<svg onload="alert(2)"></svg><script>alert(3)</script>
<iframe srcdoc="<script>alert(4)</script>"></iframe>
<b style="position:fixed">text</b>

## 标题
[safe](https://example.com)
`) as string)
  const body = new JSDOM(html).window.document.body
  assert.equal(body.querySelector('script, svg, iframe, [onerror], [onload], [style]'), null)
  assert.equal(body.querySelector('a')?.getAttribute('href'), null)
  assert.equal(body.querySelector('h2')?.textContent, '标题')
  assert.equal(body.querySelector('a[href]')?.getAttribute('href'), 'https://example.com')
})
