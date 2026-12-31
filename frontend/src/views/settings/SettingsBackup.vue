<template>
  <div class="settings-section">
    <h2 class="section-title">备份与恢复</h2>
    <button class="btn btn-secondary" @click="importExternalBackup" :disabled="state.backupLoading">导入外部 ZIP 备份</button>

    <!-- 自动备份设置 -->
    <div class="auto-backup-section">
      <h3 class="subsection-title">
        <i class="fas fa-clock"></i>
        自动备份
      </h3>

      <div class="setting-item">
        <div class="setting-label">
          <label>启用自动备份</label>
          <span class="setting-desc">定期自动创建配置备份</span>
        </div>
        <div class="setting-control">
          <label class="switch">
            <input type="checkbox" v-model="state.autoBackupSettings.enabled" @change="saveAutoBackupSettings">
            <span class="slider"></span>
          </label>
        </div>
      </div>

      <div v-if="state.autoBackupSettings.enabled" class="setting-item">
        <div class="setting-label">
          <label>备份间隔</label>
          <span class="setting-desc">自动备份的时间间隔</span>
        </div>
        <div class="setting-control">
          <select v-model.number="state.autoBackupSettings.interval" @change="saveAutoBackupSettings" class="form-select">
            <option :value="30">30 分钟</option>
            <option :value="60">1 小时</option>
            <option :value="180">3 小时</option>
            <option :value="360">6 小时</option>
            <option :value="720">12 小时</option>
            <option :value="1440">24 小时</option>
          </select>
        </div>
      </div>

      <div v-if="state.autoBackupSettings.enabled" class="setting-item">
        <div class="setting-label">
          <label>最大保留备份</label>
          <span class="setting-desc">保留最近的 N 个备份文件</span>
        </div>
        <div class="setting-control">
          <select v-model.number="state.autoBackupSettings.max_backups" @change="saveAutoBackupSettings" class="form-select">
            <option :value="5">5 个</option>
            <option :value="10">10 个</option>
            <option :value="20">20 个</option>
            <option :value="50">50 个</option>
          </select>
        </div>
      </div>
    </div>

    <!-- 手动备份 -->
    <div class="manual-backup-section">
      <h3 class="subsection-title">
        <i class="fas fa-save"></i>
        手动备份
      </h3>

      <div class="setting-item">
        <div class="setting-label">
          <label>创建备份</label>
          <span class="setting-desc">导出所有配置到 ZIP 文件（包含应用配置和 Espanso 配置）</span>
        </div>
        <div class="setting-control">
          <button class="btn btn-primary" @click="createBackup" :disabled="state.backupLoading">
            <i class="fas fa-download"></i>
            {{ state.backupLoading ? '正在导出...' : '创建备份' }}
          </button>
        </div>
      </div>
    </div>

    <!-- 备份列表 -->
    <div class="backup-list-section">
      <h3 class="subsection-title">
        <i class="fas fa-history"></i>
        备份历史
        <button class="btn-refresh" @click="loadBackupList" title="刷新">
          <i class="fas fa-sync-alt"></i>
        </button>
        <button class="btn-refresh" @click="openBackupFolder" title="打开备份目录">
          <i class="fas fa-folder-open"></i>
        </button>
      </h3>

      <div v-if="state.backups.length === 0" class="empty-backup">
        <i class="fas fa-archive"></i>
        <p>暂无备份记录</p>
      </div>

      <div v-else class="backup-list">
        <div v-for="backup in state.backups" :key="backup.path" class="backup-item">
          <div class="backup-info">
            <span class="backup-name">{{ backup.name }}</span>
            <span class="backup-meta">
              {{ formatFileSize(backup.size) }} · {{ formatDate(backup.created_at) }}
            </span>
          </div>
          <div class="backup-actions">
            <button class="btn-icon-sm" @click="restoreFromBackup(backup.path)" title="合并导入此备份">
              <i class="fas fa-undo"></i>
            </button>
            <button class="btn-icon-sm danger" @click="deleteBackup(backup.path)" title="删除备份">
              <i class="fas fa-trash"></i>
            </button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { reactive, onMounted } from 'vue'
import { api } from '../../utils/api'
import { confirmChanges } from './confirmChanges'
import { ElMessage, ElMessageBox } from 'element-plus'
import './settings-shared.css'

const state = reactive({
  backupLoading: false,
  backups: [] as any[],
  autoBackupSettings: {
    enabled: false,
    interval: 60,
    max_backups: 10,
  },
})

