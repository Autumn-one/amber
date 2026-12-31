<template>
  <div
    ref="quickAddRoot"
    class="quick-add-container"
    :class="{ 'simple-view': isSimpleMode }"
    tabindex="-1"
  >
    <div class="quick-add-header">
      <h2 class="title"><i class="fas fa-bolt"></i> 快速添加触发词</h2>
      <div class="form-view-toggle" role="radiogroup" aria-label="表单模式">
        <button
          type="button"
          class="form-view-option"
          :class="{ active: isSimpleMode }"
          role="radio"
          :aria-checked="isSimpleMode"
          :disabled="!canUseSimpleMode"
          :title="canUseSimpleMode ? '极简模式' : '当前配置包含完整设置'"
          @click="selectSimpleMode"
          @keydown.right.prevent="selectFullMode"
        >
          <i class="fas fa-bolt"></i> 极简
        </button>
        <button
          type="button"
          class="form-view-option"
          :class="{ active: isFullMode }"
          role="radio"
          :aria-checked="isFullMode"
          @click="selectFullMode"
          @keydown.left.prevent="selectSimpleMode"
        >
          <i class="fas fa-sliders-h"></i> 完整
        </button>
      </div>
    </div>

    <div class="quick-add-body">
      <div v-if="draft.pending.value" class="draft-banner">有未保存的本机草稿
        <el-button link type="primary" @click="draft.restore">恢复</el-button>
        <el-button link @click="draft.discard">丢弃</el-button>
      </div>
      <form @submit.prevent="methods.handleSave">

        <!-- 触发方式 -->
        <div class="section-card" :class="{ 'simple-primary-section': isSimpleMode }">
          <div class="section-title-row"><i class="fas fa-keyboard"></i> {{ isSimpleMode ? '触发词' : '触发方式' }}</div>
          <div v-if="isFullMode" class="mode-tabs">
            <label :class="{active: state.form.triggerMode === 'single'}">
              <input type="radio" v-model="state.form.triggerMode" value="single"> 触发词
            </label>
            <label :class="{active: state.form.triggerMode === 'multiple'}">
              <input type="radio" v-model="state.form.triggerMode" value="multiple"> 多触发词
            </label>
            <label :class="{active: state.form.triggerMode === 'regex'}">
              <input type="radio" v-model="state.form.triggerMode" value="regex"> 正则
            </label>
          </div>
          <div v-if="isSimpleMode || state.form.triggerMode === 'single'">
            <input ref="triggerInput" v-model="state.form.trigger" type="text" class="form-control" aria-label="触发词" placeholder="例如 :email" autofocus @keydown="handleTriggerKeydown">
          </div>
          <div v-else-if="state.form.triggerMode === 'multiple'" class="multi-list">
            <div v-for="(t, i) in state.form.triggers" :key="i" class="multi-item">
              <input v-model="state.form.triggers[i]" type="text" class="form-control" :placeholder="'触发词 ' + (i+1)" @keydown="handleTriggerKeydown">
              <button type="button" class="btn-icon-rm" @click="state.form.triggers.splice(i, 1)"><i class="fas fa-times"></i></button>
            </div>
            <button type="button" class="btn-add" @click="state.form.triggers.push('')"><i class="fas fa-plus"></i> 添加</button>
          </div>
          <div v-else>
            <input v-model="state.form.regex" type="text" class="form-control" placeholder="正则表达式" @keydown="handleTriggerKeydown">
          </div>
        </div>

        <!-- 输出类型 -->
        <div class="section-card simple-output-section" :class="{ 'simple-primary-section': isSimpleMode }">
          <div class="section-title-row"><i class="fas fa-file-alt"></i> {{ isSimpleMode ? '输出内容' : '输出类型' }}</div>
          <div v-if="isFullMode" class="mode-tabs">
            <label :class="{active: state.form.outputType === 'replace'}"><input type="radio" v-model="state.form.outputType" value="replace"> 文本</label>
            <label :class="{active: state.form.outputType === 'html'}"><input type="radio" v-model="state.form.outputType" value="html"> HTML</label>
            <label :class="{active: state.form.outputType === 'markdown'}"><input type="radio" v-model="state.form.outputType" value="markdown"> MD</label>
            <label :class="{active: state.form.outputType === 'form'}"><input type="radio" v-model="state.form.outputType" value="form"> 表单</label>
            <label :class="{active: state.form.outputType === 'image'}"><input type="radio" v-model="state.form.outputType" value="image"> 图片</label>
          </div>
          <div v-if="isFullMode && state.form.outputType === 'image'">
            <input ref="imageOutputInput" v-model="state.form.image_path" type="text" class="form-control" placeholder="图片路径，如 $CONFIG/images/cat.png">
          </div>
          <div v-else>
            <CodeMirrorEditor
              ref="outputEditor"
              v-model="currentContent"
              v-model:mode="state.form.mode"
              :theme="isSimpleMode ? 'amber' : editorSettings.theme"
              @update:theme="methods.handleEditorThemeChange"
              :emmet-config="state.emmetConfig"
              :show-toolbar="isFullMode"
              :hide-line-numbers="isSimpleMode"
              :submit-on-ctrl-enter="isSimpleMode"
              @submit="methods.handleSave"
              :placeholder="state.form.outputType === 'form' ? '表单布局，用 [[字段名]] 定义字段' : '输入要展开的文本内容…'"
            />
          </div>
          <div class="output-mode-row" data-testid="trigger-output-mode">
            <span class="output-mode-label">上屏方式</span>
            <div class="output-mode-options" role="radiogroup" aria-label="上屏方式">
              <label class="output-mode-option" :class="{ active: state.form.force_mode === '' }" title="跟随 Espanso 全局设置">
                <input v-model="state.form.force_mode" type="radio" value=""> 自动
              </label>
              <label class="output-mode-option" :class="{ active: state.form.force_mode === 'clipboard' }" title="通过剪贴板粘贴">
                <input v-model="state.form.force_mode" type="radio" value="clipboard"> 剪贴板
              </label>
              <label class="output-mode-option" :class="{ active: state.form.force_mode === 'keys' }" title="模拟逐键输入">
                <input v-model="state.form.force_mode" type="radio" value="keys"> 按键输入
              </label>
            </div>
          </div>
        </div>

        <template v-if="isFullMode">
        <!-- 变量（折叠） -->
        <details class="section-card" :open="state.form.vars.length > 0 || undefined">
          <summary class="section-title-row" style="cursor:pointer;">
            <i class="fas fa-code"></i> 变量
            <span v-if="state.form.vars.length" style="font-size:0.7rem;color:var(--primary);font-weight:400;">({{ state.form.vars.length }})</span>
            <button type="button" class="btn-add" style="margin-left:auto;" @click.prevent="state.form.vars.push({name:'',type:'echo',params:{}})"><i class="fas fa-plus"></i> 添加</button>
          </summary>
          <div v-if="state.form.vars.length === 0" class="empty-hint">暂无变量</div>
          <div v-for="(v, i) in state.form.vars" :key="i" class="var-card">
            <div class="var-card-header">
              <input v-model="v.name" type="text" class="form-control-sm" placeholder="变量名">
              <select v-model="v.type" class="form-control-sm" @change="onVarTypeChange(v)">
                <option value="echo">静态文本</option>
                <option value="shell">Shell</option>
                <option value="script">脚本</option>
                <option value="date">日期</option>
                <option value="clipboard">剪贴板</option>
                <option value="random">随机</option>
                <option value="choice">选择</option>
                <option value="match">嵌套匹配</option>
                <option value="global">引用全局变量</option>
              </select>
              <button type="button" class="btn-icon-rm" @click="state.form.vars.splice(i, 1)"><i class="fas fa-trash"></i></button>
            </div>
            <div class="var-card-body">
              <input v-if="v.type === 'echo'" v-model="(v.params ??= {}).echo" type="text" class="form-control" placeholder="固定文本值">
              <template v-else-if="v.type === 'shell'">
                <input v-model="(v.params ??= {}).cmd" type="text" class="form-control" placeholder="Shell 命令">
                <div class="var-row">
                  <select v-model="(v.params ??= {}).shell" class="form-control-sm">
                    <option value="">默认</option><option value="cmd">cmd</option><option value="powershell">PowerShell</option><option value="pwsh">pwsh</option><option value="wsl">WSL</option><option value="nu">nu</option><option value="bash">bash</option>
                  </select>
                  <label class="chk-inline"><input type="checkbox" v-model="(v.params ??= {}).trim"> 去空白</label>
                  <label class="chk-inline"><input type="checkbox" v-model="(v.params ??= {}).debug"> 调试</label>
                </div>
              </template>
              <template v-else-if="v.type === 'date'">
                <input v-model="(v.params ??= {}).format" type="text" class="form-control" placeholder="格式，如 %Y-%m-%d %H:%M">
                <input v-model="(v.params ??= {}).offset" type="text" class="form-control" placeholder="偏移(秒)" style="margin-top:0.3rem;">
                <input v-model="(v.params ??= {}).locale" type="text" class="form-control" placeholder="区域，如 zh-CN" style="margin-top:0.3rem;">
                <input v-model="(v.params ??= {}).tz" type="text" class="form-control" placeholder="时区，如 Asia/Shanghai" style="margin-top:0.3rem;">
              </template>
              <div v-else-if="v.type === 'clipboard'" class="form-hint"><i class="fas fa-clipboard"></i> 使用当前剪贴板内容</div>
              <textarea v-else-if="v.type === 'random'" v-model="(v.params ??= {})._choicesText" class="form-control" rows="3" placeholder="每行一个选项" @input="v.params!.choices = (v.params!._choicesText || '').split('\n').filter((s: string) => s.trim())"></textarea>
              <textarea v-else-if="v.type === 'choice'" v-model="(v.params ??= {})._valuesText" class="form-control" rows="3" placeholder="每行一个选项" @input="v.params!.values = (v.params!._valuesText || '').split('\n').filter((s: string) => s.trim())"></textarea>
              <template v-else-if="v.type === 'script'">
                <textarea v-model="(v.params ??= {})._argsText" class="form-control" rows="2" placeholder="每行一个参数" @input="v.params!.args = (v.params!._argsText || '').split('\n')"></textarea>
                <div class="var-row" style="margin-top:0.3rem;">
                  <label class="chk-inline"><input type="checkbox" v-model="(v.params ??= {}).trim"> 去空白</label>
                  <label class="chk-inline"><input type="checkbox" v-model="(v.params ??= {}).debug"> 调试</label>
                </div>
              </template>
              <input v-else-if="v.type === 'match'" v-model="(v.params ??= {}).trigger" type="text" class="form-control" placeholder="引用的触发词">
              <div v-else-if="v.type === 'global'" class="form-hint"><i class="fas fa-globe"></i> 变量名需与全局变量一致（强制求值顺序）</div>
            </div>
          </div>
        </details>

        <!-- 标签 -->
        <div class="section-card">
          <div class="section-title-row"><i class="fas fa-tag"></i> 标签</div>
          <input v-model="state.form.label" type="text" class="form-control" placeholder="描述（可选）" style="margin-bottom:0.4rem;">
          <TagSelector v-model="state.form.tag_ids" :available-tags="state.tags" :show-manage="false" @create-tag="methods.handleCreateTag" />
        </div>

        <!-- 高级选项（折叠） -->
        <details class="section-card">
          <summary class="section-title-row" style="cursor:pointer;"><i class="fas fa-sliders-h"></i> 高级选项</summary>
          <div style="padding-top:0.4rem;">
            <div class="var-row">
              <label class="chk-inline"><input type="checkbox" v-model="state.form.word"> 仅完整单词</label>
              <label class="chk-inline"><input type="checkbox" v-model="state.form.left_word"> 仅词首</label>
              <label class="chk-inline"><input type="checkbox" v-model="state.form.right_word"> 仅词尾</label>
              <label class="chk-inline"><input type="checkbox" v-model="state.form.propagate_case"> 大小写传播</label>
            </div>
            <div v-if="state.form.propagate_case" class="var-row">
              <select v-model="state.form.uppercase_style" class="form-control-sm">
                <option value="">默认</option><option value="capitalize_words">每词首字母大写</option><option value="uppercase">全大写</option>
              </select>
            </div>
          </div>
        </details>
        </template>

      </form>
    </div>

    <div class="quick-add-footer">
      <select v-model="target" aria-label="保存到文件" :title="target" class="form-control">
        <option v-for="file in files" :key="file" :value="file">{{ file }}</option>
      </select>
      <label class="remember" title="下次快速添加时使用此文件"><input type="checkbox" v-model="remember" @change="saveTarget"> 记住</label>
      <button type="button" class="btn-sm btn-outline" @click="methods.closeWindow">取消 <span>Esc</span></button>
      <button type="button" class="btn-sm btn-primary" :disabled="state.saving || !methods.hasValidInput()" @click="methods.handleSave">
        {{ state.saving ? '保存中…' : '保存' }}
        <span v-if="isSimpleMode && !state.saving">Ctrl+Enter</span>
      </button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { reactive, ref, computed, onMounted, onBeforeUnmount, nextTick } from 'vue'
