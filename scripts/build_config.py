"""构建配置：定义 PYD 编译范围与跳过的模块。"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STAGING = ROOT / "build" / "staging"
DIST = ROOT / "dist"
FRONTEND_DIST = ROOT / "frontend" / "dist"

APP_NAME = "Amber"

# 编译为 PYD 的核心业务模块（import 路径）
CYTHON_MODULES = [
    "Api",
    "helper.espanso",
    "helper.espanso_yaml",
    "helper.edit_history",
    "helper.store",
    "helper.trigger_io",
    "helper.trigger_stats",
    "helper.trigger_conflict",
    "helper.sync_common",
    "helper.sync_events",
    "helper.auto_sync",
    "helper.auto_backup",
    "helper.git_sync",
    "helper.webdav_sync",
    "helper.backup",
    "helper.config_token",
    "helper.installer",
    "helper.system",
    "helper.packages",
    "helper.hotkey",
    "helper.build_info",
    "helper.webview2",
    "helper.updater",
]

# 保留为 .py 的模块（相对项目根目录）
KEEP_AS_PY = [
    "main.py",
    "helper/__init__.py",
    # main.py 启动最早阶段导入，需随包分发
    "helper/single_instance.py",
    # 运行时动态 pip 安装 + __import__，编译收益低且易出问题
    "helper/dependencies.py",
    # main.py 启动最早阶段配置专用日志线程
    "helper/app_logging.py",
    # Cython 会破坏 pystray WNDPROC 中阻塞式 TrackPopupMenuEx 的命令返回
    "helper/tray.py",
    # 会话埋点需要保留可恢复状态并动态读取 Windows System.Management
    "helper/telemetry.py",
    # 埋点端点通过频道 Release 镜像读取并缓存
    "helper/telemetry_config.py",
    # 埋点配置仓库白名单由构建与运行时共同校验
    "helper/telemetry_registry.py",
    # PYD 网络模块共享的 TLS 信任配置
    "helper/http_client.py",
    # main.py / Api.py 启动时导入，公告轮询模块必须随包分发
    "helper/announcement.py",
]

SKIP_PYD_REASONS = {
    "main.py": "应用入口，Nuitka 需要 .py 脚本",
    "helper/__init__.py": "空包标记文件",
    "helper/single_instance.py": "main.py 启动最早阶段导入的单实例控制",
    "helper/dependencies.py": "运行时动态安装依赖，含 __import__ 动态调用",
    "helper/app_logging.py": "应用启动最早阶段配置专用日志线程",
    "helper/tray.py": "Win32 模态托盘菜单必须保留 Python/ctypes 调用边界",
    "helper/telemetry.py": "生命周期埋点与动态 Windows 硬件信息读取",
    "helper/telemetry_config.py": "频道 Release 埋点配置解析与缓存",
    "helper/telemetry_registry.py": "埋点配置仓库白名单与命名校验",
    "helper/http_client.py": "PYD 网络模块共享的 TLS 信任配置",
    "helper/announcement.py": "公告读取、缓存与后台轮询",
}


def module_to_source_path(module: str) -> Path:
    return ROOT / f"{module.replace('.', '/')}.py"


def module_to_staging_path(module: str) -> Path:
    return STAGING / f"{module.replace('.', '/')}.py"
