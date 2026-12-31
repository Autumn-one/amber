<template>
  <div class="settings-section">
    <h2 class="section-title">Espanso 配置</h2>

    <div class="setting-item">
      <div class="setting-label">
        <label>配置目录</label>
        <span class="setting-desc">Espanso 配置文件存放位置</span>
      </div>
      <div class="setting-control">
        <div class="path-display">
          <input type="text" v-model="state.espansoInfo.config_dir" readonly class="form-control">
          <button class="btn-icon" @click="openConfigDir">
            <i class="fas fa-folder-open"></i>
          </button>
        </div>
      </div>
    </div>

    <div class="setting-item">
      <div class="setting-label">
        <label>Match 目录</label>
        <span class="setting-desc">触发词配置文件存放位置</span>
      </div>
      <div class="setting-control">
        <div class="path-display">
          <input type="text" v-model="state.espansoInfo.match_dir" readonly class="form-control">
          <button class="btn-icon" @click="openMatchDir">
            <i class="fas fa-folder-open"></i>
          </button>
        </div>
      </div>
    </div>

    <div class="setting-item">
      <div class="setting-label">
        <label>重启 Espanso</label>
        <span class="setting-desc">重启 Espanso 服务以应用配置更改</span>
      </div>
      <div class="setting-control">
        <button class="btn btn-outline" @click="openLogViewer">
          <i class="fas fa-file-alt"></i>
          查看日志
        </button>
        <button class="btn btn-outline" @click="restartEspanso">
          <i class="fas fa-sync-alt"></i>
          重启服务
        </button>
      </div>
    </div>

    <h3 class="subsection-title" style="margin-top: 1.5rem;"><i class="fas fa-bell"></i> 通知与行为</h3>

    <div class="setting-item">
      <div class="setting-label">
        <label>显示通知</label>
        <span class="setting-desc">Espanso 配置重载等事件的系统通知</span>
      </div>
      <div class="setting-control">
        <el-switch v-model="state.espansoOptions.show_notifications" @change="saveEspansoOption('show_notifications', state.espansoOptions.show_notifications)" />
      </div>
    </div>

    <div class="setting-item">
      <div class="setting-label">
        <label>显示托盘图标</label>
        <span class="setting-desc">在系统托盘显示 Espanso 图标</span>
      </div>
      <div class="setting-control">
        <el-switch v-model="state.espansoOptions.show_icon" @change="saveEspansoOption('show_icon', state.espansoOptions.show_icon)" />
      </div>
    </div>

    <div class="setting-item">
      <div class="setting-label">
        <label>使用统计</label>
        <span class="setting-desc">记录触发词使用数据（Amber 的使用统计功能依赖此开关，修改后需重启 Espanso）</span>
      </div>
      <div class="setting-control">
        <el-switch v-model="state.espansoOptions.stats_enabled" @change="saveStatsEnabled(state.espansoOptions.stats_enabled)" />
      </div>
    </div>

    <div class="setting-item">
      <div class="setting-label">
        <label>自动重载</label>
        <span class="setting-desc">配置文件变更时自动重载（关闭后需手动重启）</span>
      </div>
      <div class="setting-control">
        <el-switch v-model="state.espansoOptions.auto_restart" @change="saveEspansoOption('auto_restart', state.espansoOptions.auto_restart)" />
      </div>
    </div>

    <h3 class="subsection-title" style="margin-top: 1.5rem;"><i class="fas fa-keyboard"></i> 快捷键与触发</h3>

    <div class="setting-item">
      <div class="setting-label">
        <label>切换按键</label>
        <span class="setting-desc">双击此按键可快速启用/禁用 Espanso</span>
      </div>
      <div class="setting-control">
        <el-select v-model="state.espansoOptions.toggle_key" @change="saveEspansoOption('toggle_key', state.espansoOptions.toggle_key || null)" style="width: 160px;">
          <el-option value="OFF" label="关闭" />
          <el-option value="CTRL" label="Ctrl" />
          <el-option value="ALT" label="Alt" />
          <el-option value="SHIFT" label="Shift" />
          <el-option value="META" label="Meta (Win)" />
          <el-option value="LEFT_CTRL" label="左 Ctrl" />
          <el-option value="RIGHT_CTRL" label="右 Ctrl" />
          <el-option value="LEFT_ALT" label="左 Alt" />
          <el-option value="RIGHT_ALT" label="右 Alt" />
          <el-option value="LEFT_SHIFT" label="左 Shift" />
          <el-option value="RIGHT_SHIFT" label="右 Shift" />
          <el-option value="LEFT_META" label="左 Meta" />
          <el-option value="RIGHT_META" label="右 Meta" />
        </el-select>
      </div>
    </div>

    <div class="setting-item">
      <div class="setting-label">
        <label>搜索栏快捷键</label>
        <span class="setting-desc">打开 Espanso 搜索栏的快捷键组合，如 ALT+SPACE；清空表示关闭</span>
      </div>
      <div class="setting-control">
        <el-input v-model="state.espansoOptions.search_shortcut" @change="saveEspansoOption('search_shortcut', state.espansoOptions.search_shortcut && state.espansoOptions.search_shortcut.trim() ? state.espansoOptions.search_shortcut.trim().toUpperCase() : 'OFF')" placeholder="ALT+SPACE" style="width: 200px;" clearable />
      </div>
    </div>

    <div class="setting-item">
      <div class="setting-label">
        <label>搜索栏触发词</label>
        <span class="setting-desc">输入此触发词可打开搜索栏，设为 off 或清空表示关闭</span>
      </div>
      <div class="setting-control">
        <el-input v-model="state.espansoOptions.search_trigger" @change="saveEspansoOption('search_trigger', state.espansoOptions.search_trigger || 'off')" placeholder="例如: jkj（留空或 off 关闭）" style="width: 200px;" clearable />
      </div>
    </div>

    <h3 class="subsection-title" style="margin-top: 1.5rem;"><i class="fas fa-cogs"></i> 输入与剪贴板</h3>

    <div class="setting-item">
      <div class="setting-label">
        <label>默认输出模式</label>
        <span class="setting-desc">全局的文本注入方式</span>
      </div>
      <div class="setting-control">
        <el-select v-model="state.espansoOptions.backend" @change="saveEspansoOption('backend', state.espansoOptions.backend || null)" style="width: 160px;">
          <el-option value="auto" label="自动" />
          <el-option value="clipboard" label="剪贴板" />
          <el-option value="inject" label="按键注入" />
        </el-select>
      </div>
    </div>

    <div class="setting-item">
      <div class="setting-label">
        <label>保留剪贴板</label>
        <span class="setting-desc">展开后恢复之前的剪贴板内容</span>
      </div>
      <div class="setting-control">
        <el-switch v-model="state.espansoOptions.preserve_clipboard" @change="saveEspansoOption('preserve_clipboard', state.espansoOptions.preserve_clipboard)" />
      </div>
    </div>

    <div class="setting-item">
      <div class="setting-label">
        <label>退格撤销</label>
        <span class="setting-desc">展开后立即按退格键可撤销展开</span>
      </div>
      <div class="setting-control">
        <el-switch v-model="state.espansoOptions.undo_backspace" @change="saveEspansoOption('undo_backspace', state.espansoOptions.undo_backspace)" />
      </div>
    </div>

    <div class="setting-item">
      <div class="setting-label">
        <label>退格追踪数</label>
        <span class="setting-desc">输入触发词时退格纠错的最大追踪步数，超过此数 espanso 将丢失匹配状态</span>
      </div>
      <div class="setting-control">
        <el-input-number v-model="state.espansoOptions.backspace_limit" @change="saveEspansoOption('backspace_limit', state.espansoOptions.backspace_limit ?? null)" :min="0" :max="20" style="width: 120px;" />
      </div>
    </div>

    <div class="setting-item">
      <div class="setting-label">
        <label>剪贴板切换阈值</label>
        <span class="setting-desc">超过此字符数时自动切换为剪贴板模式（仅 auto 模式）</span>
      </div>
      <div class="setting-control">
        <el-input-number v-model="state.espansoOptions.clipboard_threshold" @change="saveEspansoOption('clipboard_threshold', state.espansoOptions.clipboard_threshold ?? null)" :min="0" :step="10" style="width: 140px;" />
      </div>
    </div>

    <h3 class="subsection-title" style="margin-top: 1.5rem;"><i class="fas fa-toolbox"></i> 高级选项</h3>
    <p class="section-desc" style="margin: 0 0 0.75rem 0; font-size: 0.75rem; color: var(--text-light);">
      以下为 espanso 高级配置项，清空数值表示恢复默认。修改后需重启 Espanso 生效。
    </p>

    <div class="setting-item">
      <div class="setting-label">
        <label>粘贴快捷键</label>
        <span class="setting-desc">展开内容时模拟的粘贴组合键，如 CTRL+V、CTRL+SHIFT+V（清空恢复默认）</span>
      </div>
      <div class="setting-control">
        <el-input v-model="state.espansoOptions.paste_shortcut" @change="saveEspansoOption('paste_shortcut', state.espansoOptions.paste_shortcut && state.espansoOptions.paste_shortcut.trim() ? state.espansoOptions.paste_shortcut.trim().toUpperCase() : null)" placeholder="CTRL+V" style="width: 200px;" clearable />
      </div>
    </div>

    <div class="setting-item">
      <div class="setting-label">
        <label>粘贴按键间隔</label>
        <span class="setting-desc">模拟粘贴快捷键时按键事件之间的间隔（毫秒，默认 10）</span>
      </div>
      <div class="setting-control">
        <el-input-number v-model="state.espansoOptions.paste_shortcut_event_delay" @change="saveEspansoOption('paste_shortcut_event_delay', state.espansoOptions.paste_shortcut_event_delay ?? null)" :min="0" :max="500" style="width: 140px;" />
      </div>
    </div>

    <div class="setting-item">
      <div class="setting-label">
        <label>文本注入间隔</label>
        <span class="setting-desc">文本注入事件间隔（毫秒）。目标应用丢字时增大（默认 0-1）</span>
      </div>
      <div class="setting-control">
        <el-input-number v-model="state.espansoOptions.inject_delay" @change="saveEspansoOption('inject_delay', state.espansoOptions.inject_delay ?? null)" :min="0" :max="100" style="width: 140px;" />
      </div>
    </div>

    <div class="setting-item">
      <div class="setting-label">
        <label>按键注入间隔</label>
        <span class="setting-desc">按键注入事件间隔（毫秒）。触发词删除不完整时增大（默认 0-1）</span>
      </div>
      <div class="setting-control">
        <el-input-number v-model="state.espansoOptions.key_delay" @change="saveEspansoOption('key_delay', state.espansoOptions.key_delay ?? null)" :min="0" :max="100" style="width: 140px;" />
      </div>
    </div>

    <div class="setting-item">
      <div class="setting-label">
        <label>粘贴前延迟</label>
        <span class="setting-desc">复制到剪贴板后、触发粘贴前的等待（毫秒，默认 300）。粘贴出旧内容时增大</span>
      </div>
      <div class="setting-control">
        <el-input-number v-model="state.espansoOptions.pre_paste_delay" @change="saveEspansoOption('pre_paste_delay', state.espansoOptions.pre_paste_delay ?? null)" :min="0" :step="50" style="width: 140px;" />
      </div>
    </div>

    <div class="setting-item">
      <div class="setting-label">
        <label>剪贴板恢复延迟</label>
        <span class="setting-desc">展开后恢复原剪贴板前的等待（毫秒，默认 300）</span>
      </div>
      <div class="setting-control">
        <el-input-number v-model="state.espansoOptions.restore_clipboard_delay" @change="saveEspansoOption('restore_clipboard_delay', state.espansoOptions.restore_clipboard_delay ?? null)" :min="0" :step="50" style="width: 140px;" />
      </div>
    </div>

    <div class="setting-item">
      <div class="setting-label">
        <label>表单关闭延迟</label>
        <span class="setting-desc">表单关闭后返回文本前的等待（毫秒，默认 200）</span>
      </div>
      <div class="setting-control">
        <el-input-number v-model="state.espansoOptions.post_form_delay" @change="saveEspansoOption('post_form_delay', state.espansoOptions.post_form_delay ?? null)" :min="0" :step="50" style="width: 140px;" />
      </div>
    </div>

    <div class="setting-item">
      <div class="setting-label">
        <label>搜索栏关闭延迟</label>
        <span class="setting-desc">搜索栏关闭后返回文本前的等待（毫秒，默认 200）</span>
      </div>
      <div class="setting-control">
        <el-input-number v-model="state.espansoOptions.post_search_delay" @change="saveEspansoOption('post_search_delay', state.espansoOptions.post_search_delay ?? null)" :min="0" :step="50" style="width: 140px;" />
      </div>
    </div>

    <div class="setting-item">
      <div class="setting-label">
        <label>表单最大宽度</label>
        <span class="setting-desc">表单窗口宽度上限（像素，默认 700）</span>
      </div>
      <div class="setting-control">
        <el-input-number v-model="state.espansoOptions.max_form_width" @change="saveEspansoOption('max_form_width', state.espansoOptions.max_form_width ?? null)" :min="100" :step="50" style="width: 140px;" />
      </div>
    </div>

    <div class="setting-item">
      <div class="setting-label">
        <label>表单最大高度</label>
        <span class="setting-desc">表单窗口高度上限（像素，默认 500）</span>
      </div>
      <div class="setting-control">
        <el-input-number v-model="state.espansoOptions.max_form_height" @change="saveEspansoOption('max_form_height', state.espansoOptions.max_form_height ?? null)" :min="100" :step="50" style="width: 140px;" />
      </div>
    </div>

    <div class="setting-item">
      <div class="setting-label">
        <label>正则缓冲区长度</label>
        <span class="setting-desc">正则触发匹配的最大字符数（v2.3.0+，默认 30）。长正则触发不生效时增大</span>
      </div>
      <div class="setting-control">
        <el-input-number v-model="state.espansoOptions.max_regex_buffer_size" @change="saveEspansoOption('max_regex_buffer_size', state.espansoOptions.max_regex_buffer_size ?? null)" :min="10" :step="10" style="width: 140px;" />
      </div>
    </div>

    <div class="setting-item">
      <div class="setting-label">
        <label>应用内置补丁</label>
        <span class="setting-desc">espanso 为终端等程序内置的延迟/粘贴快捷键补丁（默认开启）</span>
      </div>
      <div class="setting-control">
        <el-switch v-model="state.espansoOptions.apply_patch" @change="saveEspansoOption('apply_patch', state.espansoOptions.apply_patch)" />
      </div>
    </div>

    <h3 class="subsection-title" style="margin-top: 1.5rem;"><i class="fab fa-windows"></i> Windows 专属</h3>

    <div class="setting-item">
      <div class="setting-label">
        <label>ALT 码输入</label>
        <span class="setting-desc">恢复 Windows 的 ALT 码字符输入功能（默认关闭）</span>
      </div>
      <div class="setting-control">
        <el-switch v-model="state.espansoOptions.emulate_alt_codes" @change="saveEspansoOption('emulate_alt_codes', state.espansoOptions.emulate_alt_codes)" />
      </div>
    </div>

    <div class="setting-item">
      <div class="setting-label">
        <label>过滤软件生成按键</label>
        <span class="setting-desc">过滤无硬件来源的按键事件（默认开启）。使用软件级虚拟键盘时需关闭</span>
      </div>
      <div class="setting-control">
        <el-switch v-model="state.espansoOptions.win32_exclude_orphan_events" @change="saveEspansoOption('win32_exclude_orphan_events', state.espansoOptions.win32_exclude_orphan_events)" />
      </div>
    </div>

    <div class="setting-item">
      <div class="setting-label">
        <label>键盘布局缓存间隔</label>
        <span class="setting-desc">键盘布局缓存的最大时长（毫秒，默认 2000）。频繁切换布局丢检测时减小</span>
      </div>
      <div class="setting-control">
        <el-input-number v-model="state.espansoOptions.win32_keyboard_layout_cache_interval" @change="saveEspansoOption('win32_keyboard_layout_cache_interval', state.espansoOptions.win32_keyboard_layout_cache_interval ?? null)" :min="0" :step="500" style="width: 140px;" />
      </div>
    </div>

    <div class="setting-item" style="flex-direction: column; align-items: stretch;">
      <div class="setting-label" style="margin-bottom: 0.4rem;">
        <label>词分隔符</label>
        <span class="setting-desc">标记单词边界的字符（"仅完整单词"触发依赖），支持 \n \r \t \x0c \xa0 转义；清空恢复默认</span>
      </div>
      <el-input v-model="state.wordSeparatorsText" type="textarea" :rows="3" placeholder="每行一个分隔符，例如：&#10;,&#10;.&#10;?" style="width: 100%;" />
      <div style="margin-top: 0.4rem; display: flex; gap: 0.5rem;">
        <button class="btn btn-outline" style="font-size: 0.75rem;" @click="saveWordSeparators">保存词分隔符</button>
        <button class="btn btn-outline" style="font-size: 0.75rem;" @click="resetWordSeparators">恢复默认</button>
      </div>
    </div>

    <!-- 日志查看弹窗 -->
    <div v-if="logViewer.visible" class="log-overlay" @click.self="logViewer.visible = false">
      <div class="log-modal">
        <div class="log-modal-head">
          <span><i class="fas fa-file-alt" style="color: var(--primary); margin-right: 0.4rem;"></i>Espanso 运行日志（末尾 {{ logViewer.maxLines }} 行）</span>
          <div style="display: flex; gap: 0.4rem;">
            <button class="btn btn-outline" style="font-size: 0.72rem;" @click="loadLog">
              <i class="fas fa-sync-alt"></i> 刷新
            </button>
            <button class="log-close" @click="logViewer.visible = false"><i class="fas fa-times"></i></button>
          </div>
        </div>
        <pre class="log-content" v-text="logViewer.loading ? '加载中...' : (logViewer.content || logViewer.error || '（空）')"></pre>
        <div class="log-modal-foot">
          <span class="log-path">{{ logViewer.path || '' }}</span>
          <button class="btn btn-outline" style="font-size: 0.72rem;" @click="openLogDir">打开日志目录</button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { reactive, onMounted } from 'vue'
