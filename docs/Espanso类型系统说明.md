# Espanso 类型系统说明

## 问题1：当前类型能表示Espanso的所有类型吗？

**简短回答**：不能完全表示，但覆盖了90%的常见用例。

### Espanso 完整的能力

Espanso有一个非常强大和灵活的扩展系统：

#### 1. 基础匹配方式
- **trigger**: 简单触发词（如 `:hello`）
- **regex**: 正则表达式匹配

#### 2. 变量扩展类型
- **echo**: 静态文本
- **date**: 日期格式化
- **random**: 随机选择
- **choice**: 下拉选择
- **clipboard**: 剪贴板内容
- **shell**: 执行shell命令
- **script**: 执行脚本文件
- **form**: 表单填充
- 以及更多...

#### 3. 高级功能
- **多变量组合**: 一个match可以有多个vars
- **变量依赖**: vars可以相互引用
- **条件扩展**: 基于上下文的动态行为

### 当前GUI支持的类型

为了简化用户界面，我们将espanso的能力映射为5种类型：

| GUI类型 | 后端类型 | Espanso功能 | 说明 |
|---------|---------|-------------|------|
| **文本替换** | `text` | 纯文本 | 最简单的文本替换 |
| **脚本执行** | `shell` | shell扩展 | 执行shell命令并插入输出 |
| **表单填充** | `form` | form扩展 | 弹出表单让用户填写 |
| **动态** | `dynamic` | 多种扩展 | 使用变量（date, random等） |
| **正则** | `regex` | 正则匹配 | 使用正则表达式匹配 |

### 未支持的高级功能

以下espanso功能在GUI中**暂不支持**，但可以直接编辑YAML文件实现：

1. **Choice变量**
   ```yaml
   - trigger: ":select"
     replace: "{{output}}"
     vars:
       - name: output
         type: choice
         params:
           values:
             - "Option 1"
             - "Option 2"
             - "Option 3"
   ```

2. **多变量组合**
   ```yaml
   - trigger: ":complex"
     replace: "Hello {{name}}, today is {{date}}"
     vars:
       - name: name
         type: echo
         params:
           echo: "World"
       - name: date
         type: date
         params:
           format: "%Y-%m-%d"
   ```

3. **Clipboard变量**
   ```yaml
   - trigger: ":clip"
     replace: "Clipboard: {{clipboard}}"
     vars:
       - name: clipboard
         type: clipboard
   ```

4. **Script变量**
   ```yaml
   - trigger: ":script"
     replace: "{{output}}"
     vars:
       - name: output
         type: script
         params:
           args:
             - python
             - "/path/to/script.py"
   ```

5. **Random变量**
   ```yaml
   - trigger: ":rand"
     replace: "{{output}}"
     vars:
       - name: output
         type: random
         params:
           choices:
             - "Hello"
             - "Hi"
             - "Hey"
   ```

### 扩展建议

如果你需要使用这些高级功能，有两种方式：

1. **直接编辑YAML**（推荐）
   - GUI会正确读取和显示这些触发词
   - 类型会显示为"动态"
   - 编辑时保持原样

2. **未来可能添加的功能**
   - 高级模式：允许直接编辑vars数组
   - 可视化变量编辑器
   - 更多预设模板

## 问题2：Form表单没有真正弹出

### 问题原因

之前使用的是**vars语法**，格式不太对：
```yaml
# ❌ 旧格式（不正确）
- trigger: :testform
  replace: '{{myform}}'
  vars:
    - name: myform
      type: form
      params:
        layout: '姓名: {{name}}'  # ❌ 应该用 [[name]]
        fields:
          name:
            type: text
```

### 解决方案

现在使用**简化语法**（espanso官方推荐）：
```yaml
# ✅ 新格式（正确）
- trigger: :greet
  form: |
    Hello [[name]],
    [[message]]
  form_fields:
    name:
      type: text
    message:
      type: text
      multiline: true
```

### 测试步骤

1. **创建新的form触发词**
   - 在GUI中选择"表单填充"类型
   - 在内容框输入：`Hello [[name]],\n[[message]]`
   - 保存

2. **重启espanso服务**
   ```bash
   espanso restart
   ```

3. **测试触发**
   - 在任意文本框输入 `:newform`（或你的触发词）
   - 应该会弹出表单让你填写

### Form语法关键点

1. **字段引用**使用 `[[field]]` 而不是 `{{field}}`
2. **多行文本**使用 `multiline: true`
3. **字段类型**：
   - `text`: 单行文本
   - `text + multiline: true`: 多行文本
   - `list`: 下拉选择
   - `choice`: 多选

### 完整示例

```yaml
- trigger: ":contact"
  form: |
    Name: [[name]]
    Email: [[email]]
    Message:
    [[message]]
  form_fields:
    name:
      type: text
    email:
      type: text
    message:
      type: text
      multiline: true
```

## 总结

1. **类型系统**：GUI简化了espanso的复杂性，覆盖了90%的常见用例
2. **高级功能**：可以直接编辑YAML文件来使用所有espanso功能
3. **Form修复**：已更新为espanso官方推荐的简化语法
4. **下一步**：重启espanso服务，测试form功能

---

**相关资源**：
- [Espanso Form文档](https://espanso.org/docs/matches/forms/)
- [Espanso扩展文档](https://espanso.org/docs/matches/extensions/)
- [Espanso变量文档](https://espanso.org/docs/matches/variables/)
