<template>
    <div class="modal-overlay" v-if="visible" @click.self="$emit('close')">
        <div class="modal" style="max-width: 560px;">
            <div class="modal-header">
                <h2 class="modal-title"><i class="fas fa-exclamation-triangle" style="color: var(--warning);"></i> 冲突检测</h2>
                <button class="modal-close" @click="$emit('close')"><i class="fas fa-times"></i></button>
            </div>
            <div class="modal-body">
                <div v-if="loading" style="text-align: center; padding: 2rem; color: var(--text-light);">
                    <i class="fas fa-spinner fa-spin"></i> 检测中...
                </div>
                <div v-else-if="failure" role="alert" style="color:var(--danger)">
                    {{ failure }} <button class="btn btn-outline" @click="check">重试</button>
                </div>
                <div v-else-if="conflicts.length === 0" style="text-align: center; padding: 2rem; color: var(--success);">
                    <i class="fas fa-check-circle" style="font-size: 2rem; margin-bottom: 0.5rem; display: block;"></i>
                    没有发现冲突
                </div>
                <div v-else>
                    <p style="margin-bottom: 0.75rem; font-size: 0.85rem; color: var(--text-secondary);">
                        发现 {{ conflicts.length }} 个冲突
                    </p>
                    <div style="max-height: 400px; overflow-y: auto;">
                        <div v-for="(c, idx) in conflicts" :key="idx" style="border: 1px solid var(--border); border-radius: 6px; padding: 0.6rem; margin-bottom: 0.5rem;">
                            <div style="display: flex; align-items: center; gap: 0.5rem; margin-bottom: 0.35rem;">
                                <el-tag :type="c.severity === 'error' ? 'danger' : 'warning'" size="small">
                                    {{ c.type === 'duplicate' ? '重复' : '前缀冲突' }}
                                </el-tag>
                                <code style="font-size: 0.85rem;">{{ c.trigger_text }}</code>
                            </div>
                            <p style="font-size: 0.8rem; color: var(--text-secondary); margin: 0 0 0.35rem;">{{ c.message }}</p>
                            <div v-for="(item, i) in c.items" :key="i" style="font-size: 0.75rem; color: var(--text-light); padding-left: 0.5rem; border-left: 2px solid var(--border);">
                                <code>{{ item.trigger }}</code> → {{ item.replace || '(无内容)' }}
                                <span style="margin-left: 0.5rem; opacity: 0.7;">{{ item.file_name }}</span>
                            </div>
                        </div>
                    </div>
                </div>
            </div>
            <div class="modal-footer">
                <button class="btn btn-outline" @click="$emit('close')">关闭</button>
            </div>
        </div>
    </div>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'
import { api } from '../../utils/api'

const props = defineProps<{
    visible: boolean
}>()

const emit = defineEmits<{
    (e: 'close'): void
}>()

const loading = ref(false)
const conflicts = ref<any[]>([])

const failure = ref('')
let version = 0
async function check() {
    const request = ++version
    loading.value = true
    failure.value = ''
    conflicts.value = []
    try {
        const result = await api.detectTriggerConflicts()
        if (request !== version) return
        if (result.success) conflicts.value = result.conflicts || []
        else failure.value = result.error || '检测失败'
    } catch {
        if (request === version) failure.value = '检测失败'
    } finally {
        if (request === version) loading.value = false
    }
}
watch(() => props.visible, visible => { if (visible) void check(); else version++ })
</script>

<style scoped>
@import './home-shared.css';
</style>
