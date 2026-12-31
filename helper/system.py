"""
系统级别操作模块
处理：开机自启动、打开文件夹、调用Espanso命令等
"""
import os
import sys
import subprocess
import platform
import shutil
from pathlib import Path
from typing import Any, Dict, Optional, Tuple


def get_platform() -> str:
    """获取当前平台"""
    return platform.system().lower()


def open_directory(path: str) -> bool:
    """在文件管理器中打开目录"""
    try:
        if get_platform() == "windows":
            os.startfile(path)
        elif get_platform() == "darwin":  # macOS
            subprocess.run(["open", path])
        else:  # Linux
            subprocess.run(["xdg-open", path])
        return True
    except Exception as e:
        print(f"打开目录失败: {e}")
        return False


def run_espanso_command(command: str) -> Tuple[bool, str]:
    """
    执行Espanso命令
    返回: (是否成功, 输出信息)
    """
    try:
        executable = _get_espanso_executable()
        if not executable:
            return False, "未找到 espanso.exe"
        result = subprocess.run(
            [executable, command],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
        success = result.returncode == 0
        output = result.stdout if success else result.stderr
        return success, output
    except subprocess.TimeoutExpired:
        return False, "命令执行超时"
    except Exception as e:
        return False, str(e)


def run_espanso_args(args, timeout: int = 300) -> Tuple[bool, str]:
    """按参数列表执行 espanso CLI（支持多级子命令），返回 (是否成功, 输出)。"""
    try:
        executable = _get_espanso_executable()
        if not executable:
            return False, "未找到 espanso 可执行文件"
        result = subprocess.run(
            [executable, *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
        output = (result.stdout or "").strip()
        err = (result.stderr or "").strip()
        if not output and err:
            output = err
        return result.returncode == 0, output
    except subprocess.TimeoutExpired:
        return False, "命令执行超时"
    except Exception as e:
        return False, str(e)


def get_espanso_runtime_dir() -> Optional[str]:
    """获取 espanso runtime 目录（日志、包索引缓存所在），通过 `espanso path runtime`。"""
    success, output = run_espanso_args(["path", "runtime"], timeout=15)
    if not success:
        return None
    for line in output.splitlines():
        line = line.strip()
        if not line:
            continue
        # `espanso path runtime` 输出裸路径；`espanso path` 输出带 "Runtime:" 前缀
        candidate = line.split(":", 1)[1].strip() if line.lower().startswith("runtime:") else line
        if candidate and Path(candidate).is_dir():
            return candidate
    return None


def get_espanso_packages_dir() -> Optional[str]:
    success, output = run_espanso_args(['path', 'packages'], timeout=15)
    if success:
        for line in output.splitlines():
            candidate = line.strip()
            if candidate.lower().startswith('packages:'):
                candidate = candidate.split(':', 1)[1].strip()
            if candidate and Path(candidate).is_dir():
                return candidate
    return None


def get_espanso_log(max_lines: int = 500) -> Tuple[bool, str, Optional[str]]:
    """读取 espanso 日志（runtime/espanso.log 的末尾 max_lines 行）。

    返回: (是否成功, 内容或错误信息, 日志文件路径)
    """
    runtime_dir = get_espanso_runtime_dir()
    if not runtime_dir:
        return False, "无法获取 espanso runtime 目录（需要 espanso 已安装）", None
    log_path = Path(runtime_dir) / "espanso.log"
    if not log_path.is_file():
        return False, "日志文件不存在（espanso 可能尚未运行过）", str(log_path)
    try:
        lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
        content = "\n".join(lines[-max_lines:]) if max_lines > 0 else "\n".join(lines)
        return True, content, str(log_path)
    except Exception as e:
        return False, f"读取日志失败: {e}", str(log_path)


# ==================== 活动窗口检测（#detect# 的 GUI 等价物）====================

def get_previous_window_info() -> Dict[str, Any]:
    """获取 Amber 窗口之前的活动窗口信息（标题/窗口类/可执行文件路径）。

    对应 espanso 文档中在目标应用输入 #detect# 的用法：
    用户无需离开 Amber 即可拿到 filter_title/filter_class/filter_exec 需要的值。
    仅支持 Windows。
    """
    if sys.platform != "win32":
        return {"success": False, "error": "当前平台不支持窗口检测，仅支持 Windows"}

    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32

        current_pid = os.getpid()
        foreground = user32.GetForegroundWindow()
        target = foreground

        # 前台是 Amber 自己时，沿 Z 序向后找第一个不属于本进程的可见窗口
        if target and _window_pid(user32, target) == current_pid:
            target = user32.GetWindow(target, 3)  # GW_HWNDNEXT
            while target:
                if user32.IsWindowVisible(target) and _window_pid(user32, target) != current_pid:
                    if not _is_cloaked(target):
                        break
                target = user32.GetWindow(target, 3)

        if not target:
            return {"success": False, "error": "未检测到其他活动窗口"}

        title = _window_text(user32, target)
        window_class = _window_class(user32, target)
        pid = _window_pid(user32, target)
        exec_path = _process_image_path(kernel32, pid)

        result: Dict[str, Any] = {
            "success": True,
            "title": title,
            "class": window_class,
            "exec": exec_path or "",
            "pid": pid,
        }
        if exec_path:
            result["exe_name"] = Path(exec_path).name
        return result
    except Exception as e:
        return {"success": False, "error": f"窗口检测失败: {e}"}


def _window_pid(user32, hwnd) -> int:
    import ctypes
    pid = ctypes.wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def _window_text(user32, hwnd) -> str:
    import ctypes
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buffer = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buffer, length + 1)
    return buffer.value


def _window_class(user32, hwnd) -> str:
    import ctypes
    buffer = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buffer, 256)
    return buffer.value


def _process_image_path(kernel32, pid: int) -> str:
    import ctypes
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        size = ctypes.wintypes.DWORD(1024)
        buffer = ctypes.create_unicode_buffer(size.value)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return buffer.value
        return ""
    finally:
        kernel32.CloseHandle(handle)


def _is_cloaked(hwnd) -> bool:
    """检测 UWP 窗口是否处于挂起（cloaked）状态。"""
    import ctypes
    try:
        dwmapi = ctypes.windll.dwmapi
        DWMWA_CLOAKED = 14
        cloaked = ctypes.wintypes.DWORD()
        hr = dwmapi.DwmGetWindowAttribute(
            ctypes.wintypes.HWND(hwnd), DWMWA_CLOAKED,
            ctypes.byref(cloaked), ctypes.sizeof(cloaked),
        )
        return hr == 0 and cloaked.value != 0
    except Exception:
        return False


def _run_espanso_detached(command: str) -> Tuple[bool, str]:
    """执行 espanso start/restart，让派生的 espansod 脱离当前进程树。

    espanso start 会派生长驻 launcher，launcher 会继承管道句柄：若用
    管道捕获输出，即使 start 进程本身退出，管道仍被 launcher 持有，
    communicate() 会永久阻塞。因此输出重定向到 DEVNULL，用有限时长的
    wait 轮询退出码；命令超时后还需确认引擎已运行。
    """
    try:
        executable = _get_espanso_executable()
        if not executable:
            return False, "未找到 espanso.exe"
        flags = 0
        if sys.platform == "win32":
            flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
        proc = subprocess.Popen(
            [executable, command],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=flags,
        )
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            if command == 'start' and is_espanso_running():
                return True, ''
            return False, '命令执行超时，无法确认重启完成' if command == 'restart' else '启动超时，引擎未就绪'
        success = proc.returncode == 0
        return success, "" if success else f"命令退出码 {proc.returncode}"
    except Exception as e:
        return False, str(e)


def start_espanso() -> Tuple[bool, str]:
    """启动 Espanso 服务（espansod 脱离 Amber 进程树）"""
    return _run_espanso_detached("start")


def restart_espanso() -> Tuple[bool, str]:
    """重启 Espanso 服务（espansod 脱离 Amber 进程树）"""
    return _run_espanso_detached("restart")


def stop_espanso() -> Tuple[bool, str]:
    """停止 Espanso 服务"""
    return run_espanso_command("stop")


def get_espanso_status() -> Tuple[bool, str]:
    """获取Espanso状态"""
    return run_espanso_command("status")


def _get_espanso_executable() -> Optional[str]:
    from . import installer

    return installer.get_espanso_executable() or shutil.which('espanso')


# ==================== 开机自启动 ====================

def get_autostart_status() -> bool:
    """检查是否已设置开机自启动"""
    if get_platform() == "windows":
        return _check_windows_autostart()
    elif get_platform() == "darwin":
        return _check_macos_autostart()
    else:
        return _check_linux_autostart()


def set_autostart(enable: bool) -> bool:
    """设置开机自启动"""
    if get_platform() == "windows":
        return _set_windows_autostart(enable)
    elif get_platform() == "darwin":
        return _set_macos_autostart(enable)
    else:
        return _set_linux_autostart(enable)


# Windows 自启动实现
def _check_windows_autostart() -> bool:
    """检查Windows开机自启动"""
    try:
        import winreg
        key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        app_name = "EspansoGUI"

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_READ) as key:
                value, _ = winreg.QueryValueEx(key, app_name)
                return value.strip().casefold() == _build_windows_autostart_command().strip().casefold()
        except WindowsError:
            return False
    except ImportError:
        print("winreg模块不可用")
        return False


