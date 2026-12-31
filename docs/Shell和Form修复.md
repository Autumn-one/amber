# Shell 和 Form 类型编辑修复

## 修复内容

修复了当点击编辑 shell 或 form 类型的触发词时，类型选择框和内容不能正确回填的问题。

## 问题原因

前端和后端使用了不同的类型名称：
- **前端下拉框**：`script` (脚本执行)
- **后端类型**：`shell`

导致编辑时无法正确映射类型。

## 修改的文件

### 1. `frontend/src/utils/api.ts`
- 更新了 `Trigger` 接口，添加了以下字段：
  - `shell_cmd?: string` - shell命令
  - `form_layout?: string` - form布局
  - `form_fields?: Record<string, any>` - form字段配置
- 在类型定义中添加了 `'shell'` 类型

### 2. `frontend/src/views/Home.vue`
- 更新了表单状态，添加 shell 和 form 相关字段
- 修复了 `openCreateModal()` - 初始化所有表单字段
- 修复了 `openEditModal()` - **添加了类型映射逻辑（shell -> script）**，根据不同类型正确填充表单数据
- 修复了 `handleSave()` - **添加了类型映射逻辑（script -> shell）**，根据不同类型正确传递数据给后端

## 类型映射关系

```
前端 (UI)    <-->    后端 (Python)
---------           -------------
replace     <-->    text
script      <-->    shell
form        <-->    form
```

## 测试步骤

### 测试 Shell 类型编辑

1. 启动应用
   ```bash
   uv run python main.py
   ```

2. 在主界面找到 shell 类型触发词（例如 `:shell`）

3. 点击"编辑"按钮

4. 验证以下内容：
   - ✅ "触发类型"下拉框应该选中"**脚本执行**"（不是显示为空或其他）
   - ✅ "展开内容"框应该显示实际的 shell 命令（例如：`echo 'Hello from your shell'`）
   - ✅ 而不是 `{{output}}`

5. 修改 shell 命令，保存

6. 重新打开编辑，验证修改是否保存成功

### 测试 Form 类型编辑

1. 在主界面找到之前创建的 form 类型触发词（例如 `:testform`）

2. 点击"编辑"按钮

3. 验证以下内容：
   - ✅ "触发类型"下拉框应该选中"表单填充"
   - ✅ "展开内容"框应该显示实际的 form 布局（例如：`姓名: {{name}}\n邮箱: {{email}}`）
   - ✅ 而不是 `{{myform}}`

4. 修改 form 布局，保存

5. 重新打开编辑，验证修改是否保存成功

## 技术细节

### 类型映射流程

**打开编辑弹窗时 (openEditModal)：**
```typescript
// 后端返回的类型
trigger.type = 'shell'  // 或 'text', 'form'

// 映射到前端类型
if (triggerType === 'text') {
    triggerType = 'replace'
} else if (triggerType === 'shell') {
    triggerType = 'script'  // ← 关键映射
}

// 设置到表单
state.form.type = 'script'  // 这样下拉框就能正确选中了
```

**保存时 (handleSave)：**
```typescript
// 前端表单类型
state.form.type = 'script'

// 映射回后端类型
let backendType = state.form.type
if (backendType === 'replace') {
    backendType = 'text'
} else if (backendType === 'script') {
    backendType = 'shell'  // ← 关键映射
}

// 发送给后端
triggerData.type = 'shell'
```

### 编辑时的数据流

**Shell 类型：**
```typescript
// 1. 从后端获取的数据
{
  type: 'shell',
  replace: '{{output}}',  // 这是 espanso 的内部格式
  shell_cmd: 'echo "Hello"'  // 实际的命令
}

// 2. 填充到表单时
state.form = {
  type: 'script',  // ← 映射：shell -> script
  replace: 'echo "Hello"',  // 使用 shell_cmd 填充
  shell_cmd: 'echo "Hello"'
}

// 3. 保存时发送给后端
{
  type: 'shell',  // ← 映射：script -> shell
  shell_cmd: 'echo "Hello"'  // 从 form.replace 获取
}
```

**Form 类型：**
```typescript
// 1. 从后端获取的数据
{
  type: 'form',
  replace: '{{myform}}',  // 这是 espanso 的内部格式
  form_layout: '姓名: {{name}}',
  form_fields: { name: { type: 'text' } }
}

// 2. 填充到表单时
state.form = {
  type: 'form',  // form类型不需要映射
  replace: '姓名: {{name}}',  // 使用 form_layout 填充
  form_layout: '姓名: {{name}}',
  form_fields: { name: { type: 'text' } }
}

// 3. 保存时发送给后端
{
  type: 'form',  // form类型不需要映射
  form_layout: '姓名: {{name}}',  // 从 form.replace 获取
  form_fields: { name: { type: 'text' } }
}
```

## 相关文件

- `helper/espanso.py` - 后端处理 shell 和 form 类型的逻辑
- `test_shell_form.py` - 测试 shell 和 form 类型的配置生成
