"""
Espanso 安装器与环境管理模块
- 多种方式检测 espanso（命令行、路径、注册表、进程）
- 路径信息缓存与验证
- 确保 espanso 运行
- 从 GitHub Release 下载安装
"""
import os
import sys
import json
import hashlib
import ipaddress
import re
import time
import shutil
import subprocess
import tempfile
import threading
import urllib.request
import zipfile
from collections import deque
from concurrent.futures import Future
from urllib.parse import urlsplit
from pathlib import Path, PurePosixPath
from typing import Dict, Any, Optional, Tuple, Callable
from . import store
from . import app_logging
from . import http_client

logger = app_logging.get_logger("installer")

# ==================== 安装状态 ====================

_install_state = {
    'stage': 'idle',
    'progress': 0,
    'message': '',
    'error': '',
    # 下载阶段附加信息
    'speed': '',        # 如 "2.5 MB/s"
    'downloaded': 0,    # 字节
    'total': 0,         # 字节
    'source': '',       # 公开进度状态不暴露当前下载源
}
_install_lock = threading.RLock()
_install_worker_lock = threading.Lock()
_ensure_running_lock = threading.Lock()
_ensure_running_future: Optional[Future[Tuple[bool, str]]] = None
_ACTIVE_INSTALL_STAGES = {'queued', 'checking', 'downloading', 'installing', 'verifying'}
MAX_INSTALLER_SIZE = 250 * 1024 * 1024
RELEASE_API_TIMEOUT_SECONDS = 15
DOWNLOAD_SOCKET_TIMEOUT_SECONDS = 20
DOWNLOAD_LOW_SPEED_LIMIT_BYTES_PER_SECOND = 200 * 1024
DOWNLOAD_SPEED_WINDOW_SECONDS = 1.0
DOWNLOAD_LOW_SPEED_DURATION_SECONDS = 5.0
ESPANSO_START_TIMEOUT_SECONDS = 10
ESPANSO_FIRST_RUN_TIMEOUT_SECONDS = 5 * 60
ESPANSO_BOOTSTRAP_EXIT_GRACE_SECONDS = 10
SILENT_SETUP_COMPLETE = 'complete'
SILENT_SETUP_NOT_NEEDED = 'not_needed'
SILENT_SETUP_FALLBACK = 'fallback'
SILENT_SETUP_BLOCKED = 'blocked'
SILENT_SETUP_PENDING = 'pending'
SILENT_SETUP_KVS_VALUES = {
    'has_completed_wizard': True,
    'has_selected_auto_start_option': True,
    'has_displayed_welcome': True,
}

GITHUB_API = 'https://api.github.com/repos/espanso/espanso/releases/latest'
USER_AGENT = 'Amber/1.0'
GITHUB_DOWNLOAD_HOSTS = {'github.com', 'api.github.com'}

# GitHub 下载镜像站前缀（拼接方式：镜像前缀 + 完整 GitHub URL）。
# 国内直连 GitHub 经常超时，镜像优先、直连兜底。
DEFAULT_DOWNLOAD_MIRRORS = [
    'https://v6.gh-proxy.org/',
    'https://cdn.gh-proxy.org/',
    'https://axisnow.gh-proxy.org/',
    'https://proxy.gitwarp.top/',
    'https://ghfast.top/',
    'https://gh-proxy.org/',
    'https://v4.gh-proxy.org/',
]
# GitHub API 不可用时的兜底资产名（按新版本优先）
KNOWN_WINDOWS_INSTALLER_ASSET_NAMES = [
    'Espanso-Win-Installer-x86_64.exe',
    'Espanso-Windows-Installer-x86_64.exe',
]
# 官方便携包：解压即用，完全不运行安装器（首选静默路径）
KNOWN_WINDOWS_PORTABLE_ASSET_NAMES = [
    'Espanso-Win-Portable-x86_64.zip',
]
# GitHub API 不可用时使用的固定安全兜底。摘要同时由 GitHub Release
# 元数据和 winget 的 Espanso.Espanso 2.4.0 清单确认。
PINNED_WINDOWS_RELEASE = {
    'tag_name': 'v2.4.0',
    'assets': [
        {
            'name': 'Espanso-Win-Installer-x86_64.exe',
            'browser_download_url': (
                'https://github.com/espanso/espanso/releases/download/'
                'v2.4.0/Espanso-Win-Installer-x86_64.exe'
            ),
            'size': 7280544,
            'digest': 'sha256:2301f98fe5516720528606318b6a05f9f5d142eaaca9e0e397337015d288b415',
        },
        {
            'name': 'Espanso-Win-Portable-x86_64.zip',
            'browser_download_url': (
                'https://github.com/espanso/espanso/releases/download/'
                'v2.4.0/Espanso-Win-Portable-x86_64.zip'
            ),
            'size': 7749701,
            'digest': 'sha256:fb45d1be883b5b3bc68446b5e7ccfd46b1caea77be41d28f05e589f8c12edbee',
        },
    ],
}


def _is_allowed_github_url(url: str) -> bool:
    try:
        parsed = urlsplit(url)
        host = (parsed.hostname or '').casefold()
        return (
            parsed.scheme == 'https'
            and parsed.username is None
            and parsed.password is None
            and parsed.port in (None, 443)
            and (host in GITHUB_DOWNLOAD_HOSTS or host.endswith('.githubusercontent.com'))
        )
    except (TypeError, ValueError):
        return False


def _is_valid_download_url(url: str) -> bool:
    """校验 HTTPS 下载地址，拒绝凭据、本机和私有 IP。"""
    try:
        parsed = urlsplit(url)
        host = (parsed.hostname or '').casefold()
        if (
            parsed.scheme != 'https'
            or not host
            or parsed.username is not None
            or parsed.password is not None
            or parsed.port not in (None, 443)
        ):
            return False
        if host == 'localhost' or host.endswith(('.localhost', '.local')):
            return False
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            pass
        else:
            if not address.is_global:
                return False
        return True
    except (TypeError, ValueError):
        return False


def _normalise_mirror(value: str) -> Optional[str]:
    value = value.strip()
    if not value or not _is_valid_download_url(value):
        return None
    parsed = urlsplit(value)
    if parsed.query or parsed.fragment:
        return None
    return value.rstrip('/') + '/'


def _is_official_release_url(url: str) -> bool:
    if not _is_allowed_github_url(url):
        return False
    parsed = urlsplit(url)
    return (
        (parsed.hostname or '').casefold() == 'github.com'
        and parsed.path.startswith('/espanso/espanso/releases/download/')
    )


def _is_sha256_digest(digest: Any) -> bool:
    if not isinstance(digest, str):
        return False
    algorithm, separator, expected = digest.partition(':')
    return (
        separator == ':'
        and algorithm.casefold() == 'sha256'
        and len(expected) == 64
        and all(char in '0123456789abcdefABCDEF' for char in expected)
    )


def get_download_mirrors() -> list:
    """获取下载镜像列表（用户设置优先，未设置为内置默认）。"""
    mirrors = store.load_config().get('app_settings', {}).get('espanso_download_mirrors')
    if isinstance(mirrors, list):
        valid = []
        for mirror in mirrors:
            normalised = _normalise_mirror(mirror) if isinstance(mirror, str) else None
            if normalised and normalised not in valid:
                valid.append(normalised)
        return valid
    return list(DEFAULT_DOWNLOAD_MIRRORS)


