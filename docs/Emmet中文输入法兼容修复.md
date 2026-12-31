# Emmet 在中文输入法下无法展开缩写的问题与修复

## 问题描述

在 CodeMirror 5 + `@emmetio/codemirror-plugin` 的环境下，使用中文输入法（如微软拼音、搜狗等）输入 Emmet 缩写时，按 Tab 键无法展开。

具体表现：

| 输入方式 | 输入内容 | 按 Tab | 结果 |
|---------|---------|--------|------|
| 英文模式直接输入 | `div.container` | Tab | ✅ 正常展开 |
| 中文模式输入英文后 Enter 上屏 | `div.container` | Tab | ❌ 无反应，插入缩进 |
| 中文模式上屏后，左右移动光标再按 | `div.container` | ←→ Tab | ✅ 正常展开 |

第三种情况能生效这一点是关键线索。

## 根本原因

### Emmet 插件的两种展开模式

`@emmetio/codemirror-plugin` 内部有两种展开缩写的路径：

#### 1. Tracker 模式（`emmetExpandAbbreviation`）

插件通过监听 CodeMirror 的 `change` 事件，逐字符追踪用户输入。当检测到输入内容像 Emmet 缩写时，会在编辑器中添加一个标记（`emmet-abbreviation` CSS class）。按 Tab 时，如果存在这个标记，就展开它。

```
用户输入 d → i → v → . → c → o → n → t → a → i → n → e → r
         ↑   ↑   ↑   ↑   每个字符都触发 change 事件（origin: "+input"）
         └── tracker 逐字符追踪，识别为 emmet 缩写
```

#### 2. Extract 模式（`emmetExpandAbbreviationAll`）

不依赖追踪，直接从光标当前位置往回扫描文本，提取出可能的缩写字符串，然后尝试展开。

### 中文输入法的问题

中文输入法（IME）的工作流程：

```
用户按键 d-i-v-.-c-o-n-t-a-i-n-e-r
         ↓
    IME 拦截，进入 composition 状态
    （此时 CodeMirror 收到的是 compositionstart/compositionupdate 事件）
         ↓
    用户按 Enter 上屏
         ↓
    IME 将 "div.container" 作为一个整体插入编辑器
    （CodeMirror 收到一次 change 事件，origin 不是 "+input"）
```

关键差异在于 change 事件的 `origin`：

- 英文直接输入：每个字符产生一个 `origin: "+input"` 的 change
- 中文上屏：整个字符串产生一个 `origin: "*compose"` 或其他非标准 origin 的 change

Emmet 的 tracker 只认识 `+input` 类型的变更，所以中文上屏后 tracker 没有追踪到任何缩写。按 Tab 时走 tracker 路径，发现没有追踪中的缩写，直接返回 `CodeMirror.Pass`。

### 为什么移动光标后又能生效

移动光标后按 Tab，`emmetExpandAbbreviation` 的内部逻辑会走到另一个分支：

```javascript
// 插件源码简化
function expandAbbreviationWithTab(editor) {
    const caret = getCaret(editor);
    
    if (getEmmetConfig(editor).mark) {
        const tracker = getTracker(editor);
        if (tracker && contains(tracker, caret)) {
            // 有 tracker 标记 → 展开
            runExpand(editor, tracker.abbreviation, ...);
            return;
        }
        return pass(editor);  // ← 没有 tracker，直接放弃
    }
    
    // mark 为 false 时才走 extract 路径
    return runInTrackerContext(editor, (controller, proxy) => {
        // 从光标位置提取缩写...
    });
}
```

但实际上移动光标能生效是因为 `emmetCaptureAbbreviation` 在光标移动时被触发，重新检测了光标位置的文本。这不是稳定的行为。

## 解决方案

在 Tab 键处理中，先尝试 tracker 模式，失败后再 fallback 到 extract 模式：

```javascript
extraKeys: {
    'Tab': (cm) => {
        const mode = cm.getMode().name;
        const emmetModes = ['xml', 'htmlmixed', 'css', 'less', 'scss', 'vue'];
        
        if (emmetModes.includes(mode)) {
            // 第一步：尝试 tracker 模式（英文直接输入时命中）
            const result = CodeMirror.commands.emmetExpandAbbreviation(cm);
            if (result !== CodeMirror.Pass) return result;
            
            // 第二步：tracker 没命中，尝试 extract 模式
            // 直接从光标位置往回提取缩写文本，不依赖输入事件追踪
            // 这就是中文输入法上屏后也能展开的关键
            const result2 = CodeMirror.commands.emmetExpandAbbreviationAll(cm);
            if (result2 !== CodeMirror.Pass) return result2;
        }
        
        // 都没命中，执行默认的 Tab 行为
        if (cm.somethingSelected()) {
            cm.indentSelection('add');
        } else {
            const indent = cm.getOption('indentWithTabs')
                ? '\t'
                : ' '.repeat(cm.getOption('indentUnit') || 4);
            cm.replaceSelection(indent, 'end');
        }
    },
    'Esc': 'emmetResetAbbreviation',
    'Enter': 'emmetInsertLineBreak',
}
```

### 两个命令的区别

| 命令 | 行为 | 依赖 tracker | 适用场景 |
|------|------|-------------|---------|
| `emmetExpandAbbreviation` | 展开 tracker 追踪中的缩写 | 是 | 英文直接输入 |
| `emmetExpandAbbreviationAll` | 从光标位置 extract 缩写并展开 | 否 | 任何输入方式 |

### 为什么不直接只用 `emmetExpandAbbreviationAll`

因为 tracker 模式有实时预览功能 — 输入时会在编辑器中显示缩写展开后的预览。如果只用 extract 模式，就失去了这个交互体验。所以最佳方案是两者结合：tracker 优先，extract 兜底。

## 适用范围

这个问题影响所有使用 IME（输入法编辑器）的语言：

- 中文（拼音、五笔等）
- 日文（假名输入）
- 韩文
- 其他需要 composition 的输入法

修复方案对所有 IME 都有效，因为它不依赖输入事件的 origin，而是直接分析编辑器中的文本内容。

## 参考

- [emmetio/codemirror-plugin 源码](https://github.com/emmetio/codemirror-plugin)
- [CodeMirror 5 change 事件文档](https://codemirror.net/5/doc/manual.html#event_change)
- [W3C Input Events - compositionend](https://www.w3.org/TR/input-events-2/#event-type-compositionend)
