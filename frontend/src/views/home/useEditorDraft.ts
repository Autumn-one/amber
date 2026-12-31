import { ref, watch, onBeforeUnmount } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api } from '../../utils/api'

export function useEditorDraft<T>(read: () => T, apply: (value: T) => void) {
    const pending = ref('')
    let key = '', original = '', sequence = 0
    let timer: ReturnType<typeof setTimeout> | undefined
    let queue = Promise.resolve(true)
    const snapshot = () => JSON.stringify(read())
    const dirty = () => !!key && original !== snapshot()
    function persist(value: string) {
        const destination = key
        clearTimeout(timer)
        queue = queue.then(async () => {
            try {
                const res = await api.draft(destination, value ? 'write' : 'remove', value)
                if (res.success) return true
            } catch {}
            ElMessage.warning('本机草稿保存或清除失败，请检查目录权限')
            return false
        })
        return queue
    }
    async function begin(id: string) {
        const request = ++sequence
        clearTimeout(timer)
        pending.value = ''
        key = id
        original = snapshot()
        await queue
        try {
            const result = await api.draft(id, 'read')
            if (sequence === request && !dirty() && result.text && result.text !== original) pending.value = result.text
        } catch { ElMessage.warning('读取草稿失败') }
    }
    function restore() {
        try {
            const value = JSON.parse(pending.value)
            pending.value = ''
            apply(value)
        } catch { ElMessage.error('草稿无法读取') }
    }
    function discard() {
        pending.value = ''
        return persist('')
    }
    async function saved() {
        ++sequence
        const done = discard()
        key = ''
        await done
    }
    let asking = false
    async function allowClose() {
        if (asking) return false
        if (dirty()) {
            asking = true
            try {
                const action = await ElMessageBox.confirm('关闭后可在同一编辑器恢复本机草稿。', '有未保存的修改', {
                    confirmButtonText: '保留草稿并关闭', cancelButtonText: '放弃修改',
                    distinguishCancelAndClose: true, closeOnClickModal: false,
                }).catch(reason => reason)
                if (action !== 'confirm' && action !== 'cancel') return false
                if (!await persist(action === 'confirm' ? snapshot() : '')) return false
            } finally { asking = false }
        }
        clearTimeout(timer)
        ++sequence
        key = ''
        return true
    }
    watch(read, () => {
        if (!key) return
        clearTimeout(timer)
        pending.value = ''
        timer = setTimeout(() => { if (key) void persist(dirty() ? snapshot() : '') }, 350)
    }, {deep:true, flush:'sync'})
    onBeforeUnmount(() => {
        clearTimeout(timer)
        if (dirty()) void persist(snapshot())
    })
    return {pending, begin, allowClose, restore, discard, saved, dirty}
}
