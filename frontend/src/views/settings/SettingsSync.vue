<template>
  <div class="settings-section">
    <h2 class="section-title" style="display: flex; align-items: center; gap: 0.5rem;">
      云同步
      <button class="btn-refresh" @click="showSyncHistory" title="同步历史" style="margin-left: auto;">
        <i class="fas fa-history"></i>
      </button>
    </h2>

    <details class="sync-section">
      <summary>迁移同步设置</summary>
      <p class="setting-desc">新令牌只包含服务地址、用户名和目录，不含密码。导入后请补充凭据并手动启用同步。旧版令牌可能含密码，请勿公开分享。</p>
      <textarea v-model="syncToken" class="form-input" rows="3" placeholder="粘贴同步设置令牌，或点击生成" aria-label="同步设置令牌"></textarea>
      <div class="setting-control">
        <button class="btn btn-primary" @click="exportToken" :disabled="tokenBusy">生成令牌</button>
        <button class="btn btn-secondary" @click="importToken" :disabled="tokenBusy || !syncToken.trim()">导入设置</button>
      </div>
    </details>

    <div v-if="state.gitAvailable || state.webdavAvailable" class="sync-section">
      <h3 class="subsection-title">
        <i class="fas fa-sliders-h"></i>
        同步控制
      </h3>

      <div class="setting-item">
        <div class="setting-label">
          <label>数据变更时同步</label>
          <span class="setting-desc">配置变更后同步所有已启用的方式</span>
        </div>
        <div class="setting-control">
          <label class="switch">
            <input type="checkbox" v-model="state.syncSettings.sync_on_change" @change="saveSyncSettings">
            <span class="slider"></span>
          </label>
        </div>
      </div>

      <div class="setting-item">
        <div class="setting-label">
          <label>定时自动同步</label>
          <span class="setting-desc">按固定间隔同步所有已启用的方式</span>
        </div>
        <div class="setting-control">
          <label class="switch">
            <input type="checkbox" v-model="state.syncSettings.auto_sync" @change="saveSyncSettings">
            <span class="slider"></span>
          </label>
        </div>
      </div>

      <div v-if="state.syncSettings.auto_sync" class="setting-item">
        <div class="setting-label">
          <label>同步间隔</label>
          <span class="setting-desc">定时自动同步的时间间隔（分钟）</span>
        </div>
        <div class="setting-control">
          <select v-model.number="state.syncSettings.sync_interval" @change="saveSyncSettings" class="form-select">
            <option :value="5">5 分钟</option>
            <option :value="15">15 分钟</option>
            <option :value="30">30 分钟</option>
            <option :value="60">1 小时</option>
            <option :value="120">2 小时</option>
          </select>
        </div>
      </div>
    </div>

    <div v-if="state.gitAvailable || state.webdavAvailable" class="section-divider"></div>

    <!-- Git 同步区域 -->
    <div v-if="state.gitAvailable" class="sync-section">
      <h3 class="subsection-title">
        <i class="fab fa-git-alt"></i>
        Git 仓库同步
      </h3>

      <div class="setting-item">
        <div class="setting-label">
          <label>启用 Git 同步</label>
          <span class="setting-desc">允许自动同步与变更同步使用 Git</span>
        </div>
        <div class="setting-control">
          <label class="switch">
            <input type="checkbox" v-model="state.gitSettings.enabled" @change="saveGitSettings">
            <span class="slider"></span>
          </label>
        </div>
      </div>

      <!-- 仓库状态 -->
      <div class="status-card">
        <div class="status-header">
          <span class="status-label">仓库状态</span>
          <span :class="['status-badge', state.gitStatus.initialized ? 'success' : 'warning']">
            {{ state.gitStatus.initialized ? '已初始化' : '未初始化' }}
          </span>
        </div>

        <!-- 未初始化时显示初始化选项 -->
        <div v-if="!state.gitStatus.initialized" class="init-options">
          <div class="init-option">
            <p>初始化本地仓库：</p>
            <button class="btn btn-primary" @click="initGitRepo">
              <i class="fas fa-plus"></i>
              初始化本地仓库
            </button>
          </div>
          <div class="divider-text">或</div>
          <div class="init-option">
            <p>从远程仓库克隆：</p>
            <div class="input-group">
              <input
                type="text"
                v-model="state.gitRemoteInput"
                placeholder="https://github.com/user/repo.git"
                class="form-control"
              >
              <el-button class="btn btn-primary" @click="cloneRemoteRepo">
                <i class="fas fa-clone"></i>
                克隆
              </el-button>
            </div>
          </div>
        </div>

        <!-- 已初始化时显示仓库信息 -->
        <div v-else class="repo-info">
          <div class="info-row">
            <span class="info-label">当前分支</span>
            <span class="info-value">{{ state.gitStatus.branch || '未知' }}</span>
          </div>
          <div class="info-row">
            <span class="info-label">远程仓库</span>
            <span class="info-value">{{ state.gitStatus.remote_url || '未设置' }}</span>
          </div>
          <div class="info-row">
            <span class="info-label">本地更改</span>
            <span :class="['info-value', state.gitStatus.has_changes ? 'text-warning' : 'text-success']">
              {{ state.gitStatus.has_changes ? '有未提交的更改' : '无更改' }}
            </span>
          </div>
          <div v-if="state.gitStatus.last_commit" class="info-row">
            <span class="info-label">最后提交</span>
            <span class="info-value commit-info">
              <code>{{ state.gitStatus.last_commit.sha }}</code>
              {{ state.gitStatus.last_commit.message }}
            </span>
          </div>
        </div>
      </div>

      <!-- 远程仓库设置（已初始化后） -->
      <div v-if="state.gitStatus.initialized" class="setting-item">
        <div class="setting-label">
          <label>远程仓库地址</label>
          <span class="setting-desc">设置或更新远程 Git 仓库地址</span>
        </div>
        <div class="setting-control">
          <div class="input-group">
            <input
              type="text"
              v-model="state.gitRemoteInput"
              placeholder="https://github.com/user/repo.git"
              class="form-control"
            >
            <button class="btn btn-outline" @click="setGitRemote">
              <i class="fas fa-link"></i>
              设置
            </button>
          </div>
        </div>
      </div>

      <!-- HTTPS 认证（仅 HTTPS URL 时显示） -->
      <div v-if="state.gitStatus.initialized && state.gitRemoteInput.startsWith('https://')" class="setting-item">
        <div class="setting-label">
          <label>HTTPS 认证</label>
          <span class="setting-desc">填写后同步操作将自动使用这些凭据，无需额外弹窗</span>
        </div>
        <div class="setting-control" style="display: flex; flex-direction: column; gap: 0.5rem;">
          <el-input
            v-model="state.gitSettings.username"
            placeholder="用户名"
          />
          <el-input
            v-model="state.gitSettings.password"
            type="password"
            show-password
            placeholder="密码 / Personal Access Token"
          />
          <button class="btn btn-outline" @click="saveGitSettings" style="align-self: flex-start;">
            <i class="fas fa-save"></i>
            保存凭据
          </button>
        </div>
      </div>

      <!-- 同步操作 -->
      <div v-if="state.gitStatus.initialized" class="sync-actions">
        <button class="btn btn-primary btn-lg" @click="gitSync" :disabled="state.gitSyncing">
          <i :class="['fas', state.gitSyncing ? 'fa-spinner fa-spin' : 'fa-sync-alt']"></i>
          {{ state.gitSyncing ? '同步中...' : '一键同步' }}
        </button>
        <div class="action-group">
          <button class="btn btn-outline" @click="gitCommit" :disabled="!state.gitStatus.has_changes">
            <i class="fas fa-check"></i>
            提交
          </button>
          <button class="btn btn-outline" @click="gitPull" :disabled="!state.gitStatus.remote_url">
            <i class="fas fa-download"></i>
            拉取
          </button>
          <button class="btn btn-outline" @click="gitPush" :disabled="!state.gitStatus.remote_url">
            <i class="fas fa-upload"></i>
            推送
          </button>
        </div>
      </div>

      <div class="setting-hint">
        <i class="fas fa-info-circle"></i>
        <span>Git 同步会将 Espanso 配置目录作为 Git 仓库进行版本控制和远程同步。建议使用私有仓库存储配置。</span>
      </div>
    </div>

    <!-- 分隔线 -->
    <div v-if="state.gitAvailable && state.webdavAvailable" class="section-divider"></div>

    <!-- WebDAV 同步区域 -->
    <div v-if="state.webdavAvailable" class="sync-section">
      <h3 class="subsection-title">
        <i class="fas fa-cloud"></i>
        WebDAV 同步
      </h3>

      <p class="sync-desc">支持坚果云、Nextcloud、OneDrive 等支持 WebDAV 协议的云存储服务。</p>

      <div class="setting-item">
        <div class="setting-label">
          <label>启用 WebDAV 同步</label>
          <span class="setting-desc">允许自动同步与变更同步使用 WebDAV</span>
        </div>
        <div class="setting-control">
          <label class="switch">
            <input type="checkbox" v-model="state.webdavSettings.enabled" @change="saveWebdavSettings">
            <span class="slider"></span>
          </label>
        </div>
      </div>

      <!-- 服务器设置 -->
      <div class="webdav-config">
        <div class="setting-item">
          <div class="setting-label">
            <label>服务器地址</label>
            <span class="setting-desc">WebDAV 服务器 URL</span>
          </div>
          <div class="setting-control">
            <input
              type="text"
              v-model="state.webdavSettings.server_url"
              placeholder="https://dav.jianguoyun.com/dav/"
              class="form-control"
            >
          </div>
        </div>

        <div class="setting-item">
          <div class="setting-label">
            <label>用户名</label>
            <span class="setting-desc">WebDAV 账户用户名</span>
          </div>
          <div class="setting-control">
            <input
              type="text"
              v-model="state.webdavSettings.username"
              placeholder="your@email.com"
              class="form-control"
            >
          </div>
        </div>

        <div class="setting-item">
          <div class="setting-label">
            <label>密码/应用密码</label>
            <span class="setting-desc">WebDAV 密码或应用专用密码</span>
          </div>
          <div class="setting-control">
            <input
              type="password"
              v-model="state.webdavSettings.password"
              placeholder="应用专用密码"
              class="form-control"
            >
          </div>
        </div>

        <div class="setting-item">
          <div class="setting-label">
            <label>远程路径</label>
            <span class="setting-desc">配置文件在云端的存储路径</span>
          </div>
          <div class="setting-control">
            <input
              type="text"
              v-model="state.webdavSettings.remote_path"
              placeholder="/Amber/"
              class="form-control"
            >
          </div>
        </div>

        <div class="setting-item">
          <div class="setting-label"><label>云端版本保留上限</label><span class="setting-desc">启用后仅在上传成功时清理更早的完整版本</span></div>
          <select v-model.number="state.webdavSettings.max_backups" class="form-select">
            <option :value="0">全部保留</option>
            <option :value="10">最近 10 个</option>
            <option :value="30">最近 30 个</option>
            <option :value="100">最近 100 个</option>
          </select>
        </div>
        <div class="config-actions">
          <button class="btn btn-outline" @click="testWebdavConnection">
            <i class="fas fa-plug"></i>
            测试连接
          </button>
          <button class="btn btn-primary" @click="saveWebdavSettings">
            <i class="fas fa-save"></i>
            保存设置
          </button>
        </div>
      </div>

      <!-- 同步操作 -->
      <div v-if="state.webdavSettings.server_url && state.webdavSettings.username" class="sync-actions">
        <div class="action-group">
          <button class="btn btn-primary" @click="webdavUpload" :disabled="state.webdavSyncing">
            <i :class="['fas', state.webdavSyncing ? 'fa-spinner fa-spin' : 'fa-cloud-upload-alt']"></i>
            {{ state.webdavSyncing ? '上传中...' : '上传到云端' }}
          </button>
          <button class="btn btn-outline" @click="webdavDownload" :disabled="state.webdavSyncing">
            <i :class="['fas', state.webdavSyncing ? 'fa-spinner fa-spin' : 'fa-cloud-download-alt']"></i>
            {{ state.webdavSyncing ? '下载中...' : '从云端恢复' }}
          </button>
        </div>
      </div>

      <!-- 远程备份列表 -->
      <div v-if="state.webdavBackups.length > 0" class="remote-backups">
        <h4 class="setting-group-title">
          <i class="fas fa-history"></i>
          云端备份
          <button class="btn-refresh" @click="loadWebdavBackups" title="刷新">
            <i class="fas fa-sync-alt"></i>
          </button>
        </h4>
        <div class="backup-list">
          <div v-for="backup in state.webdavBackups" :key="backup.path" class="backup-item">
            <div class="backup-info">
              <span class="backup-name">{{ backup.name }}</span>
            </div>
            <div class="backup-actions">
              <button class="btn-icon-sm danger" @click="deleteWebdavBackup(backup.path)" title="删除">
                <i class="fas fa-trash"></i>
              </button>
            </div>
          </div>
        </div>
      </div>

      <div class="setting-hint">
        <i class="fas fa-info-circle"></i>
        <span>WebDAV 同步会将配置打包上传到云端。建议使用坚果云等支持 WebDAV 的国内云存储服务。</span>
      </div>
    </div>

    <!-- 同步历史弹窗 -->
    <div v-if="state.syncHistoryVisible" class="sync-history-overlay" @click.self="state.syncHistoryVisible = false">
      <div class="sync-history-modal">
        <div class="sync-history-header">
          <span><i class="fas fa-history"></i> 同步历史</span>
          <button class="sync-history-close" @click="state.syncHistoryVisible = false">
            <i class="fas fa-times"></i>
          </button>
        </div>
        <div class="sync-history-body">
          <!-- 可恢复版本（统一历史） -->
          <div v-if="state.unifiedHistory.length > 0" class="sync-history-section">
            <div class="sync-history-section-title">可恢复版本</div>
            <div class="sync-history-list">
              <div v-for="(item, i) in state.unifiedHistory" :key="'u'+i" class="sync-history-item">
                <div class="sync-history-icon">
                  <i :class="['fas', item.type === 'git' ? 'fa-code-branch' : 'fa-cloud']"
                     :style="{color: item.type === 'git' ? 'var(--primary)' : 'var(--info)'}"></i>
                </div>
                <div class="sync-history-info">
                  <div class="sync-history-meta">
                    <span class="sync-history-type">{{ item.type === 'git' ? 'Git' : 'WebDAV' }}</span>
                    <span class="sync-history-time">{{ formatDate(item.time) }}</span>
                  </div>
                  <div class="sync-history-msg">{{ item.message }}</div>
                </div>
                <button v-if="item.restorable" class="sync-history-restore" @click="restoreFromUnified(item)" title="恢复此版本">
                  <i class="fas fa-undo"></i>
                </button>
              </div>
            </div>
          </div>

          <!-- 同步操作记录 -->
          <div class="sync-history-section">
            <div class="sync-history-section-title">同步操作记录</div>
            <div v-if="state.syncHistory.length === 0" style="text-align: center; padding: 1.5rem; color: var(--text-light); font-size: 0.85rem;">
              暂无同步记录
            </div>
            <div v-else class="sync-history-list">
              <div v-for="(item, i) in state.syncHistory" :key="i" class="sync-history-item">
                <div class="sync-history-icon">
                  <i :class="['fas', item.success ? 'fa-check-circle' : 'fa-times-circle']"
                     :style="{color: item.success ? 'var(--success)' : 'var(--danger)'}"></i>
                </div>
                <div class="sync-history-info">
                  <div class="sync-history-meta">
                    <span class="sync-history-type">{{ item.type }}</span>
                    <span class="sync-history-time">{{ formatDate(item.time) }}</span>
                  </div>
                  <div class="sync-history-msg">{{ item.message }}</div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { reactive, ref, onMounted } from 'vue'
