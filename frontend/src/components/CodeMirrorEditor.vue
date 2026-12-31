<template>
  <div class="codemirror-editor" :class="{ 'hide-editor-gutters': props.hideLineNumbers }">
    <div v-if="showToolbar" class="editor-toolbar">
      <!-- 语言选择 -->
      <select v-model="currentMode" @change="changeMode" aria-label="编辑器语言" class="mode-selector">
        <option v-for="m in availableModes" :key="m.value" :value="m.value">{{ m.label }}</option>
      </select>
      
      <!-- 主题选择 -->
      <select v-model="currentTheme" @change="changeTheme" aria-label="编辑器主题" class="mode-selector">
        <option v-for="t in availableThemes" :key="t.value" :value="t.value">{{ t.label }}</option>
      </select>
      
    </div>
    <div ref="editorContainer" class="editor-container"></div>
  </div>
</template>

<script setup lang="ts">
import { handleEditorTab } from "../utils/editorTab"
import { ref, nextTick, onMounted, onBeforeUnmount, watch } from 'vue'
import CodeMirror from 'codemirror'
import emmet from '@emmetio/codemirror-plugin'
import { editorSettings } from '../utils/editorState'

// 注册 Emmet
emmet(CodeMirror)

// 导入核心样式
import 'codemirror/lib/codemirror.css'

// 导入主题（深色）
import 'codemirror/theme/monokai.css'
import 'codemirror/theme/dracula.css'
import 'codemirror/theme/material.css'
import 'codemirror/theme/material-darker.css'
import 'codemirror/theme/material-ocean.css'
import 'codemirror/theme/material-palenight.css'
import 'codemirror/theme/nord.css'
import 'codemirror/theme/ayu-dark.css'
import 'codemirror/theme/ayu-mirage.css'
import 'codemirror/theme/cobalt.css'
import 'codemirror/theme/darcula.css'
import 'codemirror/theme/gruvbox-dark.css'
import 'codemirror/theme/lucario.css'
import 'codemirror/theme/midnight.css'
import 'codemirror/theme/oceanic-next.css'
import 'codemirror/theme/panda-syntax.css'
import 'codemirror/theme/shadowfox.css'
import 'codemirror/theme/tomorrow-night-eighties.css'
import 'codemirror/theme/twilight.css'
import 'codemirror/theme/vibrant-ink.css'
import 'codemirror/theme/zenburn.css'
import 'codemirror/theme/blackboard.css'
import 'codemirror/theme/mbo.css'
import 'codemirror/theme/night.css'
import 'codemirror/theme/the-matrix.css'
import 'codemirror/theme/base16-dark.css'
// 导入主题（浅色）
import 'codemirror/theme/solarized.css'
import 'codemirror/theme/eclipse.css'
import 'codemirror/theme/idea.css'
import 'codemirror/theme/neo.css'
import 'codemirror/theme/elegant.css'
import 'codemirror/theme/neat.css'
import 'codemirror/theme/base16-light.css'
import 'codemirror/theme/duotone-light.css'
import 'codemirror/theme/mdn-like.css'
import 'codemirror/theme/xq-light.css'
import 'codemirror/theme/yeti.css'

// 导入Sublime键绑定
import 'codemirror/keymap/sublime'

// 导入语言模式
import 'codemirror/mode/javascript/javascript'
import 'codemirror/mode/python/python'
import 'codemirror/mode/xml/xml'
import 'codemirror/mode/css/css'
import 'codemirror/mode/markdown/markdown'
import 'codemirror/mode/sql/sql'
import 'codemirror/mode/shell/shell'
import 'codemirror/mode/yaml/yaml'
import 'codemirror/mode/htmlmixed/htmlmixed'
import 'codemirror/mode/clike/clike' // Java, C#, C++, Objective-C, Scala, Kotlin, Ceylon
import 'codemirror/mode/go/go'
import 'codemirror/mode/rust/rust'
import 'codemirror/mode/cmake/cmake'
import 'codemirror/mode/powershell/powershell'
import 'codemirror/mode/dockerfile/dockerfile'
import 'codemirror/mode/vue/vue'