import { api, waitForApi } from '../../utils/api'
import { ElMessage } from 'element-plus'
import './settings-shared.css'

const state = reactive({
  espansoInfo: {
    config_dir: '',
    match_dir: '',
    install_dir: null as string | null
  },
  espansoOptions: {
    show_notifications: true,
    show_icon: true,
    auto_restart: true,
    stats_enabled: false,
    toggle_key: 'OFF',
    search_shortcut: 'ALT+SPACE',
    search_trigger: 'off',
    backend: 'auto',
    preserve_clipboard: true,
    undo_backspace: true,
    backspace_limit: 5,
    clipboard_threshold: 100,
    paste_shortcut: '',
    paste_shortcut_event_delay: 10,
    inject_delay: null as number | null,
    key_delay: null as number | null,
    pre_paste_delay: 300,
    restore_clipboard_delay: 300,
    post_form_delay: 200,
    post_search_delay: 200,
    max_form_width: 700,
    max_form_height: 500,
    max_regex_buffer_size: 30,
    apply_patch: true,
    emulate_alt_codes: false,
    win32_exclude_orphan_events: true,
    win32_keyboard_layout_cache_interval: 2000,
  },
  wordSeparatorsText: '',
})

async function loadEspansoInfo() {
  try {
    const info = await api.getEspansoInfo()
    state.espansoInfo = info
  } catch (error) {
    console.error('加载 Espanso 信息失败:', error)
  }
}