import { api } from '../../utils/api'
import { confirmChanges } from './confirmChanges'
import { ElMessage, ElMessageBox } from 'element-plus'
import './settings-shared.css'

const syncToken = ref('')
const tokenBusy = ref(false)

async function exportToken() {
  tokenBusy.value = true
  try {
    const result = await api.exportSyncToken()
    if (!result.success) { ElMessage.error(result.error || '生成失败'); return }
    syncToken.value = result.token || ''
  } catch { ElMessage.error('生成失败') }
  finally { tokenBusy.value = false }
}

async function importToken() {
  tokenBusy.value = true
  try {
    const preview = await api.previewSyncToken(syncToken.value.trim())
    if (!preview.success) { ElMessage.error(preview.error || '令牌无效'); return }
    const providers = Object.keys(preview.config || {}).join('、')
    await ElMessageBox.confirm(`将替换 ${providers} 的同步连接设置。确认导入？`, '导入同步设置', { type: 'warning' })
    const result = await api.importSyncToken(syncToken.value.trim())
    if (!result.success) { ElMessage.error(result.error || '导入失败'); return }
    syncToken.value = ''
    await Promise.all([loadGitStatus(), loadWebdavStatus()])
    ElMessage.success('已导入，请检查凭据和启用状态')
  } catch (error) { if (error !== 'cancel' && error !== 'close') ElMessage.error('导入失败') }
  finally { tokenBusy.value = false }
}

