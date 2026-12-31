# 需求文档：应用专属触发词

## 简介

本功能为 espanso-gui 桌面管理工具新增"应用专属触发词"能力，让用户能够指定某些触发词或配置文件只在特定应用中生效。提供两种粒度的控制方式：

1. **文件级**：通过独立的"配置文件管理"页面，以 `match/` 目录下的 `.yml` 文件为主视图，为每个 Match_File 配置应用绑定关系（底层通过 `config/` 目录的 App_Config_File 机制实现）。
2. **触发词级**：在单条触发词的编辑弹窗中直接设置 `filter_title` / `filter_exec` / `filter_class`，使该触发词仅在匹配的应用窗口中生效。

## 术语表

- **Match_Config_Page**：独立的"配置文件管理"页面（新路由 `/match-config`），以列表形式展示 `match/` 目录下的所有 `.yml` 文件，并支持为每个文件配置应用绑定
- **Trigger_Edit_Modal**：首页中用于创建和编辑单条触发词的弹窗组件
- **Match_File**：`match/` 目录下的 YAML 触发词配置文件
- **App_Config_File**：`config/` 目录下的应用专属 YAML 配置文件（如 `config/vscode.yml`），包含 `filter_title`/`filter_exec`/`filter_class`、`extra_includes`、`extra_excludes` 等字段
- **Backend**：Python 后端（`Api.py` + `helper/espanso.py`），通过 pywebview JS bridge 暴露方法给前端
- **Filter**：espanso 的应用匹配规则，包括 `filter_title`（窗口标题正则）、`filter_exec`（可执行文件正则）、`filter_class`（窗口类正则）
- **Extra_Includes**：App_Config_File 中的字段，指定该应用额外加载的 Match_File 列表
- **Extra_Excludes**：App_Config_File 中的字段，指定该应用排除不加载的 Match_File 列表
- **App_Binding**：一个 Match_File 与一个或多个 App_Config_File 之间的关联关系，表示该 Match_File 被某些应用额外加载或排除

## 需求

### 需求 1：配置文件管理页面入口

**用户故事：** 作为用户，我想从首页快速进入配置文件管理页面，以便管理 match 文件的应用绑定。

#### 验收标准

1. THE Home 页面 header 的导航区域 SHALL 包含一个"配置文件管理"按钮（与现有的"标签管理"、"设置"按钮并列）
2. WHEN 用户点击"配置文件管理"按钮, THE 路由 SHALL 导航到 `/match-config` 页面
3. THE `/match-config` 路由 SHALL 注册在 `router.ts` 中，对应 Match_Config_Page 组件

### 需求 2：Match 文件列表展示

**用户故事：** 作为用户，我想在配置文件管理页面查看所有 match 文件，以便了解当前有哪些触发词配置文件及其应用绑定状态。

#### 验收标准

1. WHEN 用户进入 Match_Config_Page, THE Match_Config_Page SHALL 从 Backend 加载 `match/` 目录下所有 `.yml` 文件的列表
2. THE Match_Config_Page SHALL 为每个 Match_File 展示以下信息：文件名、是否默认自动加载（以 `_` 开头的文件默认不自动加载）、已绑定的应用配置数量
3. IF Backend 返回加载错误, THEN THE Match_Config_Page SHALL 展示错误提示信息
4. THE Match_Config_Page SHALL 提供返回首页的导航按钮

### 需求 3：为 Match 文件配置应用绑定

**用户故事：** 作为用户，我想为某个 match 文件指定它应该在哪些应用中加载或排除，以便实现文件级的应用专属触发词。

#### 验收标准

1. WHEN 用户点击某个 Match_File 的"配置应用绑定"按钮, THE Match_Config_Page SHALL 打开应用绑定编辑弹窗
2. THE 应用绑定编辑弹窗 SHALL 展示所有已存在的 App_Config_File 列表（排除 `default.yml`），并标注每个应用配置对该 Match_File 的当前绑定状态（未绑定 / 额外加载 / 排除）
3. THE 应用绑定编辑弹窗 SHALL 为每个 App_Config_File 提供三种绑定状态选择：未绑定、额外加载（Extra_Includes）、排除（Extra_Excludes）
4. WHEN 用户将某个 App_Config_File 对该 Match_File 的绑定状态设为"额外加载", THE Backend SHALL 将该 Match_File 路径（格式为 `../match/<文件名>`）添加到对应 App_Config_File 的 Extra_Includes 列表
5. WHEN 用户将某个 App_Config_File 对该 Match_File 的绑定状态设为"排除", THE Backend SHALL 将该 Match_File 路径添加到对应 App_Config_File 的 Extra_Excludes 列表
6. WHEN 用户将绑定状态设为"未绑定", THE Backend SHALL 从对应 App_Config_File 的 Extra_Includes 和 Extra_Excludes 列表中移除该 Match_File 路径
7. WHEN 用户保存绑定配置, THE Match_Config_Page SHALL 刷新该 Match_File 的已绑定应用数量

### 需求 4：应用配置文件的创建与管理

**用户故事：** 作为用户，我想在配置文件管理页面中创建和管理应用配置文件，以便为 match 文件绑定目标应用。