import { useEditorDraft } from './home/useEditorDraft'
import { api, waitForApi } from '../utils/api'
import type { Tag } from '../utils/api'
import { ElMessage } from 'element-plus'
import CodeMirrorEditor from '../components/CodeMirrorEditor.vue'
import TagSelector from '../components/TagSelector.vue'
import { editorSettings, loadEditorSettings, saveEditorSettings } from '../utils/editorState'
import { advanceTriggerToOutput } from '../utils/triggerFocus'
import { QUICK_ADD_SHOWN_EVENT } from '../utils/quickAddRoute'
import {
  isSimpleTriggerFormCompatible,
  isSimpleSaveShortcut,
  normalizeMultipleTriggers,
  resolveTriggerFormViewMode,
  StandaloneControlGesture,
  TRIGGER_FORM_VIEW_MODE_STORAGE_KEY,
  type TriggerFormViewMode,
} from './home/triggerFormMode'

function createDefaultQuickAddForm() {
  return {
    triggerMode: 'single' as 'single' | 'multiple' | 'regex',
    trigger: '',
    triggers: [] as string[],
    regex: '',
    outputType: 'replace' as 'replace' | 'html' | 'markdown' | 'form' | 'image',
    replace: '',
    html: '',
    markdown: '',
    image_path: '',
    form_layout: '',
    form_fields: {} as Record<string, any>,
    paragraph: false,
    vars: [] as Array<{name: string, type: string, params?: Record<string, any>}>,
    label: '',
    word: false,
    left_word: false,
    right_word: false,
    propagate_case: false,
    uppercase_style: '',
    force_mode: '' as '' | 'clipboard' | 'keys',
    mode: 'text/plain',
    tag_ids: [] as string[],
  }
}

