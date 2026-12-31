<template>
  <div class="tags-manage">
    <div class="page-header">
      <div class="page-title">
        <button class="back-btn" @click="$router.push('/')">
          <i class="fas fa-arrow-left"></i>
        </button>
        <i class="fas fa-tags" style="color: var(--primary);"></i>
        标签管理
      </div>
      <div class="page-actions">
        <button class="btn btn-primary" @click="methods.openCreateModal">
          <i class="fas fa-plus"></i>
          新建标签
        </button>
      </div>
    </div>

    <div class="content-wrapper">
      <div class="tag-management-container">
        <!-- 标签列表部分 -->
        <div class="tag-list-container">
          <div class="tag-list-header">
            <div class="tag-list-title">所有标签 ({{ state.tags.length }})</div>
          </div>
          <div class="tag-list-body" v-loading="state.loading">
            <ul class="tag-list" v-if="state.tags.length > 0">
              <li
                v-for="tag in state.tags"
                :key="tag.id"
                class="tag-list-item"
                :class="{ active: state.selectedTagId === tag.id }"
                @click="methods.selectTag(tag)"
              >
                <div class="tag-info">
                  <span class="tag-color-dot" :style="{ backgroundColor: tag.color }"></span>
                  <span class="tag-name">{{ tag.name }}</span>
                  <span class="tag-count">{{ tag.count }}</span>
                </div>
                <div class="tag-actions">
                  <button class="tag-action-btn" @click.stop="methods.openEditModal(tag)">
                    <i class="fas fa-edit"></i>
                  </button>
                  <button class="tag-action-btn delete" @click.stop="methods.handleDelete(tag)">
                    <i class="fas fa-trash"></i>
                  </button>
                </div>
              </li>
            </ul>
            <div v-else class="empty-state">
              <i class="fas fa-inbox"></i>
              <p>暂无标签</p>
              <button class="btn btn-primary" @click="methods.openCreateModal">创建第一个标签</button>
            </div>
          </div>
        </div>

        <!-- 标签编辑部分 -->
        <div class="tag-edit-container" v-if="state.selectedTag">
          <h3 class="tag-edit-title">标签详情</h3>
          <div class="tag-detail">
            <div class="tag-detail-item">
              <span class="label">名称</span>
              <span class="value">{{ state.selectedTag.name }}</span>
            </div>
            <div class="tag-detail-item">
              <span class="label">描述</span>
              <span class="value">{{ state.selectedTag.description || '无' }}</span>
            </div>
            <div class="tag-detail-item">
              <span class="label">颜色</span>
              <div class="color-preview">
                <span
                  class="color-swatch"
                  :style="{ backgroundColor: state.selectedTag.color }"
                ></span>
                <span class="color-code">{{ state.selectedTag.color }}</span>
              </div>
            </div>
            <div class="tag-detail-item">
              <span class="label">使用次数</span>
              <span class="value">{{ state.selectedTag.count }} 个触发词</span>
            </div>
            <div class="tag-detail-item">
              <span class="label">创建时间</span>
              <span class="value">{{ methods.formatDate(state.selectedTag.createdAt) }}</span>
            </div>
            <div class="tag-detail-item" v-if="state.selectedTag.updatedAt">
              <span class="label">更新时间</span>
              <span class="value">{{ methods.formatDate(state.selectedTag.updatedAt) }}</span>
            </div>
          </div>

          <div class="tag-preview">
            <div class="tag-preview-label">预览效果</div>
            <div
              class="tag-preview-item"
              :style="{
                backgroundColor: state.selectedTag.color + '20',
                color: state.selectedTag.color
              }"
            >
              <span
                class="tag-preview-color"
                :style="{ backgroundColor: state.selectedTag.color }"
              ></span>
              {{ state.selectedTag.name }}
            </div>
          </div>

          <div class="form-actions">
            <button type="button" class="btn btn-outline" @click="methods.openEditModal(state.selectedTag)">
              <i class="fas fa-edit"></i>
              编辑
            </button>
            <button
              type="button"
              class="btn btn-danger"
              @click="methods.handleDelete(state.selectedTag)"
              :disabled="state.selectedTag.name === '默认'"
            >
              <i class="fas fa-trash"></i>
              删除
            </button>
          </div>
        </div>

        <!-- 空状态 -->
        <div class="tag-edit-container empty-notice" v-else>
          <i class="fas fa-hand-pointer" style="font-size: 3rem; color: var(--text-light); opacity: 0.3;"></i>
          <p style="color: var(--text-light); margin-top: 1rem;">选择一个标签查看详情</p>
        </div>
      </div>
    </div>

    <!-- 新建/编辑标签弹窗 -->
    <div class="modal-overlay" v-if="state.modalVisible">
      <div class="modal">
        <div class="modal-header">
          <h2 class="modal-title">
            <i class="fas fa-tag" style="color: var(--primary);"></i>
            {{ state.isEditMode ? '编辑标签' : '新建标签' }}
          </h2>
          <button class="modal-close" @click="methods.closeModal">
            <i class="fas fa-times"></i>
          </button>
        </div>

        <div class="modal-body">
          <form @submit.prevent="methods.handleSave">
            <div class="form-group">
              <label class="form-label required" for="tagName">标签名称</label>
              <input
                v-model="state.form.name"
                type="text"
                class="form-control"
                id="tagName"
                placeholder="输入标签名称"
                maxlength="20"
              />
              <div class="form-text">
                <i class="fas fa-info-circle"></i>
                标签名称用于组织和筛选触发词
              </div>
            </div>

            <div class="form-group">
              <label class="form-label">标签描述</label>
              <input
                v-model="state.form.description"
                type="text"
                class="form-control"
                placeholder="可选，描述这个标签的用途"
                maxlength="100"
              />
            </div>

            <div class="form-group">
              <label class="form-label">标签颜色</label>
              <div class="color-picker">
                <div
                  v-for="color in presetColors"
                  :key="color.value"
                  class="color-option"
                  :class="{ selected: state.form.color === color.value }"
                  :style="{ backgroundColor: color.value }"
                  @click="state.form.color = color.value"
                  :title="color.name"
                ></div>
              </div>
            </div>

            <div class="tag-preview">
              <div class="tag-preview-label">预览</div>
              <div
                class="tag-preview-item"
                :style="{
                  backgroundColor: state.form.color + '20',
                  color: state.form.color
                }"
              >
                <span
                  class="tag-preview-color"
                  :style="{ backgroundColor: state.form.color }"
                ></span>
                {{ state.form.name || '标签名称' }}
              </div>
            </div>
          </form>
        </div>

        <div class="modal-footer">
          <button type="button" class="btn btn-outline" @click="methods.closeModal">取消</button>
          <button
            type="button"
            class="btn btn-primary"
            @click="methods.handleSave"
            :disabled="state.saving || !state.form.name"
          >
            <i class="fas fa-save"></i>
            {{ state.saving ? '保存中...' : '保存' }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { reactive, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { api, type Tag } from '../utils/api'
import { ElMessage, ElMessageBox } from 'element-plus'

const router = useRouter()

const state = reactive({
  loading: false,
  saving: false,
  tags: [] as Tag[],
  selectedTagId: null as string | null,
  selectedTag: null as Tag | null,
  modalVisible: false,
  isEditMode: false,
  editingTagId: '',

  form: {
    name: '',
    color: '#6366f1',
    description: '',
  },
})

const presetColors = [
  { name: '靛蓝', value: '#6366f1' },
  { name: '红色', value: '#ef4444' },
  { name: '橙色', value: '#f97316' },
  { name: '黄色', value: '#eab308' },
  { name: '绿色', value: '#22c55e' },
  { name: '蓝色', value: '#3b82f6' },
  { name: '紫色', value: '#a855f7' },
  { name: '粉色', value: '#ec4899' },
  { name: '青色', value: '#06b6d4' },
  { name: '翡翠绿', value: '#10b981' },
  { name: '琥珀色', value: '#f59e0b' },
  { name: '灰色', value: '#6b7280' },
  { name: '石板灰', value: '#475569' },
  { name: '锌灰', value: '#52525b' },
  { name: '中性灰', value: '#525252' },
  { name: '石头灰', value: '#57534e' },
]

const methods = {
  async loadTags() {
    state.loading = true
    try {
      const tags = await api.getAllTags()
      state.tags = tags

      // 如果有选中的标签，更新其数据
      if (state.selectedTagId) {
        state.selectedTag = tags.find(t => t.id === state.selectedTagId) || null
      }

      console.log('标签加载成功:', tags.length)
    } catch (error) {
      console.error('加载标签失败:', error)
      ElMessage.error('加载标签失败')
      state.tags = []
    } finally {
      state.loading = false
    }
  },

  selectTag(tag: Tag) {
    state.selectedTagId = tag.id
    state.selectedTag = tag
  },

  openCreateModal() {
    state.isEditMode = false
    state.editingTagId = ''
    state.form = {
      name: '',
      color: '#6366f1',
      description: '',
    }
    state.modalVisible = true
  },

  openEditModal(tag: Tag) {
    state.isEditMode = true
    state.editingTagId = tag.id
    state.form = {
      name: tag.name,
      color: tag.color,
      description: tag.description || '',
    }
    state.modalVisible = true
  },

  closeModal() {
    state.modalVisible = false
    state.isEditMode = false
    state.editingTagId = ''
  },

  async handleSave() {
    if (!state.form.name.trim()) {
      ElMessage.warning('请输入标签名称')
      return
    }

    state.saving = true
    try {
      let result

      if (state.isEditMode && state.editingTagId) {
        // 更新模式
        result = await api.updateTag(state.editingTagId, {
          name: state.form.name,
          color: state.form.color,
          description: state.form.description,
        })
      } else {
        // 创建模式
        result = await api.createTag(state.form.name, state.form.color, state.form.description)
      }

      if (result.success) {
        ElMessage.success(result.message || '保存成功')
        methods.closeModal()
        await methods.loadTags()
      } else {
        ElMessage.error(result.error || '保存失败')
      }
    } catch (error) {
      console.error('保存标签失败:', error)
      ElMessage.error('保存失败，请重试')
    } finally {
      state.saving = false
    }
  },

  async handleDelete(tag: Tag) {
    if (tag.name === '默认') {
      ElMessage.warning('默认标签不能删除')
      return
    }

    try {
      await ElMessageBox.confirm(
        `确定要删除标签 "${tag.name}" 吗？删除后，使用此标签的触发词将失去该标签。`,
        '确认删除',
        {
          confirmButtonText: '删除',
          cancelButtonText: '取消',
          type: 'warning',
        }
      )

      const result = await api.deleteTag(tag.id)

      if (result.success) {
        ElMessage.success(result.message || '删除成功')

        // 如果删除的是当前选中的标签，清空选中
        if (state.selectedTagId === tag.id) {
          state.selectedTagId = null
          state.selectedTag = null
        }

        await methods.loadTags()
      } else {
        ElMessage.error(result.error || '删除失败')
      }
    } catch (error) {
      if (error !== 'cancel') {
        console.error('删除标签失败:', error)
        ElMessage.error('删除失败，请重试')
      }
    }
  },

  formatDate(dateString: string | undefined): string {
    if (!dateString) return '未知'

    try {
      const date = new Date(dateString)
      return date.toLocaleString('zh-CN', {
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
      })
    } catch {
      return '未知'
    }
  },
}

onMounted(() => {
  methods.loadTags()
})
</script>

<style scoped>
/* 页面布局 */
.tags-manage {
  height: 100vh;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}

.page-header {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  z-index: 100;
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 0.75rem 1rem;
  background-color: var(--bg-card);
  border-bottom: 1px solid var(--border);
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.05);
}

.content-wrapper {
  margin-top: 64px;
  height: calc(100vh - 64px);
  overflow-y: auto;
  padding: 1rem;
}

.page-title {
  font-size: 1.125rem;
  font-weight: 600;
  color: var(--text-main);
  display: flex;
  align-items: center;
  gap: 0.5rem;
}

.back-btn {
  width: 32px;
  height: 32px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 6px;
  color: var(--text-secondary);
  background-color: transparent;
  border: none;
  cursor: pointer;
  transition: all 0.2s;
  margin-right: 0.25rem;
}

.back-btn:hover {
  background-color: var(--primary-light);
  color: var(--primary);
}

.page-actions {
  display: flex;
  gap: 0.5rem;
}

.btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 0.5rem;
  padding: 0.5rem 1rem;
  border-radius: 8px;
  font-size: 0.875rem;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.2s;
  border: none;
}

