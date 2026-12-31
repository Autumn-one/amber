<template>
  <div class="settings-section announcement-section">
    <div class="announcement-header">
      <h2 class="section-title announcement-title">
        <i class="fas fa-bullhorn"></i> 公告
      </h2>
      <button
        class="announcement-refresh"
        :class="{ loading: refreshing }"
        :disabled="refreshing"
        title="手动刷新公告"
        @click="onRefresh"
      >
        <i class="fas fa-rotate-right"></i>
        <span>{{ refreshing ? '刷新中' : '刷新' }}</span>
      </button>
    </div>

    <div v-if="fetchedAtText" class="announcement-meta">
      <i class="far fa-clock"></i>
      更新于 {{ fetchedAtText }}
      <template v-if="source"> · 来源 {{ source }}</template>
    </div>

    <div v-if="loading && !content" class="announcement-placeholder">
      <i class="fas fa-spinner fa-spin"></i>
      <span>正在加载公告…</span>
    </div>

    <div v-else-if="error && !content" class="announcement-placeholder announcement-error">
      <i class="fas fa-cloud-download-alt"></i>
      <span>公告加载失败：{{ error }}</span>
      <button class="btn btn-primary announcement-retry" @click="onRefresh">
        <i class="fas fa-rotate-right"></i> 重试
      </button>
    </div>

    <div v-else-if="!content" class="announcement-placeholder">
      <i class="far fa-bell-slash"></i>
      <span>暂无公告</span>
    </div>

    <template v-else>
      <div v-if="error" class="announcement-stale">
        <i class="fas fa-exclamation-triangle"></i> 本次刷新失败，显示的是上次成功获取的内容
      </div>
      <div class="announcement-body" v-html="renderedHtml" @click="onBodyClick"></div>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { api, waitForApi, type AmberAnnouncement } from '../../utils/api'
import { ANNOUNCEMENT_CHANGED_EVENT } from '../../utils/announcement'
import { renderMarkdown } from '../../utils/markdownRenderer'
import './settings-shared.css'

const content = ref('')
const source = ref('')
const fetchedAt = ref('')
const error = ref('')
const loading = ref(true)
const refreshing = ref(false)

const renderedHtml = computed(() => (content.value ? renderMarkdown(content.value) : ''))

const fetchedAtText = computed(() => formatFetchedAt(fetchedAt.value))

function applyStatus(status: AmberAnnouncement) {
  content.value = status.content ?? ''
  source.value = status.source ?? ''
  fetchedAt.value = status.fetched_at ?? ''
  error.value = status.error ?? ''
}

function formatFetchedAt(iso: string): string {
  const time = new Date(iso).getTime()
  if (!Number.isFinite(time)) return ''
  const diffMs = Date.now() - time
  if (diffMs < 60_000) return '刚刚'
  if (diffMs < 3_600_000) return `${Math.floor(diffMs / 60_000)} 分钟前`
  if (diffMs < 86_400_000) return `${Math.floor(diffMs / 3_600_000)} 小时前`
  const d = new Date(time)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

async function loadInitial() {
  try {
    await waitForApi()
    applyStatus(await api.getAnnouncement())
  } catch {
    error.value = '公告服务暂不可用'
  } finally {
    loading.value = false
  }
}

async function onRefresh() {
  if (refreshing.value) return
  refreshing.value = true
  try {
    applyStatus(await api.refreshAnnouncement())
  } catch {
    error.value = '刷新失败，请稍后再试'
  } finally {
    refreshing.value = false
  }
}

async function onChanged() {
  try {
    applyStatus(await api.getAnnouncement())
  } catch {}
}

function onBodyClick(event: MouseEvent) {
  const anchor = (event.target as HTMLElement).closest('a')
  if (!anchor) return
  const href = anchor.getAttribute('href') || ''
  if (/^https?:\/\//i.test(href)) {
    event.preventDefault()
    api.openExternalUrl(href).catch(() => {})
  }
}

onMounted(() => {
  loadInitial()
  window.addEventListener(ANNOUNCEMENT_CHANGED_EVENT, onChanged)
})

onUnmounted(() => {
  window.removeEventListener(ANNOUNCEMENT_CHANGED_EVENT, onChanged)
})
</script>

<style scoped>
.announcement-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
  margin-bottom: 0.35rem;
  padding-bottom: 0.5rem;
  border-bottom: 2px solid var(--border);
}

.announcement-title {
  margin-bottom: 0;
  padding-bottom: 0;
  border-bottom: none;
}

.announcement-title i {
  color: var(--primary);
  margin-right: 0.25rem;
}

.announcement-refresh {
  display: inline-flex;
  align-items: center;
  gap: 0.45rem;
  padding: 0.45rem 1.1rem;
  border: none;
  border-radius: 999px;
  font-size: 0.85rem;
  font-weight: 500;
  color: var(--accent-ink);
  background: var(--accent);
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.18);
  cursor: pointer;
  transition: transform 0.15s ease, box-shadow 0.2s ease, opacity 0.2s ease;
  user-select: none;
}