const files = ref<string[]>(['base.yml'])
const target = ref('base.yml')
const remember = ref(false)
let refreshId = 0
async function loadTarget() {
  const request = ++refreshId
  try {
    const [names, settings] = await Promise.all([api.getFiles(), api.getAppSettings()])
    if (request !== refreshId) return
    files.value = [...new Set(['base.yml', ...names])]
    const last = settings.settings?.quick_add_file
    remember.value = !!last
    if (last && files.value.includes(last)) target.value = last
    else if (!files.value.includes(target.value)) target.value = 'base.yml'
  } catch { ElMessage.warning('无法刷新文件列表') }
}
async function saveTarget() {
  try {
    const saved = await api.updateAppSettings({quick_add_file: remember.value ? target.value : ''})
    if (!saved.success) throw new Error()
  } catch { ElMessage.warning('保存目标文件偏好失败') }
}
function onShown() {
  if (!draft.dirty()) void loadTarget().then(() => draft.begin('quick'))
  void methods.loadTags()
  focusTriggerInputAfterShow()
}

const state = reactive({
  saving: false,
  tags: [] as Tag[],
  emmetConfig: {} as Record<string, any>,
  form: createDefaultQuickAddForm(),
})

const draft = useEditorDraft(() => ({form: state.form, file: target.value}), value => {
  Object.assign(state.form, value.form)
  target.value = value.file
  viewMode.value = resolveTriggerFormViewMode(readPreferredViewMode(), state.form)
})
const quickAddRoot = ref<HTMLElement | null>(null)
const triggerInput = ref<HTMLInputElement | null>(null)
const viewMode = ref<TriggerFormViewMode>('simple')
const controlGesture = new StandaloneControlGesture()

