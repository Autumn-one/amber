<template>
    <div class="modal-overlay" v-if="visible" @click.self="$emit('close')">
        <div class="modal" style="max-width: 600px;">
            <div class="modal-header">
                <h2 class="modal-title">
                    <i class="fas fa-code" style="color: var(--primary);"></i>
                    Emmet 设置
                </h2>
                <button class="modal-close" @click="$emit('close')">
                    <i class="fas fa-times"></i>
                </button>
            </div>

            <div class="modal-body">
                <div class="form-text" style="margin-bottom: 10px;">
                    在此处配置 Emmet 规则 (JSON格式)。
                    <a href="https://docs.emmet.io/customization/snippets/" target="_blank" style="color: var(--primary);">
                        查看 Emmet 文档
                    </a>
                </div>
                <CodeMirrorEditor
                    v-model="localConfigString"
                    mode="json"
                    :theme="editorTheme"
                    @update:theme="$emit('update:editorTheme', $event)"
                    placeholder="输入 Emmet JSON 配置..."
                    style="height: 400px;"
                />
            </div>

            <div class="modal-footer">
                <button type="button" class="btn btn-outline" @click="$emit('close')">取消</button>
                <button
                    type="button"
                    class="btn btn-primary"
                    @click="saveEmmetSettings"
                    :disabled="saving"
                >
                    <i class="fas fa-save"></i>
                    {{ saving ? '保存中...' : '保存配置' }}
                </button>
            </div>
        </div>
    </div>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'
import { api } from '../../utils/api'
import { ElMessage } from 'element-plus'
import CodeMirrorEditor from '../../components/CodeMirrorEditor.vue'

const props = defineProps<{
    visible: boolean
    emmetConfig: Record<string, any>
    editorTheme: string
}>()

const emit = defineEmits<{
    (e: 'close'): void
    (e: 'saved', config: Record<string, any>): void
    (e: 'update:editorTheme', theme: string): void
}>()

const localConfigString = ref('')
const saving = ref(false)

watch(() => props.visible, (newVal) => {
    if (newVal) {
        localConfigString.value = JSON.stringify(props.emmetConfig, null, 2)
    }
})

async function saveEmmetSettings() {
    try {
        const config = JSON.parse(localConfigString.value)
        saving.value = true
        const result = await api.saveEmmetConfig(config)
        if (result.success) {
            ElMessage.success('Emmet 配置保存成功')
            emit('saved', config)
            emit('close')
        } else {
            ElMessage.error('保存失败')
        }
    } catch (e) {
        ElMessage.error('JSON 格式错误，请检查')
    } finally {
        saving.value = false
    }
}
</script>

<style scoped>
@import './home-shared.css';
</style>
