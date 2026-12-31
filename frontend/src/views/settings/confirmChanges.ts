import { h } from 'vue'
import { ElMessageBox, ElMessage, ElLoading } from 'element-plus'
import { api } from '../../utils/api'

export async function confirmChanges(kind: string, source: string, title: string, description: string, action: string) {
  const loading = ElLoading.service({ text:'正在校验文件并比较差异…', lock:true })
  let plan
  try {
    plan = await api.previewRestore(kind, source)
  } catch {
    ElMessage.error('无法生成差异预览')
    return
  } finally { loading.close() }
  if (!plan.success) { ElMessage.error(plan.error || '无法预览'); return }
  const totals = new Map<string, number>()
  for (const row of plan.files) totals.set(row.action, (totals.get(row.action) || 0) + 1)
  const summary = Array.from(totals, ([key, count]) => key + ' ' + count).join('　')
  const details = plan.files.map(row => {
    const label = row.action + '　' + row.name
    return row.diff ? h('details', [
      h('summary', {style:'cursor:pointer;color:var(--primary)'}, label),
      h('pre', {style:'white-space:pre-wrap;overflow-wrap:anywhere;background:var(--bg-hover);padding:8px'}, row.diff),
    ]) : h('div', {style:row.action === '删除' ? 'color:var(--danger)' : ''}, label)
  })
  const confirmed = await ElMessageBox.confirm(h('div', [
    h('p',description),
    h('strong',summary || '没有文件变化'),
    h('div',{style:'max-height:40vh;overflow:auto;overflow-wrap:anywhere;margin:12px 0'},details),
    h('small','可展开查看 YAML 差异。设置、二进制或过大的文件仅显示文件名。')
  ]), title, { confirmButtonText:action, cancelButtonText:'取消', closeOnClickModal:false }).catch(() => false)
  if (confirmed) return plan
}