.btn-primary {
  background-color: var(--accent);
  color: var(--accent-ink);
}

.btn-primary:hover {
  background-color: var(--accent-hover);
}

.btn-primary:disabled {
  background-color: var(--text-light);
  cursor: not-allowed;
  opacity: 0.6;
}

.btn-outline {
  background-color: transparent;
  border: 1px solid var(--border);
  color: var(--text-secondary);
}

.btn-outline:hover {
  border-color: var(--primary);
  color: var(--primary);
}

.btn-danger {
  background-color: var(--danger);
  color: white;
}

.btn-danger:hover:not(:disabled) {
  background-color: #dc2626;
}

.btn-danger:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.tag-management-container {
  display: grid;
  grid-template-columns: 2fr 1fr;
  gap: 1rem;
}

.tag-list-container {
  background-color: var(--bg-card);
  border-radius: 8px;
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.05);
  overflow: hidden;
}

.tag-edit-container {
  background-color: var(--bg-card);
  border-radius: 8px;
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.05);
  padding: 1rem;
  position: sticky;
  top: 1rem;
  height: fit-content;
}

.tag-edit-container.empty-notice {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 3rem 1rem;
}

.tag-list-header {
  padding: 0.75rem 1rem;
  border-bottom: 1px solid var(--border);
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.tag-list-title {
  font-weight: 600;
  color: var(--text-secondary);
}

.tag-list-body {
  padding: 0.5rem;
  min-height: 200px;
}

.tag-list {
  list-style: none;
  margin: 0;
  padding: 0;
}

.tag-list-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0.75rem;
  border-radius: 8px;
  transition: all 0.2s;
  cursor: pointer;
  margin-bottom: 0.25rem;
}