const WORD_SEPARATORS_ESCAPES: Record<string, string> = { '\\n': '\n', '\\r': '\r', '\\t': '\t', '\\x0c': '\x0c', '\\xa0': '\xa0' }
const WORD_SEPARATORS_UNESCAPES: Record<string, string> = { '\n': '\\n', '\r': '\\r', '\t': '\\t', '\x0c': '\\x0c', '\xa0': '\\xa0' }

function decodeSeparator(entry: string): string {
  return WORD_SEPARATORS_ESCAPES[entry.toLowerCase()] ?? entry
}

function encodeSeparator(entry: string): string {
  return WORD_SEPARATORS_UNESCAPES[entry] ?? entry
}

async function loadEspansoOptions() {
  const keys = ['show_notifications', 'show_icon', 'auto_restart', 'toggle_key', 'search_shortcut', 'search_trigger', 'backend', 'preserve_clipboard', 'undo_backspace', 'backspace_limit', 'clipboard_threshold', 'paste_shortcut', 'paste_shortcut_event_delay', 'inject_delay', 'key_delay', 'pre_paste_delay', 'restore_clipboard_delay', 'post_form_delay', 'post_search_delay', 'max_form_width', 'max_form_height', 'max_regex_buffer_size', 'apply_patch', 'emulate_alt_codes', 'win32_exclude_orphan_events', 'win32_keyboard_layout_cache_interval']
  const defaults: Record<string, any> = {
    show_notifications: true, show_icon: true, auto_restart: true,
    toggle_key: 'OFF', search_shortcut: 'ALT+SPACE', search_trigger: 'off',
    backend: 'auto', preserve_clipboard: true, undo_backspace: true,
    backspace_limit: 5, clipboard_threshold: 100,
    paste_shortcut: '', paste_shortcut_event_delay: 10,
    inject_delay: null, key_delay: null,
    pre_paste_delay: 300, restore_clipboard_delay: 300,
    post_form_delay: 200, post_search_delay: 200,
    max_form_width: 700, max_form_height: 500, max_regex_buffer_size: 30,
    apply_patch: true, emulate_alt_codes: false,
    win32_exclude_orphan_events: true, win32_keyboard_layout_cache_interval: 2000,
  }
  for (const key of keys) {
    try {
      const res = await api.getEspansoOption(key)
      if (res.success && res.value != null) {
        (state.espansoOptions as any)[key] = res.value
      } else {
        (state.espansoOptions as any)[key] = defaults[key]
      }
    } catch { /* use default */ }
  }
  // 统计开关（嵌套键 stats.enabled）
  try {
    const res = await api.getEspansoOption('stats_enabled')
    state.espansoOptions.stats_enabled = !!(res.success && res.value)
  } catch { /* use default */ }
  // 词分隔符（仅当用户显式配置时显示，否则留空表示默认）
  try {
    const res = await api.getEspansoOption('word_separators')
    if (res.success && Array.isArray(res.value)) {
      state.wordSeparatorsText = (res.value as string[]).map(encodeSeparator).join('\n')
    } else {
      state.wordSeparatorsText = ''
    }
  } catch { /* use default */ }
}

