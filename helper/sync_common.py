"""
同步公共模块
统一的排除规则、哈希计算等
"""
import os
import hashlib
import json
import tempfile
import threading
from pathlib import Path
from typing import Set

# 排除目录
EXCLUDE_DIRS: Set[str] = {
    '.git',
    'backups',
    '__pycache__',
    '.venv',
    'node_modules',
}

# 排除扩展名
EXCLUDE_EXTS: Set[str] = {'.bak', '.pyc', '.pyo', '.tmp', '.swp'}

# 排除特定文件（不参与哈希计算，但仍然同步）
EXCLUDE_FILES: Set[str] = {
    '.amber-config.json.bak',
    '.gitignore',
}

# 哈希计算时额外排除的文件（包含同步元数据，会被同步过程修改）
HASH_EXCLUDE_FILES: Set[str] = {
    '.amber-sync-meta.json',  # 同步元数据（哈希等）
}


def should_include_file(file_name: str) -> bool:
    """判断文件是否应该被包含在同步中"""
    if file_name in EXCLUDE_FILES:
        return False
    if any(file_name.endswith(ext) for ext in EXCLUDE_EXTS):
        return False
    return True


def should_include_in_hash(file_name: str) -> bool:
    """判断文件是否应该被包含在哈希计算中"""
    if not should_include_file(file_name):
        return False
    if file_name in HASH_EXCLUDE_FILES:
        return False
    return True


def should_include_dir(dir_name: str) -> bool:
    """判断目录是否应该被包含"""
    return dir_name not in EXCLUDE_DIRS


def compute_config_hash(config_dir: Path) -> str:
    """
    计算配置目录所有文件的综合哈希。
    只基于文件相对路径 + 文件内容，不含时间戳/权限。
    """
    hasher = hashlib.sha256()
    config_dir = Path(config_dir)

    # Prune before os.walk descends, including Git objects and backups.
    for root, dirs, files in os.walk(config_dir, topdown=True):
        dirs[:] = sorted(d for d in dirs if should_include_dir(d))
        for f in sorted(files):
            if not should_include_in_hash(f):
                continue
            file_path = Path(root) / f
            rel = str(file_path.relative_to(config_dir)).replace('\\', '/')
            hasher.update(rel.encode('utf-8'))
            try:
                hasher.update(file_path.read_bytes())
            except (OSError, IOError):
                pass  # 文件读取失败跳过

    return hasher.hexdigest()


_sync_meta_lock = threading.RLock()

def _get_sync_meta_path() -> Path:
    """同步元数据文件路径（在配置目录内，但不参与哈希计算）"""
    from . import store
    return Path(store.get_espanso_config_dir()) / '.amber-sync-meta.json'


def get_sync_meta() -> dict:
    """读取同步元数据"""
    with _sync_meta_lock:
        path = _get_sync_meta_path()
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding='utf-8'))
                return data if isinstance(data, dict) else {}
            except (OSError, json.JSONDecodeError):
                pass
        return {}


def save_sync_meta(meta: dict):
    """保存同步元数据"""
    with _sync_meta_lock:
        path = _get_sync_meta_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        temp_name = None
        try:
            with tempfile.NamedTemporaryFile(
                mode='w', encoding='utf-8', delete=False, dir=path.parent,
                prefix=f'.{path.name}.', suffix='.tmp',
            ) as temp_file:
                json.dump(meta, temp_file, ensure_ascii=False, indent=2)
                temp_file.flush()
                os.fsync(temp_file.fileno())
                temp_name = temp_file.name
            os.replace(temp_name, path)
        finally:
            if temp_name and os.path.exists(temp_name):
                os.unlink(temp_name)


def get_last_sync_hash(sync_type: str) -> str:
    """获取某个同步方式的上次哈希"""
    meta = get_sync_meta()
    return meta.get(f'{sync_type}_last_hash', '')


def set_last_sync_hash(sync_type: str, hash_value: str):
    """保存某个同步方式的哈希"""
    with _sync_meta_lock:
        meta = get_sync_meta()
        meta[f'{sync_type}_last_hash'] = hash_value
        save_sync_meta(meta)