// 导入有用的插件
import 'codemirror/addon/selection/active-line' // 高亮当前行
import 'codemirror/addon/edit/matchbrackets' // 括号匹配
import 'codemirror/addon/edit/closebrackets' // 自动闭合括号
import 'codemirror/addon/edit/trailingspace'
import 'codemirror/addon/comment/comment' // 注释功能
import 'codemirror/addon/fold/foldcode' // 代码折叠
import 'codemirror/addon/fold/foldgutter' // 代码折叠栏
import 'codemirror/addon/fold/brace-fold' // 括号折叠
import 'codemirror/addon/fold/comment-fold' // 注释折叠
import 'codemirror/addon/fold/foldgutter.css'

// 导入显示提示和placeholder
import 'codemirror/addon/hint/show-hint'
import 'codemirror/addon/hint/show-hint.css'
import 'codemirror/addon/hint/javascript-hint'
import 'codemirror/addon/hint/html-hint'
import 'codemirror/addon/hint/css-hint'
import 'codemirror/addon/hint/xml-hint'
import 'codemirror/addon/hint/sql-hint'
import 'codemirror/addon/hint/anyword-hint'
import 'codemirror/addon/display/placeholder' // placeholder 插件

interface Props {
  modelValue: string
  mode?: string
  theme?: string
  readonly?: boolean
  placeholder?: string
  emmetConfig?: Record<string, any>
  showToolbar?: boolean
  hideLineNumbers?: boolean
  submitOnCtrlEnter?: boolean
}

interface Emits {
  (e: 'update:modelValue', value: string): void
  (e: 'update:mode', value: string): void
  (e: 'update:theme', value: string): void
  (e: 'submit'): void
}

const props = withDefaults(defineProps<Props>(), {
  mode: 'text/plain',
  theme: 'monokai',
  readonly: false,
  placeholder: '输入内容...',
  emmetConfig: () => ({}),
  showToolbar: true,
  hideLineNumbers: false,
  submitOnCtrlEnter: false,
})

const emit = defineEmits<Emits>()

const editorContainer = ref<HTMLElement>()
let editor: CodeMirror.Editor | null = null
const currentMode = ref(props.mode)
const currentTheme = ref(props.theme)

// 监听编辑器变化，同步到v-model
const handleChange = (cm: CodeMirror.Editor) => {
  const value = cm.getValue()
  emit('update:modelValue', value)
}

function autoClosePairs(): boolean | { pairs: string } {
  const brackets = editorSettings.autoClosingBrackets !== 'never'
  const quotes = editorSettings.autoClosingQuotes !== 'never'
  if (brackets && quotes) return true
  if (!brackets && !quotes) return false
  return { pairs: brackets ? '()[]{}' : "''\"\"``" }
}

function applyEditorSettings() {
  if (!editor) return
  applyGutterSettings()
  editor.setOption('lineWrapping', !!editorSettings.wordWrap)
  editor.setOption('indentUnit', Number(editorSettings.tabSize) || 4)
  editor.setOption('tabSize', Number(editorSettings.tabSize) || 4)
  editor.setOption('indentWithTabs', !editorSettings.insertSpaces)
  editor.setOption('matchBrackets', !!editorSettings.bracketPairColorization)
  editor.setOption('autoCloseBrackets', autoClosePairs() as any)
  editor.setOption('showTrailingSpace', editorSettings.renderWhitespace !== 'none' as any)
  const wrapper = editor.getWrapperElement()
  wrapper.style.fontSize = `${Number(editorSettings.fontSize) || 14}px`
  wrapper.style.fontFamily = editorSettings.fontFamily || 'Consolas, monospace'
  editor.refresh()
}

function applyGutterSettings() {
  if (!editor) return
  editor.setOption('lineNumbers', !props.hideLineNumbers && !!editorSettings.lineNumbers)
  editor.setOption('foldGutter', !props.hideLineNumbers)
  editor.setOption(
    'gutters',
    props.hideLineNumbers ? [] : ['CodeMirror-linenumbers', 'CodeMirror-foldgutter'],
  )
}

