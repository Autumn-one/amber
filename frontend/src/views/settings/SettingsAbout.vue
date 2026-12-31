<template>
  <div class="settings-section">
    <h2 class="section-title">关于</h2>

    <div class="about-section">
      <div class="app-info">
        <div class="app-logo">
          <img class="app-logo-image" src="/amber-mark.png" alt="">
        </div>
        <h3 class="app-name">Amber</h3>
        <p class="app-version">版本 {{ appInfo.version }}</p>
        <p class="app-desc">一个现代化的 Espanso 图形界面管理工具</p>
      </div>

      <div class="info-grid">
        <div class="info-item">
          <div class="info-label">构建</div>
          <div class="info-value">{{ appInfo.commit }}</div>
        </div>
        <div class="info-item">
          <div class="info-label">运行环境</div>
          <div class="info-value">{{ appInfo.os }} · {{ appInfo.architecture }}</div>
        </div>
        <div class="info-item">
          <div class="info-label">许可证</div>
          <div class="info-value">{{ appInfo.license || '尚未声明' }}</div>
        </div>
      </div>

      <section class="update-section">
        <div class="update-header">
          <div>
            <h3 class="update-title">软件更新</h3>
            <span class="update-status" :class="`stage-${updateStatus.stage || 'idle'}`">
              {{ updateStageLabel(updateStatus.stage) }}
            </span>
          </div>
          <button
            class="btn btn-outline"
            :disabled="updateBusy || updateStatus.stage === 'checking'"
            title="检查更新"
            @click="checkForUpdates"
          >
            <i :class="['fas', updateBusy || updateStatus.stage === 'checking' ? 'fa-spinner fa-spin' : 'fa-sync-alt']"></i>
            检查更新
          </button>
        </div>

        <div class="update-facts">
          <div><span>当前版本</span><strong>{{ appInfo.version }}</strong></div>
          <div><span>更新频道</span><strong>{{ updateStatus.channel || '未配置' }}</strong></div>
          <div><span>最新版本</span><strong>{{ updateStatus.latest?.version || '—' }}</strong></div>
          <div><span>上次检查</span><strong>{{ formatCheckedAt(updateStatus.last_checked_at) }}</strong></div>
        </div>

        <div v-if="updateStatus.error || updateStatus.check_error" class="update-error">
          <i class="fas fa-circle-exclamation"></i>
          {{ updateStatus.error || updateStatus.check_error }}
        </div>

        <div
          v-if="['downloading', 'verifying', 'ready', 'installing'].includes(updateStatus.stage || '')"
          class="update-progress"
        >
          <el-progress :percentage="Math.max(0, Math.min(100, updateStatus.progress || 0))" />
          <div class="update-progress-meta">
            <span>{{ updateStatus.message }}</span>
            <span v-if="updateStatus.total">
              {{ formatUpdateBytes(updateStatus.downloaded) }} / {{ formatUpdateBytes(updateStatus.total) }}
            </span>
          </div>
        </div>

        <div v-if="updateStatus.update_available" class="update-actions">
          <button
            v-if="!['downloading', 'verifying', 'ready', 'installing'].includes(updateStatus.stage || '')"
            class="btn btn-primary"
            :disabled="updateBusy"
            @click="downloadUpdate"
          >
            <i class="fas fa-download"></i>
            下载 {{ updateStatus.latest?.version }}
          </button>
          <button
            v-if="updateStatus.stage === 'ready'"
            class="btn btn-primary"
            :disabled="updateBusy"
            @click="installUpdate"
          >
            <i class="fas fa-rotate"></i>
            安装并重启
          </button>
        </div>
      </section>

      <CommunityLinks />

      <div class="about-links">
        <button v-if="appInfo.repository_url" class="btn btn-outline" @click="openGithub">
          <i class="fab fa-github"></i>
          GitHub
        </button>
        <button class="btn btn-outline" @click="openDocs">
          <i class="fas fa-book"></i>
          文档
        </button>
        <button class="btn btn-outline" @click="openAppLogs">
          <i class="fas fa-file-alt"></i>
          应用日志
        </button>
        <button class="btn btn-outline" @click="exportDiagnostics">
          <i class="fas fa-download"></i>
          导出诊断
        </button>
        <button class="btn btn-outline" @click="openThirdPartyNotices">
          <i class="fas fa-scale-balanced"></i>
          第三方声明
        </button>
        <button v-if="isDev" class="btn btn-outline" @click="openDevTools">
          <i class="fas fa-bug"></i>
          开发者工具
        </button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { api, waitForApi, type AmberUpdateStatus } from '../../utils/api'