const state = reactive({
  gitAvailable: false,
  gitStatus: {
    initialized: false,
    remote_url: null as string | null,
    branch: null as string | null,
    has_changes: false,
    last_commit: null as { sha: string; message: string; author: string; date: string } | null
  },
  gitSettings: {
    enabled: false,
    remote_url: '',
    username: '',
    password: ''
  },
  gitSyncing: false,
  gitRemoteInput: '',
  webdavAvailable: false,
  webdavSettings: {
    enabled: false,
    server_url: '',
    username: '',
    password: '',
    remote_path: '/Amber/',
    max_backups: 0,
  },
  syncSettings: {
    auto_sync: false,
    sync_interval: 30,
    sync_on_change: true,
  },
  webdavSyncing: false,
  webdavConnected: false,
  webdavBackups: [] as Array<{ name: string; path: string }>,
  syncHistoryVisible: false,
  syncHistory: [] as Array<{ time: string; type: string; success: boolean; message: string }>,
  gitCommits: [] as Array<{ sha: string; sha_short: string; message: string; author: string; date: string }>,
  unifiedHistory: [] as Array<{ time: string; type: string; message: string; restore_id: string; restorable: boolean }>,
})

function formatDate(dateStr: string): string {
  try {
    const date = new Date(dateStr)
    return date.toLocaleString('zh-CN')
  } catch {
    return dateStr
  }
}