async function saveStatsEnabled(enabled: boolean) {
  try {
    const result = await api.setStatsEnabled(enabled)
    if (!result.success) {
      const current = await api.getEspansoOption('stats_enabled')
      if (current.success) state.espansoOptions.stats_enabled = !!current.value
      ElMessage.error(result.error || '保存失败')
    }
  } catch {
    ElMessage.error('保存失败')
  }
}

async function saveWordSeparators() {
  const entries = state.wordSeparatorsText
    .split('\n')
    .map(s => decodeSeparator(s.trim()))
    .filter(s => s.length > 0)
  try {
    const result = await api.setEspansoOption('word_separators', entries.length ? entries : null)
    if (result.success) {
      if (!entries.length) state.wordSeparatorsText = ''
      ElMessage.success('词分隔符已保存')
    } else {
      ElMessage.error(result.error || '保存失败')
    }
  } catch {
    ElMessage.error('保存失败')
  }
}

async function resetWordSeparators() {
  state.wordSeparatorsText = ''
  try {
    const result = await api.setEspansoOption('word_separators', null)
    if (result.success) ElMessage.success('已恢复默认词分隔符')
    else ElMessage.error(result.error || '操作失败')
  } catch {
    ElMessage.error('操作失败')
  }
}

// ===== 日志查看器 =====
const logViewer = reactive({
  visible: false,
  loading: false,
  content: '',
  error: '',
  path: '',
  maxLines: 500,
})

