<template>
    <div class="modal-overlay sandbox" @click.self="emit('close')">
        <section class="modal" role="dialog" aria-label="试运行">
            <header class="modal-header">
                <h2 class="modal-title">试运行</h2>
                <button class="modal-close" aria-label="关闭试运行" @click="emit('close')">×</button>
            </header>
            <div class="modal-body">
                <p>仅模拟展开，不执行命令或脚本，不读取剪贴板，也不写入配置。</p>
                <label>示例输入<input v-model="sample" class="form-control" maxlength="2048" @keydown.enter.prevent="run"></label>
                <label v-for="name in names" :key="name">{{ name }} 的模拟值
                    <input v-model="values[name]" class="form-control">
                </label>
                <div role="status">
                    <p v-if="result.error" style="color:var(--danger)">{{ result.error }}</p>
                    <pre v-if="result.text !== undefined">{{ result.text }}</pre>
                    <p v-for="note in result.notes" :key="note">{{ note }}</p>
                </div>
            </div>
            <div class="modal-footer"><button class="btn btn-primary" @click="run">模拟展开</button></div>
        </section>
    </div>
</template>

<script setup lang="ts">
const props = defineProps<{form: any}>()
const emit = defineEmits(['close'])
const sample = ref(props.form.triggerMode === 'multiple' ? props.form.triggers[0] : props.form.triggerMode === 'regex' ? '' : props.form.trigger)
const names = new Set<string>(Array.from(String(props.form.form_layout || '').matchAll(/\[\[(\w+)\]\]/g), m => m[1]))
for (const v of props.form.vars) if (!['date','echo','choice','random'].includes(v.type) && v.name) names.add(v.name)
const values = reactive<Record<string,string>>(Object.create(null))
const result = ref<{text?:string; error?:string; notes?:string[]}>({})
let worker: Worker | undefined
let timeout: ReturnType<typeof setTimeout>
function stop() { worker?.terminate(); clearTimeout(timeout) }
function run() {
    stop()
    result.value = {}
    worker = new Worker(new URL('./sandbox.worker.ts', import.meta.url), {type:'module'})
    worker.onmessage = e => { result.value = e.data; stop() }
    worker.onerror = () => { result.value = {error:'试运行启动失败'}; stop() }
    timeout = setTimeout(() => { stop(); result.value = {error:'试运行超时，请检查正则表达式'} }, 1500)
    worker.postMessage(JSON.parse(JSON.stringify({form: props.form, values, sample:sample.value})))
}
onMounted(() => { if (sample.value) run() })
onBeforeUnmount(stop)
</script>

<style scoped>
@import './home-shared.css';
.sandbox { z-index:1100; color:var(--text-main) }
label { display:block;margin:10px 0 }
pre { background:var(--bg-hover);padding:12px;white-space:pre-wrap;overflow-wrap:anywhere }
p { margin:8px 0; color:var(--text-secondary) }
</style>
