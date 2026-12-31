"""espanso 包管理：已安装列表、Hub 索引浏览、安装/卸载/更新。

对应 espanso CLI 的 package 子命令与 hub.espanso.org 包索引：
- 列表：直接读取 match/packages/ 下的 _manifest.yml（与 `espanso package list` 一致）
- 安装/卸载/更新：调用 espanso CLI（保证 sha256 校验、版本解析等行为与官方一致）
- Hub 索引：复用 espanso 的 runtime 缓存文件（package_index_cache.json，1 小时 TTL）
"""
import json
import re
import time
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import yaml

from . import http_client, system

ESPANSO_HUB_PACKAGE_INDEX_URL = "https://github.com/espanso/hub/releases/latest/download/package_index.json"
PACKAGE_INDEX_CACHE_FILE = "package_index_cache.json"
PACKAGE_INDEX_CACHE_TTL_SECONDS = 60 * 60


def _valid_package_name(name: Optional[str]) -> bool:
    if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,127}', name.strip()):
        return False
    clean = name.strip()
    root = _get_packages_dir().resolve()
    # Reject junctions/symlinks as well as textual traversal and CLI options.
    return (root / clean).resolve().parent == root and not clean.endswith('.')


def _get_packages_dir() -> Path:
    from . import espanso
    discovered = system.get_espanso_packages_dir()
    if discovered:
        return Path(discovered)
    current = espanso.get_espanso_match_dir() / 'packages'
    legacy = Path(espanso.get_espanso_conf_dir()) / 'packages'
    return legacy if not current.is_dir() and legacy.is_dir() else current


def list_packages() -> List[Dict[str, Any]]:
    """列出已安装的包（读取 match/packages/ 目录）。"""
    packages_dir = _get_packages_dir()
    if not packages_dir.is_dir():
        return []

    packages: List[Dict[str, Any]] = []
    for entry in sorted(packages_dir.iterdir(), key=lambda p: p.name.lower()):
        if not entry.is_dir():
            continue
        manifest_path = entry / "_manifest.yml"
        if manifest_path.is_file():
            try:
                manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8")) or {}
                if not isinstance(manifest, dict):
                    raise ValueError('包清单必须是对象')
            except Exception as error:  # noqa: BLE001
                packages.append({
                    "name": entry.name, "title": entry.name, "description": "",
                    "version": "", "author": "", "legacy": False, "parse_error": str(error),
                })
                continue
            packages.append({
                "name": entry.name,
                "title": manifest.get("title") or entry.name,
                "description": manifest.get("description", ""),
                "version": manifest.get("version", ""),
                "author": manifest.get("author", ""),
                "homepage": manifest.get("homepage", ""),
                "tags": manifest.get("tags", []),
                "legacy": False,
            })
        else:
            # 无 _manifest.yml 的旧式（legacy）包
            packages.append({
                "name": entry.name, "title": entry.name, "description": "",
                "version": "", "author": "", "legacy": True,
            })
    return packages


def install_package(
    name: Optional[str],
    version: Optional[str] = None,
    force: bool = False,
    external: bool = False,
    git_url: Optional[str] = None,
    git_branch: Optional[str] = None,
    use_native_git: bool = False,
) -> Tuple[bool, str]:
    """安装包：`espanso install <name> [选项]`。"""
    if not _valid_package_name(name):
        return False, "包名不合法"
    for label, value in (("版本", version), ("Git 地址", git_url), ("Git 分支", git_branch)):
        if value is not None and (not isinstance(value, str) or value.lstrip().startswith('-')
                                  or any(ord(char) < 32 for char in value)):
            return False, f"{label}不合法"
    args = ["install", name.strip()]
    if version:
        args.extend(["--version", version])
    if force:
        args.append("--force")
    if external:
        args.append("--external")
    if git_url:
        args.extend(["--git", git_url])
    if git_branch:
        args.extend(["--git-branch", git_branch])
    if use_native_git:
        args.append("--use-native-git")
    return system.run_espanso_args(args)


def uninstall_package(name: Optional[str]) -> Tuple[bool, str]:
    """卸载包：`espanso uninstall <name>`。"""
    if not _valid_package_name(name):
        return False, "包名不合法"
    return system.run_espanso_args(["uninstall", name.strip()])


def update_package(name: Optional[str]) -> Tuple[bool, str]:
    """更新包：`espanso package update <name|all>`。"""
    if not _valid_package_name(name):
        return False, "包名不合法"
    return system.run_espanso_args(["package", "update", name.strip()])


def _read_cached_index(runtime_dir: Path) -> Optional[Dict[str, Any]]:
    cache_file = runtime_dir / PACKAGE_INDEX_CACHE_FILE
    if not cache_file.is_file():
        return None
    try:
        cached = json.loads(cache_file.read_text(encoding="utf-8"))
        return cached
    except Exception:  # noqa: BLE001 - 缓存损坏时当作未命中
        return None


def _download_index() -> Optional[Dict[str, Any]]:
    """从 Espanso Hub 下载包索引。"""
    try:
        req = urllib.request.Request(
            ESPANSO_HUB_PACKAGE_INDEX_URL,
            headers={"User-Agent": "Amber/1.0"},
        )
        with urllib.request.urlopen(
            req,
            timeout=30,
            context=http_client.get_ssl_context(),
        ) as resp:  # nosec B310 - 固定的 https URL
            if resp.status != 200:
                return None
            return json.loads(resp.read().decode("utf-8"))
    except Exception as error:  # noqa: BLE001
        print(f"[包管理] 下载 Hub 索引失败: {error}")
        return None


def get_hub_packages(force_refresh: bool = False) -> Tuple[bool, Any]:
    """获取 Hub 包索引（与 espanso CLI 共享缓存）。

    返回: (success, packages 列表 或 错误消息)
    """
    runtime_dir_raw = system.get_espanso_runtime_dir()
    runtime_dir = Path(runtime_dir_raw) if runtime_dir_raw else None
    index: Optional[Dict[str, Any]] = None

    if runtime_dir and not force_refresh:
        cached = _read_cached_index(runtime_dir)
        if isinstance(cached, dict):
            cached_at = cached.get("cached_at", 0)
            if isinstance(cached_at, (int, float)) and time.time() - cached_at < PACKAGE_INDEX_CACHE_TTL_SECONDS:
                index = cached.get("index")

    if not isinstance(index, dict):
        index = _download_index()
        # 写回 espanso 的缓存文件，保持与 CLI 一致的 TTL 语义
        if index and runtime_dir and isinstance(index.get("packages"), list):
            try:
                cache_file = runtime_dir / PACKAGE_INDEX_CACHE_FILE
                from .espanso import _atomic_write_text
                _atomic_write_text(cache_file, json.dumps(
                    {"cached_at": int(time.time()), "index": index}, ensure_ascii=False))
            except Exception as error:  # noqa: BLE001
                print(f"[包管理] 写入索引缓存失败: {error}")

    hub_packages = index.get("packages") if isinstance(index, dict) else None
    if not isinstance(hub_packages, list):
        return False, "无法获取 Hub 包索引，请检查网络连接"
    return True, hub_packages


def get_packages_dir() -> str:
    return str(_get_packages_dir())
