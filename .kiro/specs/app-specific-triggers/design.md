# 设计文档：应用专属触发词

## 概述

本设计为 espanso-gui 实现两种粒度的应用专属触发词功能：

1. **文件级绑定**：新增独立的 Match_Config_Page（`/match-config` 路由），以 `match/` 目录下的 `.yml` 文件为主视图，通过操作 `config/` 目录下的 App_Config_File 实现文件与应用的绑定关系管理。
2. **触发词级过滤**：在 Trigger_Edit_Modal 中新增"应用过滤"配置段，支持为单条触发词设置 `filter_title` / `filter_exec` / `filter_class`。

技术栈保持不变：Python + pywebview（后端），Vue 3 + TypeScript（前端），YAML 文件存储。

## 架构

系统沿用现有的 pywebview JS bridge 架构，前端通过 `window.pywebview.api` 调用 `Api.py` 中的方法，`Api.py` 委托 `helper/espanso.py` 进行文件读写。

```mermaid
graph TD
    subgraph Frontend["前端 (Vue 3 + TypeScript)"]
        A[Home.vue - 导航按钮] -->|router.push| B[MatchConfig.vue - 配置文件管理页]
        A -->|打开弹窗| C[TriggerEditModal - 应用过滤段]
        B --> D[AppBindingDialog - 应用绑定弹窗]
        B --> E[AppConfigDialog - 新建/编辑应用配置弹窗]
    end

    subgraph API["api.ts"]
        F[getMatchFileList]
        G[getAppConfigs / getAppConfig]
        H[saveAppConfig / createAppConfig / deleteAppConfig]
        I[createTrigger / updateTrigger - 含 filter 字段]
    end

    subgraph Backend["后端 (Python)"]
        J[Api.py - get_match_file_list]
        K[Api.py - 现有 app config 方法]
        L[espanso.py - get_match_file_list]
        M[espanso.py - 现有 app config 函数]
        N[espanso.py - parse_triggers / _build_match_obj - 扩展 filter 字段]
    end

    B --> F --> J --> L
    B --> G --> K --> M
    D --> H --> K --> M
    C --> I --> N

    subgraph Storage["文件系统"]
        O["config/*.yml (App_Config_File)"]
        P["match/*.yml (Match_File)"]
    end

    M --> O
    N --> P
    L --> P
```

## 组件与接口

### 前端新增/修改组件

| 组件 | 路径 | 说明 |
|------|------|------|
| `MatchConfig.vue` | `frontend/src/views/MatchConfig.vue` | 新页面：配置文件管理，展示 match 文件列表及应用绑定 |
| `AppBindingDialog` | `MatchConfig.vue` 内嵌 | 弹窗：为某个 match 文件配置应用绑定状态 |
| `AppConfigDialog` | `MatchConfig.vue` 内嵌 | 弹窗：新建/编辑 App_Config_File |
| `Home.vue` | 修改 header nav-icon 区域 | 新增"配置文件管理"导航按钮 |
| `TriggerEditModal` | 修改现有弹窗组件 | 高级选项区新增"应用过滤"配置段 |
| `router.ts` | 新增 `/match-config` 路由 | 注册 MatchConfig.vue |

### 前端 api.ts 新增方法

```typescript
// 获取 match 文件列表（含自动加载状态）
async getMatchFileList(): Promise<{
  success: boolean
  files?: MatchFileInfo[]
  error?: string
}>

interface MatchFileInfo {
  file_name: string
  auto_loaded: boolean  // 不以 _ 开头则为 true
}
```

现有 `getAppConfigs`、`getAppConfig`、`saveAppConfig`、`createAppConfig`、`deleteAppConfig`、`getMatchFiles` 方法已满足需求，无需新增。

### Trigger 类型扩展

```typescript
// 在现有 Trigger interface 中新增：
export interface Trigger {
  // ... 现有字段 ...
  filter_title?: string
  filter_exec?: string
  filter_class?: string
}
```

### 后端新增/修改接口

