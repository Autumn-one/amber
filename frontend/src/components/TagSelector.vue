<template>
  <div class="tag-selector">
    <div class="form-label">
      <i class="fas fa-tags"></i>
      标签
      <span class="label-hint">（可选，直接输入即可创建新标签）</span>
    </div>

    <!-- 已选择的标签 -->
    <div class="selected-tags" v-if="selectedTags.length > 0">
      <div
        v-for="tag in selectedTags"
        :key="tag.id"
        class="tag-chip"
        :style="{ backgroundColor: tag.color + '20', color: tag.color }"
      >
        <span class="tag-dot" :style="{ backgroundColor: tag.color }"></span>
        <span class="tag-name">{{ tag.name }}</span>
        <button
          type="button"
          class="tag-remove"
          @click="removeTag(tag.id)"
          :style="{ color: tag.color }"
        >
          <i class="fas fa-times"></i>
        </button>
      </div>
    </div>

    <!-- 标签选择下拉框 -->
    <div class="tag-select-container">
      <div class="tag-select-wrapper">
        <i class="fas fa-search tag-search-icon"></i>
        <input
          v-model="searchKeyword"
          type="text"
          class="tag-search-input"
          placeholder="输入标签名搜索或创建新标签..."
          @focus="showDropdown = true"
          @blur="handleBlur"
          @keydown.enter.prevent="handleEnterKey"
        />
        <i
          v-if="searchKeyword"
          class="fas fa-times-circle tag-clear-icon"
          @mousedown.prevent="clearSearch"
        ></i>
        <i class="fas fa-chevron-down tag-dropdown-icon" v-if="!showDropdown && !searchKeyword"></i>
        <i class="fas fa-chevron-up tag-dropdown-icon" v-else-if="showDropdown && !searchKeyword"></i>
      </div>

      <!-- 快速创建提示 -->
      <div class="quick-create-hint" v-if="canCreateTag && searchKeyword">
        <i class="fas fa-magic"></i>
        <span>按 <kbd>Enter</kbd> 快速创建新标签 "<strong>{{ searchKeyword }}</strong>"</span>
      </div>

      <!-- 下拉选项 -->
      <div class="tag-dropdown" v-show="showDropdown">
        <!-- 创建新标签（放在最上面，更明显） -->
        <div class="tag-create-section" v-if="canCreateTag">
          <div class="tag-create-header">
            <i class="fas fa-plus-circle"></i>
            <span>创建新标签</span>
          </div>
          <div class="tag-option create-new" @mousedown.prevent="createNewTag">
            <div class="create-new-content">
              <i class="fas fa-plus"></i>
              <span class="create-new-name">{{ searchKeyword }}</span>
            </div>
            <span class="create-new-action">
              <i class="fas fa-check"></i> 创建并选择
            </span>
          </div>
        </div>

        <!-- 可用标签列表 -->
        <div class="tag-options" v-if="filteredAvailableTags.length > 0">
          <div class="tag-option-label">选择现有标签</div>
          <div
            v-for="tag in filteredAvailableTags"
            :key="tag.id"
            class="tag-option"
            @mousedown.prevent="selectTag(tag)"
          >
            <span class="tag-dot" :style="{ backgroundColor: tag.color }"></span>
            <span class="tag-name">{{ tag.name }}</span>
            <span class="tag-count">({{ tag.count }})</span>
          </div>
        </div>

        <!-- 无匹配结果 -->
        <div class="tag-empty" v-if="filteredAvailableTags.length === 0 && !canCreateTag">
          <i class="fas fa-inbox"></i>
          <span>没有找到匹配的标签</span>
        </div>
      </div>
    </div>

    <!-- 快速操作 -->
    <div class="tag-quick-actions" v-if="showManage">
      <button
        type="button"
        class="tag-quick-btn"
        @click="$emit('manage-tags')"
      >
        <i class="fas fa-cog"></i>
        <span>管理所有标签</span>
      </button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, watch } from 'vue'
import type { Tag } from '../utils/api'

interface Props {
  modelValue: string[] // 已选择的标签ID数组
  availableTags: Tag[] // 所有可用的标签
  showManage?: boolean // 是否显示管理标签按钮
}

interface Emits {
  (e: 'update:modelValue', value: string[]): void
  (e: 'create-tag', name: string): void
  (e: 'manage-tags'): void
}

const props = withDefaults(defineProps<Props>(), {
  showManage: true
})
const emit = defineEmits<Emits>()

const searchKeyword = ref('')
const showDropdown = ref(false)

// 已选择的标签对象
const selectedTags = computed(() => {
  return props.availableTags.filter(tag => props.modelValue.includes(tag.id))
})

