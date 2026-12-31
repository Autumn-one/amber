<template>
    <!-- 导出弹窗 -->
    <div class="modal-overlay" v-if="exportVisible" @click.self="$emit('close-export')">
        <div class="modal" style="max-width: 420px;">
            <div class="modal-header">
                <h2 class="modal-title"><i class="fas fa-file-export" style="color: var(--primary);"></i> 导出触发词</h2>
                <button class="modal-close" @click="$emit('close-export')"><i class="fas fa-times"></i></button>
            </div>
            <div class="modal-body">
                <p style="margin-bottom: 0.75rem; font-size: 0.85rem; color: var(--text-secondary);">
                    将导出 {{ selectedCount > 0 ? selectedCount + ' 个选中的' : '当前文件所有' }} 触发词
                </p>
                <div class="form-group">
                    <label class="form-label">导出格式</label>
                    <div style="display: flex; gap: 0.5rem;">
                        <label style="display: flex; align-items: center; gap: 0.25rem; cursor: pointer; font-size: 0.85rem;">
                            <input type="radio" v-model="exportFormat" value="json"> Amber JSON（带标签）
                        </label>
                        <label style="display: flex; align-items: center; gap: 0.25rem; cursor: pointer; font-size: 0.85rem;">
                            <input type="radio" v-model="exportFormat" value="yml"> Espanso YML（原生）
                        </label>
                    </div>
                </div>
            </div>
            <div class="modal-footer">
                <button class="btn btn-outline" @click="$emit('close-export')">取消</button>
                <button class="btn btn-primary" @click="doExport">导出</button>
            </div>
        </div>
    </div>

    <!-- 导入弹窗 -->
    <div class="modal-overlay" v-if="importVisible" @click.self="$emit('close-import')">
        <div class="modal" style="max-width: 520px;">
            <div class="modal-header">
                <h2 class="modal-title"><i class="fas fa-file-import" style="color: var(--primary);"></i> 导入触发词</h2>
                <button class="modal-close" @click="$emit('close-import')"><i class="fas fa-times"></i></button>
            </div>
            <div class="modal-body">
                <div class="form-group">
                    <label class="form-label">来源</label>
                    <div style="display: flex; gap: 0.75rem; margin-bottom: 0.5rem;">
                        <label style="display: flex; align-items: center; gap: 0.25rem; cursor: pointer; font-size: 0.85rem;">
                            <input type="radio" v-model="importSource" value="file"> 本地文件
                        </label>
                        <label style="display: flex; align-items: center; gap: 0.25rem; cursor: pointer; font-size: 0.85rem;">
                            <input type="radio" v-model="importSource" value="url"> URL
                        </label>
                    </div>
                    <input v-if="importSource === 'url'" v-model="importUrl" class="form-control" placeholder="https://example.com/triggers.yml" />
                    <div v-else style="display: flex; gap: 0.5rem;">
                        <input v-model="importFilePath" class="form-control" placeholder="选择 yml 或 json 文件..." readonly />
                        <button class="btn btn-outline" @click="selectImportFile" style="white-space: nowrap;">选择文件</button>
                    </div>
                </div>
                <div style="margin-bottom: 0.75rem;">
                    <button class="btn btn-outline" @click="parseImport" :disabled="importLoading" style="width: 100%;">
                        <i :class="['fas', importLoading ? 'fa-spinner fa-spin' : 'fa-search']"></i>
                        {{ importLoading ? '解析中...' : '解析文件' }}
                    </button>
                </div>
                <div v-if="importParsed">
                    <div class="form-group">
                        <label class="form-label">导入到</label>
                        <select v-model="importTargetFile" class="form-control">
                            <option v-for="f in files" :key="f" :value="f">{{ f }}</option>
                        </select>
                    </div>
                    <div v-if="importParsed.conflicts.length > 0" class="form-group">
                        <label class="form-label">冲突处理（{{ importParsed.conflicts.length }} 个冲突）</label>
                        <select v-model="importConflictMode" class="form-control">
                            <option value="skip">跳过已存在的</option>
                            <option value="overwrite">覆盖已存在的</option>
                        </select>
                        <details :open="importConflictMode === 'overwrite'">
                            <summary>涉及 {{ importParsed.affected.length }} 条原规则，覆盖会移除整组别名</summary>
                            <div v-for="(item, i) in importParsed.affected" :key="i" style="overflow-wrap:anywhere">
                                {{ item.file }} · 第 {{ item.line }} 行　{{ item.aliases.join(' / ') }} → {{ item.content }}
                            </div>
                        </details>
                    </div>
                    <div style="max-height: 200px; overflow-y: auto; border: 1px solid var(--border); border-radius: 6px; padding: 0.5rem; font-size: 0.8rem;">
                        <div v-for="(t, i) in importParsed.triggers" :key="i" style="padding: 0.25rem 0; border-bottom: 1px solid var(--border); display: flex; align-items: center; gap: 0.5rem;">
                            <i v-if="importParsed.conflicts.some(k => k === (t.regex ? '正则: ' + t.regex : t.trigger) || t.triggers?.includes(k))" class="fas fa-exclamation-triangle" style="color: var(--warning); font-size: 0.7rem;" title="已存在"></i>
                            <code>{{ t.triggers?.join(' / ') || t.trigger || t.regex }}</code>
                            <span style="color: var(--text-light);">→</span>
                            <span style="color: var(--text-secondary); overflow: hidden; text-overflow: ellipsis; white-space: nowrap;">{{ (t.replace || t.html || t.markdown || '').substring(0, 40) }}</span>
                        </div>
                    </div>
                    <p style="margin-top: 0.5rem; font-size: 0.8rem; color: var(--text-light);">共 {{ importParsed.triggers.length }} 个触发词</p>
                </div>
            </div>
            <div class="modal-footer">
                <button class="btn btn-outline" @click="$emit('close-import')">取消</button>
                <button class="btn btn-primary" @click="doImport" :disabled="!canImport || importLoading">导入</button>
            </div>
        </div>
    </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { api, type ImportImpact } from '../../utils/api'
