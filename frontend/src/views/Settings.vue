<template>
  <div class="settings">
    <div class="page-header">
      <div class="page-title">
        <button class="back-btn" title="返回触发词列表" @click="$router.push('/')">
          <i aria-hidden="true" class="fas fa-arrow-left"></i>
        </button>
        设置
      </div>
    </div>

    <div class="content-wrapper">
      <div class="settings-container">
        <!-- 侧边栏 -->
        <div class="settings-sidebar">
          <nav aria-label="设置分类" class="settings-menu">
            <button
              v-for="category in settingsCategories"
              :key="category.id"
              class="menu-item"
              :class="{ active: activeCategory === category.id, separated: category.id === 'backup' || category.id === 'announcement' }"
              :aria-current="activeCategory === category.id ? 'page' : undefined"
              @click="activeCategory = category.id"
            >
              <i aria-hidden="true" :class="category.icon"></i>
              <span>{{ category.name }}</span>
              <span
                v-if="category.id === 'announcement' && announcementHasNew"
                class="menu-bell"
                title="有新公告"
              >
                <i aria-hidden="true" class="fas fa-bell"></i>
              </span>
            </button>
          </nav>
        </div>

        <!-- 设置内容区 -->
        <div class="settings-content" :key="activeCategory">
          <SettingsGeneral v-if="activeCategory === 'general'" />
          <SettingsHotkeys v-if="activeCategory === 'hotkeys'" />
          <SettingsEditor v-if="activeCategory === 'editor'" />
          <SettingsBackup v-if="activeCategory === 'backup'" />
          <SettingsSync v-if="activeCategory === 'sync'" />
          <SettingsEspanso v-if="activeCategory === 'espanso'" />
          <SettingsAnnouncement v-if="activeCategory === 'announcement'" />
          <SettingsAbout v-if="activeCategory === 'about'" />
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, onUnmounted, watch } from 'vue'
import { useRoute } from 'vue-router'
import { api, waitForApi } from '../utils/api'
import { ANNOUNCEMENT_CHANGED_EVENT, ANNOUNCEMENT_SEEN_DELAY_MS } from '../utils/announcement'
import SettingsGeneral from './settings/SettingsGeneral.vue'
import SettingsHotkeys from './settings/SettingsHotkeys.vue'
import SettingsEditor from './settings/SettingsEditor.vue'
import SettingsBackup from './settings/SettingsBackup.vue'
import SettingsSync from './settings/SettingsSync.vue'
import SettingsEspanso from './settings/SettingsEspanso.vue'
import SettingsAnnouncement from './settings/SettingsAnnouncement.vue'
import SettingsAbout from './settings/SettingsAbout.vue'
import { resolveSettingsSection } from './settings/settingsSection'

const settingsCategories = [
  { id: 'general', name: '通用', icon: 'fas fa-sliders-h' },
  { id: 'hotkeys', name: '快捷键', icon: 'fas fa-keyboard' },
  { id: 'editor', name: '编辑器', icon: 'fas fa-code' },
  { id: 'backup', name: '备份恢复', icon: 'fas fa-cloud-upload-alt' },
  { id: 'sync', name: '云同步', icon: 'fas fa-sync-alt' },
  { id: 'espanso', name: 'Espanso', icon: 'fas fa-terminal' },
  { id: 'announcement', name: '公告', icon: 'fas fa-bullhorn' },
  { id: 'about', name: '关于', icon: 'fas fa-info-circle' }
] as const

const route = useRoute()
const settingsSectionIds = settingsCategories.map(category => category.id)
const activeCategory = ref(
  resolveSettingsSection(route.query.section, settingsSectionIds, 'general'),
)

watch(
  () => route.query.section,
  (section) => {
    activeCategory.value = resolveSettingsSection(
      section,
      settingsSectionIds,
      activeCategory.value,
    )
  },
)

// 公告未读铃铛：后端检测到新公告时点亮，在公告页停留满 2 秒后熄灭
const announcementHasNew = ref(false)
let announcementHash = ''
let announcementSeenTimer: number | undefined

function clearAnnouncementSeenTimer() {
  if (announcementSeenTimer !== undefined) {
    clearTimeout(announcementSeenTimer)
    announcementSeenTimer = undefined
  }
}