// 可选的标签（未选择的）
const availableTags = computed(() => {
  return props.availableTags.filter(tag => !props.modelValue.includes(tag.id))
})

// 根据搜索关键词过滤可用标签
const filteredAvailableTags = computed(() => {
  if (!searchKeyword.value) {
    return availableTags.value
  }

  const keyword = searchKeyword.value.toLowerCase()
  return availableTags.value.filter(tag =>
    tag.name.toLowerCase().includes(keyword)
  )
})

// 是否可以创建新标签
const canCreateTag = computed(() => {
  if (!searchKeyword.value.trim()) return false

  // 检查是否已存在同名标签
  const exists = props.availableTags.some(
    tag => tag.name.toLowerCase() === searchKeyword.value.toLowerCase()
  )

  return !exists
})

// 选择标签
function selectTag(tag: Tag) {
  const newValue = [...props.modelValue, tag.id]
  emit('update:modelValue', newValue)
  searchKeyword.value = ''
  showDropdown.value = false
}

// 移除标签
function removeTag(tagId: string) {
  const newValue = props.modelValue.filter(id => id !== tagId)
  emit('update:modelValue', newValue)
}

// 创建新标签
function createNewTag() {
  if (!canCreateTag.value) return

  const tagName = searchKeyword.value.trim()
  if (!tagName) return

  // 触发create-tag事件，父组件负责处理创建逻辑
  emit('create-tag', tagName)

  // 清空搜索框并关闭下拉框
  searchKeyword.value = ''
  showDropdown.value = false
}

// 处理回车键
function handleEnterKey() {
  if (canCreateTag.value) {
    createNewTag()
  } else if (filteredAvailableTags.value.length > 0) {
    selectTag(filteredAvailableTags.value[0])
  }
}

// 处理失焦
function handleBlur() {
  setTimeout(() => {
    showDropdown.value = false
  }, 200)
}

// 清除搜索
function clearSearch() {
  searchKeyword.value = ''
  showDropdown.value = false
}

// 监听搜索关键词变化，自动显示下拉框
watch(searchKeyword, (newValue) => {
  if (newValue) {
    showDropdown.value = true
  }
})
</script>

<style scoped>
.tag-selector {
  width: 100%;
}

.form-label {
  display: flex;
  align-items: center;
  gap: 0.35rem;
  margin-bottom: 0.35rem;
  font-size: 0.8rem;
  font-weight: 500;
  color: var(--text-main);
}

.label-hint {
  font-size: 0.7rem;
  color: var(--text-light);
  font-weight: 400;
}

/* 已选择的标签 */
.selected-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 0.3rem;
  margin-bottom: 0.4rem;
}

.tag-chip {
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
  padding: 0.2rem 0.5rem;
  border-radius: 50px;
  font-size: 0.75rem;
  font-weight: 500;
  transition: all 0.2s;
}

.tag-chip:hover {
  filter: brightness(0.95);
}

.tag-dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 50%;
}

.tag-name {
  flex: 1;
}

.tag-remove {
  background: none;
  border: none;
  padding: 0;
  cursor: pointer;
  font-size: 0.75rem;
  opacity: 0.7;
  transition: opacity 0.2s;
}

.tag-remove:hover {
  opacity: 1;
}

/* 标签选择框 */
.tag-select-container {
  position: relative;
}

.tag-select-wrapper {
  position: relative;
  display: flex;
  align-items: center;
}

.tag-search-icon {
  position: absolute;
  left: 0.5rem;
  color: var(--text-light);
  font-size: 0.75rem;
  pointer-events: none;
}

.tag-search-input {
  width: 100%;
  padding: 0.4rem 2rem 0.4rem 2rem;
  border: 1px solid var(--border);
  border-radius: 6px;
  font-size: 0.8rem;
  transition: all 0.2s;
  background-color: var(--bg-card);
}

.tag-search-input:focus {
  outline: none;
  border-color: var(--primary);
  box-shadow: 0 0 0 3px var(--focus-ring);
}

.tag-dropdown-icon {
  position: absolute;
  right: 0.5rem;
  color: var(--text-light);
  font-size: 0.65rem;
  pointer-events: none;
  transition: transform 0.2s;
}

.tag-clear-icon {
  position: absolute;
  right: 0.5rem;
  color: var(--text-light);
  font-size: 0.75rem;
  cursor: pointer;
  transition: color 0.2s;
}

.tag-clear-icon:hover {
  color: var(--danger);
}

/* 下拉选项 */
.tag-dropdown {
  position: absolute;
  top: calc(100% + 0.25rem);
  left: 0;
  right: 0;
  background-color: var(--bg-card);
  border: 1px solid var(--border);
  border-radius: 8px;
  box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.1), 0 2px 4px -1px rgba(0, 0, 0, 0.06);
  max-height: 300px;
  overflow-y: auto;
  z-index: 50;
}

