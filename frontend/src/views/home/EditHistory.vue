<template>
    <div class="modal-overlay" @click.self="emit('close')">
        <section class="modal" role="dialog" aria-label="撤销与回收站">
            <header class="modal-header">
                <h2 class="modal-title">撤销与回收站</h2>
                <button class="modal-close" aria-label="关闭" @click="emit('close')">×</button>
            </header>
            <div class="modal-body">
                <p>仅在本机保留最近 20 次文件操作。撤销前会检查文件是否又被修改。</p>
                <label><input v-model="trash" type="checkbox"> 只看删除记录</label>
                <p v-if="!visible.length">暂无记录</p>
                <article v-for="row in visible" :key="row.id">
                    <strong>{{ row.label }}</strong>　{{ row.time.replace('T', ' ') }}
                    <div>{{ row.files.join('、') }}</div>
                    <el-button type="primary" link :disabled="busy" @click="handle(row, false)">撤销并恢复</el-button>
                    <el-button type="danger" link :disabled="busy" @click="handle(row, true)">移除记录</el-button>
                </article>
            </div>
        </section>
    </div>
</template>

<script setup lang="ts">
import { api, type EditRecord } from '../../utils/api'
import { ElMessage, ElMessageBox } from 'element-plus'
const emit = defineEmits(['close', 'restored'])
const rows = ref<EditRecord[]>([])
const busy = ref(false)
const trash = ref(false)
const visible = computed(() => rows.value.filter(r => !trash.value || r.label.includes('删除')))
async function refresh() {
    try { rows.value = await api.listEdits() } catch { ElMessage.error('无法读取操作历史') }
}
onMounted(refresh)
async function handle(row: EditRecord, discard: boolean) {
    const text = discard ? '永久移除此记录？文件内容不会变化。' : '将恢复到此操作前的版本。涉及 ' + row.files.join('、')
    if (!await ElMessageBox.confirm(text, row.label, {confirmButtonText: discard ? '移除' : '恢复', cancelButtonText:'取消'}).catch(() => false)) return
    busy.value = true
    try {
        const res = await api.undoEdit(row.id, discard)
        if (!res.success) return ElMessage.error(res.error || '操作失败')
        await refresh()
        if (!discard) { emit('restored'); ElMessage.success('已恢复') }
    } catch { ElMessage.error('无法完成操作') }
    finally { busy.value = false }
}
</script>

<style scoped>
@import './home-shared.css';
article { padding: 12px 0; border-bottom: 1px solid var(--border); overflow-wrap:anywhere; }
article div, p { color:var(--text-secondary); margin:6px 0; }
</style>
