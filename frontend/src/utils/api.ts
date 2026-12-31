/**
 * 前后端API通信工具
 * 通过pywebview的JavaScript桥接调用Python后端
 */

// 类型定义
export interface Trigger {
  revision?: string
  id: string
  starred?: boolean
  // 触发方式
  trigger: string
  triggers?: string[]       // 多触发词
  regex?: string            // 正则触发
  triggerMode: 'single' | 'multiple' | 'regex'
  // 输出类型
  outputType: 'replace' | 'html' | 'markdown' | 'form' | 'image'
  replace: string
  html?: string
  markdown?: string
  image_path?: string
  form_layout?: string
  form_fields?: Record<string, any>
  paragraph?: boolean       // markdown 段落模式
  // 变量
  vars?: VarDefinition[]
  // 高级选项
  label?: string
  word?: boolean
  left_word?: boolean
  right_word?: boolean
  propagate_case?: boolean
  uppercase_style?: string
  force_mode?: 'clipboard' | 'keys'
  search_terms?: string[]
  comment?: string
  // 应用过滤
  filter_title?: string
  filter_exec?: string
  filter_class?: string
  // 元信息
  type: string              // 后端解析的简化类型标签（用于列表展示）
  tags: string[]
  tag_ids: string[]
  file_path: string
  file_name: string
  line_number?: number
  editor_mode?: string
  created_at?: string
  updated_at?: string
}

export interface VarDefinition {
  name: string
  type: 'shell' | 'script' | 'date' | 'echo' | 'clipboard' | 'choice' | 'random' | 'form' | 'match' | 'global'
  params?: Record<string, any>
  inject_vars?: boolean
  depends_on?: string[]
}

export interface EditRecord { id: string; time: string; label: string; files: string[] }

export interface ImportImpact { file: string; line: number; aliases: string[]; content: string }

export interface Tag {
  id: string
  name: string
  color: string
  description?: string
  count: number
  createdAt?: string
  updatedAt?: string
}

export interface EspansoInfo {
  config_dir: string
  match_dir: string
  install_dir: string | null
}

export interface AmberAppInfo {
  success: boolean
  app?: string
  version?: string
  build_id?: string
  commit?: string
  dirty?: boolean
  repository_url?: string
  license?: string
  description?: string
  frozen?: boolean
  os?: string
  os_version?: string
  architecture?: string
  python?: string
  update_repository?: string
  update_channel?: string
  update_poll_seconds?: number
  update_mirrors?: string[]
  error?: string
}

export interface AmberUpdateInstaller {
  name: string
  url: string
  sha256: string
  size: number
}

export interface AmberUpdateRelease {
  version: string
  tag: string
  name: string
  notes: string
  published_at: string
  installer: AmberUpdateInstaller
}

export interface AmberReleaseMessage {
  id: string
  title: string
  body: string
  level: 'info' | 'warning' | 'error'
  published_at: string
  expires_at: string
}

export interface AmberUpdateStatus {
  success: boolean
  configured?: boolean
  stage?: 'disabled' | 'idle' | 'checking' | 'up_to_date' | 'available' | 'downloading' | 'verifying' | 'ready' | 'installing' | 'error'
  message?: string
  error?: string
  check_error?: string
  current_version?: string
  repository?: string
  channel?: string
  feed_url?: string
  last_checked_at?: string
  update_available?: boolean
  latest?: AmberUpdateRelease | null
  broadcast?: AmberReleaseMessage | null
  progress?: number
  downloaded?: number
  total?: number
  source?: string
  installer_path?: string
  package_version?: string
}

export interface AmberAnnouncement {
  success: boolean
  content?: string
  content_hash?: string
  fetched_at?: string
  source?: string
  has_new?: boolean
  loading?: boolean
  error?: string
  source_page?: string
  poll_seconds?: number
}

export interface RefreshResult {
  success: boolean
  trigger_count?: number
  tag_count?: number
  error?: string
}

export interface MatchFileInfo {
  file_name: string
  auto_loaded: boolean
}

export interface AppConfig {
  file_name: string
  filter_type: string
  filter_value: string
  enable: boolean
  extra_includes_count?: number
  extra_excludes_count?: number
}

export interface AppConfigDetail extends AppConfig {
  revision: string
  filter_os: string
  extra_includes: string[]
  extra_excludes: string[]
  use_standard_includes: boolean | null
  includes: string[]
  excludes: string[]
  backend: string
  paste_shortcut: string
  inject_delay: number | null
  key_delay: number | null
  clipboard_threshold: number | null
  pre_paste_delay: number | null
}

// 检查pywebview API是否可用
function checkApiAvailable(): boolean {
  return !!(window as any).pywebview && !!(window as any).pywebview.api
}