type OutputEditorHandle = { focus: () => void, refresh: () => void }
const outputEditor = ref<OutputEditorHandle | null>(null)
const imageOutputInput = ref<HTMLInputElement | null>(null)

const isSimpleMode = computed(() => viewMode.value === 'simple')
const isFullMode = computed(() => viewMode.value === 'full')
const canUseSimpleMode = computed(() => isSimpleTriggerFormCompatible(state.form))
function readPreferredViewMode(): TriggerFormViewMode {
  try {
    return localStorage.getItem(TRIGGER_FORM_VIEW_MODE_STORAGE_KEY) === 'full' ? 'full' : 'simple'
  } catch {
    return 'simple'
  }
}

function persistViewMode(mode: TriggerFormViewMode) {
  try {
    localStorage.setItem(TRIGGER_FORM_VIEW_MODE_STORAGE_KEY, mode)
  } catch {
    // The view still works when WebView storage is unavailable.
  }
}

function quickAddHasFocus(): boolean {
  const activeElement = document.activeElement
  return !!activeElement && !!quickAddRoot.value?.contains(activeElement)
}

async function setViewMode(mode: TriggerFormViewMode): Promise<boolean> {
  if (mode === 'simple' && !canUseSimpleMode.value) {
    ElMessage.info('当前配置包含完整设置')
    return false
  }
  if (viewMode.value === mode) return true

  const activeElement = document.activeElement
  const restoreTriggerFocus = activeElement === triggerInput.value
  const restoreOutputFocus = !!activeElement?.closest('.CodeMirror')
  viewMode.value = mode
  persistViewMode(mode)

  await nextTick()
  outputEditor.value?.refresh()
  if (restoreTriggerFocus) triggerInput.value?.focus()
  else if (restoreOutputFocus) outputEditor.value?.focus()
  return true
}