.tag-list-item:hover {
  background-color: #f3f4f6;
}

.tag-list-item.active {
  background-color: var(--primary-light);
}

.tag-info {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  flex: 1;
}

.tag-color-dot {
  width: 16px;
  height: 16px;
  border-radius: 50%;
  flex-shrink: 0;
}

.tag-name {
  font-weight: 500;
  flex: 1;
}

.tag-count {
  font-size: 0.75rem;
  color: var(--text-light);
  background-color: #f3f4f6;
  padding: 0.15rem 0.5rem;
  border-radius: 50px;
}

.tag-actions {
  display: flex;
  gap: 0.5rem;
  opacity: 0.5;
  transition: all 0.2s;
}

.tag-list-item:hover .tag-actions {
  opacity: 1;
}

.tag-action-btn {
  width: 28px;
  height: 28px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 6px;
  color: var(--text-light);
  background: transparent;
  border: none;
  cursor: pointer;
  transition: all 0.2s;
}

.tag-action-btn:hover {
  background-color: var(--primary-light);
  color: var(--primary);
}

.tag-action-btn.delete:hover {
  background-color: var(--danger-light);
  color: var(--danger);
}

.tag-edit-title {
  font-weight: 600;
  margin-bottom: 1rem;
  font-size: 1rem;
}