/**
 * 等待 pywebview API 就绪
 * pywebview 注入完成后会触发 window.pywebviewready 事件
 */
export function waitForApi(timeout = 10000): Promise<void> {
  return new Promise((resolve, reject) => {
    if (checkApiAvailable()) {
      resolve()
      return
    }

    const timer = setTimeout(() => {
      window.removeEventListener('pywebviewready', onReady)
      reject(new Error('pywebview API timeout'))
    }, timeout)

    function onReady() {
      clearTimeout(timer)
      resolve()
    }

    window.addEventListener('pywebviewready', onReady, { once: true })
    if (checkApiAvailable()) {
      window.removeEventListener('pywebviewready', onReady)
      clearTimeout(timer)
      resolve()
    }
  })
}

/**
 * 调用Python API的通用方法
 */
async function callApi<T>(method: string, ...args: any[]): Promise<T> {
  if (!checkApiAvailable()) {
    console.warn('pywebview API not available, using mock data')
    throw new Error('API not available')
  }

  try {
    const api = (window as any).pywebview.api
    const result = await api[method](...args)
    return result as T
  } catch (error) {
    console.error(`API call failed: ${method}`, error)
    throw error
  }
}

/**
 * API方法集合
 */
export const api = {
  /**
   * 测试连接
   */
  async sayHello(): Promise<string> {
    return callApi<string>('say_hello')
  },

  async getAppInfo(): Promise<AmberAppInfo> {
    return callApi<AmberAppInfo>('get_app_info')
  },

  async getAppUpdateStatus(): Promise<AmberUpdateStatus> {
    return callApi<AmberUpdateStatus>('get_app_update_status')
  },

  async checkAppUpdate(): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('check_app_update')
  },

  async startAppUpdateDownload(): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('start_app_update_download')
  },

  async installAppUpdate(): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('install_app_update')
  },

  async getAnnouncement(): Promise<AmberAnnouncement> {
    return callApi<AmberAnnouncement>('get_announcement')
  },

  async refreshAnnouncement(): Promise<AmberAnnouncement> {
    return callApi<AmberAnnouncement>('refresh_announcement')
  },

  async markAnnouncementSeen(contentHash: string): Promise<AmberAnnouncement> {
    return callApi<AmberAnnouncement>('mark_announcement_seen', contentHash)
  },

  async openExternalUrl(url: string): Promise<{ success: boolean; error?: string }> {
    return callApi('open_external_url', url)
  },

  async showMainWindowForNotification(): Promise<{ success: boolean; error?: string }> {
    return callApi('show_main_window_for_notification')
  },

  async showAppUpdateWindow(): Promise<{ success: boolean; error?: string }> {
    return callApi('show_app_update_window')
  },

  async getAppLog(maxLines: number = 500): Promise<{ success: boolean; content?: string; path?: string; error?: string }> {
    return callApi('get_app_log', maxLines)
  },

  async openAppLogDirectory(): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('open_app_log_directory')
  },

  async exportAppDiagnostics(): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('export_app_diagnostics')
  },

  async openThirdPartyNotices(): Promise<{ success: boolean; error?: string }> {
    return callApi('open_third_party_notices')
  },

  /**
   * 获取所有triggers
   */
  previewYaml: (data: Partial<Trigger>, editingId: string) =>
    callApi<{success: boolean; yaml?: string; error?: string}>('preview_trigger_yaml', data, editingId),
  draft: (key: string, action: 'read'|'write'|'remove', text = '') =>
    callApi<{success: boolean; text?: string; error?: string}>('editor_draft', key, action, text),
  replaceOutputs: (ids:string[], find:string, replacement:string, revisions:Record<string,string|undefined>) =>
    callApi<{success:boolean; error?:string; count:number}>('replace_outputs', ids, find, replacement, revisions),
  listEdits: () => callApi<EditRecord[]>('list_edits'),
  undoEdit: (id: string, discard: boolean) => callApi<{success:boolean; error?:string}>('undo_edit', id, discard),

  previewScope: (file: string) => callApi<{success:boolean; files?: Record<string,string>; error?:string}>('preview_scope', file),

  async getWorkspace(fileName?: string) {
    return callApi<{triggers: Trigger[]; tags: Tag[]; files: string[]; errors: {file: string; message: string}[]}>('get_workspace', fileName)
  },

  async getTriggers(fileName?: string): Promise<Trigger[]> {
    return callApi<Trigger[]>('get_triggers', fileName)
  },

  /**
   * 获取所有配置文件名
   */
  async getFiles(): Promise<string[]> {
    return callApi<string[]>('get_files')
  },

  async createConfigFile(fileName: string): Promise<{ success: boolean; message?: string; file_name?: string; error?: string }> {
    return callApi('create_config_file', fileName)
  },

  async deleteConfigFile(fileName: string): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('delete_config_file', fileName)
  },

  async renameConfigFile(oldName: string, newName: string): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('rename_config_file', oldName, newName)
  },

  async getGlobalVars(fileName: string): Promise<{ success: boolean; revision?: string; global_vars?: any[]; error?: string }> {
    return callApi('get_global_vars', fileName)
  },

  async saveGlobalVars(fileName: string, globalVars: any[], revision: string): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('save_global_vars', fileName, globalVars, revision)
  },

  async getFileImports(fileName: string): Promise<{ success: boolean; revision?: string; imports?: string[]; error?: string }> {
    return callApi('get_file_imports', fileName)
  },

  async saveFileImports(fileName: string, imports: string[], revision: string): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('save_file_imports', fileName, imports, revision)
  },

  /**
   * 获取配置文件内容
   */
  async getFileContent(fileName: string): Promise<{ success: boolean; revision?: string; content?: string; error?: string }> {
    return callApi('get_file_content', fileName)
  },

  /**
   * 保存配置文件内容
   */
  async saveFileContent(fileName: string, content: string, revision?: string, create = false): Promise<{ success: boolean; diff?: string; content?: string; revision?: string; message?: string; error?: string }> {
    return callApi('save_file_content', fileName, content, revision, create)
  },

  /**
   * 获取所有tags
   */
  async getTags(): Promise<Tag[]> {
    return callApi<Tag[]>('get_tags')
  },

  /**
   * 刷新数据
   */
  async refreshData(): Promise<RefreshResult> {
    return callApi<RefreshResult>('refresh_data')
  },

  /**
   * 获取Espanso信息
   */
  async getEspansoInfo(): Promise<EspansoInfo> {
    return callApi<EspansoInfo>('get_espanso_info')
  },

  /**
   * 搜索triggers
   */
  async searchTriggers(keyword: string): Promise<Trigger[]> {
    return callApi<Trigger[]>('search_triggers', keyword)
  },

  /**
   * 按标签筛选triggers
   */
  async filterTriggersByTag(tagName: string): Promise<Trigger[]> {
    return callApi<Trigger[]>('filter_triggers_by_tag', tagName)
  },

  /**
   * 创建新的trigger
   */
  async createTrigger(triggerData: Partial<Trigger>, fileName: string = 'base.yml'): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('create_trigger', triggerData, fileName)
  },

  /**
   * 更新现有trigger
   */
  async updateTrigger(triggerId: string, newData: Partial<Trigger>): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('update_trigger', triggerId, newData)
  },

  /**
   * 删除trigger
   */
  async deleteTrigger(triggerId: string, revision?: string): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('delete_trigger', triggerId, revision)
  },

  async moveTrigger(triggerId: string, targetFile: string, revision?: string): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('move_trigger', triggerId, targetFile, revision)
  },

  async batchMutateTriggers(triggerIds: string[], targetFile: string | null = null, revisions?: Record<string, string | undefined>): Promise<{ success: boolean; count: number; error?: string }> {
    return callApi('batch_mutate_triggers', triggerIds, targetFile, revisions)
  },

  // ==================== 标签管理方法 ====================

  /**
   * 获取所有标签（带统计）
   */
  async getAllTags(): Promise<Tag[]> {
    return callApi<Tag[]>('get_all_tags')
  },

  /**
   * 创建新标签
   */
  async createTag(name: string, color: string = '#6366f1', description: string = ''): Promise<{ success: boolean; message?: string; tag?: Tag; error?: string }> {
    return callApi('create_tag', name, color, description)
  },

  /**
   * 更新标签
   */
  async updateTag(tagId: string, updates: { name?: string; color?: string; description?: string }): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('update_tag', tagId, updates.name, updates.color, updates.description)
  },

  /**
   * 删除标签
   */
  async deleteTag(tagId: string): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('delete_tag', tagId)
  },

  /**
   * 根据ID获取标签
   */
  async getTagById(tagId: string): Promise<{ success: boolean; tag?: Tag; error?: string }> {
    return callApi('get_tag_by_id', tagId)
  },

  /**
   * 为trigger添加标签
   */
  async addTriggerTag(triggerId: string, tagId: string, revision?: string): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('add_trigger_tag', triggerId, tagId, revision)
  },

  /**
   * 从trigger移除标签
   */
  async removeTriggerTag(triggerId: string, tagId: string, revision?: string): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('remove_trigger_tag', triggerId, tagId, revision)
  },

  /**
   * 获取 Emmet 配置
   */
  async getEmmetConfig(): Promise<{ success: boolean; config?: Record<string, any>; error?: string }> {
    return callApi('get_emmet_config')
  },

  /**
   * 保存 Emmet 配置
   */
  async saveEmmetConfig(config: Record<string, any>): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('save_emmet_config', config)
  },

  /**
   * 获取编辑器主题
   */
  async getEditorTheme(): Promise<{ success: boolean; theme?: string; error?: string }> {
    return callApi('get_editor_theme')
  },

  /**
   * 保存编辑器主题
   */
  async saveEditorTheme(theme: string): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('save_editor_theme', theme)
  },

  // ==================== 应用设置 ====================

  /**
   * 获取所有应用设置
   */
  async getAppSettings(): Promise<{ success: boolean; settings?: Record<string, any>; error?: string }> {
    return callApi('get_app_settings')
  },

  /**
   * 更新应用设置
   */
  async updateAppSettings(settings: Record<string, any>): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('update_app_settings', settings)
  },

  /**
   * 获取编辑器设置
   */
  async getEditorSettings(): Promise<{ success: boolean; settings?: Record<string, any>; error?: string }> {
    return callApi('get_editor_settings')
  },

  /**
   * 保存编辑器设置
   */
  async saveEditorSettings(settings: Record<string, any>): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('save_editor_settings', settings)
  },

  // ==================== 系统操作 ====================

  /**
   * 打开开发者工具
   */
  async openDevTools(): Promise<{ success: boolean; error?: string }> {
    return callApi('open_devtools')
  },

  /**
   * 是否开发模式（构建后为 false，控制右下角开发者工具按钮等）
   */
  async isDevMode(): Promise<{ success: boolean; dev?: boolean; error?: string }> {
    return callApi('is_dev_mode')
  },

  /**
   * 在文件管理器中打开配置目录
   */
  async openConfigDirectory(): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('open_config_directory')
  },

  /**
   * 在文件管理器中打开Match目录
   */
  async openMatchDirectory(): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('open_match_directory')
  },

  /**
   * 重启Espanso服务
   */
  async restartEspanso(): Promise<{ success: boolean; message?: string; error?: string; output?: string }> {
    return callApi('restart_espanso')
  },

  /**
   * 获取Espanso运行状态
   */
  async getEspansoStatus(): Promise<{ success: boolean; running?: boolean; status?: string; error?: string }> {
    return callApi('get_espanso_status')
  },

  /**
   * 获取开机自启动状态
   */
  async getAutostartStatus(): Promise<{ success: boolean; enabled?: boolean; error?: string }> {
    return callApi('get_autostart_status')
  },

  /**
   * 设置开机自启动
   */
  async setAutostart(enable: boolean): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('set_autostart', enable)
  },

  /**
   * 获取启动时是否显示窗口
   */
  async getShowOnStartup(): Promise<{ success: boolean; show_on_startup?: boolean; error?: string }> {
    return callApi('get_show_on_startup')
  },

  /**
   * 设置启动时是否显示窗口
   */
  async setShowOnStartup(show: boolean): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('set_show_on_startup', show)
  },

  // ==================== 快捷键设置 ====================

  /**
   * 获取快捷键设置
   */
  async getHotkeySettings(): Promise<{ success: boolean; hotkeys?: Record<string, string>; error?: string }> {
    return callApi('get_hotkey_settings')
  },

  /**
   * 保存快捷键设置
   */
  async saveHotkeySettings(hotkeys: Record<string, string>): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('save_hotkey_settings', hotkeys)
  },

  async getHotkeySuppressMode(): Promise<{ success: boolean; suppress?: boolean; error?: string }> {
    return callApi('get_hotkey_suppress')
  },

  async saveHotkeySuppressMode(suppress: boolean): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('save_hotkey_suppress', suppress)
  },

  // ==================== Espanso 检测和管理 ====================

  /**
   * 获取 Espanso 系统信息（综合）
   */
  async getEspansoSystemInfo(): Promise<{
    success: boolean
    installed?: boolean
    running?: boolean
    version?: string
    config_path?: string
    config_exists?: boolean
    platform?: string
    install_instructions?: any
    error?: string
  }> {
    return callApi('get_espanso_system_info')
  },

  /**
   * 检查 Espanso 是否已安装
   */
  async isEspansoInstalled(): Promise<{ success: boolean; installed?: boolean; error?: string }> {
    return callApi('is_espanso_installed')
  },

  /**
   * 检查 Espanso 是否正在运行
   */
  async isEspansoRunning(): Promise<{ success: boolean; running?: boolean; error?: string }> {
    return callApi('is_espanso_running')
  },

  /**
   * 获取 Espanso 版本
   */
  async getEspansoVersion(): Promise<{ success: boolean; version?: string; error?: string }> {
    return callApi('get_espanso_version')
  },

  /**
   * 启动 Espanso 服务
   */
  async startEspanso(): Promise<{ success: boolean; message?: string; output?: string; error?: string }> {
    return callApi('start_espanso')
  },

  /**
   * 停止 Espanso 服务
   */
  async stopEspanso(): Promise<{ success: boolean; message?: string; output?: string; error?: string }> {
    return callApi('stop_espanso')
  },

  /**
   * 获取 Espanso 安装指南
   */
  async getEspansoInstallInstructions(): Promise<{ success: boolean; instructions?: any; error?: string }> {
    return callApi('get_espanso_install_instructions')
  },

  // ==================== 备份与恢复 ====================

  /**
   * 导出配置到 ZIP 文件
   */
  async exportConfig(outputPath?: string): Promise<{ success: boolean; path?: string; message?: string; error?: string }> {
    return callApi('export_config', outputPath)
  },

  /**
   * 从 ZIP 文件导入配置
   */
  previewRestore: (kind: string, source: string, overwrite = true) => callApi<{
    success:boolean; error?:string; revision:string; version?:string
    files:{name:string; action:string; diff:string}[]
  }>('preview_restore', kind, source, overwrite),

  async importConfig(zipPath: string, overwrite?: boolean, revision?: string): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('import_config', zipPath, overwrite || false, revision)
  },

  /**
   * 列出所有备份文件
   */
  async listBackups(): Promise<{ success: boolean; backups?: any[]; error?: string }> {
    return callApi('list_backups')
  },

  /**
   * 删除备份文件
   */
  async deleteBackup(backupPath: string): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('delete_backup', backupPath)
  },

  /**
   * 获取备份文件信息
   */
  async getBackupInfo(zipPath: string): Promise<{ success: boolean; metadata?: any; files?: any[]; total_files?: number; error?: string }> {
    return callApi('get_backup_info', zipPath)
  },

  async selectBackupFile(): Promise<string | null> {
    return callApi('select_file_dialog', 'backup')
  },

  // ==================== Git 远程同步 ====================

  /**
   * 检查 Git 是否可用
   */
  async isGitAvailable(): Promise<{ success: boolean; available?: boolean; error?: string }> {
    return callApi('is_git_available')
  },

  /**
   * 获取 Git 仓库状态
   */
  async getGitRepoStatus(): Promise<{
    success: boolean
    initialized?: boolean
    remote_url?: string | null
    branch?: string | null
    has_changes?: boolean
    last_commit?: {
      sha: string
      message: string
      author: string
      date: string
    } | null
    error?: string
  }> {
    return callApi('get_git_repo_status')
  },

  /**
   * 初始化 Git 仓库
   */
  async initGitRepo(remoteUrl?: string): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('init_git_repo', remoteUrl)
  },

  /**
   * 设置远程仓库地址
   */
  async setGitRemote(remoteUrl: string): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('set_git_remote', remoteUrl)
  },

  /**
   * Git 提交更改
   */
  async gitCommit(message?: string): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('git_commit', message)
  },

  /**
   * Git 推送到远程
   */
  async gitPush(): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('git_push')
  },

  /**
   * Git 从远程拉取
   */
  async gitPull(): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('git_pull')
  },

  /**
   * Git 完整同步（提交+拉取+推送）
   */
  async gitSyncWithRemote(): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('git_sync_with_remote')
  },

  /**
   * 获取 Git 同步设置
   */
  async getGitSettings(): Promise<{
    success: boolean
    settings?: {
      enabled: boolean
      remote_url: string
      username: string
      password: string
    }
    error?: string
  }> {
    return callApi('get_git_settings')
  },

  /**
   * 保存 Git 同步设置
   */
  async saveGitSettings(settings: {
    enabled: boolean
    remote_url: string
    username: string
    password: string
  }): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('save_git_settings', settings)
  },

  // ==================== WebDAV 远程同步 ====================

  /**
   * 检查 WebDAV 是否可用
   */
  async isWebdavAvailable(): Promise<{ success: boolean; available?: boolean; error?: string }> {
    return callApi('is_webdav_available')
  },

  /**
   * 测试 WebDAV 连接
   */
  async testWebdavConnection(settings?: {
    server_url: string
    username: string
    password: string
    remote_path: string
  }): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('test_webdav_connection', settings)
  },

  /**
   * 上传配置到 WebDAV
   */
  async webdavUpload(revision?: string): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('webdav_upload', revision)
  },

  /**
   * 从 WebDAV 下载配置
   */
  async webdavDownload(overwrite?: boolean): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('webdav_download', overwrite || false)
  },

  /**
   * 列出远程备份
   */
  async listWebdavBackups(): Promise<{
    success: boolean
    backups?: Array<{ name: string; path: string }>
    error?: string
  }> {
    return callApi('list_webdav_backups')
  },

  /**
   * 删除远程备份
   */
  async deleteWebdavBackup(remotePath: string): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('delete_webdav_backup', remotePath)
  },

  /**
   * 获取 WebDAV 同步设置
   */
  async getWebdavSettings(): Promise<{
    success: boolean
    settings?: {
      enabled: boolean
      server_url: string
      username: string
      password: string
      remote_path: string
    }
    error?: string
  }> {
    return callApi('get_webdav_settings')
  },

  /**
   * 保存 WebDAV 同步设置
   */
  async saveWebdavSettings(settings: {
    enabled: boolean
    server_url: string
    username: string
    password: string
    remote_path: string
  }): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('save_webdav_settings', settings)
  },

  /**
   * WebDAV 同步
   */
  async webdavSync(): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('webdav_sync')
  },

  /**
   * 立即同步所有已启用的同步方式
   */
  async syncAll(force: boolean = true): Promise<{ success: boolean; results?: Record<string, { success: boolean; message: string }>; error?: string }> {
    return callApi('sync_all', force)
  },

  /**
   * 获取统一同步设置
   */
  async getSyncSettings(): Promise<{ success: boolean; settings?: { auto_sync: boolean; sync_interval: number; sync_on_change: boolean }; error?: string }> {
    return callApi('get_sync_settings')
  },

  /**
   * 保存统一同步设置
   */
  async saveSyncSettings(settings: { auto_sync: boolean; sync_interval: number; sync_on_change: boolean }): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('save_sync_settings', settings)
  },

  /**
   * 检查配置是否有变更
   */
  async checkConfigChanged(): Promise<{ success: boolean; has_changes?: boolean; error?: string }> {
    return callApi('check_config_changed')
  },

  /**
   * 获取统一同步历史
   */
  async getUnifiedSyncHistory(): Promise<{ success: boolean; history?: Array<{ time: string; type: string; message: string; restore_id: string; restorable: boolean }>; error?: string }> {
    return callApi('get_unified_sync_history')
  },

  /**
   * 从同步历史恢复
   */
  async restoreFromSync(syncType: string, restoreId: string, revision?: string): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('restore_from_sync', syncType, restoreId, revision)
  },

  // ==================== 同步配置令牌 ====================

  async exportSyncToken(): Promise<{ success: boolean; token?: string; error?: string }> {
    return callApi('export_sync_token')
  },

  async importSyncToken(token: string): Promise<{ success: boolean; message?: string; config?: any; error?: string }> {
    return callApi('import_sync_token', token)
  },

  async previewSyncToken(token: string): Promise<{ success: boolean; config?: any; error?: string }> {
    return callApi('preview_sync_token', token)
  },

  // ==================== 核心引擎安装 ====================

  async checkCoreEngine(): Promise<{ success: boolean; installed?: boolean; installed_str?: string; running?: boolean; running_str?: string; version?: string; error?: string }> {
    return callApi('check_core_engine')
  },

  async startCoreInstall(): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('start_core_install')
  },

  async getInstallProgress(): Promise<{ success: boolean; stage?: string; progress?: number; message?: string; error?: string; speed?: string; downloaded?: number; total?: number; source?: string }> {
    return callApi('get_install_progress')
  },

  async startCoreEngine(): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('start_core_engine')
  },

  // ==================== 同步冲突处理 ====================

  async resolveGitConflict(strategy: string): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('resolve_git_conflict', strategy)
  },

  async checkWebdavConflict(): Promise<{ success: boolean; has_conflict?: boolean; error?: string }> {
    return callApi('check_webdav_conflict')
  },

  // ==================== 冲突检测 ====================

  async detectTriggerConflicts(): Promise<{ success: boolean; conflicts?: any[]; count?: number; error?: string }> {
    return callApi('detect_trigger_conflicts')
  },

  // ==================== 触发词统计 ====================

  async getTriggerStats(): Promise<{ success: boolean; stats?: Record<string, { count: number; last_used: string | null; starred: boolean }>; error?: string }> {
    return callApi('get_trigger_stats')
  },

  async scanTriggerLog(): Promise<{ success: boolean; new_matches?: number; message?: string; error?: string }> {
    return callApi('scan_trigger_log')
  },

  async toggleTriggerStar(triggerId: string, revision?: string): Promise<{ success: boolean; starred?: boolean; error?: string }> {
    return callApi('toggle_trigger_star', triggerId, revision)
  },

  // ==================== 触发词导入导出 ====================

  /**
   * 导出触发词
   */
  async exportTriggers(triggerIds: string[], format: string = 'json', revisions?: Record<string, string | undefined>): Promise<{ success: boolean; content?: string; filename?: string; format?: string; error?: string }> {
    return callApi('export_triggers', { trigger_ids: triggerIds, format, revisions })
  },

  /**
   * 解析本地导入文件
   */
  async parseImportFile(filePath: string): Promise<{ success: boolean; triggers?: any[]; format?: string; conflicts?: string[]; revision?: string; affected?: ImportImpact[]; error?: string }> {
    return callApi('parse_import_file', filePath)
  },

  /**
   * 从 URL 解析导入
   */
  async parseImportUrl(url: string): Promise<{ success: boolean; triggers?: any[]; format?: string; conflicts?: string[]; revision?: string; affected?: ImportImpact[]; error?: string }> {
    return callApi('parse_import_url', url)
  },

  /**
   * 执行导入触发词
   */
  async importTriggers(triggers: any[], targetFile: string = 'base.yml', conflictMode: string = 'skip', revision?: string): Promise<{ success: boolean; imported?: number; skipped?: number; overwritten?: number; message?: string; error?: string }> {
    return callApi('import_triggers', { triggers, target_file: targetFile, conflict_mode: conflictMode, revision })
  },

  // ==================== 依赖管理 ====================

  /**
   * 获取依赖状态
   */
  async getDependenciesStatus(): Promise<{
    success: boolean
    dependencies?: Record<string, {
      installed: boolean
      package_spec: string
      description: string
      import_name: string
      display_name?: string
      install_method?: string
      reason?: string
      runtime_path?: string
    }>
    error?: string
  }> {
    return callApi('get_dependencies_status')
  },

  /**
   * 安装指定依赖
   */
  async installDependency(depName: string): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('install_dependency', depName)
  },

  /**
   * 安装所有缺失的依赖
   */
  async installAllDependencies(): Promise<{
    success: boolean
    results?: Record<string, [boolean, string]>
    summary?: string
    error?: string
  }> {
    return callApi('install_all_dependencies')
  },

  // ==================== 应用配置管理 ====================

  /**
   * 获取所有应用配置列表
   */
  async getAppConfigs(): Promise<{ success: boolean; configs?: AppConfig[]; error?: string }> {
    return callApi('get_app_configs')
  },

  /**
   * 获取单个应用配置
   */
  async getAppConfig(fileName: string): Promise<{ success: boolean; config?: AppConfigDetail; error?: string }> {
    return callApi('get_app_config', fileName)
  },

  /**
   * 保存应用配置
   */
  async saveAppConfig(fileName: string, config: Partial<AppConfigDetail>): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('save_app_config', fileName, config)
  },

  /**
   * 新建应用配置
   */
  async createAppConfig(fileName: string): Promise<{ success: boolean; message?: string; file_name?: string; error?: string }> {
    return callApi('create_app_config', fileName)
  },

  /**
   * 删除应用配置
   */
  async deleteAppConfig(fileName: string): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('delete_app_config', fileName)
  },

  /**
   * 获取 match 文件列表（用于 extra_includes 选择器）
   */
  async getMatchFiles(): Promise<{ success: boolean; files?: string[]; error?: string }> {
    return callApi('get_match_files')
  },

  /**
   * 重启自动同步定时器
   */
  async restartAutoSync(): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('restart_auto_sync')
  },

  /**
   * 获取同步历史记录
   */
  async getSyncHistory(): Promise<{ success: boolean; history?: Array<{ time: string; type: string; success: boolean; message: string }>; error?: string }> {
    return callApi('get_sync_history')
  },

  /**
   * 获取 Git 提交历史
   */
  async getGitCommitHistory(maxCount?: number): Promise<{ success: boolean; commits?: Array<{ sha: string; sha_short: string; message: string; author: string; date: string }>; error?: string }> {
    return callApi('get_git_commit_history', maxCount || 30)
  },

  /**
   * 恢复到指定 Git 提交
   */
  async restoreGitCommit(sha: string): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('restore_git_commit', sha)
  },

  /**
   * 打开备份文件夹
   */
  async openBackupFolder(): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('open_backup_folder')
  },

  /**
   * 获取 espanso default.yml 选项
   */
  async getEspansoOption(key: string): Promise<{ success: boolean; value?: any; error?: string }> {
    return callApi('get_espanso_option', key)
  },

  /**
   * 设置 espanso default.yml 选项
   */
  async setEspansoOption(key: string, value: any): Promise<{ success: boolean; message?: string; error?: string }> {
    // pywebview 直接传 false 作为参数会被序列化为 None，包在对象里传
    return callApi('set_espanso_option', { key, value })
  },

  /**
   * 设置 espanso 统计开关（stats.enabled）
   */
  async setStatsEnabled(enabled: boolean): Promise<{ success: boolean; message?: string; error?: string }> {
    // pywebview 直接传 bool 参数会被序列化为 None，用字符串参数规避
    return callApi('set_stats_enabled', enabled ? 'yes' : 'no')
  },

  /**
   * 获取 match 文件列表（含自动加载状态）
   */
  async getMatchFileList(): Promise<{ success: boolean; files?: MatchFileInfo[]; error?: string }> {
    return callApi('get_match_file_list')
  },

  /**
   * 获取已安装的 espanso 包
   */
  async getInstalledPackages(): Promise<{ success: boolean; packages?: EspansoPackage[]; error?: string }> {
    return callApi('get_installed_packages')
  },

  /**
   * 安装 espanso 包
   */
  async installPackage(data: {
    name: string; version?: string; force?: boolean;
    external?: boolean; git_url?: string; git_branch?: string; use_native_git?: boolean;
  }): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('install_package', data)
  },

  /**
   * 卸载 espanso 包
   */
  async uninstallPackage(name: string): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('uninstall_package', name)
  },

  /**
   * 更新 espanso 包（name 可为 all）
   */
  async updatePackage(name: string): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('update_package', name)
  },

  /**
   * 获取 Espanso Hub 包索引
   */
  async getHubPackages(forceRefresh: boolean = false): Promise<{ success: boolean; packages?: HubPackageInfo[]; error?: string }> {
    return callApi('get_hub_packages', forceRefresh)
  },

  /**
   * 打开包目录
   */
  async openPackagesDirectory(): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('open_packages_directory')
  },

  /**
   * 读取 espanso 运行日志
   */
  async getEspansoLog(maxLines: number = 500): Promise<{ success: boolean; content?: string; path?: string; error?: string }> {
    return callApi('get_espanso_log', maxLines)
  },

  /**
   * 打开日志所在目录
   */
  async openLogDirectory(): Promise<{ success: boolean; message?: string; error?: string }> {
    return callApi('open_log_directory')
  },

  /**
   * 检测 Amber 之前的活动窗口（#detect# 的 GUI 等价物）
   */
  async detectPreviousWindow(): Promise<{
    success: boolean; title?: string; class?: string;
    exec?: string; exe_name?: string; pid?: number; error?: string;
  }> {
    return callApi('detect_previous_window')
  }
}

