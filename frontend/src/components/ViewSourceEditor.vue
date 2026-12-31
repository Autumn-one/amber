<template>
  <div class="view-source-editor-container">
    <textarea ref="editorElement"></textarea>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, onBeforeUnmount, watch, nextTick } from 'vue'
import CodeMirror from 'codemirror'
import { editorSettings } from '../utils/editorState'
import 'codemirror/lib/codemirror.css'
import 'codemirror/mode/yaml/yaml'

// Themes
import 'codemirror/theme/monokai.css'
import 'codemirror/theme/dracula.css'
import 'codemirror/theme/material.css'
import 'codemirror/theme/nord.css'
import 'codemirror/theme/solarized.css'
import 'codemirror/theme/eclipse.css'
import 'codemirror/theme/idea.css'

const props = defineProps<{
  modelValue: string
  theme?: string
  highlightLine?: number
  readOnly?: boolean
}>()

const emit = defineEmits<{
  (e: 'update:modelValue', value: string): void
  (e: 'update:theme', value: string): void
}>()

const editorElement = ref<HTMLTextAreaElement>()
let editor: CodeMirror.EditorFromTextArea | null = null

function handleChange() {
  if (editor) emit('update:modelValue', editor.getValue())
}

function applyEditorSettings() {
  if (!editor) return
  editor.setOption('lineNumbers', !!editorSettings.lineNumbers)
  editor.setOption('lineWrapping', !!editorSettings.wordWrap)
  editor.setOption('indentUnit', Number(editorSettings.tabSize) || 4)
  editor.setOption('tabSize', Number(editorSettings.tabSize) || 4)
  editor.setOption('indentWithTabs', !editorSettings.insertSpaces)
  const wrapper = editor.getWrapperElement()
  wrapper.style.fontSize = `${Number(editorSettings.fontSize) || 14}px`
  wrapper.style.fontFamily = editorSettings.fontFamily || 'Consolas, monospace'
  editor.refresh()
}

onMounted(() => {
  if (!editorElement.value) return

  editor = CodeMirror.fromTextArea(editorElement.value, {
    mode: 'yaml',
    theme: props.theme || 'monokai',
    lineNumbers: editorSettings.lineNumbers,
    readOnly: props.readOnly || false,
    viewportMargin: Infinity,
    lineWrapping: editorSettings.wordWrap,
    indentUnit: editorSettings.tabSize,
    tabSize: editorSettings.tabSize,
    indentWithTabs: !editorSettings.insertSpaces,
  })

  editor.setValue(props.modelValue || '')

  // 监听变化
  editor.on('change', handleChange)
  applyEditorSettings()

  // 立即刷新编辑器以修复光标偏移问题
  nextTick(() => {
    if (editor) {
      editor.refresh()
    }

    // 高亮并滚动到指定行
    if (props.highlightLine && props.highlightLine > 0) {
      highlightAndScrollToLine(props.highlightLine!)
    }
  })
})

// 高亮并滚动到指定行
function highlightAndScrollToLine(lineNumber: number) {
  if (!editor) return

  // CodeMirror 的行号从 0 开始，所以需要减 1
  const lineIndex = lineNumber - 1

  // 清除之前的高亮
  editor.eachLine((line) => {
    editor!.removeLineClass(line, 'background')
    editor!.removeLineClass(line, 'wrap')
  })

  // 添加高亮类到目标行
  editor.addLineClass(lineIndex, 'background', 'highlight-line')
  editor.addLineClass(lineIndex, 'wrap', 'highlight-line-wrap')

  // 滚动到目标行（居中显示）
  const coords = editor.charCoords({ line: lineIndex, ch: 0 }, 'local')
  const scrollInfo = editor.getScrollInfo()
  const middleHeight = scrollInfo.clientHeight / 2
  editor.scrollTo(null, coords.top - middleHeight)
}

// 监听 modelValue 变化
watch(() => props.modelValue, (newValue) => {
  if (editor && editor.getValue() !== newValue) {
    editor.setValue(newValue || '')
    // 内容改变后刷新编辑器
    nextTick(() => {
      if (editor) {
        editor.refresh()
      }
    })
  }
})

// 监听 theme 变化
watch(() => props.theme, (newTheme) => {
  if (editor && newTheme) {
    editor.setOption('theme', newTheme)
    // 主题改变后刷新编辑器
    nextTick(() => {
      if (editor) {
        editor.refresh()
      }
    })
  }
})

// 监听 highlightLine 变化
watch(() => props.highlightLine, (newLine) => {
  if (editor && newLine && newLine > 0) {
    nextTick(() => {
      if (editor) {
        editor.refresh()
      }
      highlightAndScrollToLine(newLine)
    })
  }
})

watch(editorSettings, applyEditorSettings, { deep: true })

onBeforeUnmount(() => {
  if (!editor) return
  editor.off('change', handleChange)
  editor.toTextArea()
  editor = null
})
</script>

<style scoped>
.view-source-editor-container {
  width: 100%;
  height: 60vh;
  border: 1px solid var(--border);
  border-radius: 8px;
  overflow: hidden;
  position: relative;
}

.view-source-editor-container :deep(.CodeMirror) {
  height: 100%;
  font-family: 'Consolas', 'Monaco', 'Courier New', monospace;
  font-size: 14px;
}

.view-source-editor-container :deep(.CodeMirror-lines) {
  padding: 4px 0;
}

.view-source-editor-container :deep(.CodeMirror pre) {
  padding: 0 4px;
}

/* 高亮行样式 */
.view-source-editor-container :deep(.highlight-line) {
  background-color: rgba(255, 255, 0, 0.2) !important;
}

.view-source-editor-container :deep(.highlight-line-wrap) {
  background-color: rgba(255, 255, 0, 0.1);
  border-left: 3px solid #ffeb3b;
}
</style>