.tag-detail {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
  margin-bottom: 1.5rem;
}

.tag-detail-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-bottom: 0.75rem;
  border-bottom: 1px solid var(--border);
}

.tag-detail-item:last-child {
  border-bottom: none;
}

.tag-detail-item .label {
  font-size: 0.875rem;
  color: var(--text-secondary);
  font-weight: 500;
}

.tag-detail-item .value {
  font-size: 0.875rem;
  color: var(--text-main);
}

.color-preview {
  display: flex;
  align-items: center;
  gap: 0.5rem;
}

.color-swatch {
  width: 20px;
  height: 20px;
  border-radius: 4px;
  border: 1px solid var(--border);
}

.color-code {
  font-size: 0.75rem;
  font-family: monospace;
  color: var(--text-light);
}

.tag-preview {
  margin-top: 1.5rem;
  margin-bottom: 1.5rem;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 0.5rem;
}

.tag-preview-label {
  font-size: 0.75rem;
  color: var(--text-light);
}

.tag-preview-item {
  display: inline-flex;
  align-items: center;
  gap: 0.375rem;
  padding: 0.375rem 0.85rem;
  border-radius: 50px;
  font-size: 0.875rem;
  font-weight: 500;
}

.tag-preview-color {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 50%;
}

.form-actions {
  display: flex;
  justify-content: flex-end;
  gap: 0.5rem;
  margin-top: 1.5rem;
  padding-top: 1.5rem;
  border-top: 1px solid var(--border);
}

