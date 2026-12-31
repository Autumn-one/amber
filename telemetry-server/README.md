# Amber 遥测服务

Amber 遥测服务以单个 Go 二进制提供以下能力：

- SQLite 会话存储，WAL 模式和完整同步写入
- 旧 JSONL 自动迁移及原文件备份
- 令牌认证的会话 API 和一致性 SQLite 快照下载
- `/admin/` 网页管理后台，包含设备汇总、设备历史、搜索、分页和数据库下载
- 自动生成自签 TLS 证书和 SHA-256 指纹
- Windows 定时同步客户端
- Linux systemd 一键安装

服务只保存哈希机器码、版本、会话时间、运行时长及退出状态，不保存原始硬件信息。

## 本机开发

```powershell
cd telemetry-server
go test ./...
go run . serve
```

本机默认地址：

- 健康检查：`http://127.0.0.1:8787/healthz`
- 管理后台：`http://127.0.0.1:8787/admin/`
- SQLite 快照：`http://127.0.0.1:8787/v1/export`

默认数据库为 `data/telemetry.db`。若存在 `data/sessions.jsonl`，启动时会自动导入每个
会话的最后状态，并把原文件重命名为 `sessions.jsonl.migrated.bak`。迁移标记写入 SQLite，
后续启动不会重复导入。

## 管理后台

远程部署设置管理令牌后，访问 `/admin/` 会进入令牌登录页。登录成功后
令牌不会保存在网页存储中，服务只设置 HttpOnly、SameSite=Strict Cookie。

后台首页按设备汇总显示：

- 设备总数和当前活跃设备数
- 每台设备的最新版本、最新状态和累计运行时长
- 当前运行的设备优先排序，支持机器码搜索和分页
- 点击设备进入专用页面，只查看该设备的历史会话
- 一致性 SQLite 数据库下载

## Windows 自动同步

GitHub 仓库配置完成后，在 Windows PowerShell 运行一行命令：

```powershell
irm https://github.com/Autumn-one/amber/releases/download/telemetry-latest/amber-telemetry-install-windows-sync.ps1 | iex
```

脚本会依次询问服务器地址、管理令牌和 TLS 证书指纹，然后：

1. 下载并校验 Windows 同步二进制。
2. 使用当前 Windows 用户的 DPAPI 加密令牌。
3. 立即下载并校验 SQLite 快照。
4. 将数据库保存到“文档\Amber Telemetry\telemetry.db”。
5. 注册登录时和每 30 分钟运行的计划任务。
6. 更新时保留上一份 `telemetry.db.previous`。

同步客户端不会普通地跳过自签证书验证，而是固定 Linux 安装器输出的 SHA-256 证书
指纹。下载后还会验证 HTTP 校验和、SQLite 文件头和 `PRAGMA integrity_check`。

手动同步命令：

```powershell
$env:AMBER_TELEMETRY_ADMIN_TOKEN = 'admin-token'
amber-telemetry.exe sync `
  -url https://SERVER_IP:8787 `
  -fingerprint CERTIFICATE_SHA256 `
  -output telemetry.db
```

## Linux 一键安装

发布仓库配置完成后，只需一行：

```bash
curl -fsSL https://github.com/Autumn-one/amber/releases/download/telemetry-latest/amber-telemetry-install.sh | sudo bash
```

安装脚本会：

- 识别 linux/amd64 或 linux/arm64
- 从最新 GitHub Release 下载并校验 SHA-256
- 安装 systemd 服务
- 分别生成 256 位写入令牌和管理令牌
- 生成 ECDSA 自签 TLS 证书
- 启用并检查服务
- 在启用的 ufw/firewalld 中开放端口 8787
- 输出管理后台地址、两枚令牌、证书指纹和 Windows 同步命令

凭据同时保存在 `/root/amber-telemetry-credentials.txt`，权限为 `0600`。

常用选项：

```bash
# 指定服务器对外地址和端口
curl -fsSL URL/install.sh | sudo bash -s -- --host 203.0.113.10 --port 8787

# 只监听本机，不启用 TLS 和防火墙
curl -fsSL URL/install.sh | sudo bash -s -- --local-only

# 不修改防火墙
curl -fsSL URL/install.sh | sudo bash -s -- --no-firewall
```

自签证书适合同步客户端的指纹固定，但普通浏览器首次访问管理后台会提示证书不受信任。
有域名时建议使用 Caddy 或 Nginx 提供公开可信的 HTTPS，并让服务改回仅监听回环地址。
反向代理终止 HTTPS 时还必须设置 `AMBER_TELEMETRY_SECURE_COOKIES=true`，确保管理后台
Cookie 始终带 `Secure`；服务直接提供 HTTPS 时无需额外设置。

## 服务配置

Linux 配置文件为 `/etc/amber-telemetry.env`：

```text
AMBER_TELEMETRY_LISTEN=0.0.0.0:8787
AMBER_TELEMETRY_DATABASE=/var/lib/amber-telemetry/telemetry.db
AMBER_TELEMETRY_LEGACY_JSONL=/var/lib/amber-telemetry/sessions.jsonl
AMBER_TELEMETRY_STALE_AFTER=90s
AMBER_TELEMETRY_ADMIN_TOKEN=generated-admin-token
AMBER_TELEMETRY_INGEST_TOKEN=generated-ingest-token
AMBER_TELEMETRY_TLS_CERT=/var/lib/amber-telemetry/server.crt
AMBER_TELEMETRY_TLS_KEY=/var/lib/amber-telemetry/server.key
# 仅在 Caddy/Nginx 等反向代理终止 HTTPS 时启用
AMBER_TELEMETRY_SECURE_COOKIES=false
```

写入令牌只能提交会话；管理令牌才可查看后台、读取会话和下载数据库。非回环监听必须
同时配置两枚不同的令牌和 TLS，否则服务拒绝启动。旧的 `AMBER_TELEMETRY_TOKEN`
仅保留给回环开发环境；公网升级时请改用 `AMBER_TELEMETRY_INGEST_TOKEN` 和
`AMBER_TELEMETRY_ADMIN_TOKEN`。安装脚本检测到旧的同-token 配置时会自动轮换写入令牌。

## 发布

`.github/workflows/release.yml` 构建并发布以下遥测专用资产：

- `amber-telemetry-linux-amd64`
- `amber-telemetry-linux-arm64`
- `amber-telemetry-windows-amd64.exe`
- 每个文件对应的 `.sha256`

资产发布到当前项目仓库 `Autumn-one/amber` 的 `telemetry-latest` prerelease，不会替换
Amber 应用版本 Release 或频道 feed。workflow 使用当前仓库自带的 `GITHUB_TOKEN`，不再
依赖跨仓库发布令牌。

## 退出时间语义

正常退出、更新退出和 Windows 系统关机记录精确退出时间。强制结束或断电无法在事件
发生后继续执行代码，因此服务以最后心跳估算退出时间，并标记
`exit_time_estimated=true`。客户端下次启动会把会话补记为
`previous_run_interrupted`；新实例替换旧实例则补记为 `replaced_by_new_instance`。