// ==================== 同步功能可用性 ====================

async function loadDependenciesStatus() {
  try {
    const gitResult = await api.isGitAvailable()
    console.log('[Settings] isGitAvailable:', JSON.stringify(gitResult))
    state.gitAvailable = !!(gitResult.success && gitResult.available)
  } catch (e) {
    console.error('检测 Git 可用性失败:', e)
  }
  try {
    const webdavResult = await api.isWebdavAvailable()
    console.log('[Settings] isWebdavAvailable:', JSON.stringify(webdavResult))
    state.webdavAvailable = !!(webdavResult.success && webdavResult.available)
  } catch (e) {
    console.error('检测 WebDAV 可用性失败:', e)
  }
  console.log('[Settings] 最终状态: git=', state.gitAvailable, 'webdav=', state.webdavAvailable)
}

async function loadSyncSettings() {
  try {
    const result = await api.getSyncSettings()
    if (result.success && result.settings) {
      Object.assign(state.syncSettings, result.settings)
    }
  } catch (error) {
    console.error('加载统一同步设置失败:', error)
  }
}

async function saveSyncSettings() {
  try {
    const result = await api.saveSyncSettings({ ...state.syncSettings })
    if (result.success) {
      ElMessage.success(result.message || '同步设置已保存')
    } else {
      ElMessage.error(result.error || '保存失败')
      await loadSyncSettings()
    }
  } catch (error) {
    console.error('保存统一同步设置失败:', error)
    ElMessage.error('保存失败')
    await loadSyncSettings()
  }
}

