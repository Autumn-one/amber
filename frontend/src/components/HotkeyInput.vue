<template>
  <div
    class="hotkey-input"
    :class="{ recording: isRecording, 'has-value': modelValue }"
    @click="startRecording"
    tabindex="0"
    @keydown="handleKeyDown"
    @blur="stopRecording"
  >
    <div class="hotkey-display">
      <span v-if="isRecording" class="recording-hint">
        <i class="fas fa-keyboard"></i>
        按下快捷键...
      </span>
      <span v-else-if="modelValue" class="hotkey-value">
        {{ formatHotkey(modelValue) }}
      </span>
      <span v-else class="placeholder">
        点击设置快捷键
      </span>
    </div>
    <button
      v-if="modelValue && !isRecording"
      class="clear-btn"
      @click.stop="clearHotkey"
      title="清除快捷键"
    >
      <i class="fas fa-times"></i>
    </button>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'

interface Props {
  modelValue: string
}

interface Emits {
  (e: 'update:modelValue', value: string): void
}

const props = defineProps<Props>()
const emit = defineEmits<Emits>()

const isRecording = ref(false)

// 开始录入
function startRecording() {
  isRecording.value = true
}

// 停止录入
function stopRecording() {
  isRecording.value = false
}

// 处理按键
function handleKeyDown(event: KeyboardEvent) {
  if (!isRecording.value) return

  event.preventDefault()
  event.stopPropagation()

  // 忽略单独的修饰键
  const ignoredKeys = ['Control', 'Alt', 'Shift', 'Meta']
  if (ignoredKeys.includes(event.key)) {
    return
  }

  // 构建快捷键字符串
  const parts: string[] = []

  if (event.ctrlKey) parts.push('Ctrl')
  if (event.altKey) parts.push('Alt')
  if (event.shiftKey) parts.push('Shift')
  if (event.metaKey) parts.push('Meta')

  // 获取按键名称
  let key = event.key

  // 规范化按键名称
  if (key === ' ') key = 'Space'
  else if (key === 'Escape') key = 'Esc'
  else if (key.length === 1) key = key.toUpperCase()
  else if (key.startsWith('Arrow')) key = key.replace('Arrow', '')

  parts.push(key)

  const hotkey = parts.join('+')

  // 至少需要一个修饰键（除了 F1-F12 等功能键）
  const isFunctionKey = /^F\d+$/.test(key)
  const hasModifier = event.ctrlKey || event.altKey || event.shiftKey || event.metaKey

  if (!hasModifier && !isFunctionKey) {
    // 单个普通键不能作为快捷键
    return
  }

  emit('update:modelValue', hotkey)
  stopRecording()
}

// 清除快捷键
function clearHotkey() {
  emit('update:modelValue', '')
}

// 格式化快捷键显示
function formatHotkey(hotkey: string): string {
  if (!hotkey) return ''

  // 替换为更友好的符号
  return hotkey
    .replace('Ctrl', '⌃ Ctrl')
    .replace('Alt', '⌥ Alt')
    .replace('Shift', '⇧ Shift')
    .replace('Meta', '⌘ Meta')
}
</script>

<style scoped>
.hotkey-input {
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-width: 200px;
  padding: 0.5rem 0.75rem;
  border: 1px solid var(--border);
  border-radius: 8px;
  background-color: var(--bg-main);
  cursor: pointer;
  transition: all 0.2s;
  outline: none;
}

.hotkey-input:hover {
  border-color: var(--primary);
}

.hotkey-input:focus,
.hotkey-input.recording {
  border-color: var(--primary);
  box-shadow: 0 0 0 2px var(--primary-light);
}

.hotkey-input.recording {
  background-color: var(--primary-light);
}

.hotkey-display {
  flex: 1;
  font-size: 0.875rem;
}

.recording-hint {
  color: var(--primary);
  font-weight: 500;
  display: flex;
  align-items: center;
  gap: 0.5rem;
}

.recording-hint i {
  animation: pulse 1s infinite;
}

@keyframes pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.5; }
}

.hotkey-value {
  color: var(--text-main);
  font-family: 'Consolas', 'Monaco', monospace;
  font-weight: 500;
}

.placeholder {
  color: var(--text-light);
}

.clear-btn {
  width: 24px;
  height: 24px;
  display: flex;
  align-items: center;
  justify-content: center;
  border: none;
  border-radius: 4px;
  background-color: transparent;
  color: var(--text-light);
  cursor: pointer;
  transition: all 0.2s;
}

.clear-btn:hover {
  background-color: var(--danger-light);
  color: var(--danger);
}
</style>