.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 3rem 1rem;
  color: var(--text-light);
}

.empty-state i {
  font-size: 3rem;
  opacity: 0.3;
  margin-bottom: 1rem;
}

.empty-state p {
  margin-bottom: 1rem;
}

/* 弹窗样式 */
.modal-overlay {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background-color: rgba(0, 0, 0, 0.5);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1000;
  animation: fadeIn 0.2s ease-out;
}

.modal {
  background-color: var(--bg-card);
  border-radius: 12px;
  box-shadow: 0 20px 25px -5px rgba(0, 0, 0, 0.1), 0 10px 10px -5px rgba(0, 0, 0, 0.04);
  width: 100%;
  max-width: 500px;
  max-height: 90vh;
  overflow: hidden;
  animation: slideIn 0.2s ease-out;
}

.modal-header {
  padding: 1.5rem;
  border-bottom: 1px solid var(--border);
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.modal-title {
  font-size: 1.25rem;
  font-weight: 600;
  color: var(--text-main);
  display: flex;
  align-items: center;
  gap: 0.5rem;
}

.modal-close {
  width: 32px;
  height: 32px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 6px;
  color: var(--text-light);
  background-color: transparent;
  border: none;
  cursor: pointer;
  transition: all 0.2s;
}

.modal-close:hover {
  background-color: var(--danger-light);
  color: var(--danger);
}

.modal-body {
  padding: 1.5rem;
  max-height: calc(90vh - 140px);
  overflow-y: auto;
}

.modal-footer {
  padding: 1.5rem;
  border-top: 1px solid var(--border);
  display: flex;
  justify-content: flex-end;
  gap: 0.75rem;
  background-color: var(--bg-main);
}

.form-group {
  margin-bottom: 1.5rem;
}

.form-group:last-child {
  margin-bottom: 0;
}

.form-label {
  display: block;
  margin-bottom: 0.5rem;
  font-size: 0.875rem;
  font-weight: 500;
  color: var(--text-main);
}

.form-label.required::after {
  content: ' *';
  color: var(--danger);
}

.form-control {
  width: 100%;
  padding: 0.75rem;
  border: 1px solid var(--border);
  border-radius: 8px;
  font-size: 0.875rem;
  transition: all 0.2s;
  background-color: var(--bg-card);
  box-sizing: border-box;
}

.form-control:focus {
  outline: none;
  border-color: var(--primary);
  box-shadow: 0 0 0 3px var(--focus-ring);
}

.form-text {
  font-size: 0.75rem;
  color: var(--text-light);
  margin-top: 0.5rem;
  display: flex;
  align-items: center;
  gap: 0.25rem;
}

.color-picker {
  display: grid;
  grid-template-columns: repeat(8, 1fr);
  gap: 0.5rem;
  margin-top: 0.5rem;
}

.color-option {
  width: 36px;
  height: 36px;
  border-radius: 8px;
  border: 2px solid transparent;
  cursor: pointer;
  transition: all 0.2s;
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
}

.color-option:hover {
  transform: scale(1.1);
  border-color: var(--text-light);
}

.color-option.selected {
  border-color: var(--text-main);
  transform: scale(1.1);
}

.color-option.selected::after {
  content: '✓';
  color: white;
  font-size: 1rem;
  font-weight: bold;
  text-shadow: 0 0 2px rgba(0, 0, 0, 0.5);
}

@keyframes fadeIn {
  from {
    opacity: 0;
  }
  to {
    opacity: 1;
  }
}

@keyframes slideIn {
  from {
    opacity: 0;
    transform: translateY(-20px) scale(0.95);
  }
  to {
    opacity: 1;
    transform: translateY(0) scale(1);
  }
}

@media (max-width: 768px) {
  .tag-management-container {
    grid-template-columns: 1fr;
  }

  .tag-edit-container {
    position: static;
  }

  .color-picker {
    grid-template-columns: repeat(6, 1fr);
  }
}
</style>