// ==================== Git 同步功能 ====================

async function loadGitStatus() {
  try {
    const availableResult = await api.isGitAvailable()
    state.gitAvailable = availableResult.success && availableResult.available === true

    if (!state.gitAvailable) return

    const statusResult = await api.getGitRepoStatus()
    if (statusResult.success) {
      state.gitStatus = {
        initialized: statusResult.initialized || false,
        remote_url: statusResult.remote_url || null,
        branch: statusResult.branch || null,
        has_changes: statusResult.has_changes || false,
        last_commit: statusResult.last_commit || null
      }
      state.gitRemoteInput = statusResult.remote_url || ''
    }

    const settingsResult = await api.getGitSettings()
    if (settingsResult.success && settingsResult.settings) {
      Object.assign(state.gitSettings, settingsResult.settings)
    }
  } catch (error) {
    console.error('加载 Git 状态失败:', error)
  }
}

async function initGitRepo() {
  try {
    const result = await api.initGitRepo()
    if (result.success) {
      ElMessage.success(result.message || 'Git 仓库初始化成功')
      await loadGitStatus()
    } else {
      ElMessage.error(result.error || '初始化失败')
    }
  } catch (error) {
    console.error('初始化 Git 仓库失败:', error)
    ElMessage.error('初始化失败')
  }
}

async function cloneRemoteRepo() {
  if (!state.gitRemoteInput.trim()) {
    ElMessage.warning('请输入远程仓库地址')
    return
  }
  try {
    const result = await api.initGitRepo(state.gitRemoteInput.trim())
    if (result.success) {
      ElMessage.success(result.message || '克隆成功')
      await loadGitStatus()
    } else {
      if (result.error?.includes('AUTH_REQUIRED:')) {
        ElMessage.error('认证失败，请检查上方 HTTPS 认证的用户名和密码是否正确')
      } else {
        ElMessage.error(result.error || '克隆失败')
      }
    }
  } catch (error) {
    console.error('克隆远程仓库失败:', error)
    ElMessage.error('克隆失败')
  }
}

async function setGitRemote() {
  if (!state.gitRemoteInput.trim()) {
    ElMessage.warning('请输入远程仓库地址')
    return
  }
  try {
    const result = await api.setGitRemote(state.gitRemoteInput.trim())
    if (result.success) {
      ElMessage.success(result.message || '设置成功')
      await loadGitStatus()
    } else {
      ElMessage.error(result.error || '设置失败')
    }
  } catch (error) {
    console.error('设置远程仓库失败:', error)
    ElMessage.error('设置失败')
  }
}

async function gitSync() {
  state.gitSyncing = true
  try {
    if (!await confirmChanges('git-changes', 'sync', 'Git 同步预览',
      '将提交本地修改、拉取并推送。以下为双方相对共同版本的变动，实际结果取决于合并。', '同步')) return
    const result = await api.gitSyncWithRemote()
    if (result.success) {
      ElMessage.success(result.message || '同步完成')
      await loadGitStatus()
    } else {
      if (result.error?.includes('AUTH_REQUIRED:')) {
        ElMessage.error('认证失败，请检查上方 HTTPS 认证的用户名和密码是否正确')
      } else {
        ElMessage.error(result.error || '同步失败')
      }
    }
  } catch (error) {
    console.error('Git 同步失败:', error)
    ElMessage.error('同步失败')
  } finally {
    state.gitSyncing = false
  }
}