#### 验收标准

1. THE Match_Config_Page SHALL 提供"新建应用配置"按钮，用于创建新的 App_Config_File
2. WHEN 用户点击"新建应用配置"按钮, THE Match_Config_Page SHALL 弹出新建对话框，要求输入文件名、选择 Filter 类型（`filter_title`、`filter_exec`、`filter_class`）并填写匹配值
3. WHEN 用户提交合法配置, THE Backend SHALL 在 `config/` 目录下创建对应的 App_Config_File
4. IF 用户提交的文件名已存在, THEN THE Backend SHALL 返回错误且不覆盖已有文件
5. IF 用户提交的文件名包含非法字符（`/`、`\`、`..`）, THEN THE Backend SHALL 返回文件名不合法的错误
6. THE Match_Config_Page SHALL 提供编辑已有 App_Config_File 的功能，支持修改 Filter 类型和值、启用/禁用状态、高级选项（`backend`、`paste_shortcut`、`inject_delay`、`key_delay`、`clipboard_threshold`、`pre_paste_delay`）
7. THE Match_Config_Page SHALL 提供删除 App_Config_File 的功能，删除前弹出确认对话框
8. WHEN 删除 App_Config_File 成功, THE Match_Config_Page SHALL 从所有 Match_File 的绑定状态中移除该应用配置

### 需求 5：后端 Match 文件与应用绑定查询接口

**用户故事：** 作为用户，我想让前端能高效获取 match 文件列表及其应用绑定关系，以便页面快速加载。

#### 验收标准

1. THE Backend SHALL 提供获取所有 Match_File 列表的接口，返回每个文件的文件名和是否默认自动加载
2. THE Backend SHALL 提供获取所有 App_Config_File 列表的接口，返回每个文件的文件名、Filter 类型和值、启用状态、Extra_Includes 列表、Extra_Excludes 列表
3. THE Backend SHALL 提供保存 App_Config_File 的接口，支持更新 Filter、启用状态、Extra_Includes、Extra_Excludes 和高级选项
4. FOR ALL 有效的 App_Config_File, 读取后再写入再读取 SHALL 产生等价的配置内容（往返一致性）

### 需求 6：触发词级应用过滤 — 编辑弹窗集成

**用户故事：** 作为用户，我想在编辑单条触发词时直接指定该触发词只在哪些应用中生效，以便实现更细粒度的应用专属控制。

#### 验收标准

1. THE Trigger_Edit_Modal SHALL 在高级选项区域新增"应用过滤"配置段
2. THE "应用过滤"配置段 SHALL 提供一个开关，默认关闭（表示该触发词在所有应用中生效）
3. WHEN 用户开启"应用过滤"开关, THE Trigger_Edit_Modal SHALL 展示 Filter 类型选择（`filter_title`、`filter_exec`、`filter_class`）和对应的正则输入框
4. WHEN 用户保存带有应用过滤设置的触发词, THE Backend SHALL 在该触发词的 YAML match 对象中写入对应的 Filter 字段
5. WHEN 用户关闭"应用过滤"开关并保存, THE Backend SHALL 从该触发词的 YAML match 对象中移除所有 Filter 字段

### 需求 7：触发词级应用过滤 — 后端读写支持

**用户故事：** 作为用户，我想让已设置应用过滤的触发词在重新加载后仍保留过滤配置，以便配置持久化。

#### 验收标准

1. WHEN Backend 解析 Match_File 中的触发词, THE Backend SHALL 读取每条触发词的 `filter_title`、`filter_exec`、`filter_class` 字段并包含在返回数据中
2. WHEN Backend 创建新触发词, THE Backend SHALL 将前端传入的 Filter 字段写入 YAML match 对象
3. WHEN Backend 更新已有触发词, THE Backend SHALL 根据前端传入的数据更新或移除 Filter 字段
4. FOR ALL 包含 Filter 字段的触发词, 解析后再序列化回 YAML 再解析 SHALL 产生等价的 Filter 配置（往返一致性）

### 需求 8：触发词列表中的应用过滤标识

**用户故事：** 作为用户，我想在触发词列表中一眼看出哪些触发词设置了应用过滤，以便快速了解配置状态。

#### 验收标准

1. WHEN 某条触发词包含 Filter 字段（`filter_title`、`filter_exec` 或 `filter_class`）, THE 触发词列表 SHALL 在该触发词行上展示一个应用过滤标识图标或标签
2. THE 应用过滤标识 SHALL 通过 tooltip 或其他方式展示具体的 Filter 类型和值

### 需求 9：配置保存后重启提示

**用户故事：** 作为用户，我想在保存应用绑定配置或带应用过滤的触发词后得到提示，以便知道需要重启 espanso 使配置生效。

#### 验收标准

1. WHEN 用户成功保存 App_Config_File 的绑定变更或带有 Filter 字段的触发词, THE 界面 SHALL 展示提示信息，告知用户需要重启 espanso 使配置生效
2. THE 提示信息 SHALL 提供一个"立即重启"按钮，点击后调用 Backend 的重启 espanso 方法