def save_download_mirrors(mirrors: list) -> Tuple[bool, str]:
    """保存下载镜像列表（每行一个 https 前缀；清空表示仅直连 GitHub）。"""
    if not isinstance(mirrors, list):
        return False, '镜像列表格式错误'
    if len(mirrors) > 8:
        return False, '下载镜像最多设置 8 个'
    cleaned = []
    for item in mirrors:
        if not isinstance(item, str):
            return False, '镜像地址必须是字符串'
        if not item.strip():
            continue
        normalised = _normalise_mirror(item)
        if not normalised:
            return False, f'镜像地址不合法: {item}（需要 https 前缀）'
        if normalised not in cleaned:
            cleaned.append(normalised)
    if not store.set_app_setting('espanso_download_mirrors', cleaned):
        return False, '镜像设置保存失败'
    return True, '镜像设置已保存'


def get_install_state() -> Dict[str, Any]:
    with _install_lock:
        return dict(_install_state)


def _set_state(
    stage: str,
    progress: int = 0,
    message: str = '',
    error: str = '',
    *,
    log_state: bool = True,
    **extras,
):
    with _install_lock:
        previous_stage = _install_state['stage']
        _install_state['stage'] = stage
        _install_state['progress'] = progress
        _install_state['message'] = message
        _install_state['error'] = error
        if stage == 'downloading':
            if previous_stage != 'downloading':
                _install_state.update(speed='', downloaded=0, total=0, source='')
            _install_state['source'] = ''
            for key in ('speed', 'downloaded', 'total'):
                if key in extras:
                    _install_state[key] = extras[key]
        elif stage != 'downloading':
            _install_state['speed'] = ''
            _install_state['downloaded'] = 0
            _install_state['total'] = 0
            _install_state['source'] = ''
    if not log_state:
        return
    print(f"[安装] {stage}: {message} ({progress}%)")
    if stage == "error":
        logger.error("stage=%s progress=%s error=%s", stage, progress, error)
    else:
        logger.info("stage=%s progress=%s message=%s", stage, progress, message)


# ==================== 路径缓存 ====================

def _get_cached_paths() -> Dict[str, str]:
    """从 app_settings 读取缓存的 espanso 路径"""
    config = store.load_config()
    return config.get("app_settings", {}).get("espanso_paths", {})


def _save_cached_paths(paths: Dict[str, str]):
    store.set_app_setting("espanso_paths", paths)


def _validate_cached_paths() -> bool:
    """验证缓存的路径是否仍然有效"""
    cached = _get_cached_paths()
    exe = cached.get("exe_path", "")
    if exe and Path(exe).exists():
        return True
    return False


def _cli_candidates(base: Path):
    """某个安装目录下的 CLI 候选（espanso.exe > espansod.exe > espanso.cmd）。"""
    return (base / 'espanso.exe', base / 'espansod.exe', base / 'espanso.cmd')


def _discover_exe_path() -> Optional[str]:
    """发现 espanso 可执行文件路径"""
    # 1. shutil.which
    import shutil as sh
    found = sh.which('espanso')
    if found:
        resolved = Path(found).resolve()
        # which 找到 .cmd 时优先替换为同目录的 .exe（stdout 可捕获）
        if resolved.suffix.lower() == '.cmd':
            for candidate in _cli_candidates(resolved.parent):
                if candidate.is_file():
                    return str(candidate)
        return str(resolved)

    # 2. 常见安装路径 (Windows)
    if sys.platform == 'win32':
        candidates = []
        if os.environ.get('PROGRAMFILES'):
            candidates.extend(_cli_candidates(Path(os.environ['PROGRAMFILES']) / 'Espanso'))
        if os.environ.get('LOCALAPPDATA'):
            candidates.extend(_cli_candidates(Path(os.environ['LOCALAPPDATA']) / 'Programs' / 'Espanso'))
        candidates.extend(_cli_candidates(Path.home() / 'AppData' / 'Local' / 'Programs' / 'Espanso'))
        registry_info = _get_registry_install_info()
        if registry_info.get('install_location'):
            candidates.extend(_cli_candidates(Path(registry_info['install_location'])))
        for p in candidates:
            if p.is_file():
                return str(p)

    return None


def get_espanso_executable() -> Optional[str]:
    """返回可执行 Espanso CLI 的 .exe 或 .cmd 路径。

    优先级: espanso.exe > espansod.exe > espanso.cmd。
    espanso.cmd 只是转发到 espansod.exe 的 shim，且经 Python subprocess
    捕获不到 stdout（rc 正常但输出为空），因此仅作最后回退；
    espansod.exe 本身就是完整 CLI（espanso.cmd 的全部参数都转发给它）。
    """
    cached = _get_cached_paths().get('exe_path', '')
    if cached:
        path = Path(cached)
        if path.name.lower() in ('espansod.exe', 'espanso.exe', 'espanso.cmd'):
            for candidate in (
                path.with_name('espanso.exe'),
                path.with_name('espansod.exe'),
                path.with_name('espanso.cmd'),
            ):
                if candidate.is_file():
                    return str(candidate)
        if path.is_file() and path.name.lower() in ('espanso.exe', 'espanso.cmd'):
            return str(path)
    discovered = _discover_exe_path()
    return discovered


def _discover_config_dir(executable: Optional[str] = None) -> Optional[str]:
    """发现 espanso 配置目录（便携模式优先：exe 同级的 .espanso）。"""
    if sys.platform == 'win32':
        exe = executable or _discover_exe_path()
        if exe:
            portable = Path(exe).parent / '.espanso'
            if portable.is_dir():
                return str(portable)
        p = Path(os.environ.get('APPDATA', '')) / 'espanso'
        if p.exists():
            return str(p)
    elif sys.platform == 'darwin':
        p = Path.home() / 'Library' / 'Application Support' / 'espanso'
        if p.exists():
            return str(p)
    else:
        p = Path.home() / '.config' / 'espanso'
        if p.exists():
            return str(p)
    return None


# ==================== 检测 ====================