async function gitCommit() {
  try {
    if (!await confirmChanges('git-changes', 'commit', 'Git 提交预览',
      '以下为工作区相对当前提交的变动。', '提交')) return
    const result = await api.gitCommit()
    if (result.success) {
      ElMessage.success(result.message || '提交成功')
      await loadGitStatus()
    } else {
      ElMessage.error(result.error || '提交失败')
    }
  } catch (error) {
    console.error('Git 提交失败:', error)
    ElMessage.error('提交失败')
  }
}

async function gitPush() {
  try {
    if (!await confirmChanges('git-changes', 'push', 'Git 推送预览',
      '以下为本地提交相对共同版本的变动，未提交的文件不会推送。', '推送')) return
    const result = await api.gitPush()
    if (result.success) {
      ElMessage.success(result.message || '推送成功')
      await loadGitStatus()
    } else {
      if (result.error?.includes('AUTH_REQUIRED:')) {
        ElMessage.error('认证失败，请检查上方 HTTPS 认证的用户名和密码是否正确')
      } else {
        ElMessage.error(result.error || '推送失败')
      }
    }
  } catch (error) {
    console.error('Git 推送失败:', error)
    ElMessage.error('推送失败')
  }
}

async function gitPull() {
  try {
    if (!await confirmChanges('git-changes', 'pull', 'Git 拉取预览',
      '拉取前会提交本地修改。以下分别显示双方的变动，实际结果取决于合并。', '拉取')) return
    const result = await api.gitPull()
    if (result.success) {
      ElMessage.success(result.message || '拉取成功')
      await loadGitStatus()
    } else {
      if (result.error?.includes('AUTH_REQUIRED:')) {
        ElMessage.error('认证失败，请检查上方 HTTPS 认证的用户名和密码是否正确')
      } else {
        ElMessage.error(result.error || '拉取失败')
      }
    }
  } catch (error) {
    console.error('Git 拉取失败:', error)
    ElMessage.error('拉取失败')
  }
}

async function showSyncHistory() {
  try {
    const [historyRes, commitsRes, unifiedRes] = await Promise.all([
      api.getSyncHistory(),
      api.getGitCommitHistory(),
      api.getUnifiedSyncHistory(),
    ])
    if (historyRes.success && historyRes.history) {
      state.syncHistory = historyRes.history
    }
    if (commitsRes.success && commitsRes.commits) {
      state.gitCommits = commitsRes.commits
    }
    if (unifiedRes.success && unifiedRes.history) {
      state.unifiedHistory = unifiedRes.history
    }
  } catch (e) {
    console.error('加载同步历史失败:', e)
  }
  state.syncHistoryVisible = true
}

async function saveGitSettings() {
  try {
    const result = await api.saveGitSettings({ ...state.gitSettings })
    if (result.success) {
      ElMessage.success(result.message || '设置已保存')
    } else {
      ElMessage.error(result.error || '保存失败')
      await loadGitStatus()
    }
  } catch (error) {
    console.error('保存 Git 设置失败:', error)
    ElMessage.error('保存失败')
    await loadGitStatus()
  }
}

// ==================== WebDAV 同步功能 ====================

async function loadWebdavStatus() {
  try {
    const availableResult = await api.isWebdavAvailable()
    console.log('[Settings] loadWebdavStatus isWebdavAvailable:', JSON.stringify(availableResult))
    state.webdavAvailable = !!(availableResult.success && availableResult.available)

    if (!state.webdavAvailable) return

    const settingsResult = await api.getWebdavSettings()
    if (settingsResult.success && settingsResult.settings) {
      Object.assign(state.webdavSettings, settingsResult.settings)
    }
  } catch (error) {
    console.error('加载 WebDAV 状态失败:', error)
  }
}

async function testWebdavConnection() {
  try {
    const result = await api.testWebdavConnection(state.webdavSettings)
    if (result.success) {
      state.webdavConnected = true
      ElMessage.success(result.message || '连接成功')
    } else {
      state.webdavConnected = false
      ElMessage.error(result.error || '连接失败')
    }
  } catch (error) {
    console.error('测试 WebDAV 连接失败:', error)
    ElMessage.error('连接失败')
  }
}

async function saveWebdavSettings() {
  try {
    const result = await api.saveWebdavSettings({ ...state.webdavSettings })
    if (result.success) {
      ElMessage.success(result.message || '设置已保存')
    } else {
      ElMessage.error(result.error || '保存失败')
      await loadWebdavStatus()
    }
  } catch (error) {
    console.error('保存 WebDAV 设置失败:', error)
    ElMessage.error('保存失败')
    await loadWebdavStatus()
  }
}