function emitSubmit() {
  emit('submit')
}

// 可用的语言模式
const availableModes = [
  { value: 'text/plain', label: '纯文本' },
  { value: 'javascript', label: 'JavaScript' },
  { value: 'text/typescript', label: 'TypeScript' }, // TS 需要 text/typescript 且依赖 javascript mode
  { value: 'python', label: 'Python' },
  { value: 'xml', label: 'XML' },
  { value: 'text/html', label: 'HTML' },
  { value: 'css', label: 'CSS' },
  { value: 'text/x-java', label: 'Java' },
  { value: 'text/x-csharp', label: 'C#' },
  { value: 'text/x-go', label: 'Go' },
  { value: 'text/x-rustsrc', label: 'Rust' },
  { value: 'markdown', label: 'Markdown' },
  { value: 'sql', label: 'SQL' },
  { value: 'shell', label: 'Shell' },
  { value: 'powershell', label: 'PowerShell' },
  { value: 'yaml', label: 'YAML' },
  { value: 'json', label: 'JSON' },
  { value: 'dockerfile', label: 'Dockerfile' },
  { value: 'cmake', label: 'CMake' },
  { value: 'vue', label: 'Vue' }
]

// 可用的主题
const availableThemes = [
  // 深色
  { value: 'monokai', label: '🌙 Monokai' },
  { value: 'dracula', label: '🌙 Dracula' },
  { value: 'material', label: '🌙 Material' },
  { value: 'material-darker', label: '🌙 Material Darker' },
  { value: 'material-ocean', label: '🌙 Material Ocean' },
  { value: 'material-palenight', label: '🌙 Material Palenight' },
  { value: 'nord', label: '🌙 Nord' },
  { value: 'ayu-dark', label: '🌙 Ayu Dark' },
  { value: 'ayu-mirage', label: '🌙 Ayu Mirage' },
  { value: 'cobalt', label: '🌙 Cobalt' },
  { value: 'darcula', label: '🌙 Darcula' },
  { value: 'gruvbox-dark', label: '🌙 Gruvbox Dark' },
  { value: 'lucario', label: '🌙 Lucario' },
  { value: 'midnight', label: '🌙 Midnight' },
  { value: 'oceanic-next', label: '🌙 Oceanic Next' },
  { value: 'panda-syntax', label: '🌙 Panda' },
  { value: 'shadowfox', label: '🌙 Shadowfox' },
  { value: 'tomorrow-night-eighties', label: '🌙 Tomorrow Night' },
  { value: 'twilight', label: '🌙 Twilight' },
  { value: 'vibrant-ink', label: '🌙 Vibrant Ink' },
  { value: 'zenburn', label: '🌙 Zenburn' },
  { value: 'blackboard', label: '🌙 Blackboard' },
  { value: 'mbo', label: '🌙 MBO' },
  { value: 'night', label: '🌙 Night' },
  { value: 'the-matrix', label: '🌙 The Matrix' },
  { value: 'base16-dark', label: '🌙 Base16 Dark' },
  // 浅色
  { value: 'solarized light', label: '☀️ Solarized Light' },
  { value: 'solarized dark', label: '🌙 Solarized Dark' },
  { value: 'eclipse', label: '☀️ Eclipse' },
  { value: 'idea', label: '☀️ IntelliJ' },
  { value: 'neo', label: '☀️ Neo' },
  { value: 'elegant', label: '☀️ Elegant' },
  { value: 'neat', label: '☀️ Neat' },
  { value: 'base16-light', label: '☀️ Base16 Light' },
  { value: 'duotone-light', label: '☀️ Duotone Light' },
  { value: 'mdn-like', label: '☀️ MDN' },
  { value: 'xq-light', label: '☀️ XQ Light' },
  { value: 'yeti', label: '☀️ Yeti' },
]