import { ElMessage } from 'element-plus'
import { getImportInputKey } from './importState'

const props = defineProps<{
    exportVisible: boolean
    importVisible: boolean
    files: string[]
    exportRevisions: Record<string, string | undefined>
    selectedRowIds: string[]
    filteredTriggerIds: string[]
    selectedCount: number
}>()

const emit = defineEmits<{
    (e: 'close-export'): void
    (e: 'close-import'): void
    (e: 'imported'): void
}>()

const exportFormat = ref<'json' | 'yml'>('json')
const importSource = ref<'file' | 'url'>('file')
const importUrl = ref('')
const importFilePath = ref('')
const importParsed = ref<null | { triggers: any[]; format: string; conflicts: string[]; affected: ImportImpact[]; revision?: string; inputKey: string }>(null)
const importTargetFile = ref('base.yml')
const importConflictMode = ref<'skip' | 'overwrite'>('skip')
const importLoading = ref(false)
let parseRequestId = 0
const importInputKey = computed(() => getImportInputKey(
    importSource.value,
    importUrl.value,
    importFilePath.value,
))
const canImport = computed(() => importParsed.value?.inputKey === importInputKey.value)

watch(importInputKey, () => {
    parseRequestId += 1
    importParsed.value = null
    importLoading.value = false
})

async function doExport() {
    const ids = props.selectedRowIds.length > 0 ? props.selectedRowIds : props.filteredTriggerIds
    if (ids.length === 0) { ElMessage.warning('没有可导出的触发词'); return }
    try {
        const result = await api.exportTriggers(ids, exportFormat.value, props.exportRevisions)
        if (result.success && result.content) {
            const w = (window as any).pywebview
            if (w && w.api && w.api.save_export_file) {
                const saveResult = await w.api.save_export_file({ content: result.content, filename: result.filename || 'export.json' })
                if (saveResult.success) {
                    emit('close-export')
                    ElMessage.success(saveResult.message || `已导出 ${ids.length} 个触发词`)
                } else if (saveResult.error !== '已取消') {
                    ElMessage.error(saveResult.error || '保存失败')
                }
            } else {
                const blob = new Blob([result.content], { type: 'text/plain;charset=utf-8' })
                const url = URL.createObjectURL(blob)
                const a = document.createElement('a')
                a.href = url; a.download = result.filename || 'export.json'; a.click()
                URL.revokeObjectURL(url)
                emit('close-export')
                ElMessage.success(`已导出 ${ids.length} 个触发词`)
            }
        } else { ElMessage.error(result.error || '导出失败') }
    } catch { ElMessage.error('导出失败') }
}

async function selectImportFile() {
    try {
        const w = (window as any).pywebview
        if (w && w.api) {
            const result = await w.api.select_file_dialog()
            if (result) importFilePath.value = result
        }
    } catch { ElMessage.info('请手动输入文件路径') }
}

async function parseImport() {
    const requestId = ++parseRequestId
    importLoading.value = true
    importParsed.value = null
    importConflictMode.value = 'skip'
    const inputKey = importInputKey.value
    try {
        let result
        if (importSource.value === 'url') {
            if (!importUrl.value.trim()) { ElMessage.warning('请输入 URL'); importLoading.value = false; return }
            result = await api.parseImportUrl(importUrl.value.trim())
        } else {
            if (!importFilePath.value.trim()) { ElMessage.warning('请选择文件'); importLoading.value = false; return }
            result = await api.parseImportFile(importFilePath.value.trim())
        }
        const isCurrent = requestId === parseRequestId && importInputKey.value === inputKey
        if (result.success && isCurrent) {
            importParsed.value = { triggers: result.triggers || [], format: result.format || '', conflicts: result.conflicts || [], affected: result.affected || [], revision: result.revision, inputKey }
            ElMessage.success(`解析成功，找到 ${importParsed.value.triggers.length} 个触发词`)
        } else if (!result.success && isCurrent) { ElMessage.error(result.error || '解析失败') }
    } catch {
        if (requestId === parseRequestId) ElMessage.error('解析失败')
    }
    finally {
        if (requestId === parseRequestId) importLoading.value = false
    }
}

async function doImport() {
    if (!importParsed.value || importParsed.value.inputKey !== importInputKey.value) {
        importParsed.value = null
        return
    }
    importLoading.value = true
    try {
        const result = await api.importTriggers(importParsed.value.triggers, importTargetFile.value, importConflictMode.value, importParsed.value.revision)
        if (result.success) {
            ElMessage.success(result.message || '导入成功')
            emit('close-import')
            importParsed.value = null
            emit('imported')
        } else { ElMessage.error(result.error || '导入失败') }
    } catch { ElMessage.error('导入失败') }
    finally { importLoading.value = false }
}
</script>

<style scoped>
@import './home-shared.css';
</style>