| 方法 | 位置 | 说明 |
|------|------|------|
| `get_match_file_list()` | `espanso.py` 新增 | 返回 match 文件列表，含 `auto_loaded` 标志 |
| `get_match_file_list()` | `Api.py` 新增 | 暴露给前端的 JS bridge 方法 |
| `parse_triggers()` | `espanso.py` 修改 | 解析时读取 `filter_title`/`filter_exec`/`filter_class` |
| `_build_match_obj()` | `espanso.py` 修改 | 构建时写入 filter 字段 |

### 后端接口详细设计

#### `get_match_file_list()` — espanso.py

```python
def get_match_file_list() -> List[Dict[str, Any]]:
    """获取 match/ 目录下所有 .yml 文件列表，含自动加载标志"""
    match_dir = get_espanso_match_dir()
    if not match_dir.exists():
        return []
    results = []
    for f in sorted(match_dir.rglob("*.yml")):
        rel = str(f.relative_to(match_dir)).replace('\\', '/')
        results.append({
            'file_name': rel,
            'auto_loaded': not f.name.startswith('_'),
        })
    return results
```

#### `parse_triggers()` 修改 — 新增 filter 字段读取

在 `trigger_data` 构建处追加：

```python
# 应用过滤字段
'filter_title': match.get('filter_title', ''),
'filter_exec': match.get('filter_exec', ''),
'filter_class': match.get('filter_class', ''),
```

#### `_build_match_obj()` 修改 — 新增 filter 字段写入

在高级选项区域末尾追加：

```python
# 应用过滤
for fkey in ('filter_title', 'filter_exec', 'filter_class'):
    if data.get(fkey):
        match_obj[fkey] = data[fkey]
```

## 数据模型

### Match 文件列表数据

```typescript
interface MatchFileInfo {
  file_name: string      // 相对于 match/ 的路径，如 "base.yml" 或 "packages/emoji.yml"
  auto_loaded: boolean   // true = 不以 _ 开头，默认对所有应用生效
}
```

### 应用绑定状态（前端计算）

前端通过对比 `MatchFileInfo.file_name` 与各 `AppConfigDetail.extra_includes` / `extra_excludes` 列表来计算绑定状态。路径格式为 `../match/<file_name>`。

```typescript
type BindingStatus = 'none' | 'include' | 'exclude'

// 计算某个 match 文件在某个 app config 中的绑定状态
function getBindingStatus(matchFileName: string, appConfig: AppConfigDetail): BindingStatus {
  const matchPath = `../match/${matchFileName}`
  if (appConfig.extra_includes.includes(matchPath)) return 'include'
  if (appConfig.extra_excludes.includes(matchPath)) return 'exclude'
  return 'none'
}
```

### 触发词 Filter 数据（YAML 层面）

espanso 原生支持在 match 对象中设置 filter 字段：

```yaml
# match/base.yml
matches:
  - trigger: ":vscode"
    replace: "VS Code snippet"
    filter_title: "Visual Studio Code"
```

在前端 Trigger 对象中以 `filter_title`、`filter_exec`、`filter_class` 三个可选字段表示。

### App_Config_File 数据（已有，无需修改）

```typescript
// 已有 AppConfigDetail interface，完全满足需求
interface AppConfigDetail {
  file_name: string
  filter_type: string        // 'title' | 'exec' | 'class'
  filter_value: string
  enable: boolean
  extra_includes: string[]   // ["../match/_code_snippets.yml"]
  extra_excludes: string[]   // ["../match/packages/all-emojis/*"]
  backend: string
  paste_shortcut: string
  inject_delay: number | null
  key_delay: number | null
  clipboard_threshold: number | null
  pre_paste_delay: number | null
}
```


## 正确性属性 (Correctness Properties)

*属性是在系统所有有效执行中都应成立的特征或行为——本质上是关于系统应该做什么的形式化陈述。属性是人类可读规范与机器可验证正确性保证之间的桥梁。*

### Property 1: Match 文件列表完整性与自动加载标志正确性

*For any* set of `.yml` files in the `match/` directory, `get_match_file_list()` should return a list containing every file, and for each file, `auto_loaded` should be `true` if and only if the file name does not start with `_`.

**Validates: Requirements 5.1, 2.2**

### Property 2: App_Config_File 往返一致性

*For any* valid `AppConfigDetail` object (with valid filter_type, filter_value, enable, extra_includes, extra_excludes, and advanced options), calling `save_app_config(file_name, config)` followed by `get_app_config(file_name)` should return an equivalent configuration.

