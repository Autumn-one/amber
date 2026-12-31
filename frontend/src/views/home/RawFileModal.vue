<template>
    <div class="modal-overlay" v-if="visible" @click.self="requestClose()">
        <div class="modal" style="max-width: 900px;">
            <div class="modal-header">
                <h2 class="modal-title">
                    <i class="fas fa-file-code" style="color: var(--primary);"></i>
                    编辑配置文件: {{ fileName }}
                    <span v-if="highlightLine" style="font-size: 0.875rem; color: var(--text-secondary); font-weight: normal;">
                        (第 {{ highlightLine }} 行)
                    </span>
                </h2>
                <button class="modal-close" @click="requestClose()">
                    <i class="fas fa-times"></i>
                </button>
            </div>

            <div class="modal-body">
                <div v-if="draft.pending.value" style="margin-bottom:8px">
                    有未保存的本机草稿
                    <el-button link type="primary" @click="draft.restore">恢复</el-button>
                    <el-button link @click="draft.discard">丢弃</el-button>
                </div>
                <div v-if="conflict" role="alert">
                    <strong>磁盘文件已变化，草稿未被覆盖。请核对差异后合并或另存。</strong>
                    <pre style="max-height:140px;overflow:auto;white-space:pre-wrap">{{ conflict.diff }}</pre>
                    <button class="btn btn-outline" @click="acceptRevision">已手动合并，允许再次保存</button>
                    <button class="btn btn-outline" @click="saveCopy">另存为</button>
                </div>
                <ViewSourceEditor
                    v-model="localContent"
                    :theme="editorTheme"
                    @update:theme="$emit('update:editorTheme', $event)"
                    :highlight-line="highlightLine"
                    :read-only="false"
                />
                <div class="form-text">
                    <i class="fas fa-exclamation-triangle" style="color: var(--warning);"></i>
                    直接编辑源文件可能导致配置错误，请确保YAML格式正确。
                </div>
            </div>

            <div class="modal-footer">
                <button type="button" class="btn btn-outline" @click="requestClose()">取消</button>
                <button
                    type="button"
                    class="btn btn-primary"
                    @click="saveRawFile()"
                    :disabled="saving || !!conflict"
                >
                    <i class="fas fa-save"></i>
                    {{ saving ? '保存中...' : '保存文件' }}
                </button>
            </div>
        </div>
    </div>
</template>

<script setup lang="ts">
import { useEditorDraft } from './useEditorDraft'
import { ref, watch } from 'vue'
import { api } from '../../utils/api'
import { ElMessage, ElMessageBox } from 'element-plus'
import ViewSourceEditor from '../../components/ViewSourceEditor.vue'

const props = defineProps<{
    visible: boolean
    fileName: string
    revision: string
    content: string
    highlightLine: number
    editorTheme: string
}>()

const emit = defineEmits<{
    (e: 'close'): void
    (e: 'saved'): void
    (e: 'update:editorTheme', theme: string): void
}>()

const localContent = ref('')
const saving = ref(false)
const revision = ref('')
const draft = useEditorDraft(() => ({content: localContent.value, revision: revision.value}), value => {
    localContent.value = value.content
    revision.value = value.revision
})
async function requestClose() {
    if (!saving.value && await draft.allowClose()) emit('close')
}
defineExpose({requestClose})
const conflict = ref<{diff: string; revision: string} | null>(null)

function acceptRevision() {
    if (conflict.value) revision.value = conflict.value.revision
    conflict.value = null
}

async function saveCopy() {
    const result = await ElMessageBox.prompt('请输入新的文件名', '另存草稿', { confirmButtonText: '另存', cancelButtonText: '取消' }).catch(() => null)
    if (result?.value?.trim()) await saveRawFile(result.value.trim())
}

watch(() => props.visible, (newVal) => {
    if (newVal) {
        conflict.value = null
        revision.value = props.revision
        localContent.value = props.content
        void draft.begin('raw:' + props.fileName)
    }
})

async function saveRawFile(copyName = '') {
    if (!props.fileName) return
    saving.value = true
    try {
        const result = await api.saveFileContent(copyName || props.fileName, localContent.value, revision.value, !!copyName)
        if (result.success) {
            ElMessage.success('文件保存成功')
            await draft.saved()
            emit('close')
            emit('saved')
        } else {
            if (result.revision && result.diff !== undefined) conflict.value = {diff: result.diff, revision: result.revision}
            ElMessage.error(result.error || '保存失败，请检查YAML格式')
        }
    } catch (error) {
        console.error('保存失败:', error)
        ElMessage.error('保存失败')
    } finally {
        saving.value = false
    }
}
</script>

<style scoped>
@import './home-shared.css';
</style>