def _check_process_running() -> bool:
    """通过进程列表检测 espanso 是否在运行"""
    try:
        if sys.platform == 'win32':
            result = subprocess.run(
                ['tasklist', '/FI', 'IMAGENAME eq espansod.exe', '/NH'],
                capture_output=True, text=True, timeout=5,
                encoding='utf-8', errors='replace',
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            return 'espansod.exe' in result.stdout.lower()
        else:
            result = subprocess.run(
                ['pgrep', '-x', 'espanso'], capture_output=True, timeout=5,
            )
            return result.returncode == 0
    except Exception:
        return False


def _check_command() -> bool:
    """通过命令行检测"""
    return shutil.which('espanso') is not None


def _check_registry() -> bool:
    """通过注册表检测 (Windows)"""
    location = _get_registry_install_info().get('install_location')
    return bool(location and any(path.is_file() for path in _cli_candidates(Path(location))))


def _get_registry_install_info() -> Dict[str, str]:
    if sys.platform != 'win32':
        return {}
    try:
        import winreg
        uninstall_path = r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall'
        views = {0, getattr(winreg, 'KEY_WOW64_64KEY', 0), getattr(winreg, 'KEY_WOW64_32KEY', 0)}
        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            for view in views:
                try:
                    with winreg.OpenKey(root, uninstall_path, 0, winreg.KEY_READ | view) as uninstall:
                        index = 0
                        while True:
                            try:
                                subkey_name = winreg.EnumKey(uninstall, index)
                                index += 1
                            except OSError:
                                break
                            try:
                                with winreg.OpenKey(uninstall, subkey_name) as subkey:
                                    try:
                                        display_name = str(winreg.QueryValueEx(subkey, 'DisplayName')[0])
                                    except OSError:
                                        display_name = subkey_name
                                    if 'espanso' not in display_name.casefold():
                                        continue
                                    try:
                                        version = str(winreg.QueryValueEx(subkey, 'DisplayVersion')[0])
                                    except OSError:
                                        version = ''
                                    try:
                                        install_location = str(winreg.QueryValueEx(subkey, 'InstallLocation')[0])
                                    except OSError:
                                        install_location = ''
                                    return {
                                        'display_name': display_name,
                                        'version': version,
                                        'install_location': install_location,
                                    }
                            except OSError:
                                continue
                except OSError:
                    continue
    except ImportError:
        return {}
    return {}


def is_espanso_installed() -> bool:
    """
    综合检测 espanso 是否已安装。
    优先用缓存路径快速验证，失效则全面检测。
    """
    # 快速路径：缓存验证
    if _validate_cached_paths():
        return True

    # 全面检测
    if _check_command():
        _init_paths()
        return True

    if _discover_exe_path():
        _init_paths()
        return True

    if _check_registry():
        _init_paths()
        return True

    # 进程在跑也算安装了
    if _check_process_running():
        _init_paths()
        return True

    return False


def _init_paths():
    """检测到安装后，初始化并缓存路径信息"""
    exe = _discover_exe_path()
    config_dir = _discover_config_dir(exe)
    paths = {
        'exe_path': exe or '',
        'config_dir': config_dir or '',
        'match_dir': str(Path(config_dir) / 'match') if config_dir else '',
        'config_subdir': str(Path(config_dir) / 'config') if config_dir else '',
    }
    _save_cached_paths(paths)
    print(f"[引擎] 路径已缓存: exe={exe}, config={config_dir}")


def get_engine_info() -> Dict[str, Any]:
    """获取引擎完整状态（每次启动调用）"""
    installed = is_espanso_installed()
    running = is_espanso_running() if installed else False
    version = get_espanso_version() if installed else None
    paths = _get_cached_paths()
    return {
        'installed': installed,
        'running': running,
        'version': version,
        'paths': paths,
    }


# ==================== 运行保障 ====================

def get_espanso_version() -> Optional[str]:
    try:
        exe = get_espanso_executable()
        if not exe:
            return None
        result = subprocess.run(
            [exe, '--version'],
            capture_output=True, text=True, timeout=5,
            encoding='utf-8', errors='replace',
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0,
        )
        output = (result.stdout + result.stderr).strip()
        if output:
            return output
        if result.returncode == 0:
            return "已安装"
    except Exception:
        pass
    registry_version = _get_registry_install_info().get('version')
    return registry_version or None


def _normalise_espanso_version(value: Optional[str]) -> str:
    match = re.search(r'(?<!\d)(\d+\.\d+\.\d+)(?!\d)', str(value or ''))
    return match.group(1) if match else ''


def _is_silent_setup_supported(version: str) -> bool:
    """后台完成 Espanso 首次设置的已验证版本范围。

    KVS 标志机制在 espanso 2.4.x 源码中核实一致；更高的 2.x 版本若语义变化，
    写入前的快照校验或启动等待会安全回退到官方向导，不会破坏既有偏好。
    """
    match = re.fullmatch(r'2\.(\d+)\.\d+', version)
    return bool(match) and int(match.group(1)) >= 4


def _run_espanso_setup_command(
    executable: str,
    args: list[str],
    timeout: int = 30,
) -> Tuple[bool, str]:
    try:
        result = subprocess.run(
            [executable, *args],
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            timeout=timeout,
            creationflags=(
                getattr(subprocess, 'CREATE_NO_WINDOW', 0)
                if sys.platform == 'win32' else 0
            ),
        )
        output = '\n'.join(
            value.strip() for value in (result.stdout, result.stderr) if value and value.strip()
        )
        logger.info(
            "Espanso setup command command=%s returncode=%s output_bytes=%s",
            ' '.join(args),
            result.returncode,
            len(output.encode('utf-8')),
        )
        return result.returncode == 0, output
    except subprocess.TimeoutExpired:
        logger.warning("Espanso setup command timed out command=%s timeout=%ss", ' '.join(args), timeout)
        return False, "命令执行超时"
    except Exception as error:
        logger.exception("Espanso setup command failed command=%s", ' '.join(args))
        return False, str(error)


def _discover_runtime_dir(executable: str) -> Optional[Path]:
    ok, output = _run_espanso_setup_command(executable, ['path', 'runtime'], timeout=15)
    if not ok:
        return None
    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        candidate = line.split(':', 1)[1].strip() if line.casefold().startswith('runtime:') else line
        path = Path(os.path.expandvars(candidate))
        if path.is_dir():
            return path.resolve()
    return None


def _espanso_startup_shortcut() -> Path:
    app_data = Path(os.environ.get('APPDATA', Path.home()))
    return app_data / 'Microsoft' / 'Windows' / 'Start Menu' / 'Programs' / 'Startup' / 'espanso.lnk'


def _write_atomic_bytes(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f'{path.name}.amber.tmp')
    try:
        with open(temporary, 'wb') as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _snapshot_silent_setup_kvs(kvs_dir: Path) -> Dict[str, Optional[bytes]]:
    snapshot: Dict[str, Optional[bytes]] = {}
    for key in SILENT_SETUP_KVS_VALUES:
        path = kvs_dir / key
        content = path.read_bytes() if path.is_file() else None
        if content is not None and not isinstance(json.loads(content), bool):
            raise ValueError(f'Espanso 偏好格式不兼容: {key}')
        snapshot[key] = content
    return snapshot


def _write_silent_setup_kvs(kvs_dir: Path) -> Dict[str, Optional[bytes]]:
    snapshot = _snapshot_silent_setup_kvs(kvs_dir)
    try:
        for key, value in SILENT_SETUP_KVS_VALUES.items():
            _write_atomic_bytes(kvs_dir / key, json.dumps(value).encode('ascii'))
    except Exception:
        _restore_silent_setup_kvs(kvs_dir, snapshot)
        raise
    return snapshot


def _restore_silent_setup_kvs(
    kvs_dir: Path,
    snapshot: Dict[str, Optional[bytes]],
) -> None:
    for key, content in snapshot.items():
        path = kvs_dir / key
        if content is None:
            path.unlink(missing_ok=True)
        else:
            _write_atomic_bytes(path, content)


def is_espanso_running() -> bool:
    """检测 espanso worker 是否在运行。

    以 `espanso status` 的返回码为准（0=运行中，非 0=未运行）。
    Windows 上 `espanso stop` 之后 launcher 进程（espansod.exe）会残留
    数秒，进程名检测在该窗口期会误报"运行中"，导致 ensure_running
    提前返回而不重启 worker。CLI 不可用时才回退到进程名检测。
    """
    executable = get_espanso_executable()
    if executable:
        try:
            result = subprocess.run(
                [executable, 'status'],
                capture_output=True, timeout=5,
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0,
            )
            return result.returncode == 0
        except Exception:
            pass
    return _check_process_running()


def _ensure_running_once(
    timeout_seconds: int = ESPANSO_START_TIMEOUT_SECONDS,
    wait_callback: Optional[Callable[[int, int, bool], None]] = None,
    launch_if_needed: bool = True,
) -> Tuple[bool, str]:
    """确保 Espanso 运行，并允许首次设置向导完成后再判定结果。"""
    if is_espanso_running():
        return True, "核心服务运行中"

    if launch_if_needed:
        print("[引擎] 核心服务未运行，正在启动...")

    exe = get_espanso_executable()

    if not exe:
        return False, "未找到 Espanso CLI"

    try:
        timeout_seconds = max(int(timeout_seconds), 1)
        start_process = None
        if launch_if_needed:
            creationflags = 0
            if sys.platform == 'win32':
                creationflags = (
                    getattr(subprocess, 'CREATE_NO_WINDOW', 0)
                    | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
                    | getattr(subprocess, 'DETACHED_PROCESS', 0)
                )
            start_process = subprocess.Popen(
                [exe, 'start'],
                creationflags=creationflags,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            logger.info(
                "Espanso start requested executable=%s pid=%s timeout=%ss",
                Path(exe).name,
                start_process.pid,
                timeout_seconds,
            )
        else:
            logger.info(
                "Waiting for existing Espanso bootstrap executable=%s timeout=%ss",
                Path(exe).name,
                timeout_seconds,
            )

        bootstrap_seen = _check_process_running() if not launch_if_needed else False
        bootstrap_missing_seconds = 0
        for elapsed in range(1, timeout_seconds + 1):
            time.sleep(1)
            if is_espanso_running():
                print("[引擎] 核心服务已启动")
                logger.info("Espanso service running elapsed=%ss", elapsed)
                return True, "核心服务已启动"
            bootstrap_active = _check_process_running()
            if bootstrap_active:
                bootstrap_seen = True
                bootstrap_missing_seconds = 0
            elif bootstrap_seen:
                bootstrap_missing_seconds += 1

            if wait_callback:
                try:
                    wait_callback(elapsed, timeout_seconds, bootstrap_active)
                except Exception:
                    logger.exception("Espanso start wait callback failed")

            if elapsed == 1 or elapsed % 15 == 0:
                logger.info(
                    "Espanso start pending elapsed=%ss bootstrap_active=%s",
                    elapsed,
                    bootstrap_active,
                )

            if bootstrap_seen and bootstrap_missing_seconds >= ESPANSO_BOOTSTRAP_EXIT_GRACE_SECONDS:
                logger.warning(
                    "Espanso first-run process closed before service startup elapsed=%ss",
                    elapsed,
                )
                return False, "Espanso 初始设置窗口已关闭，服务尚未启动"

            if (
                start_process is not None
                and not bootstrap_seen
                and elapsed >= ESPANSO_START_TIMEOUT_SECONDS
                and start_process.poll() is not None
            ):
                logger.warning(
                    "Espanso start command exited before service startup elapsed=%ss returncode=%s",
                    elapsed,
                    start_process.returncode,
                )
                return False, f"启动进程已退出（代码 {start_process.returncode}）"

        bootstrap_active = _check_process_running()
        logger.warning(
            "Espanso start timed out timeout=%ss bootstrap_active=%s",
            timeout_seconds,
            bootstrap_active,
        )
        if bootstrap_seen or bootstrap_active:
            return False, "Espanso 初始设置尚未完成"
        return False, "启动超时"
    except Exception as e:
        logger.exception("Espanso start failed")
        return False, f"启动失败: {e}"


def ensure_running(
    timeout_seconds: int = ESPANSO_START_TIMEOUT_SECONDS,
    wait_callback: Optional[Callable[[int, int, bool], None]] = None,
    launch_if_needed: bool = True,
) -> Tuple[bool, str]:
    """Single-flight Espanso startup; concurrent callers share one result."""
    global _ensure_running_future

    with _ensure_running_lock:
        future = _ensure_running_future
        if future is None:
            future = Future()
            _ensure_running_future = future
            is_leader = True
        else:
            is_leader = False

    if not is_leader:
        logger.info("Waiting for in-flight Espanso startup")
        started = time.monotonic()
        timeout = max(0, timeout_seconds)
        while True:
            elapsed = time.monotonic() - started
            if wait_callback:
                wait_callback(int(elapsed), timeout_seconds, _check_process_running())
            try:
                return future.result(timeout=max(0, min(1, timeout - elapsed)))
            except TimeoutError:
                if time.monotonic() - started >= timeout:
                    return False, '等待现有启动任务超时'

    try:
        result = _ensure_running_once(
            timeout_seconds=timeout_seconds,
            wait_callback=wait_callback,
            launch_if_needed=launch_if_needed,
        )
    except BaseException as error:
        future.set_exception(error)
        raise
    else:
        future.set_result(result)
        return result
    finally:
        with _ensure_running_lock:
            if _ensure_running_future is future:
                _ensure_running_future = None


def _complete_first_run_silently(
    wait_callback: Optional[Callable[[int, int, bool], None]] = None,
) -> Tuple[str, str]:
    """Complete the verified Espanso 2.4.0 first run without opening its wizard."""
    if sys.platform != 'win32':
        return SILENT_SETUP_FALLBACK, '当前平台不支持后台设置'

    executable = get_espanso_executable()
    if not executable:
        return SILENT_SETUP_FALLBACK, '未找到 Espanso CLI'

    version = _normalise_espanso_version(get_espanso_version())
    if not _is_silent_setup_supported(version):
        logger.info("Espanso silent setup skipped unsupported_version=%s", version or 'unknown')
        return SILENT_SETUP_FALLBACK, f'Espanso {version or "未知版本"} 未验证后台设置'

    runtime_dir = _discover_runtime_dir(executable)
    if not runtime_dir:
        logger.warning("Espanso silent setup skipped: runtime directory unavailable")
        return SILENT_SETUP_FALLBACK, '无法获取 Espanso 运行目录'
    kvs_dir = runtime_dir / 'kvs'

    try:
        current = _snapshot_silent_setup_kvs(kvs_dir)
        completed = current.get('has_completed_wizard')
        if completed is not None and json.loads(completed) is True:
            logger.info("Espanso silent setup not needed version=%s", version)
            return SILENT_SETUP_NOT_NEEDED, 'Espanso 初始设置已完成'
    except Exception as error:
        logger.warning("Espanso silent setup skipped incompatible preferences error=%s", error)
        return SILENT_SETUP_FALLBACK, str(error)

    if _check_process_running():
        logger.info("Espanso silent setup blocked by an existing bootstrap process")
        return SILENT_SETUP_BLOCKED, 'Espanso 初始设置进程已在运行'

    startup_shortcut = _espanso_startup_shortcut()
    shortcut_existed = startup_shortcut.is_file()
    registered_by_amber = False
    snapshot: Optional[Dict[str, Optional[bytes]]] = None

    try:
        if not shortcut_existed:
            registered, output = _run_espanso_setup_command(
                executable, ['service', 'register'], timeout=30,
            )
            if not registered:
                logger.warning(
                    "Espanso silent setup service registration failed output=%s",
                    output[:300],
                )
                return SILENT_SETUP_FALLBACK, '注册 Espanso 开机启动失败'
            registered_by_amber = True

        snapshot = _write_silent_setup_kvs(kvs_dir)
        logger.info(
            "Espanso silent setup preferences committed version=%s auto_start=true path_modified=false",
            version,
        )

        running, message = ensure_running(
            timeout_seconds=60,
            wait_callback=wait_callback,
        )
        if running:
            logger.info("Espanso silent setup completed version=%s", version)
            return SILENT_SETUP_COMPLETE, message

        if _check_process_running():
            logger.warning("Espanso silent setup remains active after initial wait message=%s", message)
            return SILENT_SETUP_PENDING, message

        _restore_silent_setup_kvs(kvs_dir, snapshot)
        snapshot = None
        if registered_by_amber:
            _run_espanso_setup_command(executable, ['service', 'unregister'], timeout=30)
            registered_by_amber = False
        logger.warning("Espanso silent setup rolled back message=%s", message)
        return SILENT_SETUP_FALLBACK, message
    except Exception as error:
        if snapshot is not None and not _check_process_running():
            try:
                _restore_silent_setup_kvs(kvs_dir, snapshot)
            except Exception:
                logger.exception("Espanso silent setup preference rollback failed")
        if registered_by_amber and not _check_process_running():
            _run_espanso_setup_command(executable, ['service', 'unregister'], timeout=30)
        logger.exception("Espanso silent setup failed")
        return SILENT_SETUP_FALLBACK, f'后台设置失败: {error}'


def _finish_espanso_setup() -> Tuple[bool, str]:
    _set_state('verifying', 96, '正在后台完成 Espanso 初始设置...')

    def on_silent_wait(elapsed, _timeout_seconds, _bootstrap_active):
        _set_state(
            'verifying', 98,
            f'正在后台启动 Espanso 核心服务... ({elapsed}s)',
            log_state=False,
        )

    status, message = _complete_first_run_silently(wait_callback=on_silent_wait)
    if status == SILENT_SETUP_COMPLETE:
        return True, message

    if status == SILENT_SETUP_NOT_NEEDED:
        _set_state('verifying', 98, '正在启动 Espanso 核心服务...')
        return ensure_running(timeout_seconds=30)

    if status == SILENT_SETUP_BLOCKED:
        _set_state('verifying', 98, '正在等待现有 Espanso 设置进程完成...')

        def on_existing_wait(elapsed, _timeout_seconds, bootstrap_active):
            if bootstrap_active:
                state_message = f'请完成已打开的 Espanso 设置... ({elapsed}s)'
            else:
                state_message = f'正在等待 Espanso 核心服务启动... ({elapsed}s)'
            _set_state('verifying', 98, state_message, log_state=False)

        return ensure_running(
            timeout_seconds=ESPANSO_FIRST_RUN_TIMEOUT_SECONDS,
            wait_callback=on_existing_wait,
            launch_if_needed=False,
        )

    if status == SILENT_SETUP_PENDING:
        _set_state('verifying', 98, '正在等待后台 Espanso 设置完成...')
        return ensure_running(
            timeout_seconds=ESPANSO_FIRST_RUN_TIMEOUT_SECONDS,
            wait_callback=on_silent_wait,
            launch_if_needed=False,
        )

    logger.warning("Espanso silent setup unavailable; using official wizard reason=%s", message)
    _set_state(
        'verifying', 98,
        '正在启动 Espanso；如出现官方设置窗口，请完成设置...',
    )

    def on_official_wait(elapsed, _timeout_seconds, bootstrap_active):
        if bootstrap_active:
            state_message = f'请完成弹出的 Espanso 初始设置... ({elapsed}s)'
        else:
            state_message = f'正在等待 Espanso 核心服务启动... ({elapsed}s)'
        _set_state('verifying', 98, state_message, log_state=False)

    bootstrap_active = _check_process_running()
    return ensure_running(
        timeout_seconds=ESPANSO_FIRST_RUN_TIMEOUT_SECONDS,
        wait_callback=on_official_wait,
        launch_if_needed=not bootstrap_active,
    )


# 后台守护线程：定期检查 espanso 是否在运行
_watchdog_timer: Optional[threading.Timer] = None
_watchdog_running = False
_WATCHDOG_INTERVAL = 30  # 每 30 秒检查一次


def start_watchdog():
    """启动 espanso 运行守护"""
    global _watchdog_running
    if _watchdog_running:
        return
    _watchdog_running = True
    _schedule_watchdog()
    print("[引擎] 运行守护已启动")


def stop_watchdog():
    global _watchdog_running, _watchdog_timer
    _watchdog_running = False
    if _watchdog_timer:
        _watchdog_timer.cancel()
        _watchdog_timer = None


def _schedule_watchdog():
    global _watchdog_timer
    if not _watchdog_running:
        return
    _watchdog_timer = threading.Timer(_WATCHDOG_INTERVAL, _watchdog_tick)
    _watchdog_timer.daemon = True
    _watchdog_timer.start()


def _watchdog_tick():
    if not _watchdog_running:
        return
    if not is_espanso_running():
        print("[引擎] 检测到核心服务停止，正在重启...")
        try:
            exe = get_espanso_executable()
            if exe and Path(exe).exists():
                subprocess.Popen([exe, 'start'],
                               creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS)
            else:
                print("[引擎] 重启失败: 未找到 Espanso CLI")
        except Exception as e:
            print(f"[引擎] 重启失败: {e}")
    _schedule_watchdog()


# ==================== 安装流程 ====================

def get_latest_release() -> Tuple[bool, Dict[str, Any]]:
    started = time.monotonic()
    try:
        if not _is_allowed_github_url(GITHUB_API):
            return False, {'error': 'GitHub API URL 不安全'}
        logger.info(
            "Espanso release request started host=api.github.com timeout=%ss",
            RELEASE_API_TIMEOUT_SECONDS,
        )
        req = urllib.request.Request(GITHUB_API, headers={'User-Agent': USER_AGENT})
        with urllib.request.urlopen(
            req,
            timeout=RELEASE_API_TIMEOUT_SECONDS,
            context=http_client.get_ssl_context(),
        ) as resp:  # nosec B310 - URL and redirect are restricted to GitHub HTTPS hosts
            if not _is_allowed_github_url(resp.geturl()):
                return False, {'error': 'GitHub API 重定向目标不安全'}
            raw = resp.read()
            data = json.loads(raw)
        logger.info(
            "Espanso release request completed elapsed=%.2fs bytes=%s",
            time.monotonic() - started,
            len(raw),
        )
        return True, data
    except Exception as e:
        logger.warning(
            "Espanso release request failed elapsed=%.2fs error_type=%s error=%s",
            time.monotonic() - started,
            type(e).__name__,
            e,
        )
        return False, {'error': str(e)}


def _fallback_release() -> Dict[str, Any]:
    """GitHub API 不可用时返回带固定摘要的已知安全版本。"""
    return json.loads(json.dumps(PINNED_WINDOWS_RELEASE))


def _find_windows_asset(release: Dict, names: list) -> Optional[Dict]:
    for asset in release.get('assets', []):
        name = asset.get('name', '')
        try:
            size = int(asset.get('size', 0))
        except (TypeError, ValueError):
            size = 0
        if (
            name in names
            and Path(name).name == name
            and _is_official_release_url(asset.get('browser_download_url', ''))
            and _is_sha256_digest(asset.get('digest'))
            and 0 < size <= MAX_INSTALLER_SIZE
        ):
            return asset
    return None


def _download_candidates(github_url: str) -> list:
    """镜像优先、直连兜底的下载地址候选列表。"""
    if not _is_official_release_url(github_url):
        raise ValueError('安装资产必须来自 Espanso 官方 GitHub Release')
    candidates = [mirror.rstrip('/') + '/' + github_url for mirror in get_download_mirrors()]
    candidates.append(github_url)
    return candidates


class _DownloadTooSlowError(TimeoutError):
    def __init__(self, speed: float):
        self.speed = speed
        super().__init__(f'下载速度连续 5 秒过低: {speed / 1024:.0f} KB/s')


class _DownloadSpeedMonitor:
    def __init__(
        self,
        started_at: float,
        speed_window_seconds: float = DOWNLOAD_SPEED_WINDOW_SECONDS,
        low_speed_duration: float = DOWNLOAD_LOW_SPEED_DURATION_SECONDS,
        minimum_speed: float = DOWNLOAD_LOW_SPEED_LIMIT_BYTES_PER_SECOND,
    ):
        self.speed_window_seconds = speed_window_seconds
        self.low_speed_duration = low_speed_duration
        self.minimum_speed = minimum_speed
        self.samples = deque([(started_at, 0)])
        self.low_speed_since: Optional[float] = None

    def observe(self, downloaded: int, now: float) -> Tuple[float, bool]:
        self.samples.append((now, downloaded))
        cutoff = now - self.speed_window_seconds
        while len(self.samples) >= 2 and self.samples[1][0] <= cutoff:
            self.samples.popleft()

        sample_time, sample_bytes = self.samples[0]
        elapsed = max(now - sample_time, 0.001)
        speed = max(downloaded - sample_bytes, 0) / elapsed
        window_ready = elapsed >= self.speed_window_seconds
        if window_ready and speed < self.minimum_speed:
            if self.low_speed_since is None:
                self.low_speed_since = sample_time
        elif window_ready:
            self.low_speed_since = None
        too_slow = bool(
            self.low_speed_since is not None
            and now - self.low_speed_since >= self.low_speed_duration
        )
        return speed, too_slow


def _download_file(
    url: str, dest: str, progress_cb: Optional[Callable] = None,
    expected_size: int = 0,
    enforce_low_speed: bool = True,
    slow_cb: Optional[Callable[[float], None]] = None,
) -> bool:
    host = urlsplit(url).hostname or ''
    started = time.monotonic()
    downloaded = 0
    total = 0
    try:
        if not _is_valid_download_url(url):
            raise ValueError("下载地址必须是安全的 HTTPS 地址")
        logger.info(
            "Espanso download connection started host=%s timeout=%ss expected_bytes=%s",
            host,
            DOWNLOAD_SOCKET_TIMEOUT_SECONDS,
            expected_size,
        )
        req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT})
        with urllib.request.urlopen(
            req,
            timeout=DOWNLOAD_SOCKET_TIMEOUT_SECONDS,
            context=http_client.get_ssl_context(),
        ) as resp:  # nosec B310 - 仅接受 https 且已校验的地址
            final = resp.geturl()
            if not _is_valid_download_url(final):
                raise ValueError("下载重定向目标不安全")
            total = int(resp.headers.get('Content-Length', 0))
            if total > MAX_INSTALLER_SIZE or expected_size > MAX_INSTALLER_SIZE:
                raise ValueError("安装包超过大小限制")
            if total == 0 and expected_size:
                total = expected_size
            logger.info(
                "Espanso download connected host=%s final_host=%s content_bytes=%s elapsed=%.2fs",
                host,
                urlsplit(final).hostname or '',
                total,
                time.monotonic() - started,
            )
            speed_monitor = _DownloadSpeedMonitor(time.monotonic())

            with open(dest, 'wb') as f:
                while True:
                    chunk = resp.read(8192)
                    if not chunk:
                        break
                    downloaded += len(chunk)
                    if downloaded > MAX_INSTALLER_SIZE:
                        raise ValueError("安装包超过大小限制")
                    f.write(chunk)
                    current_speed, too_slow = speed_monitor.observe(
                        downloaded, time.monotonic(),
                    )
                    if progress_cb and total:
                        progress_cb(downloaded, total, current_speed)
                    if enforce_low_speed and too_slow:
                        raise _DownloadTooSlowError(current_speed)
        if total and downloaded != total:
            raise ValueError(f"下载不完整: {downloaded}/{total} 字节")
        if expected_size and downloaded != expected_size:
            raise ValueError(f"资产大小不匹配: {downloaded}/{expected_size} 字节")
        logger.info(
            "Espanso download completed host=%s bytes=%s elapsed=%.2fs",
            host,
            downloaded,
            time.monotonic() - started,
        )
        return True
    except Exception as e:
        if isinstance(e, _DownloadTooSlowError) and slow_cb:
            slow_cb(e.speed)
        print(f"[安装] 下载失败({host}): {e}")
        logger.warning(
            "Espanso download failed host=%s elapsed=%.2fs downloaded_bytes=%s expected_bytes=%s "
            "error_type=%s error=%s",
            host,
            time.monotonic() - started,
            downloaded,
            expected_size,
            type(e).__name__,
            e,
        )
        try:
            Path(dest).unlink(missing_ok=True)
        except OSError:
            pass
        return False


