<template>
    <div class="modal-overlay" v-if="visible" @click.self="$emit('close')">
        <div class="modal" style="max-width: 500px;">
            <div class="modal-header">
                <h2 class="modal-title"><i class="fas fa-link" style="color: var(--primary);"></i> 导入管理 — {{ fileName }}</h2>
                <button class="modal-close" @click="$emit('close')"><i class="fas fa-times"></i></button>
            </div>
            <div class="modal-body">
                <div class="form-text" style="margin-bottom: 0.5rem;">
                    <i class="fas fa-info-circle"></i> 导入以 <code>_</code> 开头的文件（这些文件不会被 espanso 自动加载，需要通过导入才生效）。
                </div>
                <button type="button" class="btn-add-small" style="margin-bottom: 0.5rem;" @click="imports.push('')">
                    <i class="fas fa-plus"></i> 添加导入
                </button>
                <div v-if="imports.length === 0" class="empty-hint">暂无导入</div>
                <div v-for="(imp, i) in imports" :key="i" style="display: flex; gap: 0.3rem; margin-bottom: 0.3rem; align-items: center;">
                    <select v-model="imports[i]" class="form-control" style="font-size: 0.8rem;">
                        <option value="">请选择文件...</option>
                        <option v-for="file in availableImportFiles" :key="file" :value="'./' + file">
                            {{ file }}
                        </option>
                    </select>
                    <button type="button" class="btn-icon-remove" @click="imports.splice(i, 1)"><i class="fas fa-trash"></i></button>
                </div>
                <div v-if="availableImportFiles.length === 0" class="form-text" style="margin-top: 0.4rem;">
                    <i class="fas fa-lightbulb"></i> 没有以 <code>_</code> 开头的文件。新建文件时以下划线开头（如 <code>_snippets</code>）即可创建不自动加载的文件。
                </div>
            </div>
            <div class="modal-footer">
                <button class="btn btn-outline" @click="$emit('close')">取消</button>
                <button class="btn btn-primary" @click="saveImports" :disabled="saving">
                    <i class="fas fa-save"></i> {{ saving ? '保存中...' : '保存' }}
                </button>
            </div>
        </div>
    </div>
</template>

<script setup lang="ts">
import { ref, computed, watch } from 'vue'
import { api } from '../../utils/api'
import { ElMessage } from 'element-plus'

const props = defineProps<{
    visible: boolean
    fileName: string
    revision: string
    files: string[]
    initialImports: string[]
}>()

const emit = defineEmits<{
    (e: 'close'): void
    (e: 'saved'): void
}>()

const imports = ref<string[]>([])
const saving = ref(false)

const availableImportFiles = computed(() => {
    return props.files.filter(f => f !== props.fileName && f.startsWith('_'))
})

watch(() => props.visible, (newVal) => {
    if (newVal) {
        imports.value = [...(props.initialImports || [])]
    }
})

async function saveImports() {
    saving.value = true
    try {
        const result = await api.saveFileImports(props.fileName, imports.value, props.revision)
        if (result.success) {
            ElMessage.success(result.message || '保存成功')
            emit('close')
            emit('saved')
        } else {
            ElMessage.error(result.error || '保存失败')
        }
    } catch (e) {
        ElMessage.error('保存失败')
    } finally {
        saving.value = false
    }
}
</script>

<style scoped>
@import './home-shared.css';
</style>
