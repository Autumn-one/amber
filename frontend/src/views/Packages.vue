<template>
  <div class="pk-page">
    <div class="pk-header">
      <div class="pk-header-left">
        <button class="pk-back-btn" @click="$router.push('/')">
          <i class="fas fa-arrow-left"></i>
        </button>
        <h1 class="pk-title">包管理</h1>
      </div>
      <div class="pk-header-actions">
        <button class="pk-btn pk-btn-outline" @click="openPackagesDir" title="在文件管理器中打开">
          <i class="fas fa-folder-open"></i> 包目录
        </button>
        <button class="pk-btn pk-btn-outline" @click="reloadAll">
          <i class="fas fa-sync-alt"></i> 刷新
        </button>
      </div>
    </div>

    <div class="pk-content">
      <div class="pk-tabs">
        <button :class="['pk-tab', activeTab === 'installed' ? 'active' : '']" @click="activeTab = 'installed'">
          <i class="fas fa-box-open"></i> 已安装 ({{ installed.length }})
        </button>
        <button :class="['pk-tab', activeTab === 'hub' ? 'active' : '']" @click="activeTab = 'hub'">
          <i class="fas fa-store"></i> Hub 市场
        </button>
      </div>

      <!-- 已安装 -->
      <div v-if="activeTab === 'installed'" class="pk-section">
        <div class="pk-toolbar">
          <button class="pk-btn pk-btn-outline" @click="updateAll" :disabled="busy">
            <i class="fas fa-arrow-up"></i> 全部更新
          </button>
        </div>
        <div v-if="loadingInstalled" class="pk-loading"><i class="fas fa-spinner fa-spin"></i> 加载中...</div>
        <div v-else-if="installed.length === 0" class="pk-empty">
          <i class="fas fa-box-open"></i>
          <p>尚未安装任何包，到「Hub 市场」安装一个吧</p>
        </div>
        <div v-else class="pk-list">
          <div v-for="pkg in installed" :key="pkg.name" class="pk-card">
            <div class="pk-card-main">
              <div class="pk-card-title">
                <span class="pk-name">{{ pkg.title || pkg.name }}</span>
                <code class="pk-id">{{ pkg.name }}</code>
                <span v-if="pkg.legacy" class="pk-badge pk-badge-gray">旧格式</span>
                <span v-else-if="pkg.version" class="pk-badge pk-badge-blue">v{{ pkg.version }}</span>
              </div>
              <div v-if="pkg.description" class="pk-desc">{{ pkg.description }}</div>
              <div class="pk-meta">
                <span v-if="pkg.author"><i class="fas fa-user"></i> {{ pkg.author }}</span>
                <span v-if="pkg.homepage" class="pk-link" @click="openHome(pkg.homepage)"><i class="fas fa-globe"></i> 主页</span>
              </div>
            </div>
            <div class="pk-card-actions">
              <button class="pk-btn pk-btn-outline pk-btn-sm" @click="updateOne(pkg)" :disabled="busy">
                <i class="fas fa-arrow-up"></i> 更新
              </button>
              <button class="pk-btn pk-btn-danger pk-btn-sm" @click="confirmUninstall(pkg)" :disabled="busy">
                <i class="fas fa-trash"></i> 卸载
              </button>
            </div>
          </div>
        </div>
      </div>

      <!-- Hub 市场 -->
      <div v-else class="pk-section">
        <div class="pk-toolbar">
          <input v-model="hubSearch" type="text" class="pk-input pk-search" placeholder="搜索包名、标题、作者或描述...">
          <button class="pk-btn pk-btn-outline" @click="refreshHubIndex" :disabled="hubLoading">
            <i class="fas" :class="hubLoading ? 'fa-spinner fa-spin' : 'fa-cloud-download-alt'"></i>
            {{ hubLoading ? '获取中...' : '刷新索引' }}
          </button>
        </div>
        <div v-if="hubLoading && hubPackages.length === 0" class="pk-loading"><i class="fas fa-spinner fa-spin"></i> 正在获取 Hub 索引...</div>
        <div v-else-if="hubError" class="pk-empty">
          <i class="fas fa-exclamation-triangle"></i>
          <p>{{ hubError }}</p>
        </div>
        <div v-else-if="filteredHub.length === 0" class="pk-empty">
          <i class="fas fa-search"></i>
          <p>{{ hubPackages.length === 0 ? '索引为空' : '没有匹配的包' }}</p>
        </div>
        <div v-else class="pk-list">
          <div v-for="pkg in filteredHub" :key="`${pkg.name}@${pkg.version}`" class="pk-card">
            <div class="pk-card-main">
              <div class="pk-card-title">
                <span class="pk-name">{{ pkg.title || pkg.name }}</span>
                <code class="pk-id">{{ pkg.name }}</code>
                <span class="pk-badge pk-badge-blue">v{{ pkg.version }}</span>
                <span v-if="installedNames.has(pkg.name)" class="pk-badge pk-badge-green">已安装</span>
              </div>
              <div v-if="pkg.description" class="pk-desc">{{ pkg.description }}</div>
              <div class="pk-meta">
                <span v-if="pkg.author"><i class="fas fa-user"></i> {{ pkg.author }}</span>
              </div>
            </div>
            <div class="pk-card-actions">
              <button class="pk-btn pk-btn-primary pk-btn-sm" @click="openInstallDialog(pkg)" :disabled="busy">
                <i class="fas fa-download"></i> 安装
              </button>
            </div>
          </div>
        </div>
        <div class="pk-hint">
          <i class="fas fa-info-circle"></i>
          Hub 包来自 hub.espanso.org（人工审核）；外部 Git 仓库的包未经审核，请谨慎安装。
        </div>
      </div>
    </div>

    <!-- 安装选项弹窗 -->
    <div v-if="installDialog.visible" class="pk-overlay" @click.self="installDialog.visible = false">
      <div class="pk-modal">
        <div class="pk-modal-head">
          <span>安装 {{ installDialog.title }}</span>
          <button class="pk-modal-close" @click="installDialog.visible = false"><i class="fas fa-times"></i></button>
        </div>
        <div class="pk-modal-body">
          <div class="pk-field">
            <label class="pk-label">来源</label>
            <div class="pk-radios">
              <label><input type="radio" value="hub" v-model="installDialog.source" /> Espanso Hub</label>
              <label><input type="radio" value="git" v-model="installDialog.source" /> 外部 Git 仓库</label>
            </div>
          </div>
          <div v-if="installDialog.source === 'hub'" class="pk-field">
            <label class="pk-label">版本（留空安装最新版）</label>
            <input v-model="installDialog.version" class="pk-input" placeholder="例如 1.0.0" />
          </div>
          <template v-else>
            <div class="pk-field">
              <label class="pk-label">Git 仓库地址</label>
              <input v-model="installDialog.gitUrl" class="pk-input" placeholder="https://github.com/user/repo" />
            </div>
            <div class="pk-field">
              <label class="pk-label">分支（可选）</label>
              <input v-model="installDialog.gitBranch" class="pk-input" placeholder="main" />
            </div>
          </template>
          <div class="pk-field">
            <label class="pk-check"><input type="checkbox" v-model="installDialog.force" /> 强制覆盖本地修改（--force）</label>
          </div>
        </div>
        <div class="pk-modal-foot">
          <button class="pk-btn pk-btn-outline" @click="installDialog.visible = false">取消</button>
          <button class="pk-btn pk-btn-primary" @click="doInstall" :disabled="busy">
            <i class="fas fa-spinner fa-spin" v-if="busy"></i>
            {{ busy ? '安装中...' : '安装' }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { api, type EspansoPackage, type HubPackageInfo } from '../utils/api'
import { ElMessage, ElMessageBox } from 'element-plus'

const activeTab = ref<'installed' | 'hub'>('installed')
const installed = ref<EspansoPackage[]>([])
const loadingInstalled = ref(true)
const busy = ref(false)

const hubPackages = ref<HubPackageInfo[]>([])
const hubLoading = ref(false)
const hubError = ref('')
const hubSearch = ref('')

const installDialog = ref({
  visible: false,
  name: '',
  title: '',
  source: 'hub' as 'hub' | 'git',
  version: '',
  force: false,
  gitUrl: '',
  gitBranch: '',
})

const installedNames = computed(() => new Set(installed.value.map(p => p.name)))

const filteredHub = computed(() => {
  const kw = hubSearch.value.trim().toLowerCase()
  if (!kw) return hubPackages.value
  return hubPackages.value.filter(p =>
    p.name.toLowerCase().includes(kw) ||
    (p.title || '').toLowerCase().includes(kw) ||
    (p.author || '').toLowerCase().includes(kw) ||
    (p.description || '').toLowerCase().includes(kw)
  )
})

async function loadInstalled() {
  loadingInstalled.value = true
  try {
    const res = await api.getInstalledPackages()
    if (res.success && res.packages) installed.value = res.packages
    else ElMessage.error(res.error || '加载已安装包失败')
  } catch (e: any) {
    ElMessage.error('加载失败: ' + (e.message || e))
  } finally {
    loadingInstalled.value = false
  }
}

async function loadHub(force = false) {
  hubLoading.value = true
  hubError.value = ''
  try {
    const res = await api.getHubPackages(force)
    if (res.success && res.packages) hubPackages.value = res.packages
    else hubError.value = res.error || '获取 Hub 索引失败'
  } catch (e: any) {
    hubError.value = '获取 Hub 索引失败: ' + (e.message || e)
  } finally {
    hubLoading.value = false
  }
}

function refreshHubIndex() { loadHub(true) }

function reloadAll() {
  loadInstalled()
  if (hubPackages.value.length === 0 && !hubLoading.value) loadHub()
}

async function openHome(url: string) {
  try {
    const result = await api.openExternalUrl(url)
    if (!result.success) ElMessage.error(result.error || '无法打开包主页')
  } catch { ElMessage.error('无法打开包主页') }
}

async function openPackagesDir() {
  try {
    const res = await api.openPackagesDirectory()
    if (!res.success) ElMessage.error(res.error || '打开失败')
  } catch { ElMessage.error('打开失败') }
}

function openInstallDialog(pkg: HubPackageInfo) {
  installDialog.value = {
    visible: true,
    name: pkg.name,
    title: pkg.title || pkg.name,
    source: 'hub',
    version: pkg.version || '',
    force: false,
    gitUrl: '',
    gitBranch: '',
  }
}

async function doInstall() {
  const d = installDialog.value
  if (!d.name.trim()) { ElMessage.warning('包名不能为空'); return }
  if (d.source === 'git' && !d.gitUrl.trim()) { ElMessage.warning('请输入 Git 仓库地址'); return }
  busy.value = true
  try {
    const res = await api.installPackage({
      name: d.name.trim(),
      version: d.source === 'hub' ? d.version.trim() : undefined,
      force: d.force,
      external: d.source === 'git',
      git_url: d.source === 'git' ? d.gitUrl.trim() : undefined,
      git_branch: d.source === 'git' && d.gitBranch.trim() ? d.gitBranch.trim() : undefined,
    })
    if (res.success) {
      ElMessage.success(`已安装 ${d.name}`)
      installDialog.value.visible = false
      await loadInstalled()
    } else {
      ElMessage.error(res.error || '安装失败')
    }
  } finally {
    busy.value = false
  }
}

async function updateOne(pkg: EspansoPackage) {
  busy.value = true
  try {
    const res = await api.updatePackage(pkg.name)
    if (res.success) { ElMessage.success(res.message || `已更新 ${pkg.name}`); await loadInstalled() }
    else ElMessage.error(res.error || '更新失败')
  } finally { busy.value = false }
}

async function updateAll() {
  if (installed.value.filter(p => !p.legacy).length === 0) {
    ElMessage.info('没有可更新的包')
    return
  }
  busy.value = true
  try {
    const res = await api.updatePackage('all')
    if (res.success) { ElMessage.success(res.message || '全部更新完成'); await loadInstalled() }
    else ElMessage.error(res.error || '更新失败')
  } finally { busy.value = false }
}

async function confirmUninstall(pkg: EspansoPackage) {
  try {
    await ElMessageBox.confirm(`卸载包 "${pkg.name}"？其触发词将从 espanso 移除。`, '确认卸载', {
      confirmButtonText: '卸载', cancelButtonText: '取消', type: 'warning',
    })
  } catch { return }
  busy.value = true
  try {
    const res = await api.uninstallPackage(pkg.name)
    if (res.success) { ElMessage.success(`已卸载 ${pkg.name}`); await loadInstalled() }
    else ElMessage.error(res.error || '卸载失败')
  } finally { busy.value = false }
}

onMounted(() => {
  loadInstalled()
  loadHub()
})
</script>

<style scoped>
.pk-page { height: 100vh; display: flex; flex-direction: column; background: var(--bg-main); }
.pk-header { display: flex; align-items: center; justify-content: space-between; padding: 0.75rem 1rem; background: var(--bg-card); border-bottom: 1px solid var(--border); }
.pk-header-left { display: flex; align-items: center; gap: 0.75rem; }
.pk-header-actions { display: flex; gap: 0.5rem; }
.pk-back-btn { width: 32px; height: 32px; display: flex; align-items: center; justify-content: center; border-radius: 6px; border: 1px solid var(--border); background: transparent; color: var(--text-secondary); cursor: pointer; }
.pk-back-btn:hover { border-color: var(--primary); color: var(--primary); }
.pk-title { font-size: 1.1rem; font-weight: 600; color: var(--text-main); margin: 0; }
.pk-content { flex: 1; overflow-y: auto; padding: 1rem; }
.pk-tabs { display: flex; gap: 0.5rem; margin-bottom: 0.75rem; }
.pk-tab { display: inline-flex; align-items: center; gap: 0.35rem; padding: 0.4rem 0.9rem; border-radius: 8px; border: 1px solid var(--border); background: var(--bg-card); color: var(--text-secondary); font-size: 0.85rem; cursor: pointer; }
.pk-tab.active { background: var(--primary-light); color: var(--primary); border-color: var(--primary); font-weight: 600; }
.pk-section { background: var(--bg-card); border-radius: 8px; border: 1px solid var(--border); padding: 0.75rem; }
.pk-toolbar { display: flex; gap: 0.5rem; margin-bottom: 0.75rem; align-items: center; }
.pk-search { flex: 1; max-width: 320px; }
.pk-input { padding: 0.4rem 0.6rem; border: 1px solid var(--border); border-radius: 6px; font-size: 0.8rem; background: var(--bg-card); color: var(--text-main); outline: none; }
.pk-input:focus { border-color: var(--primary); }
.pk-list { display: flex; flex-direction: column; gap: 0.5rem; }
.pk-card { display: flex; align-items: center; gap: 0.75rem; border: 1px solid var(--border); border-radius: 8px; padding: 0.6rem 0.75rem; }
.pk-card:hover { border-color: var(--primary); }
.pk-card-main { flex: 1; min-width: 0; }
.pk-card-title { display: flex; align-items: center; gap: 0.4rem; flex-wrap: wrap; }
.pk-name { font-size: 0.88rem; font-weight: 600; color: var(--text-main); }
.pk-id { font-size: 0.7rem; background: var(--bg-main); border: 1px solid var(--border); border-radius: 4px; padding: 0.05rem 0.3rem; color: var(--text-secondary); }
.pk-badge { font-size: 0.65rem; padding: 0.1rem 0.4rem; border-radius: 50px; font-weight: 500; }
.pk-badge-blue { background: rgba(59,130,246,0.12); color: #3b82f6; }
.pk-badge-green { background: var(--success-light); color: var(--success); }
.pk-badge-gray { background: rgba(156,163,175,0.15); color: var(--text-secondary); }
.pk-desc { font-size: 0.75rem; color: var(--text-secondary); margin-top: 0.15rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.pk-meta { display: flex; gap: 0.75rem; font-size: 0.72rem; color: var(--text-light); margin-top: 0.15rem; }
.pk-link { cursor: pointer; color: var(--primary); }
.pk-link:hover { text-decoration: underline; }
.pk-card-actions { display: flex; gap: 0.4rem; flex-shrink: 0; }
.pk-loading, .pk-empty { text-align: center; padding: 1.5rem; color: var(--text-light); font-size: 0.85rem; }
.pk-empty i { font-size: 1.5rem; margin-bottom: 0.5rem; display: block; }
.pk-hint { margin-top: 0.75rem; font-size: 0.72rem; color: var(--text-light); }
.pk-btn { display: inline-flex; align-items: center; gap: 0.35rem; padding: 0.4rem 0.75rem; border-radius: 6px; font-size: 0.78rem; font-weight: 500; cursor: pointer; border: none; transition: all 0.15s; }
.pk-btn:disabled { opacity: 0.6; cursor: not-allowed; }
.pk-btn-primary { background: var(--accent); color: var(--accent-ink); }
.pk-btn-primary:hover:not(:disabled) { background: var(--accent-hover); }
.pk-btn-outline { background: transparent; border: 1px solid var(--border); color: var(--text-secondary); }
.pk-btn-outline:hover:not(:disabled) { border-color: var(--primary); color: var(--primary); }
.pk-btn-danger { background: transparent; border: 1px solid var(--danger); color: var(--danger); }
.pk-btn-danger:hover:not(:disabled) { background: var(--danger-light); }
.pk-btn-sm { padding: 0.25rem 0.55rem; font-size: 0.72rem; }
.pk-overlay { position: fixed; top: 0; left: 0; right: 0; bottom: 0; background: rgba(0,0,0,0.5); display: flex; align-items: center; justify-content: center; z-index: 1000; }
.pk-modal { background: var(--bg-card); border-radius: 12px; width: 90%; max-width: 460px; max-height: 80vh; display: flex; flex-direction: column; box-shadow: 0 20px 25px rgba(0,0,0,0.15); }
.pk-modal-head { display: flex; align-items: center; justify-content: space-between; padding: 0.75rem 1rem; border-bottom: 1px solid var(--border); font-size: 0.9rem; font-weight: 600; color: var(--text-main); }
.pk-modal-close { width: 28px; height: 28px; display: flex; align-items: center; justify-content: center; border-radius: 6px; border: none; background: transparent; color: var(--text-light); cursor: pointer; }
.pk-modal-close:hover { background: var(--danger-light); color: var(--danger); }
.pk-modal-body { flex: 1; overflow-y: auto; padding: 1rem; }
.pk-modal-foot { display: flex; justify-content: flex-end; gap: 0.5rem; padding: 0.75rem 1rem; border-top: 1px solid var(--border); }
.pk-field { margin-bottom: 0.75rem; }
.pk-label { display: block; margin-bottom: 0.3rem; font-size: 0.78rem; font-weight: 500; color: var(--text-main); }
.pk-field .pk-input { width: 100%; box-sizing: border-box; }
.pk-radios { display: flex; gap: 1rem; }
.pk-radios label { display: inline-flex; align-items: center; gap: 0.3rem; font-size: 0.8rem; color: var(--text-secondary); cursor: pointer; }
.pk-check { display: inline-flex; align-items: center; gap: 0.35rem; font-size: 0.78rem; color: var(--text-secondary); cursor: pointer; }
</style>
