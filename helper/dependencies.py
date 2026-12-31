"""云同步可选依赖检测。"""
import importlib
import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, Tuple

from . import app_logging

logger = app_logging.get_logger("dependencies")


def _known_git_paths() -> list[Path]:
    candidates = []
    configured = os.environ.get("GIT_PYTHON_GIT_EXECUTABLE", "").strip()
    if configured:
        candidates.append(Path(configured))
    discovered = shutil.which("git")
    if discovered:
        candidates.append(Path(discovered))
    for base in (
        os.environ.get("ProgramFiles"),
        os.environ.get("ProgramFiles(x86)"),
        os.environ.get("LOCALAPPDATA"),
    ):
        if not base:
            continue
        root = Path(base)
        candidates.extend((
            root / "Git" / "cmd" / "git.exe",
            root / "Git" / "bin" / "git.exe",
            root / "Programs" / "Git" / "cmd" / "git.exe",
            root / "Programs" / "Git" / "bin" / "git.exe",
        ))
    return candidates


def _find_git_executable() -> Path | None:
    seen = set()
    for candidate in _known_git_paths():
        try:
            resolved = candidate.expanduser().resolve()
        except OSError:
            continue
        key = str(resolved).casefold()
        if key in seen:
            continue
        seen.add(key)
        if resolved.is_file():
            return resolved
    return None


def _activate_git_runtime(executable: Path) -> Tuple[bool, str]:
    os.environ["GIT_PYTHON_GIT_EXECUTABLE"] = str(executable)
    importlib.invalidate_caches()
    try:
        git_module = importlib.import_module("git")
        git_module.refresh(str(executable))
        logger.info("Git runtime activated executable=%s", executable)
        return True, f"Git for Windows 已启用: {executable}"
    except Exception as error:
        logger.exception("Git runtime activation failed executable=%s", executable)
        return False, f"GitPython 无法使用 Git 运行时: {error}"


def _git_dependency_status() -> Tuple[bool, str, str]:
    executable = _find_git_executable()
    if executable is None:
        return False, "未检测到 Git for Windows", ""
    available, message = _activate_git_runtime(executable)
    return available, "" if available else message, str(executable)


def check_package(package_name: str) -> bool:
    """检查 Python 包是否已安装"""
    try:
        __import__(package_name)
        return True
    except Exception as error:
        logger.warning(
            "Python dependency import failed package=%s error_type=%s error=%s",
            package_name,
            type(error).__name__,
            error,
        )
        return False


def _get_install_command(package_spec: str) -> list[str] | None:
    uv_executable = shutil.which("uv")
    if uv_executable:
        return [
            uv_executable,
            "pip",
            "install",
            "--python",
            sys.executable,
            package_spec,
        ]

    try:
        pip_available = importlib.util.find_spec("pip") is not None
    except (ImportError, ValueError):
        pip_available = False
    if pip_available:
        return [sys.executable, "-m", "pip", "install", package_spec]
    return None


def install_package(package_spec: str) -> Tuple[bool, str]:
    """
    安装 Python 包
    参数: package_spec - 包规范，如 "gitpython>=3.1.40"
    返回: (是否成功, 消息)
    """
    if getattr(sys, "frozen", False):
        return False, "发布版的该 Python 依赖应已包含在 Amber 安装包中，请重新安装或更新 Amber"

    command = _get_install_command(package_spec)
    if command is None:
        return False, "未找到 uv，且当前 Python 解释器未安装 pip，无法安装可选依赖"

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300  # 5分钟超时
        )

        if result.returncode == 0:
            return True, f"成功安装 {package_spec}"
        else:
            return False, f"安装失败: {result.stderr}"

    except subprocess.TimeoutExpired:
        return False, "安装超时"
    except Exception as e:
        return False, f"安装出错: {str(e)}"


def get_optional_dependencies() -> Dict[str, Dict]:
    """
    获取可选依赖的状态
    返回: {包名: {installed: bool, package_spec: str, description: str}}
    """
    git_installed, git_reason, git_path = _git_dependency_status()
    dependencies = {
        "gitpython": {
            "installed": git_installed,
            "package_spec": "",
            "description": "使用系统已有 Git 的仓库同步功能",
            "import_name": "git",
            "display_name": "Git for Windows",
            "install_method": "external",
            "reason": git_reason,
            "runtime_path": git_path,
        },
        "webdavclient3": {
            "installed": check_package("webdav3"),
            "package_spec": "webdavclient3>=3.14.6",
            "description": "WebDAV 云同步功能",
            "import_name": "webdav3",
            "display_name": "WebDAV Client",
            "install_method": "bundled" if getattr(sys, "frozen", False) else "pip",
            "reason": "",
            "runtime_path": "",
        }
    }

    return dependencies


def install_dependency(dep_name: str) -> Tuple[bool, str]:
    """
    安装指定的可选依赖
    参数: dep_name - 依赖名称（如 "gitpython"）
    返回: (是否成功, 消息)
    """
    deps = get_optional_dependencies()

    if dep_name not in deps:
        return False, f"未知的依赖: {dep_name}"

    dep = deps[dep_name]

    if dep["installed"]:
        return True, f"{dep_name} 已安装"

    if dep_name == "gitpython":
        return False, "未检测到 Git for Windows，Git 同步功能保持关闭"
    return install_package(dep["package_spec"])


def install_all_missing() -> Dict[str, Tuple[bool, str]]:
    """
    安装所有缺失的可选依赖
    返回: {dep_name: (success, message)}
    """
    deps = get_optional_dependencies()
    results = {}

    for name, info in deps.items():
        if not info["installed"]:
            results[name] = install_dependency(name)
        else:
            results[name] = (True, f"{name} 已安装")

    return results


def check_all_dependencies() -> Dict[str, bool]:
    """
    检查所有可选依赖的安装状态
    返回: {dep_name: installed}
    """
    deps = get_optional_dependencies()
    return {name: info["installed"] for name, info in deps.items()}