def _download_with_mirrors(
    github_url: str, dest: str, progress_cb: Optional[Callable] = None,
    expected_size: int = 0, source_cb: Optional[Callable] = None,
) -> Tuple[bool, str]:
    """按 镜像→直连 的顺序尝试下载，返回 (是否成功, 使用的下载源域名)。"""
    try:
        candidates = _download_candidates(github_url)
    except ValueError as error:
        print(f"[安装] 拒绝下载: {error}")
        return False, ''
    slow_candidates = []
    for index, url in enumerate(candidates, start=1):
        host = urlsplit(url).hostname or ''
        is_direct = host in GITHUB_DOWNLOAD_HOSTS or host.endswith('.githubusercontent.com')
        label = 'GitHub 直连' if is_direct else host
        logger.info(
            "Espanso download candidate attempt=%s/%s source=%s host=%s",
            index,
            len(candidates),
            label,
            host,
        )
        if source_cb:
            source_cb(label, index, len(candidates))
        slow_speed = []
        if _download_file(
            url,
            dest,
            progress_cb,
            expected_size,
            enforce_low_speed=index < len(candidates),
            slow_cb=lambda speed: slow_speed.append(speed),
        ):
            logger.info("Espanso download source selected source=%s", label)
            return True, label
        if slow_speed:
            slow_candidates.append((url, label, slow_speed[-1]))

    if slow_candidates:
        url, label, speed = slow_candidates[-1]
        retry_attempt = len(candidates) + 1
        logger.warning(
            "Retrying last usable slow source source=%s measured_kib_s=%.0f low_speed_cutoff=false",
            label,
            speed / 1024,
        )
        if source_cb:
            source_cb(label, retry_attempt, retry_attempt)
        if _download_file(
            url,
            dest,
            progress_cb,
            expected_size,
            enforce_low_speed=False,
        ):
            logger.info("Espanso slow fallback source selected source=%s", label)
            return True, label
    logger.error("Espanso download exhausted candidates=%s", len(candidates))
    return False, ''