async function loadLog() {
  logViewer.loading = true
  logViewer.error = ''
  try {
    const res = await api.getEspansoLog(logViewer.maxLines)
    if (res.success) {
      logViewer.content = res.content || ''
      logViewer.path = res.path || ''
    } else {
      logViewer.content = ''
      logViewer.error = res.error || '读取日志失败'
    }
  } catch (e: any) {
    logViewer.error = '读取日志失败: ' + (e.message || e)
  } finally {
    logViewer.loading = false
  }
}

async function openLogViewer() {
  logViewer.visible = true
  await loadLog()
}

async function openLogDir() {
  try {
    const result = await api.openLogDirectory()
    if (!result.success) ElMessage.error(result.error || '打开失败')
  } catch {
    ElMessage.error('打开失败')
  }
}

async function saveEspansoOption(key: string, value: any) {
  try {
    const result = await api.setEspansoOption(key, value)
    if (!result.success) {
      const current = await api.getEspansoOption(key)
      if (current.success) (state.espansoOptions as any)[key] = current.value
      ElMessage.error(result.error || '保存失败')
    }
  } catch (e) {
    ElMessage.error('保存失败')
  }
}

async function openConfigDir() {
  try {
    const result = await api.openConfigDirectory()
    if (result.success) {
      ElMessage.success(result.message || '已打开配置目录')
    } else {
      ElMessage.error(result.error || '打开失败')
    }
  } catch (error) {
    console.error('打开配置目录失败:', error)
    ElMessage.error('打开失败')
  }
}