.announcement-refresh:hover:not(:disabled) {
  transform: translateY(-1px);
  box-shadow: 0 4px 14px rgba(0, 0, 0, 0.24);
}

.announcement-refresh:active:not(:disabled) {
  transform: translateY(0) scale(0.97);
}

.announcement-refresh:disabled {
  opacity: 0.75;
  cursor: default;
}

.announcement-refresh.loading i {
  animation: announcement-spin 0.9s linear infinite;
}

@keyframes announcement-spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}

.announcement-meta {
  display: flex;
  align-items: center;
  gap: 0.4rem;
  font-size: 0.78rem;
  color: var(--text-light);
  margin-bottom: 0.9rem;
}

.announcement-placeholder {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 0.6rem;
  padding: 3.5rem 1rem;
  border: 1px dashed var(--border);
  border-radius: 12px;
  color: var(--text-secondary);
  font-size: 0.9rem;
  text-align: center;
}

.announcement-placeholder > i {
  font-size: 1.6rem;
  color: var(--text-light);
}

.announcement-error > i {
  color: var(--danger);
}

.announcement-retry {
  margin-top: 0.4rem;
  border-radius: 999px;
}

.announcement-stale {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  padding: 0.6rem 0.9rem;
  margin-bottom: 0.9rem;
  border-radius: 8px;
  background-color: var(--info-light);
  color: var(--info);
  font-size: 0.8rem;
}

.announcement-body {
  background-color: var(--bg-card);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 1.25rem 1.5rem;
  font-size: 0.9rem;
  line-height: 1.8;
  color: var(--text-main);
  overflow-x: hidden;
}

.announcement-body :deep(h1),
.announcement-body :deep(h2),
.announcement-body :deep(h3),
.announcement-body :deep(h4) {
  font-weight: 600;
  color: var(--text-main);
  line-height: 1.4;
  margin: 1.1rem 0 0.5rem;
}

.announcement-body :deep(h1) {
  font-size: 1.3rem;
  padding-bottom: 0.4rem;
  border-bottom: 1px solid var(--border);
}

.announcement-body :deep(h2) {
  font-size: 1.12rem;
  padding-bottom: 0.35rem;
  border-bottom: 1px solid var(--border);
}

.announcement-body :deep(h3) { font-size: 1rem; }
.announcement-body :deep(h4) { font-size: 0.92rem; }

.announcement-body :deep(h1:first-child),
.announcement-body :deep(h2:first-child),
.announcement-body :deep(h3:first-child),
.announcement-body :deep(p:first-child) {
  margin-top: 0;
}

.announcement-body :deep(p) { margin: 0.55rem 0; }

.announcement-body :deep(a) {
  color: var(--primary);
  text-decoration: none;
  border-bottom: 1px solid transparent;
  transition: border-color 0.15s ease;
}

.announcement-body :deep(a:hover) {
  border-bottom-color: var(--primary);
}

.announcement-body :deep(ul),
.announcement-body :deep(ol) {
  margin: 0.5rem 0 0.5rem 1.4rem;
  padding: 0;
}

.announcement-body :deep(li) {
  margin-bottom: 0.3rem;
  line-height: 1.7;
}

.announcement-body :deep(blockquote) {
  margin: 0.7rem 0;
  padding: 0.5rem 0.9rem;
  border-left: 3px solid var(--primary);
  background-color: var(--primary-light);
  border-radius: 0 8px 8px 0;
  color: var(--text-secondary);
}

.announcement-body :deep(blockquote p) { margin: 0.2rem 0; }

.announcement-body :deep(code) {
  background: var(--primary-light);
  color: var(--primary);
  padding: 0.12rem 0.4rem;
  border-radius: 4px;
  font-size: 0.82rem;
  font-family: 'Consolas', 'Monaco', monospace;
}

.announcement-body :deep(pre) {
  background: #0d1117;
  border-radius: 8px;
  padding: 0.8rem 1rem;
  overflow-x: auto;
  font-size: 0.8rem;
  line-height: 1.6;
  margin: 0.7rem 0;
}

.announcement-body :deep(pre code) {
  background: none;
  color: inherit;
  padding: 0;
  border-radius: 0;
}

.announcement-body :deep(hr) {
  border: none;
  border-top: 1px solid var(--border);
  margin: 1.1rem 0;
}

.announcement-body :deep(img) {
  max-width: 100%;
  border-radius: 8px;
}

.announcement-body :deep(table) {
  width: 100%;
  border-collapse: collapse;
  margin: 0.7rem 0;
  font-size: 0.85rem;
}

.announcement-body :deep(th) {
  background: var(--accent);
  color: var(--accent-ink);
  padding: 0.45rem 0.65rem;
  text-align: left;
  font-weight: 600;
}

.announcement-body :deep(td) {
  border-bottom: 1px solid var(--border);
  padding: 0.4rem 0.65rem;
}

.announcement-body :deep(tr:nth-child(even) td) {
  background: var(--bg-main);
}

.announcement-body > :deep(*:last-child) {
  margin-bottom: 0;
}
</style>
