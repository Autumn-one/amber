<template>
    <div class="modal-overlay" v-if="visible" @click.self="$emit('close')">
        <div class="modal" style="max-width: 560px;">
            <div class="modal-header">
                <h2 class="modal-title"><i class="fas fa-globe" style="color: var(--primary);"></i> 全局变量 — {{ fileName }}</h2>
                <button class="modal-close" @click="$emit('close')"><i class="fas fa-times"></i></button>
            </div>
            <div class="modal-body">
                <div class="form-text" style="margin-bottom: 0.5rem;">
                    <i class="fas fa-info-circle"></i> 全局变量在此文件的所有触发词中共享，用 <code v-pre>{{变量名}}</code> 引用。
                </div>
                <button type="button" class="btn-add-small" style="margin-bottom: 0.5rem;" @click="vars.push({name:'',type:'echo',params:{}})">
                    <i class="fas fa-plus"></i> 添加变量
                </button>
                <div v-if="vars.length === 0" class="empty-hint">暂无全局变量</div>
                <div v-for="(v, i) in vars" :key="i" class="var-card">
                    <div class="var-card-header">
                        <input v-model="v.name" type="text" class="form-control-sm" placeholder="变量名">
                        <select v-model="v.type" class="form-control-sm">
                            <option value="echo">静态文本</option>
                            <option value="shell">Shell</option>
                            <option value="script">脚本</option>
                            <option value="date">日期</option>
                            <option value="clipboard">剪贴板</option>
                            <option value="random">随机</option>
                            <option value="choice">选择</option>
                        </select>
                        <button type="button" class="btn-icon-remove" @click="vars.splice(i, 1)"><i class="fas fa-trash"></i></button>
                    </div>
                    <div class="var-card-body">
                        <input v-if="v.type === 'echo'" v-model="(v.params ??= {}).echo" type="text" class="form-control" placeholder="固定文本值">
                        <template v-else-if="v.type === 'shell'">
                            <input v-model="(v.params ??= {}).cmd" type="text" class="form-control" placeholder="Shell 命令">
                        </template>
                        <template v-else-if="v.type === 'date'">
                            <input v-model="(v.params ??= {}).format" type="text" class="form-control" placeholder="格式，如 %Y-%m-%d">
                        </template>
                        <div v-else-if="v.type === 'clipboard'" class="form-text"><i class="fas fa-clipboard"></i> 剪贴板内容</div>
                        <textarea v-else-if="v.type === 'random'" v-model="(v.params ??= {})._choicesText" class="form-control" rows="2" placeholder="每行一个选项" @input="v.params!.choices = (v.params!._choicesText || '').split('\n').filter((s: string) => s.trim())"></textarea>
                        <textarea v-else-if="v.type === 'choice'" v-model="(v.params ??= {})._valuesText" class="form-control" rows="2" placeholder="每行一个选项" @input="v.params!.values = (v.params!._valuesText || '').split('\n').filter((s: string) => s.trim())"></textarea>
                        <textarea v-else-if="v.type === 'script'" v-model="(v.params ??= {})._argsText" class="form-control" rows="2" placeholder="每行一个参数" @input="v.params!.args = (v.params!._argsText || '').split('\n')"></textarea>
                    </div>
                </div>
            </div>
            <div class="modal-footer">
                <button class="btn btn-outline" @click="$emit('close')">取消</button>
                <button class="btn btn-primary" @click="saveGlobalVars" :disabled="saving">
                    <i class="fas fa-save"></i> {{ saving ? '保存中...' : '保存' }}
                </button>
            </div>
        </div>
    </div>
</template>

<script setup lang="ts">
import { ref, reactive, watch } from 'vue'
import { api } from '../../utils/api'
import { ElMessage } from 'element-plus'
import { hydrateVariableTemporaryFields } from './formTemporaryFields'

const props = defineProps<{
    visible: boolean
    fileName: string
    revision: string
    initialVars: Array<{name: string, type: string, params?: Record<string, any>}>
}>()

const emit = defineEmits<{
    (e: 'close'): void
    (e: 'saved'): void
}>()

const vars = ref<Array<{name: string, type: string, params?: Record<string, any>}>>([])
const saving = ref(false)

watch(() => props.visible, (newVal) => {
    if (newVal) {
        const nextVars = JSON.parse(JSON.stringify(props.initialVars || []))
        hydrateVariableTemporaryFields(nextVars)
        vars.value = nextVars
    }
})

async function saveGlobalVars() {
    saving.value = true
    try {
        const result = await api.saveGlobalVars(props.fileName, vars.value, props.revision)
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