.tag-option-label {
  padding: 0.3rem 0.5rem;
  font-size: 0.7rem;
  font-weight: 600;
  color: var(--text-light);
  text-transform: uppercase;
  letter-spacing: 0.05em;
}

.tag-option {
  display: flex;
  align-items: center;
  gap: 0.35rem;
  padding: 0.4rem 0.5rem;
  cursor: pointer;
  transition: all 0.2s;
  font-size: 0.8rem;
}

.tag-option:hover {
  background-color: var(--primary-light);
  color: var(--primary);
}

.tag-option.create {
  color: var(--primary);
  font-weight: 500;
}

.tag-option.create i {
  color: var(--primary);
}

.tag-count {
  margin-left: auto;
  font-size: 0.7rem;
  color: var(--text-light);
}

.tag-empty {
  padding: 1rem 0.75rem;
  text-align: center;
  color: var(--text-light);
  font-size: 0.8rem;
}

.tag-empty i {
  display: block;
  font-size: 1.5rem;
  margin-bottom: 0.3rem;
  opacity: 0.3;
}

/* 快速操作 */
.tag-quick-actions {
  margin-top: 0.4rem;
  display: flex;
  gap: 0.4rem;
}

.tag-quick-btn {
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
  padding: 0.25rem 0.5rem;
  border: 1px solid var(--border);
  border-radius: 5px;
  background-color: transparent;
  color: var(--text-secondary);
  font-size: 0.7rem;
  cursor: pointer;
  transition: all 0.2s;
}

.tag-quick-btn:hover {
  border-color: var(--primary);
  color: var(--primary);
  background-color: var(--primary-light);
}

/* 滚动条样式 */
.tag-dropdown::-webkit-scrollbar {
  width: 6px;
}

.tag-dropdown::-webkit-scrollbar-track {
  background: transparent;
}

.tag-dropdown::-webkit-scrollbar-thumb {
  background-color: var(--border);
  border-radius: 3px;
}

.tag-dropdown::-webkit-scrollbar-thumb:hover {
  background-color: var(--text-light);
}

/* 快速创建提示 */
.quick-create-hint {
  padding: 0.4rem 0.5rem;
  background: linear-gradient(135deg, var(--primary-light) 0%, var(--focus-ring) 100%);
  border-left: 3px solid var(--primary);
  margin-bottom: 0.35rem;
  display: flex;
  align-items: center;
  gap: 0.35rem;
  font-size: 0.75rem;
  color: var(--primary);
  font-weight: 500;
}

.quick-create-hint i {
  color: var(--primary);
  font-size: 0.8rem;
}

.quick-create-hint strong {
  font-weight: 600;
  color: var(--text-main);
}

.quick-create-hint kbd {
  padding: 0.25rem 0.5rem;
  background-color: var(--bg-card);
  border: 1px solid var(--primary);
  border-radius: 4px;
  font-family: monospace;
  font-size: 0.6875rem;
  font-weight: 600;
  box-shadow: 0 2px 4px var(--focus-ring);
  color: var(--primary);
}

/* 创建新标签区域 */
.tag-create-section {
  border-bottom: 1px solid var(--border);
  margin-bottom: 0.3rem;
}

.tag-create-header {
  display: flex;
  align-items: center;
  gap: 0.3rem;
  padding: 0.3rem 0.5rem;
  font-size: 0.7rem;
  font-weight: 600;
  color: var(--primary);
  background-color: var(--primary-light);
}

.tag-create-header i {
  color: var(--primary);
}

.tag-option.create-new {
  background-color: var(--primary-light);
  border: 2px solid var(--primary);
  margin: 0.3rem;
  border-radius: 6px;
  padding: 0.5rem;
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.tag-option.create-new:hover {
  background-color: var(--accent);
  border-color: var(--primary);
}

.tag-option.create-new:hover .create-new-content,
.tag-option.create-new:hover .create-new-content i,
.tag-option.create-new:hover .create-new-name {
  color: var(--accent-ink);
}

.create-new-content {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  flex: 1;
}

.create-new-content i {
  color: var(--primary);
  font-size: 0.75rem;
}

.create-new-name {
  font-weight: 500;
  color: var(--text-main);
}

.create-new-action {
  display: flex;
  align-items: center;
  gap: 0.2rem;
  font-size: 0.7rem;
  color: var(--accent-ink);
  background-color: var(--accent);
  padding: 0.25rem 0.5rem;
  border-radius: 4px;
  font-weight: 600;
}

.tag-option.create-new:hover .create-new-action {
  background-color: var(--bg-card);
  color: var(--primary);
}
</style>