def _set_windows_autostart(enable: bool) -> bool:
    """设置Windows开机自启动"""
    try:
        import winreg
        key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        app_name = "EspansoGUI"

        if enable:
            app_command = _build_windows_autostart_command()
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
                winreg.SetValueEx(key, app_name, 0, winreg.REG_SZ, app_command)
        else:
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_WRITE) as key:
                    winreg.DeleteValue(key, app_name)
            except WindowsError:
                pass  # 如果不存在，也算成功

        return True
    except Exception as e:
        print(f"设置Windows自启动失败: {e}")
        return False


def _build_windows_autostart_command() -> str:
    if getattr(sys, 'frozen', False):
        args = [str(Path(sys.executable).resolve())]
    else:
        python = Path(sys.executable).resolve()
        pythonw = python.with_name('pythonw.exe')
        if pythonw.exists():
            python = pythonw
        main_script = Path(__file__).resolve().parent.parent / 'main.py'
        args = [str(python), str(main_script.resolve())]
    return subprocess.list2cmdline(args)


# macOS 自启动实现
def _check_macos_autostart() -> bool:
    """检查macOS开机自启动"""
    plist_path = Path.home() / "Library/LaunchAgents/com.espansogui.plist"
    return plist_path.exists()


def _set_macos_autostart(enable: bool) -> bool:
    """设置macOS开机自启动"""
    try:
        plist_dir = Path.home() / "Library/LaunchAgents"
        plist_path = plist_dir / "com.espansogui.plist"

        if enable:
            # 创建plist文件
            plist_dir.mkdir(parents=True, exist_ok=True)

            if getattr(sys, 'frozen', False):
                app_path = sys.executable
            else:
                app_path = os.path.abspath("main.py")

            plist_content = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.espansogui</string>
    <key>ProgramArguments</key>
    <array>
        <string>{sys.executable}</string>
        <string>{app_path}</string>
    </array>
    <key>RunAtLoad</key>
    <true/>