function selectSimpleMode() {
  void setViewMode('simple')
}

function selectFullMode() {
  void setViewMode('full')
}

function toggleViewMode() {
  void setViewMode(isSimpleMode.value ? 'full' : 'simple')
}

function handleWindowKeydown(event: KeyboardEvent) {
  controlGesture.keydown(event, quickAddHasFocus())
}

function handleWindowKeyup(event: KeyboardEvent) {
  if (controlGesture.keyup(event, quickAddHasFocus())) toggleViewMode()
}

function cancelControlGesture() {
  controlGesture.cancel()
}

async function focusActiveOutput() {
  await nextTick()
  if (state.form.outputType === 'image') imageOutputInput.value?.focus()
  else outputEditor.value?.focus()
}

function handleTriggerKeydown(event: KeyboardEvent) {
  void advanceTriggerToOutput(event, focusActiveOutput)
}

function focusTriggerInputAfterShow() {
  void nextTick(() => {
    outputEditor.value?.refresh()
    requestAnimationFrame(() => {
      requestAnimationFrame(() => triggerInput.value?.focus({ preventScroll: true }))
    })
  })
}

const currentContent = computed({
  get: () => {
    const f = state.form
    if (f.outputType === 'html') return f.html
    if (f.outputType === 'markdown') return f.markdown
    if (f.outputType === 'form') return f.form_layout
    return f.replace
  },
  set: (v: string) => {
    const f = state.form
    if (f.outputType === 'html') f.html = v
    else if (f.outputType === 'markdown') f.markdown = v
    else if (f.outputType === 'form') f.form_layout = v
    else f.replace = v
  }
})

// espanso 中 shell/script 的 trim 默认为 true，切换类型时让复选框反映真实默认值
function onVarTypeChange(v: {name: string, type: string, params?: Record<string, any>}) {
  if ((v.type === 'shell' || v.type === 'script') && (v.params || {}).trim === undefined) {
    (v.params ??= {}).trim = true
  }
}

