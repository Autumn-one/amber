<p align="center">
  <img src="assets/amber-mark.png" width="128" alt="Amber">
</p>

# Espanso GUI 2 (Amber)

一个现代化的 Espanso 文本扩展管理器桌面应用。

## 项目简介

Espanso GUI 2（代号：Amber）是一个跨平台的图形界面应用，用于管理 [Espanso](https://espanso.org/) 文本扩展工具。通过可视化界面创建、编辑和组织文本触发器，无需手动编辑配置文件。

## 技术栈

### 后端
- Python 3.13
- pywebview 5.4+ (原生窗口)
- PyYAML 6.0.2+ (配置解析)

### 前端
- Vue 3 + TypeScript
- Vite 6.3 (构建工具)
- Element Plus (UI组件)
- Pinia (状态管理)
- UnoCSS (原子化CSS)

## 开发环境要求

- Python 3.13+
- Node.js 22+
- pnpm (包管理器)
- uv (Python包管理器)
- Espanso (已安装并配置)

## 安装与运行

在工作目录的上一级打开终端，克隆源码并进入项目目录。

```bash
git clone https://github.com/Autumn-one/amber.git amber-source
cd amber-source
```

### 1. 安装Python依赖
```bash
uv sync
```

### 2. 安装前端依赖
```bash
cd frontend
pnpm install
```

### 3. 启动前端开发服务器
```bash
cd frontend
pnpm dev
```

### 4. 启动应用
```bash
uv run python main.py
```

## 功能特性

### ✅ 已实现
- ✅ 读取Espanso配置文件
- ✅ 显示所有triggers列表
- ✅ 搜索和筛选triggers
- ✅ 按tag筛选triggers
- ✅ **创建新的trigger**
- ✅ **编辑现有trigger**
- ✅ **删除trigger**
- ✅ 数据持久化到YAML文件
- ✅ 自动刷新数据
- ✅ 表单验证
- ✅ 操作确认对话框

### 🚧 开发中
- 🚧 Tags的完整管理功能
- 🚧 多文件管理
- 🚧 支持更多trigger类型（regex、script、form）

### 📋 规划中
- 📋 设置页面
- 📋 导入/导出功能
- 📋 与Espanso进程集成
- 📋 配置备份和恢复

## 快速开始

### 使用示例

1. **创建Trigger**
   - 点击右上角 "+" 按钮
   - 填写触发词（如 `:hello`）和展开内容（如 `Hello, World!`）
   - 点击保存

2. **编辑Trigger**
   - 在列表中找到要编辑的trigger
   - 点击"编辑"按钮
   - 修改内容后保存

3. **删除Trigger**
   - 在列表中找到要删除的trigger
   - 点击"删除"按钮
   - 确认删除

所有操作会自动保存到 `%APPDATA%\espanso\match\base.yml`

## 测试

### 测试后端CRUD功能
```bash
uv run python test_crud.py
```

### 测试前端TypeScript类型
```bash
cd frontend
npx tsc --noEmit
```

## Windows 构建

```powershell
# 日常目录版
build.bat

# 全量构建并生成 release\Amber-Setup-<version>.exe
build.bat -Clean
```

完整的环境、签名和发布验收步骤见 [构建与发布](docs/构建与发布.md)。

GitHub Release + npm 自动更新、消息推送及 C# WPF 发布管理器见 [发布管理器与自动更新](docs/发布管理器与自动更新.md)。运行 `release-manager.bat` 可构建并打开管理器。

应用版本发布使用根目录的单命令入口。它会自动选择下一个版本、提交版本号、执行完整
测试和全量构建、发布 npm 与 GitHub、验证公开下载，然后静默安装并启动正式产物：

```powershell
.\publish-release.bat

# 需要指定版本时
.\publish-release.bat -Version 0.2.0-beta.1
```

直接运行 `scripts\publish_release.ps1` 而不加 `-Publish` 只生成只读发布计划，不会修改
源码或远端状态。首次使用前仍需通过 `release-manager.bat` 保存发布配置与凭据。

Windows 安装器会在系统缺少 Microsoft Edge WebView2 Runtime 时自动安装微软签名的 Evergreen Bootstrapper；直接运行 `dist` 目录版则要求系统已经安装 WebView2。

## 埋点端点配置

Amber 不在客户端写死埋点服务器。新构建从 `telemetry-registry.json` 固化的 `Autumn-one/amber` 仓库读取当前频道的 `endpoint.json` Release 资产；下载镜像按配置顺序回退，并缓存最后一次有效配置。服务器地址、ingest token 和自签名 TLS 指纹可独立更新，无需重新打包 Amber；后台管理 token 不参与客户端分发。

配置由 Amber 发布管理器发布到 `telemetry-config-amber-{channel}` prerelease，使用发布管理器已有的仓库设置和 Windows Credential Manager 凭据；详细操作和故障分类见 [发布管理器与自动更新](docs/发布管理器与自动更新.md#埋点端点配置)。

## 项目结构

```
amber-source/
├── main.py                 # 应用入口
├── Api.py                  # 前后端API桥接
├── helper/
│   └── espanso.py         # Espanso配置工具（含CRUD）
├── frontend/              # Vue 3前端
│   ├── src/
│   │   ├── views/        # 页面组件
│   │   ├── router/       # 路由配置
│   │   ├── stores/       # 状态管理
│   │   └── utils/
│   │       └── api.ts    # API调用封装
│   └── package.json
├── test_crud.py          # CRUD测试脚本
├── docs/                 # 使用、测试和构建文档
├── pyproject.toml        # Python项目配置
└── .mcp.json            # MCP服务器配置
```

## MCP服务器

项目配置了以下MCP服务器以增强开发体验：

- **filesystem**: 以启动目录为根目录，请从项目根目录启动
- **fetch**: 网络请求工具

## 文档

- [功能说明](./docs/功能完成说明.md)
- [测试指南](./docs/测试说明.md)

## 许可证

Amber 自身许可证待维护者确定。构建产物包含自动生成的 `THIRD_PARTY_NOTICES.txt`，用于列出随程序分发的 Python、前端及其他第三方组件许可；这不能替代 Amber 自身许可证。

## 贡献

欢迎提交Issue和Pull Request！

---

**当前版本：** 0.1.1-beta.9（小范围公测）