async function syncAnnouncementState(): Promise<boolean> {
  try {
    const status = await api.getAnnouncement()
    announcementHasNew.value = !!status.has_new
    announcementHash = status.content_hash || ''
  } catch {
    announcementHasNew.value = false
  }
  return announcementHasNew.value
}

function scheduleAnnouncementSeen() {
  clearAnnouncementSeenTimer()
  if (!announcementHasNew.value) return
  const viewedHash = announcementHash
  announcementSeenTimer = window.setTimeout(async () => {
    announcementSeenTimer = undefined
    try {
      const status = await api.markAnnouncementSeen(viewedHash)
      announcementHasNew.value = !!status.has_new
    } catch {}
  }, ANNOUNCEMENT_SEEN_DELAY_MS)
}

function handleAnnouncementChanged() {
  syncAnnouncementState().then((hasNew) => {
    if (hasNew && activeCategory.value === 'announcement') {
      scheduleAnnouncementSeen()
    }
  })
}

watch(activeCategory, (category) => {
  if (category === 'announcement') {
    scheduleAnnouncementSeen()
  } else {
    clearAnnouncementSeenTimer()
  }
})

onMounted(async () => {
  try { await waitForApi() } catch {}
  await syncAnnouncementState()
  if (activeCategory.value === 'announcement') {
    scheduleAnnouncementSeen()
  }
  window.addEventListener(ANNOUNCEMENT_CHANGED_EVENT, handleAnnouncementChanged)
})

onUnmounted(() => {
  clearAnnouncementSeenTimer()
  window.removeEventListener(ANNOUNCEMENT_CHANGED_EVENT, handleAnnouncementChanged)
})
</script>

<style scoped>
.settings {
  height: 100vh;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  background-color: var(--bg-main);
}

.page-header {
  padding: 0 18px;
  border-bottom: 1px solid var(--divider);
  background: var(--bg-card);
}

.page-title {
  display: flex;
  height: 65px;
  align-items: center;
  gap: 12px;
  font-size: 19px;
  font-weight: 600;
}

.back-btn {
  width: 34px;
  height: 34px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--bg-card);
  color: var(--text-secondary);
  cursor: pointer;
}

.back-btn:hover {
  background: var(--bg-main);
  color: var(--text-main);
}

.content-wrapper { flex: 1; min-height: 0; }
.settings-container { display: flex; height: 100%; }

.settings-sidebar {
  flex: 0 0 clamp(168px, 18.5vw, 242px);
  border-right: 1px solid var(--divider);
  padding: 16px 12px;
  overflow-y: auto;
}

.settings-content {
  flex: 1;
  min-width: 0;
  background: var(--bg-card);
  overflow: auto;
  padding: 22px clamp(20px, 3vw, 48px);
}

.settings-menu { display: grid; gap: 4px; }
.menu-item {
  display: flex;
  align-items: center;
  gap: 11px;
  position: relative;
  border: none;
  border-radius: 7px;
  height: 39px;
  padding: 0 12px;
  color: var(--text-secondary);
  background: transparent;
  cursor: pointer;
  font-size: 14px;
}
.menu-item.separated { margin-top: 21px; }
.menu-item.separated::before {
  content: '';
  position: absolute;
  top: -13px;
  inset-inline: 6px;
  height: 1px;
  background: var(--divider);
}

.menu-item i { width: 16px; font-size: 14px; }
.menu-item:hover { background: var(--bg-hover); color: var(--text-main); }
.menu-item.active { background: var(--primary-light); color: var(--primary); font-weight: 600; }

@media (max-height: 650px) {
  .page-title { height: 55px; }
  .settings-content { padding-block: 14px; }
}

.menu-bell {
  margin-left: auto;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: #f5a623;
  font-size: 0.8rem;
  transform-origin: top center;
  animation: bell-swing 1.6s ease-in-out 2;
  filter: drop-shadow(0 0 3px rgba(245, 166, 35, 0.55));
}

.menu-item.active .menu-bell {
  color: #e8910a;
}

@keyframes bell-swing {
  0%, 100% { transform: rotate(0deg); }
  10% { transform: rotate(18deg); }
  20% { transform: rotate(-14deg); }
  30% { transform: rotate(10deg); }
  40% { transform: rotate(-6deg); }
  50% { transform: rotate(0deg); }
}
</style>
