<template>
  <main class="update-window" aria-live="polite">
    <header class="update-header">
      <img class="update-logo" src="/amber-mark.png" alt="">
      <div class="update-heading">
        <h1>Amber 更新</h1>
        <p>{{ versionSummary }}</p>
      </div>
      <span class="stage-label" :class="`stage-${status.stage || 'idle'}`">
        {{ updateStageLabel(status.stage) }}
      </span>
    </header>

    <section class="status-section">
      <div class="status-line">
        <span class="status-icon" :class="`stage-${status.stage || 'idle'}`">
          <i :class="stageIcon" aria-hidden="true"></i>
        </span>
        <div class="status-copy">
          <strong>{{ statusTitle }}</strong>
          <span>{{ statusDetail }}</span>
        </div>
        <span class="progress-value">{{ percentage }}%</span>
      </div>

      <el-progress
        class="update-progress"
        :percentage="percentage"
        :show-text="false"
        :stroke-width="10"
        :status="status.stage === 'error' ? 'exception' : status.stage === 'ready' ? 'success' : undefined"
      />

      <div class="transfer-meta">
        <span>{{ transferred }}</span>
        <span>{{ totalSize }}</span>
      </div>
    </section>

    <section v-if="visibleError" class="error-section" role="alert">
      <i class="fas fa-circle-exclamation" aria-hidden="true"></i>
      <span>{{ visibleError }}</span>
      <button class="retry-button" :disabled="retrying" @click="retryUpdate">
        <i :class="['fas', retrying ? 'fa-spinner fa-spin' : 'fa-rotate-right']" aria-hidden="true"></i>
        {{ retrying ? '正在重试' : '重试更新' }}
      </button>
    </section>

    <footer class="update-footer">
      <span><i class="fas fa-shield-halved" aria-hidden="true"></i> SHA-256 安全校验</span>
      <span>{{ status.channel ? `${status.channel} 频道` : '更新频道' }}</span>
    </footer>
  </main>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { api, waitForApi, type AmberUpdateStatus } from '../utils/api'
import { formatUpdateBytes, updateStageLabel } from '../utils/updateUi'

const POLL_INTERVAL_MS = 350
const status = reactive<AmberUpdateStatus>({ success: true, stage: 'idle', progress: 0 })
const retrying = ref(false)
const localError = ref('')
let pollTimer: number | undefined
let refreshPromise: Promise<void> | undefined

const percentage = computed(() => Math.max(0, Math.min(100, Math.round(status.progress || 0))))
const versionSummary = computed(() => {
  const current = status.current_version || '当前版本'
  const latest = status.latest?.version || '最新版本'
  return `${current}  →  ${latest}`
})
const visibleError = computed(() => localError.value || status.error || '')
const transferred = computed(() => status.total
  ? `已下载 ${formatUpdateBytes(status.downloaded)}`
  : status.message || '正在准备')
const totalSize = computed(() => status.total
  ? `共 ${formatUpdateBytes(status.total)}`
  : '')
const statusTitle = computed(() => status.message || updateStageLabel(status.stage))
const statusDetail = computed(() => {
  if (visibleError.value) return '更新未能继续'
  if (status.stage === 'verifying') return '正在确认安装包完整性'
  if (status.stage === 'ready') return '安装包已通过校验'
  if (status.stage === 'installing') return '安装进度将在安装程序窗口中继续显示'
  if (status.stage === 'downloading') return '正在获取新版本安装包'
  return '正在读取更新状态'
})
const stageIcon = computed(() => {
  if (status.stage === 'error') return 'fas fa-triangle-exclamation'
  if (status.stage === 'ready') return 'fas fa-circle-check'
  if (status.stage === 'installing') return 'fas fa-rotate fa-spin'
  if (status.stage === 'verifying') return 'fas fa-shield-halved'
  return 'fas fa-download'
})

function refreshStatus(): Promise<void> {
  if (refreshPromise) return refreshPromise
  refreshPromise = (async () => {
    try {
      const result = await api.getAppUpdateStatus()
      if (result.success) {
        Object.assign(status, result)
        if (result.stage !== 'error') localError.value = ''
      }
    } catch (error) {
      localError.value = error instanceof Error ? error.message : '无法读取更新状态'
    } finally {
      refreshPromise = undefined
    }
  })()
  return refreshPromise
}

function startPolling() {
  if (pollTimer !== undefined) return
  void refreshStatus()
  pollTimer = window.setInterval(() => void refreshStatus(), POLL_INTERVAL_MS)
}

function stopPolling() {
  if (pollTimer !== undefined) window.clearInterval(pollTimer)
  pollTimer = undefined
}

function syncPollingWithVisibility() {
  if (document.visibilityState === 'visible') startPolling()
  else stopPolling()
}

async function retryUpdate() {
  retrying.value = true
  localError.value = ''
  try {
    const result = await api.startAppUpdateDownload()
    if (!result.success) localError.value = result.error || '无法重试更新'
    await refreshStatus()
  } catch (error) {
    localError.value = error instanceof Error ? error.message : '无法重试更新'
  } finally {
    retrying.value = false
  }
}