async function webdavUpload() {
  state.webdavSyncing = true
  try {
    const plan = await confirmChanges('upload', '', 'WebDAV 上传预览', '以下文件将写入新的云端版本。', '上传')
    if (!plan) return
    const result = await api.webdavUpload(plan.revision)
    if (result.success) {
      ElMessage.success(result.message || '上传成功')
      await loadWebdavBackups()
    } else {
      ElMessage.error(result.error || '上传失败')
    }
  } catch (error) {
    console.error('WebDAV 上传失败:', error)
    ElMessage.error('上传失败')
  } finally {
    state.webdavSyncing = false
  }
}

async function webdavDownload() {
  state.webdavSyncing = true
  try {
    const plan = await confirmChanges('webdav', '', '下载 WebDAV 版本',
      '云端版本将替换本地同步范围内的文件。仅本地存在的同步文件会删除。', '下载并恢复')
    if (!plan?.version) return
    const result = await api.restoreFromSync('webdav', plan.version, plan.revision)
    if (result.success) {
      ElMessage.success(result.message || '下载成功')
    } else {
      ElMessage.error(result.error || '下载失败')
    }
  } catch (error) {
    console.error('WebDAV 下载失败:', error)
    ElMessage.error('下载失败')
  } finally {
    state.webdavSyncing = false
  }
}

async function loadWebdavBackups() {
  try {
    const result = await api.listWebdavBackups()
    if (result.success && result.backups) {
      state.webdavBackups = result.backups
    }
  } catch (error) {
    console.error('加载远程备份列表失败:', error)
  }
}

async function deleteWebdavBackup(remotePath: string) {
  try {
    await ElMessageBox.confirm('确定要删除此远程备份吗？', '确认删除', {
      confirmButtonText: '删除',
      cancelButtonText: '取消',
      type: 'warning'
    })
  } catch { return }

  try {
    const result = await api.deleteWebdavBackup(remotePath)
    if (result.success) {
      ElMessage.success(result.message || '删除成功')
      await loadWebdavBackups()
    } else {
      ElMessage.error(result.error || '删除失败')
    }
  } catch (error) {
    console.error('删除远程备份失败:', error)
    ElMessage.error('删除失败')
  }
}

async function restoreFromUnified(item: { type: string; restore_id: string; message: string }) {
  try {
    const label = item.type === 'git' ? `Git 提交 ${item.restore_id.substring(0, 7)}` : item.message
    const plan = await confirmChanges(item.type, item.restore_id, '恢复 ' + label,
      item.type === 'git' ? '检出该提交中的文件，先提交当前更改。' : '云端版本将替换本地同步文件，注意下方删除项。', '恢复')
    if (!plan) return
    const result = await api.restoreFromSync(item.type, item.restore_id, plan.revision)
    if (result.success) {
      ElMessage.success(result.message || '恢复成功')
      await api.refreshData()
      await showSyncHistory()
    } else {
      ElMessage.error(result.error || '恢复失败')
    }
  } catch { ElMessage.error('恢复失败') }
}

onMounted(async () => {
  try { await waitForApi() } catch {}
  await loadDependenciesStatus()
  await loadSyncSettings()
  await loadGitStatus()
  await loadWebdavStatus()
  if (state.webdavSettings.server_url && state.webdavSettings.username) {
    await loadWebdavBackups()
  }
})
</script>

<style scoped>
.sync-section {
  display: flex;
  flex-direction: column;
  gap: 1.5rem;
}

.status-card {
  background-color: var(--bg-main);
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 1rem;
}

.status-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 1rem;
  padding-bottom: 0.75rem;
  border-bottom: 1px solid var(--border);
}

.status-label {
  font-weight: 600;
  color: var(--text-main);
}

.status-badge {
  padding: 0.25rem 0.75rem;
  border-radius: 12px;
  font-size: 0.75rem;
  font-weight: 500;
}

.status-badge.success {
  background-color: var(--success-light);
  color: var(--success);
}

.status-badge.warning {
  background-color: var(--warning-light);
  color: var(--warning);
}