def _verify_asset_digest(file_path: str, digest: str) -> bool:
    if not _is_sha256_digest(digest):
        return False
    _, _, expected = digest.partition(':')
    hasher = hashlib.sha256()
    with open(file_path, 'rb') as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b''):
            hasher.update(chunk)
    return hasher.hexdigest().casefold() == expected.casefold()


# ==================== 免安装部署（官方便携包） ====================

PORTABLE_ARCHIVE_ROOT = 'espanso-portable'
PORTABLE_INSTALL_DIRNAME = 'Espanso'
# 便携标记目录：删除后 espanso 与安装器版本一致使用 %APPDATA%\espanso 配置
PORTABLE_MODE_MARKERS = ('.espanso', '.espanso-runtime')
PORTABLE_DROP_NAMES = {'start_espanso.bat', 'readme.txt'}
PORTABLE_MAX_UNCOMPRESSED_BYTES = 500 * 1024 * 1024


def _portable_install_dir() -> Path:
    """与 Inno 安装器 PrivilegesRequired=lowest 的默认目录一致。"""
    base = os.environ.get('LOCALAPPDATA') or str(Path.home() / 'AppData' / 'Local')
    return Path(base) / 'Programs' / PORTABLE_INSTALL_DIRNAME


def _prune_portable_backups(install_dir: Path, keep: Path) -> None:
    parent = install_dir.parent.resolve()
    prefix = install_dir.name + '.amber-old-'
    for candidate in parent.glob(prefix + '*'):
        resolved = candidate.resolve()
        if (candidate == keep or candidate.is_symlink() or resolved.parent != parent
                or not candidate.name[len(prefix):].isdigit()
                or not (candidate / 'espansod.exe').is_file()
                or (candidate / '.espanso').exists()):
            continue
        try:
            shutil.rmtree(resolved)
        except OSError:
            logger.warning('Unable to remove an older Espanso rollback copy')