onMounted(async () => {
  try { await waitForApi(5000) } catch {}
  document.addEventListener('visibilitychange', syncPollingWithVisibility)
  syncPollingWithVisibility()
})

onBeforeUnmount(() => {
  document.removeEventListener('visibilitychange', syncPollingWithVisibility)
  stopPolling()
})
</script>

<style scoped>
.update-window {
  min-height: 100vh;
  padding: 28px 30px 20px;
  display: flex;
  flex-direction: column;
  background: var(--bg-card);
  color: var(--text-main);
  overflow: hidden;
}

.update-header {
  display: grid;
  grid-template-columns: 44px minmax(0, 1fr) auto;
  align-items: center;
  gap: 13px;
  padding-bottom: 20px;
  border-bottom: 1px solid var(--border);
}

.update-logo {
  width: 44px;
  height: 44px;
  object-fit: contain;
}

.update-heading {
  min-width: 0;
}

.update-heading h1 {
  margin: 0 0 4px;
  font-size: 17px;
  line-height: 1.25;
  font-weight: 650;
  letter-spacing: 0;
}

.update-heading p {
  margin: 0;
  color: var(--text-secondary);
  font-size: 12px;
  line-height: 1.4;
  overflow-wrap: anywhere;
}

.stage-label {
  padding: 4px 8px;
  border-radius: 4px;
  background: var(--bg-hover);
  color: var(--text-secondary);
  font-size: 12px;
  white-space: nowrap;
}

.stage-label.stage-downloading,
.stage-label.stage-verifying,
.stage-label.stage-installing {
  background: var(--warning-light);
  color: #92400e;
}

.stage-label.stage-ready {
  background: var(--success-light);
  color: var(--success);
}

.stage-label.stage-error {
  background: var(--danger-light);
  color: var(--danger);
}

.status-section {
  padding: 25px 0 20px;
}

.status-line {
  display: grid;
  grid-template-columns: 34px minmax(0, 1fr) 48px;
  align-items: center;
  gap: 11px;
  margin-bottom: 18px;
}

.status-icon {
  width: 34px;
  height: 34px;
  display: grid;
  place-items: center;
  border-radius: 6px;
  background: var(--warning-light);
  color: #92400e;
  font-size: 14px;
}

.status-icon.stage-ready {
  background: var(--success-light);
  color: var(--success);
}

.status-icon.stage-error {
  background: var(--danger-light);
  color: var(--danger);
}

.status-copy {
  min-width: 0;
}

.status-copy strong,
.status-copy span {
  display: block;
  overflow-wrap: anywhere;
}

.status-copy strong {
  margin-bottom: 3px;
  font-size: 13px;
  font-weight: 650;
}

.status-copy span {
  color: var(--text-secondary);
  font-size: 12px;
}

.progress-value {
  color: var(--text-main);
  font-size: 16px;
  font-variant-numeric: tabular-nums;
  text-align: right;
}

.update-progress {
  width: 100%;
}

.update-progress :deep(.el-progress-bar__outer) {
  background: var(--bg-hover);
}

.update-progress :deep(.el-progress-bar__inner) {
  background: #d97706;
}

.transfer-meta {
  min-height: 18px;
  margin-top: 8px;
  display: flex;
  justify-content: space-between;
  gap: 16px;
  color: var(--text-light);
  font-size: 11px;
  font-variant-numeric: tabular-nums;
}

.error-section {
  min-height: 50px;
  padding: 9px 10px;
  display: grid;
  grid-template-columns: 18px minmax(0, 1fr) auto;
  align-items: center;
  gap: 8px;
  border: 1px solid color-mix(in srgb, var(--danger) 28%, transparent);
  border-radius: 6px;
  background: var(--danger-light);
  color: var(--danger);
  font-size: 12px;
}

.retry-button {
  height: 30px;
  padding: 0 10px;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  border: 1px solid currentColor;
  border-radius: 5px;
  background: transparent;
  color: inherit;
  cursor: pointer;
  font: inherit;
}

.retry-button:disabled {
  cursor: default;
  opacity: 0.65;
}

.update-footer {
  margin-top: auto;
  padding-top: 14px;
  display: flex;
  justify-content: space-between;
  gap: 16px;
  border-top: 1px solid var(--border);
  color: var(--text-light);
  font-size: 11px;
}

.update-footer i {
  margin-right: 5px;
  color: var(--success);
}

:global([data-theme="dark"]) .stage-label.stage-downloading,
:global([data-theme="dark"]) .stage-label.stage-verifying,
:global([data-theme="dark"]) .stage-label.stage-installing,
:global([data-theme="dark"]) .status-icon {
  color: var(--warning);
}

@media (max-width: 500px) {
  .update-window { padding: 22px 22px 16px; }
  .stage-label { display: none; }
  .update-header { grid-template-columns: 44px minmax(0, 1fr); }
}
</style>