.init-options {
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.init-option {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}

.init-option p {
  margin: 0;
  font-size: 0.875rem;
  color: var(--text-secondary);
}

.divider-text {
  text-align: center;
  color: var(--text-secondary);
  font-size: 0.875rem;
  position: relative;
}

.divider-text::before,
.divider-text::after {
  content: '';
  position: absolute;
  top: 50%;
  width: 40%;
  height: 1px;
  background-color: var(--border);
}

.divider-text::before { left: 0; }
.divider-text::after { right: 0; }

.repo-info {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}

.info-row {
  display: flex;
  align-items: flex-start;
  gap: 1rem;
}

.info-row .info-label {
  min-width: 80px;
  font-size: 0.813rem;
  color: var(--text-secondary);
}

.info-row .info-value {
  flex: 1;
  font-size: 0.875rem;
  color: var(--text-main);
}

.info-value.text-warning { color: var(--warning); }
.info-value.text-success { color: var(--success); }

.commit-info {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  flex-wrap: wrap;
}

.commit-info code {
  background-color: var(--bg-hover);
  padding: 0.125rem 0.375rem;
  border-radius: 4px;
  font-size: 0.75rem;
  color: var(--primary);
}

.sync-actions {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 1rem;
  padding: 1.5rem;
  background-color: var(--bg-main);
  border-radius: 8px;
  border: 1px solid var(--border);
}

.btn-lg {
  padding: 0.75rem 2rem;
  font-size: 1rem;
}

.action-group {
  display: flex;
  gap: 0.5rem;
}

.auto-sync-settings {
  padding-top: 1rem;
  border-top: 1px solid var(--border);
}

.section-divider {
  height: 1px;
  background-color: var(--border);
  margin: 2rem 0;
}

.sync-desc {
  font-size: 0.875rem;
  color: var(--text-secondary);
  margin-bottom: 1rem;
}

.webdav-config {
  background-color: var(--bg-main);
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 1rem;
}

.webdav-config .setting-item {
  padding: 0.75rem 0;
}

.webdav-config .setting-item:first-child {
  padding-top: 0;
}

.webdav-config .setting-item:last-child {
  border-bottom: none;
}

.config-actions {
  display: flex;
  gap: 0.5rem;
  justify-content: flex-end;
  margin-top: 1rem;
  padding-top: 1rem;
  border-top: 1px solid var(--border);
}

.remote-backups {
  margin-top: 1.5rem;
}

.remote-backups .setting-group-title {
  display: flex;
  align-items: center;
  gap: 0.5rem;
}

.backup-list {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}

.backup-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0.75rem 1rem;
  background-color: var(--bg-main);
  border-radius: 8px;
  border: 1px solid var(--border);
}

.backup-info {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.backup-name {
  font-size: 0.875rem;
  font-weight: 500;
  color: var(--text-main);
}

.backup-actions {
  display: flex;
  gap: 0.5rem;
}

/* 同步历史弹窗 */
.sync-history-overlay {
  position: fixed;
  top: 0; left: 0; right: 0; bottom: 0;
  background: rgba(0,0,0,0.5);
  display: flex; align-items: center; justify-content: center;
  z-index: 1000;
}
.sync-history-modal {
  background: var(--bg-card);
  border-radius: 12px;
  width: 90%; max-width: 520px; max-height: 70vh;
  display: flex; flex-direction: column;
  box-shadow: 0 20px 25px rgba(0,0,0,0.15);
}
.sync-history-header {
  display: flex; align-items: center; justify-content: space-between;
  padding: 0.75rem 1rem;
  border-bottom: 1px solid var(--border);
  font-weight: 600; font-size: 0.95rem;
}
.sync-history-close {
  width: 28px; height: 28px;
  display: flex; align-items: center; justify-content: center;
  border-radius: 6px; border: none; background: transparent;
  color: var(--text-light); cursor: pointer; transition: all 0.15s;
}
.sync-history-close:hover {
  background: var(--danger-light); color: var(--danger);
}
.sync-history-body {
  flex: 1; overflow-y: auto; padding: 0.5rem;
}
.sync-history-section { margin-bottom: 0.5rem; }
.sync-history-section-title {
  font-size: 0.8rem; font-weight: 600; color: var(--text-secondary);
  padding: 0.35rem 0.5rem; margin-bottom: 0.25rem;
}
.sync-history-list {
  display: flex; flex-direction: column; gap: 0.25rem;
}
.sync-history-item {
  display: flex; gap: 0.5rem; padding: 0.5rem;
  border-radius: 6px; border: 1px solid var(--border);
  align-items: flex-start;
}
.sync-history-item:hover { background: var(--bg-hover); }
.sync-history-icon { padding-top: 0.1rem; flex-shrink: 0; }
.sync-history-info { flex: 1; min-width: 0; }
.sync-history-meta {
  display: flex; align-items: center; gap: 0.5rem;
  font-size: 0.75rem; color: var(--text-secondary);
}
.sync-history-type { font-weight: 600; color: var(--text-main); }
.sync-history-msg {
  font-size: 0.8rem; color: var(--text-secondary);
  margin-top: 0.15rem;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.sync-history-restore {
  width: 26px; height: 26px; flex-shrink: 0;
  display: flex; align-items: center; justify-content: center;
  border-radius: 6px; border: none; background: transparent;
  color: var(--text-light); cursor: pointer; transition: all 0.15s;
  font-size: 0.75rem;
}
.sync-history-restore:hover {
  background: var(--primary-light); color: var(--primary);
}
</style>
