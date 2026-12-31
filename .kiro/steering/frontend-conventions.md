---
inclusion: auto
---

# 前端 Vue 编码规范

本项目前端使用 Vue 3 + TypeScript + `<script setup>` 语法。以下规范必须始终遵守。

## 状态管理

- 所有组件状态统一使用 `const state = reactive({...})` 管理，不要创建多个独立的 reactive 对象
- 只有在不得不使用 ref 的场景（如模板 ref、computed 等）才使用 ref
- 表单数据放在 `state.form` 下，不要单独创建 `form = reactive({...})`

```typescript
// ✅ 正确
const state = reactive({
  loading: false,
  tags: [] as Tag[],
  form: {
    trigger: '',
    outputType: 'replace',
  }
})

// ❌ 错误
const loading = ref(false)
const form = reactive({ trigger: '' })
```

## 方法组织

- 所有被模板调用的函数必须放在 `const methods = { ... }` 对象中
- 模板中统一用 `methods.xxx` 调用
- `onMounted` 等生命周期钩子中也用 `methods.xxx` 调用
- `computed` 保留在 methods 外面（它不是方法）

```typescript
// ✅ 正确
const methods = {
  async loadData() { ... },
  handleSave() { ... },
}

// 模板中: @click="methods.handleSave"

// ❌ 错误
async function loadData() { ... }
function handleSave() { ... }
```

## 其他约定

- 文档和注释使用中文
- 组件文件使用 PascalCase 命名（如 `TagSelector.vue`）
- CSS 使用 scoped，优先使用 CSS 变量（`var(--primary)` 等）
- 前端构建后需要执行 `pnpm run build` 验证无 TypeScript 错误