onMounted(async () => {
  window.addEventListener(QUICK_ADD_SHOWN_EVENT, onShown)
  try { await waitForApi() } catch (e) { console.warn('等待 pywebview API 超时') }
  await Promise.all([loadTarget(), methods.loadTags()])
  await methods.loadEmmetConfig()
  await loadEditorSettings()
  void draft.begin('quick')
  viewMode.value = resolveTriggerFormViewMode(readPreferredViewMode(), state.form)
  await nextTick()
  focusTriggerInputAfterShow()
  window.addEventListener('keydown', handleWindowKeydown, true)
  window.addEventListener('keyup', handleWindowKeyup, true)
  window.addEventListener('pointerdown', cancelControlGesture, true)
  window.addEventListener('blur', cancelControlGesture)
  window.addEventListener('keydown', methods.handleKeydown)
})

onBeforeUnmount(() => {
  window.removeEventListener(QUICK_ADD_SHOWN_EVENT, onShown)
  window.removeEventListener('keydown', handleWindowKeydown, true)
  window.removeEventListener('keyup', handleWindowKeyup, true)
  window.removeEventListener('pointerdown', cancelControlGesture, true)
  window.removeEventListener('blur', cancelControlGesture)
  window.removeEventListener('keydown', methods.handleKeydown)
})

const methods = {
  async loadTags() {
    try { state.tags = await api.getTags() } catch (e) { console.error('加载标签失败:', e) }
  },

  async loadEmmetConfig() {
    try {
      const r = await api.getEmmetConfig()
      if (r.success && r.config) state.emmetConfig = r.config
    } catch (e) { console.error('加载 Emmet 配置失败:', e) }
  },

  handleKeydown(e: KeyboardEvent) {
    if (e.isComposing || document.querySelector('.el-message-box')) return
    if (e.key === 'Escape') void methods.closeWindow()
    if (isSimpleMode.value && isSimpleSaveShortcut(e)) {
      if (!(e.target as HTMLElement).closest('.CodeMirror')) { e.preventDefault(); methods.handleSave() }
    }
  },

  hasValidInput(): boolean {
    const f = state.form
    const hasTrigger = f.triggerMode === 'single' ? !!f.trigger
      : f.triggerMode === 'multiple' ? normalizeMultipleTriggers(f.triggers).length > 0
      : !!f.regex
    const hasContent = f.outputType === 'image' ? !!f.image_path : !!currentContent.value
    return hasTrigger && hasContent
  },

  async handleSave() {
    if (state.saving) return
    if (!methods.hasValidInput()) { ElMessage.warning('请填写必要字段'); return }
    state.saving = true
    try {
      const result = await api.createTrigger({
        ...state.form,
        triggers: state.form.triggerMode === 'multiple'
          ? normalizeMultipleTriggers(state.form.triggers)
          : state.form.triggers,
        tag_ids: state.form.tag_ids,
        editor_mode: state.form.mode,
        vars: state.form.vars,
        force_mode: state.form.force_mode || undefined,
      } as any, target.value)
      if (result.success) {
        ElMessage.success(result.message || '保存成功')
        await draft.saved()
        if (remember.value) await saveTarget()
        else target.value = 'base.yml'
        methods.resetForm()
        methods.hideWindow()
      } else { ElMessage.error(result.error || '保存失败') }
    } catch (e) { console.error('保存失败:', e); ElMessage.error('保存失败') }
    finally { state.saving = false }
  },

  resetForm() {
    Object.assign(state.form, createDefaultQuickAddForm())
  },

  async handleCreateTag(name: string) {
    try {
      const r = await api.createTag(name)
      if (r.success && r.tag) {
        state.tags.push(r.tag)
        if (!state.form.tag_ids.includes(r.tag.id)) state.form.tag_ids.push(r.tag.id)
      } else { ElMessage.error(r.error || '创建标签失败') }
    } catch (e) { ElMessage.error('创建标签失败') }
  },

  async closeWindow() {
    if (!state.saving && await draft.allowClose()) {
      methods.resetForm()
      methods.hideWindow()
    }
  },

  hideWindow() {
    if ((window as any).pywebview) (window as any).pywebview.api.close_quick_add_window()
  },

  async handleEditorThemeChange(newTheme: string) {
    editorSettings.theme = newTheme
    await saveEditorSettings()
  },
}
</script>

<style scoped>
@import './home/trigger-form.css';