// 初始化编辑器
onMounted(() => {
  if (!editorContainer.value) return

  editor = CodeMirror(editorContainer.value, {
    value: props.modelValue || '',
    mode: currentMode.value,
    theme: currentTheme.value,
    keyMap: 'sublime', // 使用Sublime快捷键
    lineNumbers: !props.hideLineNumbers && editorSettings.lineNumbers,
    lineWrapping: editorSettings.wordWrap,
    styleActiveLine: true, // 高亮当前行
    matchBrackets: editorSettings.bracketPairColorization,
    autoCloseBrackets: autoClosePairs() as any,
    indentUnit: editorSettings.tabSize,
    tabSize: editorSettings.tabSize,
    indentWithTabs: !editorSettings.insertSpaces,
    readOnly: props.readonly,
    viewportMargin: Infinity,
    placeholder: props.placeholder,
    foldGutter: !props.hideLineNumbers, // 极简模式不保留空 gutter
    gutters: props.hideLineNumbers ? [] : ['CodeMirror-linenumbers', 'CodeMirror-foldgutter'],
    // Emmet 配置
    // @ts-ignore: Emmet is added dynamically by plugin
    emmet: {
      mark: true,
      preview: true,
      autoRenameTags: true,
      markTagPairs: true,
      attributeQuotes: 'double',
      markupStyle: 'html',
      config: props.emmetConfig, // 自定义 snippets 通过 config 字段传入
    },
    extraKeys: {
      'Ctrl-Space': 'autocomplete',
      'Cmd-/': 'toggleComment',
      'Ctrl-/': 'toggleComment',
      'Tab': (cm: any) => handleEditorTab(cm, (CodeMirror.commands as any).emmetExpandAbbreviation),
      'Esc': 'emmetResetAbbreviation',
      'Enter': 'emmetInsertLineBreak',
      ...(props.submitOnCtrlEnter ? { 'Ctrl-Enter': emitSubmit } : {}),
    }
  })

  editor.on('change', handleChange)
  applyEditorSettings()
})

// 监听v-model变化，更新编辑器内容
watch(() => props.modelValue, (newValue) => {
  if (editor && editor.getValue() !== newValue) {
    editor.setValue(newValue || '')
  }
})

// 监听emmetConfig变化，更新自定义snippets
watch(() => props.emmetConfig, (newConfig) => {
  if (editor) {
    // @ts-ignore
    const current = editor.getOption('emmet') || {}
    // @ts-ignore
    editor.setOption('emmet', { ...current, config: newConfig })
  }
}, { deep: true })

// 监听mode属性变化
watch(() => props.mode, (newMode) => {
  currentMode.value = newMode
  if (editor) {
    editor.setOption('mode', newMode)
  }
})

// 监听theme属性变化
watch(() => props.theme, (newTheme) => {
  currentTheme.value = newTheme
  if (editor) {
    editor.setOption('theme', newTheme)
  }
})

watch(() => props.showToolbar, () => {
  nextTick(() => editor?.refresh())
})

watch(() => props.hideLineNumbers, () => {
  applyGutterSettings()
  nextTick(() => editor?.refresh())
})

watch(() => props.submitOnCtrlEnter, (submitOnCtrlEnter) => {
  if (!editor) return
  const extraKeys = { ...((editor.getOption('extraKeys') || {}) as Record<string, any>) }
  if (submitOnCtrlEnter) extraKeys['Ctrl-Enter'] = emitSubmit
  else delete extraKeys['Ctrl-Enter']
  editor.setOption('extraKeys', extraKeys)
})

watch(editorSettings, applyEditorSettings, { deep: true })

// 切换语言模式
function changeMode() {
  if (editor) {
    editor.setOption('mode', currentMode.value)
    emit('update:mode', currentMode.value)
  }
}

// 切换主题
function changeTheme() {
  if (editor) {
    editor.setOption('theme', currentTheme.value)
    emit('update:theme', currentTheme.value)
  }
}

// 组件销毁时清理
onBeforeUnmount(() => {
  if (editor) {
    try {
      // 移除事件监听器
      editor.off('change', handleChange)

      const wrapper = editor.getWrapperElement()
      if (wrapper && wrapper.parentNode) {
        wrapper.parentNode.removeChild(wrapper)
      }
    } catch (e) {
      console.warn('CodeMirror cleanup error:', e)
    } finally {
      editor = null
    }
  }
})