**Validates: Requirements 5.4**

### Property 3: 绑定状态一致性

*For any* match file name, any app config file, and any target binding status (`none`, `include`, `exclude`), after updating the app config's `extra_includes` / `extra_excludes` lists to reflect the target status and saving, re-reading the app config should show the match file path (`../match/<file_name>`) present in `extra_includes` if status is `include`, present in `extra_excludes` if status is `exclude`, and absent from both if status is `none`.

**Validates: Requirements 3.4, 3.5, 3.6**

### Property 4: 触发词 Filter 字段往返一致性

*For any* trigger with a valid combination of filter fields (`filter_title`, `filter_exec`, `filter_class` — at most one non-empty), creating or updating the trigger via `_build_match_obj` then re-parsing the resulting YAML match object should produce equivalent filter field values.

**Validates: Requirements 7.4, 7.1, 7.2, 7.3, 6.4, 6.5**

### Property 5: 触发词过滤标识正确性

*For any* trigger object, the trigger list should display a filter indicator if and only if at least one of `filter_title`, `filter_exec`, or `filter_class` is non-empty, and the indicator's tooltip should contain the actual filter type and value.

**Validates: Requirements 8.1, 8.2**

## 错误处理

| 场景 | 处理方式 |
|------|----------|
| `match/` 目录不存在或为空 | `get_match_file_list()` 返回空列表，前端展示空状态提示 |
| `config/` 目录不存在 | `get_app_configs()` 返回空列表，前端正常展示"暂无应用配置" |
| 后端 API 调用异常 | 前端 catch 错误，展示 toast 错误提示 |
| 新建 App_Config_File 文件名已存在 | 后端返回 `{success: false, error: '文件已存在'}`，前端展示错误 |
| 新建 App_Config_File 文件名含非法字符 | 后端返回 `{success: false, error: '文件名不合法'}`，前端展示错误 |
| 删除 `default.yml` | 后端拒绝，返回错误 |
| 保存 YAML 文件失败（权限等） | 后端 catch 异常，返回 `{success: false, error: ...}`，前端展示错误 |
| 触发词 filter 字段正则语法错误 | 不在 GUI 层校验（espanso 运行时校验），但可提供正则测试提示 |

## 测试策略

### 属性测试 (Property-Based Testing)

使用 Python `hypothesis` 库对后端逻辑进行属性测试，每个属性测试至少运行 100 次迭代。

每个测试必须以注释标注对应的设计属性：
- 格式：`# Feature: app-specific-triggers, Property {number}: {property_text}`

| 属性 | 测试内容 | 生成策略 |
|------|----------|----------|
| Property 1 | `get_match_file_list()` 返回完整列表且 `auto_loaded` 正确 | 生成随机文件名（含/不含 `_` 前缀），创建临时 match 目录 |
| Property 2 | `save_app_config` → `get_app_config` 往返一致 | 生成随机 AppConfigDetail（filter_type ∈ {title, exec, class}，随机 includes/excludes 列表） |
| Property 3 | 绑定状态变更后 includes/excludes 列表正确 | 生成随机 match 文件名和 app config，随机选择绑定状态 |
| Property 4 | `_build_match_obj` → 解析往返一致（filter 字段） | 生成随机 trigger 数据，含随机 filter 字段 |
| Property 5 | 前端 filter 标识逻辑正确 | 生成随机 trigger 对象，验证标识显示逻辑函数 |

### 单元测试

使用 `pytest` (后端) 和 `vitest` (前端) 进行单元测试，覆盖具体示例和边界情况：

- 路由注册：验证 `/match-config` 路由存在且指向 MatchConfig 组件
- 导航按钮：验证 Home.vue header 包含配置文件管理按钮
- 错误处理：后端返回错误时前端展示错误提示
- 文件名校验：含 `/`、`\`、`..` 的文件名被拒绝
- 文件名重复：已存在的文件名创建失败
- 删除确认：删除前弹出确认对话框
- 重启提示：保存后展示重启 espanso 提示
- 应用过滤开关：默认关闭，开启后展示 filter 输入
- `default.yml` 保护：不允许删除