def _portable_archive_members(archive: zipfile.ZipFile) -> list:
    """校验便携包条目（防路径穿越），并剥离顶层 espanso-portable/ 目录。"""
    entries = []
    total = 0
    for info in archive.infolist():
        member = PurePosixPath(info.filename.replace('\\', '/'))
        parts = member.parts
        if (
            not parts
            or member.is_absolute()
            or any(part == '..' or ':' in part for part in parts)
        ):
            raise ValueError(f'便携包包含不安全路径: {info.filename!r}')
        if parts[0].casefold() == PORTABLE_ARCHIVE_ROOT:
            parts = parts[1:]
        if not parts:
            continue
        if len(parts) == 1 and parts[0].casefold() in PORTABLE_DROP_NAMES:
            continue
        total += info.file_size
        entries.append((info, parts))
    if total > PORTABLE_MAX_UNCOMPRESSED_BYTES:
        raise ValueError('便携包解压后超过大小限制')
    if not any(parts[-1].casefold() == 'espansod.exe' for _info, parts in entries):
        raise ValueError('便携包缺少 espansod.exe')
    return entries


def _install_portable_archive(archive_path: str) -> bool:
    """把官方便携包解压部署为免安装副本（零界面）。失败返回 False。"""
    if sys.platform != 'win32':
        return False
    if not Path(archive_path).is_file():
        return False
    install_dir = _portable_install_dir()
    parent = install_dir.parent
    try:
        parent.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        logger.warning("Espanso portable install aborted: %s", error)
        return False
    staging = Path(tempfile.mkdtemp(prefix='.amber-espanso-', dir=str(parent)))
    backup_dir: Optional[Path] = None
    try:
        with zipfile.ZipFile(archive_path) as archive:
            entries = _portable_archive_members(archive)
            for info, parts in entries:
                target = staging.joinpath(*parts)
                if not target.resolve().is_relative_to(staging.resolve()):
                    raise ValueError('便携包路径超出解压目录')
                if info.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(info) as source, open(target, 'wb') as dest:
                    shutil.copyfileobj(source, dest)
        for marker in PORTABLE_MODE_MARKERS:
            marker_path = staging / marker
            if marker_path.is_dir():
                shutil.rmtree(marker_path)
            elif marker_path.exists():
                marker_path.unlink()
        if install_dir.exists():
            backup_dir = install_dir.with_name(
                f'{install_dir.name}.amber-old-{time.time_ns()}'
            )
            install_dir.rename(backup_dir)
        staging.rename(install_dir)
        staging = None
        if backup_dir is not None:
            _prune_portable_backups(install_dir, backup_dir)
        logger.info(
            "Espanso portable install completed dir=%s backup=%s",
            install_dir, backup_dir,
        )
        return True
    except Exception as error:
        logger.warning("Espanso portable install failed: %s", error)
        if backup_dir is not None and backup_dir.exists() and not install_dir.exists():
            try:
                backup_dir.rename(install_dir)
            except OSError:
                logger.exception("Espanso portable install rollback failed")
        return False
    finally:
        if staging is not None:
            shutil.rmtree(staging, ignore_errors=True)