</dict>
</plist>
"""
            plist_path.write_text(plist_content)

            # 加载服务
            subprocess.run(["launchctl", "load", str(plist_path)])
        else:
            if plist_path.exists():
                # 卸载服务
                subprocess.run(["launchctl", "unload", str(plist_path)])
                plist_path.unlink()

        return True
    except Exception as e:
        print(f"设置macOS自启动失败: {e}")
        return False


# Linux 自启动实现
def _check_linux_autostart() -> bool:
    """检查Linux开机自启动"""
    desktop_path = Path.home() / ".config/autostart/espanso-gui.desktop"
    return desktop_path.exists()


def _set_linux_autostart(enable: bool) -> bool:
    """设置Linux开机自启动"""
    try:
        autostart_dir = Path.home() / ".config/autostart"
        desktop_path = autostart_dir / "espanso-gui.desktop"

        if enable:
            autostart_dir.mkdir(parents=True, exist_ok=True)

            if getattr(sys, 'frozen', False):
                app_path = sys.executable
            else:
                app_path = f"{sys.executable} {os.path.abspath('main.py')}"

            desktop_content = f"""[Desktop Entry]
Type=Application
Name=Espanso GUI
Exec={app_path}
Hidden=false
NoDisplay=false
X-GNOME-Autostart-enabled=true
"""
            desktop_path.write_text(desktop_content)
        else:
            if desktop_path.exists():
                desktop_path.unlink()

        return True
    except Exception as e:
        print(f"设置Linux自启动失败: {e}")
        return False


# ==================== Espanso 检测和管理 ====================

def is_espanso_installed() -> bool:
    """检查 Espanso 是否已安装"""
    from . import installer

    return installer.is_espanso_installed()


def get_espanso_version() -> Optional[str]:
    """获取 Espanso 版本号"""
    try:
        executable = _get_espanso_executable()
        if not executable:
            return None
        result = subprocess.run(
            [executable, "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
        output = (result.stdout + result.stderr).strip()
        if output:
            parts = output.split()
            if len(parts) >= 2 and parts[0].lower() == 'espanso':
                return parts[1]
            return output
        from . import installer

        return installer._get_registry_install_info().get('version') or None
    except Exception:
        return None


def is_espanso_running() -> bool:
    """检查 Espanso 是否正在运行"""
    from . import installer

    return installer.is_espanso_running()


def get_espanso_config_path() -> Optional[str]:
    """获取 Espanso 配置目录路径"""
    try:
        executable = _get_espanso_executable()
        if not executable:
            return _default_espanso_config_path()
        result = subprocess.run(
            [executable, "path", "config"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0,
        )
        if result.returncode == 0:
            config_path = result.stdout.strip()
            if config_path:
                return config_path
        return _default_espanso_config_path()
    except Exception:
        return _default_espanso_config_path()


def _default_espanso_config_path() -> str:
    if get_platform() == "windows":
        return os.path.expandvars(r"%APPDATA%\espanso")
    if get_platform() == "darwin":
        return str(Path.home() / "Library/Application Support/espanso")
    return str(Path.home() / ".config/espanso")


def get_espanso_install_instructions() -> dict:
    """获取 Espanso 安装指南"""
    platform_name = get_platform()

    if platform_name == "windows":
        return {
            "platform": "Windows",
            "methods": [
                {
                    "name": "Winget (推荐)",
                    "command": "winget install espanso",
                    "description": "使用 Windows 包管理器安装"
                },
                {
                    "name": "Scoop",
                    "command": "scoop install espanso",
                    "description": "使用 Scoop 包管理器安装"
                },
                {
                    "name": "手动下载",
                    "url": "https://espanso.org/install/",
                    "description": "从官网下载安装程序"
                }
            ],
            "post_install": [
                "安装完成后，运行 'espanso service register' 注册系统服务",
                "运行 'espanso start' 启动 Espanso"
            ]
        }
    elif platform_name == "darwin":
        return {
            "platform": "macOS",
            "methods": [
                {
                    "name": "Homebrew (推荐)",
                    "command": "brew install espanso",
                    "description": "使用 Homebrew 安装"
                },
                {
                    "name": "手动下载",
                    "url": "https://espanso.org/install/",
                    "description": "从官网下载 DMG 安装包"
                }
            ],
            "post_install": [
                "首次运行需要授予辅助功能权限",
                "运行 'espanso start' 启动 Espanso"
            ]
        }
    else:
        return {
            "platform": "Linux",
            "methods": [
                {
                    "name": "Snap (推荐)",
                    "command": "sudo snap install espanso --classic",
                    "description": "使用 Snap 安装"
                },
                {
                    "name": "DEB 包",
                    "url": "https://espanso.org/install/",
                    "description": "下载 DEB 包安装 (Ubuntu/Debian)"
                },
                {
                    "name": "AUR",
                    "command": "yay -S espanso",
                    "description": "Arch Linux 用户可使用 AUR"
                }
            ],
            "post_install": [
                "运行 'espanso service register' 注册系统服务",
                "运行 'espanso start' 启动 Espanso"
            ]
        }


def get_espanso_system_info() -> dict:
    """获取 Espanso 系统信息汇总"""
    installed = is_espanso_installed()
    running = is_espanso_running() if installed else False
    version = get_espanso_version() if installed else None
    config_path = get_espanso_config_path() if installed else None

    # 检查配置目录是否存在
    config_exists = False
    if config_path:
        config_exists = Path(config_path).exists()

    return {
        "installed": installed,
        "running": running,
        "version": version,
        "config_path": config_path,
        "config_exists": config_exists,
        "platform": get_platform(),
        "install_instructions": get_espanso_install_instructions() if not installed else None
    }
