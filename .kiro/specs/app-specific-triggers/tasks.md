# Implementation Plan: 应用专属触发词

## Overview

分两条主线实现：文件级应用绑定（Match_Config_Page）和触发词级应用过滤（Trigger_Edit_Modal filter 字段）。后端先行，前端跟进，最后集成验证。

## Tasks

- [x] 1. 后端：新增 get_match_file_list 接口并扩展 trigger filter 字段读写
  - [x] 1.1 在 `helper/espanso.py` 中新增 `get_match_file_list()` 函数
    - 遍历 `match/` 目录下所有 `.yml` 文件，返回 `[{file_name, auto_loaded}]`
    - `auto_loaded` 为 `True` 当文件名不以 `_` 开头
    - _Requirements: 5.1, 2.2_

  - [x] 1.2 在 `Api.py` 中新增 `get_match_file_list()` 方法
    - 调用 `espanso.get_match_file_list()` 并包装为 `{success, files}` 格式
    - _Requirements: 5.1_

  - [x] 1.3 在 `helper/espanso.py` 的 `parse_triggers()` 中扩展 filter 字段读取
    - 在 `trigger_data` 构建处追加 `filter_title`、`filter_exec`、`filter_class` 字段
    - 从 `match.get('filter_title', '')`、`match.get('filter_exec', '')`、`match.get('filter_class', '')` 读取
    - _Requirements: 7.1_

  - [x] 1.4 在 `helper/espanso.py` 的 `_build_match_obj()` 中扩展 filter 字段写入
    - 在高级选项末尾追加：对 `filter_title`、`filter_exec`、`filter_class` 非空时写入 match_obj
    - _Requirements: 7.2, 7.3, 6.4, 6.5_

  - [ ]* 1.5 Property test: Match 文件列表完整性与自动加载标志正确性
    - **Property 1: Match 文件列表完整性与自动加载标志正确性**
    - 使用 hypothesis 生成随机文件名（含/不含 `_` 前缀），创建临时 match 目录，验证 `get_match_file_list()` 返回完整列表且 `auto_loaded` 正确
    - **Validates: Requirements 5.1, 2.2**

  - [ ]* 1.6 Property test: 触发词 Filter 字段往返一致性
    - **Property 4: 触发词 Filter 字段往返一致性**
    - 使用 hypothesis 生成随机 trigger 数据（含随机 filter 字段），验证 `_build_match_obj` 构建后再解析 filter 字段值等价
    - **Validates: Requirements 7.4, 7.1, 7.2, 7.3, 6.4, 6.5**

- [x] 2. Checkpoint - 后端接口验证
  - Ensure all tests pass, ask the user if questions arise.

- [x] 3. 前端：新增 api.ts 方法、Trigger 类型扩展、路由注册
  - [x] 3.1 在 `frontend/src/utils/api.ts` 中新增 `getMatchFileList()` 方法和 `MatchFileInfo` 接口
    - 返回类型 `{success: boolean, files?: MatchFileInfo[], error?: string}`
    - `MatchFileInfo` 包含 `file_name: string` 和 `auto_loaded: boolean`
    - _Requirements: 5.1_

  - [x] 3.2 在 `frontend/src/utils/api.ts` 的 `Trigger` 接口中新增 filter 可选字段
    - 添加 `filter_title?: string`、`filter_exec?: string`、`filter_class?: string`
    - _Requirements: 7.1, 8.1_

  - [x] 3.3 在 `frontend/src/router/router.ts` 中注册 `/match-config` 路由
    - 导入 `MatchConfig.vue`，添加路由条目
    - _Requirements: 1.3_