export interface EspansoPackage {
  name: string
  title: string
  description: string
  version: string
  author: string
  homepage?: string
  tags?: string[]
  legacy: boolean
  parse_error?: string
}

export interface HubPackageInfo {
  name: string
  title: string
  author: string
  description: string
  version: string
}

/**
 * 开发环境下的Mock数据
 */
export const mockData = {
  triggers: [
    {
      id: 'mock_1',
      trigger: ':hello',
      replace: 'Hello, World!',
      type: 'text' as const,
      tags: ['Common Replies'],
      file_path: 'mock/base.yml',
      file_name: 'base.yml',
      label: 'Greeting',
    },
    {
      id: 'mock_2',
      trigger: ':email',
      replace: 'example@email.com',
      type: 'text' as const,
      tags: ['Personal Info'],
      file_path: 'mock/personal.yml',
      file_name: 'personal.yml',
      label: 'Email Address',
    },
    {
      id: 'mock_3',
      trigger: ':date',
      replace: '{{currentDate}}',
      type: 'dynamic' as const,
      tags: ['Text Templates'],
      file_path: 'mock/templates.yml',
      file_name: 'templates.yml',
      label: 'Current Date',
    },
  ],
  tags: [
    { name: 'Common Replies', count: 5, color: 'blue' },
    { name: 'Personal Info', count: 3, color: 'green' },
    { name: 'Text Templates', count: 8, color: 'purple' },
  ],
}

/**
 * 开发模式下使用Mock数据
 */
export function useMockApi() {
  return {
    async getTriggers() {
      return mockData.triggers
    },
    async getTags() {
      return mockData.tags
    },
    async searchTriggers(keyword: string) {
      return mockData.triggers.filter(
        t =>
          t.trigger.includes(keyword) ||
          t.replace.includes(keyword) ||
          t.label?.includes(keyword)
      )
    },
    async filterTriggersByTag(tagName: string) {
      return mockData.triggers.filter(t => t.tags.includes(tagName))
    },
  }
}