// 暴露编辑器实例，供父组件使用
defineExpose({
  getEditor: () => editor,
  focus: () => editor?.focus(),
  refresh: () => editor?.refresh(),
  setValue: (value: string) => editor?.setValue(value),
  getValue: () => editor?.getValue() || ''
})
</script>

<style scoped>
.codemirror-editor {
  display: flex;
  flex-direction: column;
  border: 1px solid var(--border);
  border-radius: 8px;
  overflow: hidden;
}

.codemirror-editor:focus-within {
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--focus-ring);
}

.editor-toolbar {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 8px 12px;
  background-color: var(--bg-main, #f3f4f6);
  border-bottom: 1px solid var(--border, #e5e7eb);
}

.mode-selector {
  padding: 4px 8px;
  border: 1px solid var(--border, #d1d5db);
  border-radius: 4px;
  background-color: var(--bg-card, white);
  color: var(--text-main, #374151);
  font-size: 12px;
  cursor: pointer;
  outline: none;
  transition: all 0.2s;
}

.mode-selector:hover, .mode-selector:focus-visible {
  border-color: var(--primary);
}

.editor-info {
  font-size: 12px;
  color: var(--text-light, #6b7280);
  margin-left: auto;
}

.editor-container {
  flex: 1;
  overflow: auto;
}

/* CodeMirror样式覆盖 */
.editor-container :deep(.CodeMirror) {
  height: auto;
  max-height: 500px;
  font-family: 'Consolas', 'Monaco', 'Courier New', monospace;
  font-size: 14px;
  line-height: 1.5;
}


.editor-container :deep(.CodeMirror-scroll) {
  min-height: 0;
}

.hide-editor-gutters .editor-container :deep(.CodeMirror-gutters) {
  display: none;
}

.hide-editor-gutters .editor-container :deep(.CodeMirror-sizer) {
  margin-left: 0 !important;
}

/* 极简文本框使用应用主题，完整模式继续使用用户的 CodeMirror 主题。 */
.editor-container :deep(.cm-s-amber) {
  background: var(--bg-card);
  color: var(--text-main);
}
.editor-container :deep(.cm-s-amber .CodeMirror-lines) { padding: 10px 0; }
.editor-container :deep(.cm-s-amber pre.CodeMirror-line),
.editor-container :deep(.cm-s-amber pre.CodeMirror-line-like) { padding: 0 12px; }
.editor-container :deep(.cm-s-amber .CodeMirror-placeholder) { color: var(--text-light); }
.editor-container :deep(.cm-s-amber .CodeMirror-activeline-background) { background: transparent; }
.editor-container :deep(.cm-s-amber .CodeMirror-cursor) { border-color: var(--text-main); }
.editor-container :deep(.cm-s-amber .CodeMirror-selected) { background: var(--primary-light); }

/* 自定义滚动条 */
.editor-container :deep(.CodeMirror-scrollbar-filler),
.editor-container :deep(.CodeMirror-gutter-filler) {
  background-color: #272822;
}

.editor-container :deep(.CodeMirror-vscrollbar),
.editor-container :deep(.CodeMirror-hscrollbar) {
  cursor: pointer;
}

.editor-container :deep(.CodeMirror-vscrollbar::-webkit-scrollbar),
.editor-container :deep(.CodeMirror-hscrollbar::-webkit-scrollbar) {
  width: 8px;
  height: 8px;
}

.editor-container :deep(.CodeMirror-vscrollbar::-webkit-scrollbar-thumb),
.editor-container :deep(.CodeMirror-hscrollbar::-webkit-scrollbar-thumb) {
  background-color: #49483e;
  border-radius: 4px;
}

.editor-container :deep(.CodeMirror-vscrollbar::-webkit-scrollbar-thumb):hover,
.editor-container :deep(.CodeMirror-hscrollbar::-webkit-scrollbar-thumb):hover {
  background-color: #66d9ef;
}
</style>