import { ElMessage } from 'element-plus'
import { formatUpdateBytes, updateStageLabel } from '../../utils/updateUi'
import { waitForManualUpdateCheck } from '../../utils/manualUpdateCheck'
import CommunityLinks from '../../components/CommunityLinks.vue'
import './settings-shared.css'

const isDev = ref(false)
const appInfo = reactive({
  version: 'unknown', commit: 'unknown', os: 'Windows', architecture: '',
  repository_url: '', license: '',
})
const updateStatus = reactive<AmberUpdateStatus>({ success: true, stage: 'idle' })
const updateBusy = ref(false)
const ACTIVE_UPDATE_STAGES = new Set(['downloading', 'verifying', 'ready', 'installing'])
let disposed = false

function formatCheckedAt(value?: string): string {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN')
}

async function readUpdateStatus(): Promise<AmberUpdateStatus> {
  const status = await api.getAppUpdateStatus()
  if (status.success) Object.assign(updateStatus, status)
  return status
}

async function refreshUpdateStatus() {
  try { await readUpdateStatus() } catch {}
}

async function checkForUpdates() {
  const previousCheckedAt = updateStatus.last_checked_at
  updateBusy.value = true
  try {
    const result = await api.checkAppUpdate()
    if (!result.success) {
      ElMessage.error(result.error || '无法检查更新')
      return
    }
    if (!ACTIVE_UPDATE_STAGES.has(updateStatus.stage || '')) {
      Object.assign(updateStatus, {
        stage: 'checking', message: '正在检查更新', error: '', check_error: '',
      })
    }

    const status = await waitForManualUpdateCheck({
      previousCheckedAt,
      readStatus: readUpdateStatus,
      isCancelled: () => disposed,
    })
    if (!status || disposed) return

    if (status.stage === 'error' || status.check_error) {
      ElMessage.error(status.check_error || status.error || '检查更新失败')
    } else if (status.update_available && status.latest?.version) {
      ElMessage.success(`发现新版本 ${status.latest.version}`)
    } else {
      ElMessage.success(status.message || '已是最新版本')
    }
  } catch (error) {
    if (disposed) return
    await refreshUpdateStatus()
    const message = error instanceof Error ? error.message : '无法检查更新'
    if (updateStatus.stage === 'checking') {
      Object.assign(updateStatus, {
        stage: 'error', message: '检查更新失败', error: message, check_error: message,
      })
    }
    ElMessage.error(message)
  } finally {
    updateBusy.value = false
  }
}

async function downloadUpdate() {
  updateBusy.value = true
  try {
    const result = await api.startAppUpdateDownload()
    if (!result.success) ElMessage.error(result.error || '无法下载更新')
    await refreshUpdateStatus()
  } catch {
    ElMessage.error('无法下载更新')
  } finally {
    updateBusy.value = false
  }
}

async function installUpdate() {
  updateBusy.value = true
  try {
    const shown = await api.showAppUpdateWindow()
    if (!shown.success) {
      ElMessage.error(shown.error || '无法显示更新进度')
      return
    }
    const result = await api.installAppUpdate()
    if (result.success) ElMessage.success(result.message || '更新安装程序已启动')
    else ElMessage.error(result.error || '无法安装更新')
  } catch {
    ElMessage.error('无法安装更新')
  } finally {
    updateBusy.value = false
  }
}

function openGithub() {
  if (appInfo.repository_url) window.open(appInfo.repository_url, '_blank')
}

function openDocs() {
  window.open('https://espanso.org/docs/', '_blank')
}

async function openAppLogs() {
  try {
    const result = await api.openAppLogDirectory()
    if (!result.success) ElMessage.error(result.error || '打开日志目录失败')
  } catch {
    ElMessage.error('打开日志目录失败')
  }
}

async function exportDiagnostics() {
  try {
    const result = await api.exportAppDiagnostics()
    if (result.success) ElMessage.success(result.message || '诊断信息已导出')
    else if (result.error !== '已取消') ElMessage.error(result.error || '导出失败')
  } catch {
    ElMessage.error('导出失败')
  }
}

