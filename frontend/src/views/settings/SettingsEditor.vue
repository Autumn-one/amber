<template>
  <div class="settings-section">
    <h2 class="section-title">编辑器设置</h2>

    <div class="setting-item">
      <div class="setting-label">
          <label for="editor-theme">编辑器主题</label>
          <span class="setting-desc">用于完整模式和源码编辑，极简模式跟随应用主题</span>
      </div>
      <div class="setting-control">
        <select id="editor-theme" v-model="editorSettings.theme" @change="saveEditorSettings" class="form-select">
          <optgroup label="深色主题">
            <option value="monokai">Monokai</option>
            <option value="dracula">Dracula</option>
            <option value="material">Material</option>
            <option value="material-darker">Material Darker</option>
            <option value="material-ocean">Material Ocean</option>
            <option value="material-palenight">Material Palenight</option>
            <option value="nord">Nord</option>
            <option value="ayu-dark">Ayu Dark</option>
            <option value="ayu-mirage">Ayu Mirage</option>
            <option value="cobalt">Cobalt</option>
            <option value="darcula">Darcula</option>
            <option value="gruvbox-dark">Gruvbox Dark</option>
            <option value="lucario">Lucario</option>
            <option value="oceanic-next">Oceanic Next</option>
            <option value="panda-syntax">Panda</option>
            <option value="shadowfox">Shadowfox</option>
            <option value="tomorrow-night-eighties">Tomorrow Night</option>
            <option value="twilight">Twilight</option>
            <option value="zenburn">Zenburn</option>
            <option value="solarized dark">Solarized Dark</option>
            <option value="base16-dark">Base16 Dark</option>
          </optgroup>
          <optgroup label="浅色主题">
            <option value="eclipse">Eclipse</option>
            <option value="idea">IntelliJ</option>
            <option value="neo">Neo</option>
            <option value="elegant">Elegant</option>
            <option value="neat">Neat</option>
            <option value="solarized light">Solarized Light</option>
            <option value="base16-light">Base16 Light</option>
            <option value="duotone-light">Duotone Light</option>
            <option value="mdn-like">MDN</option>
            <option value="xq-light">XQ Light</option>
            <option value="yeti">Yeti</option>
          </optgroup>
        </select>
      </div>
    </div>

    <div class="setting-item">
      <div class="setting-label">
        <label>字体大小</label>
        <span class="setting-desc">编辑器的字体显示大小（像素）</span>
      </div>
      <div class="setting-control">
        <select v-model.number="editorSettings.fontSize" @change="saveEditorSettings" class="form-select">
          <option :value="12">小 (12px)</option>
          <option :value="14">中 (14px)</option>
          <option :value="16">大 (16px)</option>
          <option :value="18">超大 (18px)</option>
          <option :value="20">巨大 (20px)</option>
        </select>
      </div>
    </div>

    <div class="setting-item">
      <div class="setting-label">
        <label>字体系列</label>
        <span class="setting-desc">编辑器使用的等宽字体</span>
      </div>
      <div class="setting-control">
        <select v-model="editorSettings.fontFamily" @change="saveEditorSettings" class="form-select">
          <option value="Consolas, Monaco, Courier New, monospace">Consolas</option>
          <option value="Fira Code, monospace">Fira Code</option>
          <option value="JetBrains Mono, monospace">JetBrains Mono</option>
          <option value="Source Code Pro, monospace">Source Code Pro</option>
          <option value="Monaco, Courier, monospace">Monaco</option>
        </select>
      </div>
    </div>

    <div class="setting-item">
      <div class="setting-label">
        <label>Tab 大小</label>
        <span class="setting-desc">一个Tab相当于的空格数</span>
      </div>
      <div class="setting-control">
        <select v-model.number="editorSettings.tabSize" @change="saveEditorSettings" class="form-select">
          <option :value="2">2 个空格</option>
          <option :value="4">4 个空格</option>
          <option :value="8">8 个空格</option>
        </select>
      </div>
    </div>

    <div class="setting-item">
      <div class="setting-label">
        <label>使用空格缩进</label>
        <span class="setting-desc">按Tab键时插入空格而不是Tab字符</span>
      </div>
      <div class="setting-control">
        <label class="switch">
          <input type="checkbox" v-model="editorSettings.insertSpaces" @change="saveEditorSettings">
          <span class="slider"></span>
        </label>
      </div>
    </div>

    <div class="setting-item">
      <div class="setting-label">
        <label>显示行号</label>
        <span class="setting-desc">在编辑器左侧显示行号</span>
      </div>
      <div class="setting-control">
        <label class="switch">
          <input type="checkbox" v-model="editorSettings.lineNumbers" @change="saveEditorSettings">
          <span class="slider"></span>
        </label>
      </div>
    </div>

    <div class="setting-item">
      <div class="setting-label">
        <label>自动换行</label>
        <span class="setting-desc">自动换行显示长行内容</span>
      </div>
      <div class="setting-control">
        <label class="switch">
          <input type="checkbox" v-model="editorSettings.wordWrap" @change="saveEditorSettings">
          <span class="slider"></span>
        </label>
      </div>
    </div>

    <div class="setting-item">
      <div class="setting-label">
        <label>自动闭合括号</label>
        <span class="setting-desc">输入左括号时自动补全右括号</span>
      </div>
      <div class="setting-control">
        <select v-model="editorSettings.autoClosingBrackets" @change="saveEditorSettings" class="form-select">
          <option value="always">总是</option>
          <option value="languageDefined">根据语言</option>
          <option value="never">从不</option>
        </select>
      </div>
    </div>

    <div class="setting-item">
      <div class="setting-label">
        <label>自动闭合引号</label>
        <span class="setting-desc">输入左引号时自动补全右引号</span>
      </div>
      <div class="setting-control">
        <select v-model="editorSettings.autoClosingQuotes" @change="saveEditorSettings" class="form-select">
          <option value="always">总是</option>
          <option value="languageDefined">根据语言</option>
          <option value="never">从不</option>
        </select>
      </div>
    </div>

    <div class="setting-item">
      <div class="setting-label">
        <label>括号对着色</label>
        <span class="setting-desc">为匹配的括号对使用不同颜色</span>
      </div>
      <div class="setting-control">
        <label class="switch">
          <input type="checkbox" v-model="editorSettings.bracketPairColorization" @change="saveEditorSettings">
          <span class="slider"></span>
        </label>
      </div>
    </div>

    <div class="setting-item">
      <div class="setting-label">
        <label>渲染空白字符</label>
        <span class="setting-desc">如何显示空格和Tab</span>
      </div>
      <div class="setting-control">
        <select v-model="editorSettings.renderWhitespace" @change="saveEditorSettings" class="form-select">
          <option value="none">不显示</option>
          <option value="boundary">仅边界</option>
          <option value="selection">仅选中时</option>
          <option value="all">全部显示</option>
        </select>
      </div>
    </div>

    <div class="setting-item">
      <div class="setting-label">
        <label>显示小地图</label>
        <span class="setting-desc">在编辑器右侧显示代码缩略图</span>
      </div>
      <div class="setting-control">
        <label class="switch">
          <input type="checkbox" v-model="editorSettings.minimap" @change="saveEditorSettings">
          <span class="slider"></span>
        </label>
      </div>
    </div>

    <div class="setting-item">
      <div class="setting-label">
        <label>保存时格式化</label>
        <span class="setting-desc">保存文件时自动格式化代码</span>
      </div>
      <div class="setting-control">
        <label class="switch">
          <input type="checkbox" v-model="editorSettings.formatOnSave" @change="saveEditorSettings">
          <span class="slider"></span>
        </label>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted } from 'vue'
import { editorSettings, loadEditorSettings as loadSharedEditorSettings, saveEditorSettings as saveSharedEditorSettings } from '../../utils/editorState'
import { ElMessage } from 'element-plus'
import './settings-shared.css'

async function saveEditorSettings() {
  try {
    const result = await saveSharedEditorSettings()
    if (result.success) {
      ElMessage.success('编辑器设置已保存')
    } else {
      ElMessage.error(result.error || '保存失败')
    }
  } catch (error) {
    console.error('保存编辑器设置失败:', error)
    ElMessage.error('保存失败')
  }
}

onMounted(async () => {
  try { await waitForApi() } catch {}
  await loadSharedEditorSettings()
})
</script>
