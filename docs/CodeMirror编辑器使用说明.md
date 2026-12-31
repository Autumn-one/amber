# CodeMirror 编辑器使用说明

## 🐛 已修复的问题

### 错误：`editor.toTextArea is not a function`

**问题描述：**
点击编辑按钮后，弹窗的取消和关闭按钮失效，控制台报错：
```
Uncaught (in promise) TypeError: editor.toTextArea is not a function
```

**原因：**
`editor.toTextArea()` 方法只在使用 `CodeMirror.fromTextArea()` 创建编辑器时才存在。我们使用的是 `CodeMirror()` 直接创建，所以没有这个方法。

**解决方案：**
修改了组件销毁时的清理逻辑：
```typescript
onBeforeUnmount(() => {
  if (editor) {
    try {
      // 移除所有事件监听器
      editor.off('change')

      // 获取编辑器的DOM元素
      const wrapper = editor.getWrapperElement()

      // 清空编辑器
      editor.setValue('')

      // 从DOM中移除
      if (wrapper && wrapper.parentNode) {
        wrapper.parentNode.removeChild(wrapper)
      }
    } catch (e) {
      console.warn('CodeMirror cleanup error:', e)
    } finally {
      editor = null
    }
  }
})
```

---

## ✨ CodeMirror 编辑器功能

### 支持的语言

- 纯文本
- JavaScript
- Python
- HTML/XML
- CSS
- Markdown
- SQL
- Shell
- YAML
- JSON

### Sublime 快捷键

| 快捷键 | 功能 |
|--------|------|
| `Ctrl+D` | 选择下一个相同词 |
| `Ctrl+Shift+D` | 复制当前行 |
| `Ctrl+/` | 切换行注释 |
| `Ctrl+Shift+/` | 切换块注释 |
| `Ctrl+]` | 缩进 |
| `Ctrl+[` | 取消缩进 |
| `Ctrl+Shift+K` | 删除行 |
| `Ctrl+J` | 合并行 |
| `Ctrl+G` | 跳转到行 |
| `Ctrl+F` | 查找 |
| `Ctrl+H` | 替换 |
| `Ctrl+L` | 选中整行 |
| `Ctrl+Shift+Up/Down` | 向上/下移动行 |
| `Ctrl+Enter` | 在下方插入新行 |
| `Ctrl+Shift+Enter` | 在上方插入新行 |

### 编辑器特性

✅ **主题：** Monokai（Sublime Text 经典主题）
✅ **行号：** 自动显示
✅ **当前行高亮：** 自动高亮正在编辑的行
✅ **括号匹配：** 自动匹配和高亮括号
✅ **自动闭合：** 自动闭合括号、引号等
✅ **代码折叠：** 支持折叠代码块
✅ **语法高亮：** 根据选择的语言自动高亮
✅ **自动换行：** 长行自动换行显示
✅ **双向绑定：** 与Vue的v-model完美集成

---

## 🚀 使用方法

### 在组件中使用

```vue
<template>
  <CodeMirrorEditor
    v-model="content"
    :mode="language"
    placeholder="请输入内容..."
  />
</template>

<script setup lang="ts">
import CodeMirrorEditor from '@/components/CodeMirrorEditor.vue'

const content = ref('')
const language = ref('javascript')
</script>
```

### Props

| 属性 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `modelValue` | `string` | `''` | 编辑器内容（v-model） |
| `mode` | `string` | `'text/plain'` | 语言模式 |
| `readonly` | `boolean` | `false` | 是否只读 |
| `placeholder` | `string` | `'输入内容...'` | 占位符文本 |

### 暴露的方法

```typescript
const editorRef = ref<InstanceType<typeof CodeMirrorEditor>>()

// 获取编辑器实例
const editor = editorRef.value?.getEditor()

// 聚焦编辑器
editorRef.value?.focus()

// 刷新编辑器
editorRef.value?.refresh()

// 设置内容
editorRef.value?.setValue('新内容')

// 获取内容
const content = editorRef.value?.getValue()
```

---

## 📝 使用示例

### 在 Home.vue 中的集成

编辑器已经集成到触发词的新建/编辑弹窗中：

```vue
<div class="form-group">
  <label class="form-label required">展开内容</label>
  <CodeMirrorEditor
    v-model="state.form.replace"
    :mode="state.form.mode"
    placeholder="输入要展开的文本内容..."
  />
</div>
```

### 特点

1. **语言切换：** 在编辑器顶部下拉框选择语言
2. **实时预览：** 输入时实时语法高亮
3. **快捷键：** 使用 Sublime Text 的所有快捷键
4. **自动保存：** 通过v-model自动同步到表单数据

---

## 🔧 常见问题

### Q: 如何更改主题？

A: 修改 `CodeMirrorEditor.vue` 中的主题设置：
```typescript
// 导入其他主题
import 'codemirror/theme/dracula.css'
// 或
import 'codemirror/theme/material.css'

// 修改主题配置
editor = CodeMirror(editorContainer.value, {
  theme: 'dracula', // 改为其他主题名
  // ...其他配置
})
```

### Q: 如何添加更多语言支持？

A: 在 `CodeMirrorEditor.vue` 中导入对应的语言模式：
```typescript
// 例如添加 Ruby 支持
import 'codemirror/mode/ruby/ruby'

// 在 mode-selector 中添加选项
<option value="ruby">Ruby</option>
```

### Q: 编辑器高度如何调整？

A: 修改 `.editor-container` 的样式：
```css
.editor-container {
  min-height: 200px;  /* 最小高度 */
  max-height: 500px;  /* 最大高度 */
}
```

---

## 📚 CodeMirror 5 文档

官方文档：https://codemirror.net/5/doc/manual.html

---

**更新时间：** 2025-11-22
**版本：** 1.0.0
