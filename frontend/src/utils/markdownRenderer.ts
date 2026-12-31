/**
 * Markdown 渲染器（带代码高亮）
 */
import { Marked } from 'marked'
import { sanitizeHtml } from './sanitizeHtml'
import hljs from 'highlight.js/lib/core'
import yaml from 'highlight.js/lib/languages/yaml'
import bash from 'highlight.js/lib/languages/bash'
import python from 'highlight.js/lib/languages/python'
import powershell from 'highlight.js/lib/languages/powershell'
import xml from 'highlight.js/lib/languages/xml'
import 'highlight.js/styles/github-dark.css'

// 只注册需要的语言，减小体积
hljs.registerLanguage('yaml', yaml)
hljs.registerLanguage('bash', bash)
hljs.registerLanguage('python', python)
hljs.registerLanguage('powershell', powershell)
hljs.registerLanguage('html', xml)
hljs.registerLanguage('xml', xml)

const marked = new Marked({
  renderer: {
    code({ text, lang }: { text: string; lang?: string }) {
      const language = lang && hljs.getLanguage(lang) ? lang : 'yaml'
      const highlighted = hljs.highlight(text, { language }).value
      return `<pre><code class="hljs language-${language}">${highlighted}</code></pre>`
    }
  }
})

export function renderMarkdown(md: string): string {
  return sanitizeHtml(marked.parse(md) as string)
}
