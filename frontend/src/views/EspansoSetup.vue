<template>
  <div class="setup-container">
    <div class="setup-card">
      <div class="setup-header">
        <div class="logo">
          <img class="logo-image" src="/amber-mark.png" alt="">
        </div>
        <h1 class="title">欢迎使用 Amber</h1>
        <p class="subtitle">智能文本替换工具</p>
      </div>

      <!-- 检测中 -->
      <div v-if="state.stage === 'checking'" class="setup-section">
        <div class="spinner"><i class="fas fa-spinner fa-spin"></i></div>
        <p class="status-text">{{ state.message || '正在检测系统环境...' }}</p>
      </div>

      <!-- 已安装，就绪 -->
      <div v-else-if="state.stage === 'ready'" class="setup-section">
        <div class="status-icon success"><i class="fas fa-check-circle"></i></div>
        <h2>一切就绪</h2>
        <p class="status-text" v-if="!state.running">核心服务未运行，正在启动...</p>
        <div class="action-buttons">
          <button class="btn btn-primary btn-lg" @click="goToHome">
            <i class="fas fa-arrow-right"></i> 开始使用
          </button>
        </div>
      </div>

      <!-- 未安装，需要安装 -->
      <div v-else-if="state.stage === 'need_install'" class="setup-section">
        <div class="status-icon info"><i class="fas fa-download"></i></div>
        <h2>需要安装核心组件</h2>
        <p class="status-text">
          Amber 的文本替换功能需要安装核心引擎才能正常工作。<br>
          安装过程约需 1-2 分钟。
        </p>
        <div class="action-buttons">
          <button class="btn btn-primary btn-lg" :disabled="state.installStarting" @click="startInstall">
            <i :class="state.installStarting ? 'fas fa-spinner fa-spin' : 'fas fa-download'"></i> 一键安装
          </button>
        </div>
      </div>

      <!-- 安装进行中 -->
      <div v-else-if="state.stage === 'installing'" class="setup-section">
        <div class="progress-section">
          <div class="progress-bar">
            <div class="progress-fill" :style="{ width: state.progress + '%' }"></div>
          </div>
          <p class="progress-text">{{ state.message || '安装中...' }}</p>
          <p class="progress-pct">{{ state.progress }}%</p>
        </div>
      </div>

      <!-- 安装完成 -->
      <div v-else-if="state.stage === 'done'" class="setup-section">
        <div class="status-icon success"><i class="fas fa-check-circle"></i></div>
        <h2>安装完成</h2>
        <p class="status-text">核心组件已安装并启动，正在进入主页...</p>
        <div class="action-buttons">
          <button class="btn btn-primary btn-lg" @click="goToHome">
            <i class="fas fa-arrow-right"></i> 开始使用
          </button>
        </div>
      </div>

      <!-- 安装失败 -->
      <div v-else-if="state.stage === 'error'" class="setup-section">
        <div class="status-icon error"><i class="fas fa-times-circle"></i></div>
        <h2>安装遇到问题</h2>
        <p class="status-text error-text">{{ state.error }}</p>
        <div class="action-buttons">
          <button class="btn btn-outline" @click="checkEngine">
            <i class="fas fa-sync"></i> 重新检测
          </button>
          <button class="btn btn-primary" @click="startInstall">
            <i class="fas fa-redo"></i> 重试安装
          </button>
        </div>
      </div>

      <CommunityLinks compact />
    </div>
  </div>
</template>

<script setup lang="ts">
import { reactive, onMounted, onUnmounted } from 'vue'
import { useRouter } from 'vue-router'
import { api, waitForApi } from '../utils/api'
import CommunityLinks from '../components/CommunityLinks.vue'

const router = useRouter()
let pollTimer: ReturnType<typeof setInterval> | null = null
let redirectTimer: ReturnType<typeof setTimeout> | null = null

const state = reactive({
  stage: 'checking' as 'checking' | 'ready' | 'need_install' | 'installing' | 'done' | 'error',
  progress: 0,
  message: '',
  error: '',
  running: false,
  installStarting: false,
})

const delay = (ms: number) => new Promise(resolve => setTimeout(resolve, ms))

function errorMessage(error: any, fallback: string): string {
  const message = error?.message || ''
  return message === 'pywebview API timeout' ? '应用接口未就绪，请重启 Amber' : (message || fallback)
}

async function waitUntilRunning(attempts = 12): Promise<boolean> {
  for (let attempt = 0; attempt < attempts; attempt++) {
    await delay(500)
    const check = await api.checkCoreEngine()
    if (check.success && (check.running || check.running_str === 'yes')) return true
  }
  return false
}

async function checkEngine() {
  state.stage = 'checking'
  state.message = '正在检测系统环境...'
  state.error = ''
  try {
    await waitForApi()
    const result = await api.checkCoreEngine()
    if (!result.success) throw new Error(result.error || '核心组件检测失败')
    if (result.installed || result.installed_str === 'yes') {
      state.running = result.running || result.running_str === 'yes'
      if (!state.running) {
        state.message = '核心组件已安装，正在启动服务...'
        const started = await api.startCoreEngine()
        if (!started.success || !await waitUntilRunning()) {
          throw new Error(started.error || '核心服务启动失败')
        }
        state.running = true
      }
      state.stage = 'ready'
    } else {
      state.stage = 'need_install'
    }
  } catch (error: any) {
    state.stage = 'error'
    state.error = errorMessage(error, '无法检测核心组件状态')
  }
}

