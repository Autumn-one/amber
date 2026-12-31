/**
 * 功能区块详细文档（Markdown 格式）
 * 每个 key 对应一个功能区块
 */

export const helpDocs: Record<string, { title: string; content: string }> = {

  trigger: {
    title: '触发方式 — 完整文档',
    content: `
### 单个触发词

最基本的触发方式。输入指定文本后自动替换。

\`\`\`yaml
- trigger: ":hello"
  replace: "Hello, World!"
\`\`\`

> 💡 建议触发词以 \`:\` 或 \`;\` 开头，避免日常输入时误触发。

### 多个触发词

同一个替换内容绑定多个触发词：

\`\`\`yaml
- triggers: [":hello", ":hi", ":hey"]
  replace: "Hello, World!"
\`\`\`

### 正则表达式触发

用正则匹配输入，支持命名捕获组作为变量：

\`\`\`yaml
- regex: ":greet\\\\((?P<name>.*)\\\\)"
  replace: "Hi {{name}}!"
\`\`\`

输入 \`:greet(张三)\` → 输出 \`Hi 张三!\`

#### 命名捕获组语法

espanso 使用 Rust 正则语法，命名组格式为 \`(?P<name>表达式)\`，**\`P\` 是必须的**。

捕获的值可以：
- 在 \`replace\` 中用 \`{{name}}\` 引用
- 在 Shell 变量中通过环境变量 \`$ESPANSO_NAME\` 访问

#### 正则 + Shell 变量示例

\`\`\`yaml
- regex: "=sum\\\\((?P<num1>\\\\d+),(?P<num2>\\\\d+)\\\\)"
  replace: "{{result}}"
  vars:
    - name: result
      type: shell
      params:
        cmd: "expr {{num1}} + {{num2}}"
\`\`\`

输入 \`=sum(3,5)\` → 输出 \`8\`

#### 正则限制

| 限制 | 说明 |
|------|------|
| 最大缓冲区 | 默认 30 字符（含捕获组） |
| 调整方式 | 配置 \`max_regex_buffer_size\`（v2.3.0+） |
| 性能 | 比普通触发词低，只在必要时使用 |
| YAML 转义 | 双引号中 \`\\\\d\` 表示 \`\\d\` |

### 单词边界触发

防止在单词中间误触发：

\`\`\`yaml
- trigger: "ther"
  replace: "there"
  word: true
\`\`\`

\`ther\` → \`there\`，但 \`other\` **不会**变成 \`othere\`。

| 选项 | 说明 |
|------|------|
| \`word: true\` | 仅完整单词匹配 |
| \`left_word: true\` | 仅在单词开头匹配 |
| \`right_word: true\` | 仅在单词结尾匹配 |

### 触发词消歧义

多个 match 使用相同触发词时，espanso 弹出选择对话框：

\`\`\`yaml
- trigger: ":sig"
  replace: "Best Regards, John"
- trigger: ":sig"
  replace: "All the best, John"
\`\`\`
`
  },

  output: {
    title: '输出类型 — 完整文档',
    content: `
### 文本替换（replace）

最常用的输出类型，支持变量插值：

\`\`\`yaml
- trigger: ":hello"
  replace: "Hello, World!"
\`\`\`

#### 多行文本

\`\`\`yaml
# | 保留换行
- trigger: ":poem"
  replace: |
    第一行
    第二行
    第三行

# > 折叠换行为空格
- trigger: ":fold"
  replace: >
    这些文字会被
    折叠成一行
\`\`\`

#### 变量引用

用 \`{{变量名}}\` 引用变量区块定义的变量：

\`\`\`yaml
- trigger: ":sig"
  replace: "{{name}} - {{date}}"
  vars:
    - name: name
      type: echo
      params:
        echo: "张三"
    - name: date
      type: date
      params:
        format: "%Y-%m-%d"
\`\`\`

#### 光标定位

用 \`$|$\` 指定展开后光标停留位置（每个 match 只能有一个）：

\`\`\`yaml
- trigger: ":div"
  replace: "<div>$|$</div>"
\`\`\`

### HTML 富文本

输出作为 HTML 富文本粘贴（支持加粗、颜色、链接等）：

\`\`\`yaml
- trigger: ":rich"
  html: |
    <p>这是 <b>加粗</b> 和
    <span style="color: red;">红色</span> 文字</p>
\`\`\`

### Markdown

espanso 将 Markdown 渲染为富文本后粘贴：

\`\`\`yaml
- trigger: ":md"
  markdown: "这是 **加粗** 和 *斜体* 文字"
\`\`\`

添加 \`paragraph: true\` 避免额外换行：

\`\`\`yaml
- trigger: ":md"
  markdown: "**加粗文字**"
  paragraph: true
\`\`\`

### 表单（form）

触发后弹出表单对话框：

\`\`\`yaml
- trigger: ":greet"
  form: |
    姓名: [[name]]
    邮箱: [[email]]
    留言:
    [[message]]
  form_fields:
    message:
      multiline: true
\`\`\`

#### 表单字段类型

| 类型 | 说明 | 关键属性 |
|------|------|---------|
| 文本（默认） | 单行输入框 | \`default\` |
| 多行文本 | 多行文本框 | \`multiline: true\` |
| 下拉选择 | 下拉框 | \`type: choice\`, \`values\` |
| 列表 | 列表框 | \`type: list\`, \`values\` |

#### 下拉选择示例

\`\`\`yaml
form_fields:
  fruit:
    type: choice
    values:
      - 苹果
      - 香蕉
      - 橙子
    default: 苹果
\`\`\`

#### 表单 + Shell 联动

\`\`\`yaml
- trigger: ":rev"
  replace: "{{reversed}}"
  vars:
    - name: form1
      type: form
      params:
        layout: "反转 [[text]]"
    - name: reversed
      type: shell
      params:
        cmd: "echo '{{form1.text}}' | rev"
\`\`\`

### 图片（image_path）

\`\`\`yaml
- trigger: ":cat"
  image_path: "$CONFIG/images/cat.png"
\`\`\`

- \`$CONFIG\` 自动替换为 espanso 配置目录
- Windows/macOS 支持 PNG、JPEG、GIF
- Linux 建议使用 PNG
`
  },

  vars: {
    title: '变量 — 完整文档',
    content: `
### 变量概述

变量是输出内容中的动态部分。在输出中用 \`{{变量名}}\` 引用。变量名只能包含**字母、数字和下划线**。

### 静态文本（echo）

返回固定文本值，常用于全局变量：

\`\`\`yaml
vars:
  - name: myname
    type: echo
    params:
      echo: "张三"
\`\`\`

### Shell 命令（shell）

执行命令，用输出作为变量值：

\`\`\`yaml
vars:
  - name: ip
    type: shell
    params:
      cmd: "curl -s https://api.ipify.org"
      shell: bash      # 可选：指定 shell
      trim: true       # 可选：去除首尾空白（默认 true）
      debug: true      # 可选：记录调试日志
\`\`\`

#### 可用 Shell

| 平台 | 可用 Shell |
|------|-----------|
| Windows | cmd, powershell, pwsh, wsl, nu |
| macOS | sh, bash, pwsh, nu |
| Linux | sh, bash, pwsh, nu |

#### 管道和复杂命令

\`\`\`bash
cmd: "ip a | grep 'inet 192' | awk '{ print $2 }'"
\`\`\`

#### 环境变量传递

所有已求值的变量自动注入为环境变量：

| Shell | 语法 |
|-------|------|
| Bash | \`$ESPANSO_MYNAME\` |
| PowerShell | \`$env:ESPANSO_MYNAME\` |
| CMD | \`%ESPANSO_MYNAME%\` |

### 脚本（script）

执行外部脚本文件：

\`\`\`yaml
vars:
  - name: output
    type: script
    params:
      args:
        - python
        - "%CONFIG%/scripts/myscript.py"
        - 参数1
\`\`\`

\`%CONFIG%\` 自动替换为 espanso 配置目录。

#### 内联脚本

\`\`\`yaml
vars:
  - name: output
    type: script
    params:
      args:
        - python
        - -c
        - |
          import datetime
          print(datetime.date.today())
\`\`\`

### 日期（date）

\`\`\`yaml
vars:
  - name: now
    type: date
    params:
      format: "%Y-%m-%d %H:%M"
      offset: 86400        # 偏移秒数
      locale: "zh-CN"      # 区域设置
      tz: "Asia/Shanghai"  # 时区（v2.3.0+）
\`\`\`

#### 常用格式符

| 格式 | 示例 | 说明 |
|------|------|------|
| \`%Y\` | 2026 | 四位年份 |
| \`%m\` | 03 | 月份 |
| \`%d\` | 28 | 日期 |
| \`%H\` | 14 | 小时（24h） |
| \`%M\` | 30 | 分钟 |
| \`%S\` | 05 | 秒 |
| \`%A\` | Saturday | 星期全名 |
| \`%F\` | 2026-03-28 | ISO 日期 |
| \`%T\` | 14:30:05 | ISO 时间 |

#### 偏移示例

| 偏移 | 秒数 |
|------|------|
| 明天 | 86400 |
| 昨天 | -86400 |
| 一周后 | 604800 |

### 剪贴板（clipboard）

无需额外参数：

\`\`\`yaml
vars:
  - name: clip
    type: clipboard
\`\`\`

常见用法 — 用剪贴板内容生成链接：

\`\`\`yaml
- trigger: ":a"
  replace: "<a href='{{clip}}'>$|$</a>"
  vars:
    - name: clip
      type: clipboard
\`\`\`

### 随机（random）

\`\`\`yaml
vars:
  - name: greeting
    type: random
    params:
      choices:
        - "你好！"
        - "Hi!"
        - "Hey!"
\`\`\`

### 选择（choice）

触发时弹出选择对话框：

\`\`\`yaml
vars:
  - name: quote
    type: choice
    params:
      values:
        - "每一刻都是新的开始"
        - "想象即现实"
\`\`\`

#### label + id 模式

显示文字和实际值不同：

\`\`\`yaml
values:
  - label: "显示给用户看的文字"
    id: "actual_value"
\`\`\`

### 嵌套匹配（match）

引用另一个触发词的输出：

\`\`\`yaml
- trigger: ":one"
  replace: "nested"
- trigger: ":nested"
  replace: "This is a {{output}} match"
  vars:
    - name: output
      type: match
      params:
        trigger: ":one"
\`\`\`

### 变量间引用

局部变量按从上到下顺序求值，后面可以引用前面的：

\`\`\`yaml
vars:
  - name: first
    type: echo
    params:
      echo: "Hello"
  - name: second
    type: shell
    params:
      cmd: "echo '{{first}} World'"
\`\`\`

#### inject_vars

设为 \`false\` 禁止变量注入：

\`\`\`yaml
- name: output
  type: echo
  inject_vars: false
  params:
    echo: "{{不要替换}}"
\`\`\`

#### depends_on

强制指定求值顺序（主要用于全局变量）：

\`\`\`yaml
- name: two
  type: shell
  depends_on: ["one"]
  params:
    cmd: "echo $ESPANSO_ONE"
\`\`\`
`
  },

  advanced: {
    title: '高级选项 — 完整文档',
    content: `
### 大小写传播（propagate_case）

根据输入大小写自动调整输出：

\`\`\`yaml
- trigger: "alh"
  replace: "although"
  propagate_case: true
  word: true
\`\`\`

| 输入 | 输出 |
|------|------|
| alh | although |
| Alh | Although |
| ALH | ALTHOUGH |

#### uppercase_style

控制多单词大写行为：

\`\`\`yaml
- trigger: ";ols"
  replace: "ordinary least squares"
  propagate_case: true
  uppercase_style: capitalize_words
\`\`\`

输入 \`;Ols\` → \`Ordinary Least Squares\`

| 值 | 效果 |
|------|------|
| 默认 | 仅首字母大写 |
| \`capitalize_words\` | 每个单词首字母大写 |
| \`uppercase\` | 全部大写 |

### 输出模式（force_mode）

| 值 | 说明 | 适用场景 |
|------|------|---------|
| 自动 | espanso 自动选择 | 大多数情况 |
| \`clipboard\` | 通过剪贴板粘贴 | 长文本、特殊字符 |
| \`keys\` | 模拟键盘逐字输入 | 终端等特殊场景 |

\`\`\`yaml
- trigger: ":test"
  replace: "something"
  force_mode: clipboard
\`\`\`

### 搜索标签（label）

在 espanso 搜索栏中显示的描述：

\`\`\`yaml
- trigger: ":tomorrow"
  replace: "{{date}}"
  label: "插入明天的日期"
\`\`\`

### 搜索词（search_terms）

额外的搜索关键词：

\`\`\`yaml
- trigger: ":meat"
  replace: "🥩"
  search_terms:
    - steak
    - 牛排
\`\`\`

### 特殊字符

支持十六进制和 Unicode：

\`\`\`yaml
- trigger: ":euro"
  replace: "\\u20ac"
\`\`\`

支持格式：\`\\xC4\`、\`\\u0105\`、\`\\U00000105\`

### 键盘触发

\`\`\`yaml
- trigger: "\\x05"    # CTRL+E
  replace: "testing"
  force_mode: keys
\`\`\`
`
  },
}