.quick-add-container {
  --output-height: clamp(140px, 100vh - 318px, 680px);
  height: 100vh;
  display: flex;
  flex-direction: column;
  background: var(--bg-main);
  overflow: hidden;
}
.simple-view { background: var(--bg-card); }
.quick-add-header, .quick-add-footer {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 12px 16px;
  background: var(--bg-card);
  flex-shrink: 0;
}
.quick-add-header { border-bottom: 1px solid var(--divider); }
.title { display: flex; align-items: center; gap: 8px; font-size: 16px; font-weight: 600; }
.title i { color: var(--accent-hover); }
.quick-add-body { flex: 1; overflow-y: auto; padding: 12px; min-height: 0; }
.simple-view .quick-add-body { padding: 16px 18px; }
.quick-add-footer {
  flex-wrap: wrap;
  justify-content: flex-end;
  border-top: 1px solid var(--divider);
}
.quick-add-footer select.form-control {
  width: 130px;
  flex: 1;
  min-width: 86px;
  font-size: 13px;
  padding: 6px;
  height: 35px;
  border-radius: 7px;
}
.remember { display: flex; gap: 5px; align-items: center; color: var(--text-secondary); cursor: pointer; margin-right: 6px; }
.quick-add-footer button span { font: 12px "Segoe UI", sans-serif; }
.quick-add-footer button:disabled { color: var(--text-light); background: var(--bg-hover); }

.form-control { width: 100%; padding: 0.4rem; border: 1px solid var(--border); border-radius: 5px; font-size: 0.8rem; background: var(--bg-card); color: var(--text-main); outline: none; transition: border-color 0.15s; box-sizing: border-box; }
.form-control:focus { border-color: var(--primary); box-shadow: 0 0 0 2px var(--focus-ring); }
textarea.form-control { resize: vertical; font-family: Consolas, monospace; }
.form-control-sm { padding: 0.25rem 0.4rem; border: 1px solid var(--border); border-radius: 5px; font-size: 0.75rem; background: var(--bg-card); color: var(--text-main); outline: none; }
.form-control-sm:focus { border-color: var(--primary); }

.multi-list { display: flex; flex-direction: column; gap: 0.3rem; }
.multi-item { display: flex; gap: 0.3rem; align-items: center; }

.var-card { border: 1px solid var(--border); border-radius: 5px; margin-bottom: 0.3rem; overflow: hidden; }
.var-card-header { display: flex; gap: 0.3rem; padding: 0.3rem; background: var(--bg-main); align-items: center; border-bottom: 1px solid var(--border); }
.var-card-body { padding: 0.3rem; }
.var-row { display: flex; gap: 0.4rem; align-items: center; margin-top: 0.3rem; flex-wrap: wrap; }

.btn-add { display: inline-flex; align-items: center; gap: 0.2rem; padding: 0.2rem 0.4rem; border-radius: 4px; border: 1px dashed var(--border); background: transparent; color: var(--text-secondary); font-size: 0.7rem; cursor: pointer; }
.btn-add:hover { border-color: var(--primary); color: var(--primary); }
.btn-icon-rm { width: 20px; height: 20px; display: flex; align-items: center; justify-content: center; border: none; background: transparent; color: var(--text-light); cursor: pointer; border-radius: 3px; font-size: 0.6rem; }
.btn-icon-rm:hover { background: var(--danger-light); color: var(--danger); }

.chk-inline { display: inline-flex; align-items: center; gap: 0.25rem; font-size: 0.75rem; color: var(--text-secondary); cursor: pointer; }
.empty-hint { text-align: center; padding: 0.5rem; color: var(--text-light); font-size: 0.75rem; }
.form-hint { font-size: 0.75rem; color: var(--text-light); display: flex; align-items: center; gap: 0.3rem; }

.btn-sm {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 7px;
  padding: 0 12px;
  height: 35px;
  border-radius: 7px;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  border: none;
}
.btn-sm.btn-primary { background: var(--accent); color: var(--accent-ink); }
.btn-sm.btn-primary:hover:not(:disabled) { background: var(--accent-hover); }
.btn-sm.btn-primary:disabled { cursor: not-allowed; }
.btn-sm.btn-outline { background: transparent; border: 1px solid var(--border); color: var(--text-secondary); }
.btn-sm.btn-outline:hover { border-color: var(--primary); color: var(--primary); }

@media (max-width: 450px) {
  .quick-add-footer button span { display: none; }
}
</style>