def start_install() -> bool:
    with _install_lock:
        if _install_state['stage'] in _ACTIVE_INSTALL_STAGES:
            return False
        _set_state('queued', 0, '安装任务已排队')
    thread = threading.Thread(target=_install_thread, daemon=True)
    try:
        thread.start()
        return True
    except Exception as error:
        _set_state('error', 0, '', f'无法启动安装任务: {error}')
        return False


def _install_thread():
    if not _install_worker_lock.acquire(blocking=False):
        return
    temp_dir = None
    try:
        _set_state('checking', 5, '正在检查系统环境...')

        if is_espanso_installed():
            _init_paths()
            if is_espanso_running():
                _set_state('done', 100, '核心组件已安装')
                return
            running, message = _finish_espanso_setup()
            if running:
                _set_state('done', 100, '核心组件已安装')
            else:
                _set_state('error', 100, '', f'核心组件已安装，但设置未完成: {message}')
            return

        _set_state('checking', 10, '正在获取最新版本信息...')

        ok, release = get_latest_release()
        if not ok:
            release = _fallback_release()
            _set_state('checking', 15, '无法访问 GitHub API，改用已校验的稳定版本...')
        else:
            version = release.get('tag_name', '未知')
            _set_state('checking', 15, f'找到最新版本: {version}')

        if sys.platform == 'win32':
            portable_asset = _find_windows_asset(
                release, KNOWN_WINDOWS_PORTABLE_ASSET_NAMES,
            )
            installer_asset = _find_windows_asset(
                release, KNOWN_WINDOWS_INSTALLER_ASSET_NAMES,
            )
        else:
            _set_state('error', 0, '', '当前仅支持 Windows 自动安装')
            return

        if not portable_asset and not installer_asset:
            release = _fallback_release()
            portable_asset = _find_windows_asset(
                release, KNOWN_WINDOWS_PORTABLE_ASSET_NAMES,
            )
            installer_asset = _find_windows_asset(
                release, KNOWN_WINDOWS_INSTALLER_ASSET_NAMES,
            )
            _set_state('checking', 15, '最新资产缺少可信摘要，改用已校验的稳定版本...')
        if not portable_asset and not installer_asset:
            _set_state('error', 0, '', '未找到带可信校验信息的 Windows 安装包')
            return

        temp_dir = tempfile.mkdtemp(prefix='amber_install_')
        installed = False
        last_error = '安装失败，请手动安装后重启 Amber'

        # 免安装便携包优先（不运行安装器进程，全程零界面）；
        # 失败回退 Inno 静默安装，最终才考虑打开交互安装器
        candidates = []
        if portable_asset:
            candidates.append((portable_asset, 'portable', '.zip'))
        if installer_asset:
            candidates.append((installer_asset, 'installer', '.exe'))

        for asset, kind, extension in candidates:
            download_url = asset['browser_download_url']
            file_name = asset['name']
            file_size = int(asset.get('size', 0) or 0)
            if Path(file_name).name != file_name or not file_name.lower().endswith(extension):
                logger.warning("Espanso asset rejected name=%s kind=%s", file_name, kind)
                continue

            _set_state(
                'downloading', 20,
                f'正在下载 ({file_size // 1024 // 1024}MB)' if file_size else '正在下载...',
                total=file_size,
            )

            installer_path = os.path.join(temp_dir, file_name)

            download_source = ['']
            progress_state = {
                'last_pct': 19,
                'last_update': 0.0,
                'last_logged_pct': 19,
            }

            def on_progress(downloaded, total, current_speed):
                pct = 20 + int(downloaded / total * 55)
                speed_str = (
                    f"{current_speed / 1024 / 1024:.1f} MB/s"
                    if current_speed >= 1024 * 1024
                    else f"{current_speed / 1024:.0f} KB/s"
                )
                mb_done = downloaded // 1024 // 1024
                mb_total = total // 1024 // 1024
                now = time.monotonic()
                if (
                    pct <= progress_state['last_pct']
                    and now - progress_state['last_update'] < 0.5
                    and downloaded < total
                ):
                    return
                _set_state(
                    'downloading', pct,
                    f'正在下载... {mb_done}/{mb_total}MB · {speed_str}',
                    downloaded=downloaded, total=total, speed=speed_str,
                    log_state=False,
                )
                progress_state['last_pct'] = pct
                progress_state['last_update'] = now
                if (
                    pct >= progress_state['last_logged_pct'] + 5
                    or downloaded >= total
                ):
                    logger.info(
                        "Espanso download progress source=%s progress=%s downloaded_bytes=%s "
                        "total_bytes=%s speed=%s",
                        download_source[0],
                        pct,
                        downloaded,
                        total,
                        speed_str,
                    )
                    progress_state['last_logged_pct'] = pct

            def on_source(source, attempt, attempt_count):
                download_source[0] = source
                progress_state.update(last_pct=19, last_update=0.0, last_logged_pct=19)
                size_hint = f"{file_size // 1024 // 1024}MB" if file_size else ''
                _set_state(
                    'downloading', 20,
                    f'正在连接下载节点 ({attempt}/{attempt_count})'
                    f'{" · " + size_hint if size_hint else ""}',
                    downloaded=0, total=file_size, speed='',
                )

            download_ok, _source_label = _download_with_mirrors(
                download_url, installer_path, on_progress,
                expected_size=file_size, source_cb=on_source,
            )
            if not download_ok:
                last_error = '下载失败，请检查网络后稍后重试'
                logger.warning("Espanso asset download failed kind=%s", kind)
                continue
            if not _verify_asset_digest(installer_path, asset.get('digest', '')):
                last_error = '安装包完整性校验失败'
                logger.warning("Espanso asset digest mismatch kind=%s", kind)
                continue

            if kind == 'portable':
                _set_state('installing', 80, '正在部署核心组件（免安装）...')
                if _install_portable_archive(installer_path) and is_espanso_installed():
                    installed = True
                    break
                last_error = '免安装部署失败'
                logger.warning(
                    "Espanso portable install failed; falling back to installer"
                )
                continue

            _set_state('installing', 80, '正在静默安装核心组件...')

            # espanso Windows 安装器是 Inno Setup（PrivilegesRequired=lowest，无需 UAC）：
            # 静默参数为 /VERYSILENT /NORESTART /SUPPRESSMSGBOXES
            install_success = False
            try:
                result = subprocess.run(
                    [installer_path, '/VERYSILENT', '/NORESTART', '/SUPPRESSMSGBOXES'],
                    timeout=300, capture_output=True,
                )
                if result.returncode == 0:
                    install_success = True
                else:
                    logger.warning(
                        "Espanso silent installer failed returncode=%s stdout_bytes=%s stderr_bytes=%s",
                        result.returncode,
                        len(result.stdout or b''),
                        len(result.stderr or b''),
                    )
            except subprocess.TimeoutExpired:
                logger.warning("Espanso silent installer timed out timeout=300s")
            except Exception as e:
                print(f"[安装] 静默安装失败: {e}")
                logger.exception("Espanso silent installer raised an exception")

            if not install_success:
                _set_state('installing', 85, '静默安装未成功，已打开安装程序，请按提示完成安装...')
                try:
                    os.startfile(installer_path)
                except Exception:
                    subprocess.Popen([installer_path])

            # 轮询等待安装完成
            _set_state('verifying', 90, '正在等待安装完成...')
            max_wait = 180
            waited = 0
            while waited < max_wait:
                if is_espanso_installed():
                    installed = True
                    break
                time.sleep(3)
                waited += 3
                pct = 90 + min(int(waited / max_wait * 8), 8)
                _set_state('verifying', pct, f'等待安装完成... ({waited}s)')
            if installed:
                break
            last_error = '安装超时，请手动安装后重启 Amber'

        if not installed:
            _set_state('error', 0, '', last_error)
            return

        # 初始化路径缓存
        _init_paths()

        running, message = _finish_espanso_setup()
        if not running:
            if '初始设置' in message:
                error = f'核心组件已安装，但 {message}。完成设置后请重新检测'
            else:
                error = f'安装完成，但核心服务启动失败: {message}'
            _set_state('error', 100, '', error)
            return

        _set_state('done', 100, '安装完成')

    except Exception as e:
        logger.exception("Espanso installation worker failed")
        _set_state('error', 0, '', f'安装过程出错: {e}')
    finally:
        if temp_dir:
            shutil.rmtree(temp_dir, ignore_errors=True)
        _install_worker_lock.release()