async function openMatchDir() {
  try {
    const result = await api.openMatchDirectory()
    if (result.success) {
      ElMessage.success(result.message || '已打开Match目录')
    } else {
      ElMessage.error(result.error || '打开失败')
    }
  } catch (error) {
    console.error('打开Match目录失败:', error)
    ElMessage.error('打开失败')
  }
}

async function restartEspanso() {
  try {
    const result = await api.restartEspanso()
    if (result.success) {
      ElMessage.success(result.message || 'Espanso已重启')
    } else {
      ElMessage.error(result.error || '重启失败')
    }
  } catch (error) {
    console.error('重启Espanso失败:', error)
    ElMessage.error('重启失败')
  }
}

onMounted(async () => {
  try { await waitForApi() } catch {}
  await loadEspansoInfo()
  await loadEspansoOptions()
})
</script>

<style scoped>
.setting-control { display: flex; gap: 0.5rem; align-items: center; }

.log-overlay {
  position: fixed;
  top: 0; left: 0; right: 0; bottom: 0;
  background: rgba(0,0,0,0.5);
  display: flex; align-items: center; justify-content: center;
  z-index: 2000;
}
.log-modal {
  background: var(--bg-card);
  border-radius: 12px;
  width: 90%; max-width: 860px; height: 70vh;
  display: flex; flex-direction: column;
  box-shadow: 0 25px 50px rgba(0,0,0,0.2);
}
.log-modal-head {
  display: flex; align-items: center; justify-content: space-between;
  padding: 0.7rem 1rem;
  border-bottom: 1px solid var(--border);
  font-size: 0.9rem; font-weight: 600; color: var(--text-main);
}
.log-close {
  width: 26px; height: 26px; display: flex; align-items: center; justify-content: center;
  border-radius: 6px; border: none; background: transparent;
  color: var(--text-light); cursor: pointer;
}
.log-close:hover { background: var(--danger-light); color: var(--danger); }
.log-content {
  flex: 1; margin: 0; padding: 0.75rem 1rem;
  overflow: auto;
  background: #1e1e2e; color: #cdd6f4;
  font-size: 0.72rem; line-height: 1.55;
  font-family: Consolas, 'Courier New', monospace;
  white-space: pre-wrap; word-break: break-all;
}
.log-modal-foot {
  display: flex; align-items: center; justify-content: space-between;
  padding: 0.6rem 1rem;
  border-top: 1px solid var(--border);
}
.log-path { font-size: 0.7rem; color: var(--text-light); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
</style>