async function startInstall() {
  if (state.installStarting) return
  state.installStarting = true
  state.stage = 'installing'
  state.progress = 0
  state.message = '准备安装...'
  state.error = ''

  try {
    const result = await api.startCoreInstall()
    if (!result.success) throw new Error(result.error || '启动安装失败')
    // 开始轮询进度
    startPolling()
  } catch (error: any) {
    state.stage = 'error'
    state.error = errorMessage(error, '启动安装失败')
  } finally {
    state.installStarting = false
  }
}

function startPolling() {
  if (pollTimer) clearInterval(pollTimer)
  pollTimer = setInterval(async () => {
    try {
      const result = await api.getInstallProgress()
      if (!result.success) throw new Error(result.error || '读取安装进度失败')
      state.progress = result.progress || 0
      state.message = result.message || ''

      if (result.stage === 'done') {
        stopPolling()
        state.stage = 'done'
        scheduleHomeRedirect()
      } else if (result.stage === 'error') {
        stopPolling()
        state.stage = 'error'
        state.error = result.error || '安装失败'
      }
    } catch (error: any) {
      stopPolling()
      state.stage = 'error'
      state.error = errorMessage(error, '读取安装进度失败')
    }
  }, 1000)
}

function stopPolling() {
  if (pollTimer) {
    clearInterval(pollTimer)
    pollTimer = null
  }
}

function goToHome() {
  if (redirectTimer) clearTimeout(redirectTimer)
  redirectTimer = null
  router.replace('/')
}

function scheduleHomeRedirect() {
  if (redirectTimer) clearTimeout(redirectTimer)
  redirectTimer = setTimeout(goToHome, 1000)
}

onMounted(() => { checkEngine() })
onUnmounted(() => {
  stopPolling()
  if (redirectTimer) clearTimeout(redirectTimer)
})
</script>

<style scoped>
.setup-container {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(135deg, #f8fafc 0%, #e2e8f0 100%);
  padding: 2rem;
}
.setup-card {
  background: white;
  border-radius: 20px;
  box-shadow: 0 8px 32px rgba(0,0,0,0.08);
  padding: 3rem 2.5rem;
  max-width: 480px;
  width: 100%;
  text-align: center;
}
.setup-header { margin-bottom: 2rem; }
.logo {
  width: 88px; height: 88px;
  display: flex; align-items: center; justify-content: center;
  margin: 0 auto 1.25rem;
}
.logo-image { display: block; width: 100%; height: 100%; object-fit: contain; }
.title { font-size: 1.75rem; font-weight: 700; color: #1e293b; margin: 0 0 0.35rem; }
.subtitle { color: #64748b; margin: 0; font-size: 0.95rem; }
.setup-section { padding: 1rem 0; }
.spinner { margin-bottom: 1rem; }
.spinner i { font-size: 2rem; color: #6366f1; }
.status-text { color: #64748b; font-size: 0.9rem; line-height: 1.6; margin: 0.5rem 0 1.5rem; }
.error-text { color: #ef4444; }
.status-icon {
  width: 72px; height: 72px; border-radius: 50%;
  display: flex; align-items: center; justify-content: center;
  margin: 0 auto 1rem;
}
.status-icon i { font-size: 2.25rem; }
.status-icon.success { background: #dcfce7; color: #16a34a; }
.status-icon.info { background: #dbeafe; color: #2563eb; }
.status-icon.error { background: #fee2e2; color: #dc2626; }
h2 { font-size: 1.25rem; font-weight: 600; color: #1e293b; margin: 0 0 0.5rem; }
.progress-section { padding: 1rem 0; }
.progress-bar {
  height: 8px; background: #e2e8f0; border-radius: 4px;
  overflow: hidden; margin-bottom: 1rem;
}
.progress-fill {
  height: 100%; background: linear-gradient(90deg, #6366f1, #8b5cf6);
  border-radius: 4px; transition: width 0.3s;
}
.progress-text { color: #64748b; font-size: 0.85rem; margin: 0; }
.progress-pct { color: #6366f1; font-weight: 600; font-size: 1.1rem; margin: 0.5rem 0 0; }
.action-buttons { display: flex; gap: 0.75rem; justify-content: center; flex-wrap: wrap; }
.btn {
  display: inline-flex; align-items: center; gap: 0.5rem;
  padding: 0.75rem 1.5rem; border-radius: 10px;
  font-size: 0.9rem; font-weight: 500; cursor: pointer;
  transition: all 0.2s; border: none;
}
.btn:disabled { opacity: 0.55; cursor: not-allowed; transform: none; box-shadow: none; }
.btn-lg { padding: 0.9rem 2rem; font-size: 1rem; }
.btn-primary { background: #6366f1; color: white; }
.btn-primary:hover { background: #4f46e5; transform: translateY(-1px); box-shadow: 0 4px 12px rgba(99,102,241,0.3); }
.btn-outline { background: transparent; border: 1px solid #d1d5db; color: #64748b; }
.btn-outline:hover { border-color: #6366f1; color: #6366f1; }
@media (max-height: 650px) {
  .setup-container { padding: 1rem; }
  .setup-card { padding: 1.5rem 2rem; }
  .setup-header { margin-bottom: 1rem; }
  .logo { width: 68px; height: 68px; margin-bottom: 0.75rem; }
}
</style>
