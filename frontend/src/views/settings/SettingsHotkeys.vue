<template>
  <div class="settings-section">
    <h2 class="section-title">快捷键设置</h2>

    <div class="setting-item">
      <div class="setting-label">
        <label>呼出主界面</label>
        <span class="setting-desc">按下此快捷键显示应用主窗口</span>
      </div>
      <div class="setting-control">
        <HotkeyInput
          v-model="state.hotkeys.showMainWindow"
          @update:modelValue="saveHotkeySettings"
        />
      </div>
    </div>

    <div class="setting-item">
      <div class="setting-label">
        <label>快速添加触发词</label>
        <span class="setting-desc">按下此快捷键直接弹出添加触发词窗口</span>
      </div>
      <div class="setting-control">
        <HotkeyInput
          v-model="state.hotkeys.quickAddTrigger"
          @update:modelValue="saveHotkeySettings"
        />
      </div>
    </div>

    <div class="setting-item">
      <div class="setting-label">
        <label>全局优先</label>
        <span class="setting-desc">开启后快捷键会拦截其他应用的相同快捷键，确保全局可用</span>
      </div>
      <div class="setting-control">
        <label class="switch">
          <input type="checkbox" v-model="state.hotkeySuppressMode" @change="saveHotkeySuppressMode">
          <span class="slider"></span>
        </label>
      </div>
    </div>

    <div class="setting-hint">
      <i class="fas fa-info-circle"></i>
      <span>快捷键需要包含至少一个修饰键（Ctrl、Alt、Shift）或使用功能键（F1-F12）</span>
    </div>
  </div>
</template>

<script setup lang="ts">
import { reactive, onMounted } from 'vue'
import { api } from '../../utils/api'
import { ElMessage } from 'element-plus'
import HotkeyInput from '../../components/HotkeyInput.vue'
import './settings-shared.css'

const state = reactive({
  hotkeys: {
    showMainWindow: '',
    quickAddTrigger: '',
  },
  hotkeySuppressMode: true,
})

async function loadHotkeySettings() {
  try {
    const result = await api.getHotkeySettings()
    if (result.success && result.hotkeys) {
      Object.assign(state.hotkeys, result.hotkeys)
    }
    const suppressResult = await api.getHotkeySuppressMode()
    if (suppressResult.success) {
      state.hotkeySuppressMode = suppressResult.suppress ?? true
    }
  } catch (error) {
    console.error('加载快捷键设置失败:', error)
  }
}

async function saveHotkeySuppressMode() {
  try {
    const result = await api.saveHotkeySuppressMode(state.hotkeySuppressMode)
    if (result.success) {
      ElMessage.success(state.hotkeySuppressMode ? '已开启全局优先' : '已关闭全局优先')
    } else {
      ElMessage.error(result.error || '保存失败')
    }
  } catch (error) {
    ElMessage.error('保存失败')
  }
}

async function saveHotkeySettings() {
  try {
    const result = await api.saveHotkeySettings(state.hotkeys)
    if (result.success) {
      ElMessage.success('快捷键设置已保存')
    } else {
      ElMessage.error(result.error || '保存失败')
    }
  } catch (error) {
    console.error('保存快捷键设置失败:', error)
    ElMessage.error('保存失败')
  }
}

onMounted(async () => {
  try { await waitForApi() } catch {}
  await loadHotkeySettings()
})
</script>