async function openThirdPartyNotices() {
  try {
    const result = await api.openThirdPartyNotices()
    if (!result.success) ElMessage.error(result.error || '打开第三方声明失败')
  } catch {
    ElMessage.error('打开第三方声明失败')
  }
}

async function openDevTools() {
  try {
    const result = await api.openDevTools()
    if (!result.success) {
      console.warn('打开开发者工具失败:', result.error)
    }
  } catch (e) {
    console.warn('打开开发者工具失败:', e)
  }
}

onMounted(async () => {
  disposed = false
  try { await waitForApi() } catch {}
  try {
    const info = await api.getAppInfo()
    if (info.success) Object.assign(appInfo, info)
  } catch {}
  try {
    const devRes = await api.isDevMode()
    isDev.value = !!devRes.dev
  } catch {
    isDev.value = false
  }
  await refreshUpdateStatus()
})

onBeforeUnmount(() => {
  disposed = true
})
</script>

<style scoped>
.about-section {
  display: flex;
  flex-direction: column;
  gap: 2rem;
}

.app-info {
  text-align: center;
  padding: 2rem;
}

.app-logo {
  margin-bottom: 1rem;
}

.app-logo-image {
  display: block;
  width: 96px;
  height: 96px;
  object-fit: contain;
  margin: 0 auto;
}

.app-name {
  font-size: 1.5rem;
  font-weight: 600;
  color: var(--text-main);
  margin-bottom: 0.5rem;
}

.app-version {
  font-size: 0.875rem;
  color: var(--text-secondary);
  margin-bottom: 1rem;
}

.app-desc {
  font-size: 0.938rem;
  color: var(--text-secondary);
  max-width: 400px;
  margin: 0 auto;
}

.info-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: 1rem;
}

.info-item {
  padding: 1rem;
  background-color: var(--bg-main);
  border-radius: 8px;
  border: 1px solid var(--border);
}

.info-label {
  font-size: 0.813rem;
  color: var(--text-secondary);
  margin-bottom: 0.5rem;
}

.info-value {
  font-size: 0.938rem;
  font-weight: 500;
  color: var(--text-main);
}

.update-section {
  padding: 1.25rem 0;
  border-top: 1px solid var(--border);
  border-bottom: 1px solid var(--border);
}

.update-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
  margin-bottom: 1rem;
}

.update-title {
  display: inline-block;
  margin: 0 0.6rem 0 0;
  font-size: 1rem;
  color: var(--text-main);
}

.update-status {
  display: inline-block;
  padding: 0.15rem 0.45rem;
  border-radius: 4px;
  background: var(--bg-hover);
  color: var(--text-secondary);
  font-size: 0.75rem;
}

.update-status.stage-available,
.update-status.stage-ready { background: var(--success-light); color: var(--success); }
.update-status.stage-error { background: var(--danger-light); color: var(--danger); }
.update-status.stage-downloading,
.update-status.stage-verifying,
.update-status.stage-installing { background: var(--info-light); color: var(--info); }

.update-facts {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 1rem;
}

.update-facts div {
  min-width: 0;
}

.update-facts span,
.update-facts strong {
  display: block;
}

.update-facts span {
  margin-bottom: 0.25rem;
  color: var(--text-secondary);
  font-size: 0.75rem;
}

.update-facts strong {
  overflow-wrap: anywhere;
  color: var(--text-main);
  font-size: 0.85rem;
  font-weight: 600;
}

.update-error {
  margin-top: 0.85rem;
  padding: 0.6rem 0.75rem;
  border-left: 3px solid var(--danger);
  background: var(--danger-light);
  color: var(--danger);
  font-size: 0.8rem;
}

.update-progress,
.update-actions {
  margin-top: 1rem;
}

.update-progress-meta {
  display: flex;
  justify-content: space-between;
  gap: 1rem;
  margin-top: 0.35rem;
  color: var(--text-secondary);
  font-size: 0.75rem;
}

.update-actions {
  display: flex;
  justify-content: flex-end;
}

@media (max-width: 900px) {
  .update-facts { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}

.about-links {
  display: flex;
  justify-content: center;
  gap: 1rem;
  flex-wrap: wrap;
}
</style>