- [x] 4. 前端：创建 MatchConfig.vue 页面（文件级应用绑定）
  - [x] 4.1 创建 `frontend/src/views/MatchConfig.vue` 基础页面结构
    - 页面 header 含返回首页按钮和"新建应用配置"按钮
    - 加载时调用 `getMatchFileList()` 和 `getAppConfigs()` 获取数据
    - 展示 match 文件列表：文件名、是否自动加载标识、已绑定应用数量
    - 空状态和错误提示处理
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 4.1_

  - [x] 4.2 在 MatchConfig.vue 中实现应用绑定编辑弹窗（AppBindingDialog）
    - 点击 match 文件的"配置应用绑定"按钮打开弹窗
    - 展示所有 App_Config_File 列表（排除 default.yml），标注当前绑定状态
    - 每个 App_Config_File 提供三种状态选择：未绑定 / 额外加载 / 排除
    - 保存时更新对应 App_Config_File 的 extra_includes / extra_excludes 列表
    - 路径格式为 `../match/<file_name>`
    - 保存后刷新绑定数量
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7_

  - [x] 4.3 在 MatchConfig.vue 中实现应用配置管理弹窗（AppConfigDialog）
    - 新建应用配置：输入文件名、选择 Filter 类型、填写匹配值
    - 编辑已有应用配置：修改 Filter、启用/禁用、高级选项
    - 删除应用配置：确认对话框后删除
    - _Requirements: 4.2, 4.3, 4.4, 4.5, 4.6, 4.7, 4.8_

- [x] 5. 前端：修改 Home.vue 导航和 Settings 清理
  - [x] 5.1 在 Home.vue header 导航区域新增"配置文件管理"按钮
    - 替换现有的"应用配置"按钮（`/settings?tab=app-config`）为新的"配置文件管理"按钮
    - 点击导航到 `/match-config`
    - _Requirements: 1.1, 1.2_

  - [x] 5.2 从 Settings.vue 中移除 AppConfigPanel 相关代码
    - 移除 settingsCategories 中的 `app-config` 条目
    - 移除 `isAppConfig` computed 和对应的模板区域
    - 移除 AppConfigPanel import
    - _Requirements: 1.1（功能迁移到独立页面）_

- [x] 6. Checkpoint - 文件级绑定功能验证
  - Ensure all tests pass, ask the user if questions arise.

- [x] 7. 前端：触发词级应用过滤（Trigger_Edit_Modal 扩展）
  - [x] 7.1 在 Trigger_Edit_Modal 高级选项区域新增"应用过滤"配置段
    - 添加开关，默认关闭
    - 开启后展示 Filter 类型选择（filter_title / filter_exec / filter_class）和正则输入框
    - 保存时将 filter 字段传给后端；关闭开关时清除 filter 字段
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5_

  - [x] 7.2 在触发词列表中展示应用过滤标识
    - 当触发词包含非空 filter 字段时，展示过滤标识图标
    - 通过 tooltip 展示具体的 Filter 类型和值
    - _Requirements: 8.1, 8.2_

- [x] 8. 前端：保存后重启提示
  - [x] 8.1 在 MatchConfig.vue 保存应用绑定和应用配置后展示重启提示
    - 提示信息告知用户需要重启 espanso
    - 提供"立即重启"按钮，调用 `restartEspanso()` API
    - _Requirements: 9.1, 9.2_

  - [x] 8.2 在 Trigger_Edit_Modal 保存带 filter 字段的触发词后展示重启提示
    - 当保存的触发词包含 filter 字段变更时展示提示
    - _Requirements: 9.1, 9.2_

- [x] 9. Checkpoint - 完整功能验证
  - Ensure all tests pass, ask the user if questions arise.

- [ ]* 10. Property test: App_Config_File 往返一致性
  - **Property 2: App_Config_File 往返一致性**
  - 使用 hypothesis 生成随机 AppConfigDetail（filter_type ∈ {title, exec, class}，随机 includes/excludes 列表），验证 `save_app_config` → `get_app_config` 往返一致
  - **Validates: Requirements 5.4**

- [ ]* 11. Property test: 绑定状态一致性
  - **Property 3: 绑定状态一致性**
  - 使用 hypothesis 生成随机 match 文件名和 app config，随机选择绑定状态，验证保存后 extra_includes / extra_excludes 列表正确反映绑定状态
  - **Validates: Requirements 3.4, 3.5, 3.6**

- [x] 12. Final checkpoint - 构建与集成验证
  - 运行前端构建确保无编译错误
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- 后端 `helper/espanso.py` 已有 `get_app_configs`、`get_app_config`、`save_app_config`、`create_app_config`、`delete_app_config`、`get_match_files` 函数，无需重复实现
- 前端 `api.ts` 已有 `AppConfig`、`AppConfigDetail` 接口和对应 API 方法，无需重复实现
- 现有 `AppConfigPanel.vue` 功能将迁移到独立的 `MatchConfig.vue` 页面
- Property tests 使用 Python hypothesis 库