async function loadAutoBackupSettings() {
  try {
    const result = await api.getAppSettings()
    if (result.success && result.settings?.auto_backup) {
      Object.assign(state.autoBackupSettings, result.settings.auto_backup)
    }
  } catch (error) {
    console.error('加载自动备份设置失败:', error)
  }
}

async function saveAutoBackupSettings() {
  try {
    const result = await api.updateAppSettings({ auto_backup: { ...state.autoBackupSettings } })
    if (result.success) {
      ElMessage.success('自动备份设置已保存')
    } else {
      ElMessage.error(result.error || '保存失败')
    }
  } catch (error) {
    console.error('保存自动备份设置失败:', error)
    ElMessage.error('保存失败')
  }
}

async function openBackupFolder() {
  try {
    const result = await api.openBackupFolder()
    if (!result.success) {
      ElMessage.error(result.error || '打开目录失败')
    }
  } catch (e) {
    ElMessage.error('打开目录失败')
  }
}

async function loadBackupList() {
  try {
    const result = await api.listBackups()
    if (result.success && result.backups) {
      state.backups = result.backups
    }
  } catch (error) {
    console.error('加载备份列表失败:', error)
  }
}

async function createBackup() {
  state.backupLoading = true
  try {
    const result = await api.exportConfig()
    if (result.success) {
      ElMessage.success(`备份已创建: ${result.path}`)
      await loadBackupList()
    } else {
      ElMessage.error(result.error || '创建备份失败')
    }
  } catch (error) {
    console.error('创建备份失败:', error)
    ElMessage.error('创建备份失败')
  } finally {
    state.backupLoading = false
  }
}

async function restoreFromBackup(backupPath: string) {
  try {
    const plan = await confirmChanges('backup', backupPath, '合并导入备份',
      '覆盖同名文件，保留其余本地文件。写入前自动备份，恢复结果不会自动上传。', '合并导入')
    if (!plan) return
    const result = await api.importConfig(backupPath, true, plan.revision)
    if (result.success) {
      ElMessage.success(result.message || '恢复成功')
      await loadBackupList()
    } else {
      ElMessage.error(result.error || '恢复失败')
    }
  } catch (error) {
    if (error !== 'cancel') {
      console.error('恢复备份失败:', error)
      ElMessage.error('恢复失败')
    }
  }
}

async function importExternalBackup() {
  try {
    const path = await api.selectBackupFile()
    if (path) await restoreFromBackup(path)
  } catch { ElMessage.error('无法选择备份文件') }
}

async function deleteBackup(backupPath: string) {
  try {
    await ElMessageBox.confirm('确定要删除此备份吗？此操作不可撤销。', '确认删除', {
      confirmButtonText: '删除',
      cancelButtonText: '取消',
      type: 'warning'
    })
    const result = await api.deleteBackup(backupPath)
    if (result.success) {
      ElMessage.success(result.message || '备份已删除')
      await loadBackupList()
    } else {
      ElMessage.error(result.error || '删除失败')
    }
  } catch (error) {
    if (error !== 'cancel') {
      console.error('删除备份失败:', error)
      ElMessage.error('删除失败')
    }
  }
}

function formatFileSize(bytes: number): string {
  if (bytes < 1024) return bytes + ' B'
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB'
  return (bytes / (1024 * 1024)).toFixed(1) + ' MB'
}

function formatDate(dateStr: string): string {
  try {
    const date = new Date(dateStr)
    return date.toLocaleString('zh-CN')
  } catch {
    return dateStr
  }
}

onMounted(async () => {
  try { await waitForApi() } catch {}
  await loadAutoBackupSettings()
  await loadBackupList()
})
</script>

<style scoped>
.auto-backup-section {
  margin-bottom: 2rem;
  padding-bottom: 2rem;
  border-bottom: 1px solid var(--border);
}

.manual-backup-section {
  margin-top: 1.5rem;
}

.backup-list-section {
  margin-top: 2rem;
  padding-top: 1.5rem;
  border-top: 1px solid var(--border);
}

.empty-backup {
  text-align: center;
  padding: 2rem;
  color: var(--text-secondary);
}

.empty-backup i {
  font-size: 2rem;
  margin-bottom: 0.5rem;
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

.backup-meta {
  font-size: 0.75rem;
  color: var(--text-secondary);
}

.backup-actions {
  display: flex;
  gap: 0.5rem;
}
</style>
