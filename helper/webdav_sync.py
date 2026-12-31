"""
WebDAV 远程同步模块
支持将配置同步到 WebDAV 服务器（如坚果云、Nextcloud 等）
直接同步目录结构，不打包压缩
"""
import os
import shutil
import hashlib
import json
import re
import tempfile
import zipfile
import requests
from defusedxml import ElementTree as ET
from pathlib import Path
from typing import Dict, Any, Optional, Tuple, List
from datetime import datetime
from urllib.parse import quote, unquote
from . import store

try:
    from webdav3.client import Client
    from webdav3.exceptions import WebDavException
    WEBDAV_AVAILABLE = True
except ImportError:
    WEBDAV_AVAILABLE = False

HTTP_TIMEOUT = (10, 60)
MAX_PROPFIND_RESPONSE = 5 * 1024 * 1024
COMPLETE_MARKER = '_amber_complete.json'
MAX_REMOTE_FILE = 64 * 1024 * 1024
MAX_REMOTE_TOTAL = 512 * 1024 * 1024
WINDOWS_RESERVED_NAMES = {
    'CON', 'PRN', 'AUX', 'NUL',
    *(f'COM{i}' for i in range(1, 10)),
    *(f'LPT{i}' for i in range(1, 10)),
}


def is_webdav_available() -> bool:
    global WEBDAV_AVAILABLE, Client, WebDavException
    try:
        if not WEBDAV_AVAILABLE:
            from webdav3.client import Client as DynamicClient
            from webdav3.exceptions import WebDavException as DynamicWebDavException
            Client = DynamicClient
            WebDavException = DynamicWebDavException
            WEBDAV_AVAILABLE = True
        return True
    except ImportError:
        return False


@store.synchronized_config
def get_webdav_settings() -> Dict[str, Any]:
    config = store.load_config()
    default_settings = {
        "enabled": False,
        "server_url": "",
        "username": "",
        "password": "",
        "remote_path": "/Amber/",
        "auto_sync": False,
        "sync_interval": 30,
        "max_backups": 0,
    }
    stored = config["app_settings"].get("webdav_sync", {})
    settings = {**default_settings, **stored} if isinstance(stored, dict) else default_settings.copy()
    settings["password"] = store.get_secret("webdav", "password", "")
    return settings


@store.synchronized_config
def save_webdav_settings(settings: Dict[str, Any]) -> bool:
    settings = dict(settings)
    try:
        settings['max_backups'] = int(settings.get('max_backups', 0))
        if not 0 <= settings['max_backups'] <= 1000:
            return False
    except (TypeError, ValueError):
        return False
    password = settings.pop("password", "")
    config = store.load_config()
    if not store.set_secret("webdav", "password", password):
        return False
    config["app_settings"]["webdav_sync"] = settings
    return store.save_config(config)


# ========== HTTP 工具函数 ==========

def _auth(settings: Dict[str, Any]) -> tuple:
    return (settings["username"], settings.get("password", ""))


def _remote_root(settings: Dict[str, Any]) -> str:
    parts = [p for p in settings.get("remote_path", "/Amber/").split('/') if p]
    if any(p in ('.', '..') for p in parts):
        raise ValueError('远程目录不能包含相对路径')
    return '/' + ''.join(part + '/' for part in parts)


def _url(settings: Dict[str, Any], remote_path: str) -> str:
    # PROPFIND yields decoded names. Preserve literal "%" and "#" on the wire.
    return settings["server_url"].rstrip("/") + "/" + quote(remote_path.lstrip("/"), safe="/")


def _mkcol(settings: Dict[str, Any], remote_path: str):
    """创建远程目录"""
    resp = requests.request("MKCOL", _url(settings, remote_path), auth=_auth(settings), timeout=HTTP_TIMEOUT)
    if resp.status_code not in (200, 201, 204, 405, 301):
        raise RuntimeError(f"创建远程目录失败 {remote_path}: HTTP {resp.status_code}")


def _put_file(settings: Dict[str, Any], remote_path: str, local_path: str):
    """上传单个文件"""
    with open(local_path, "rb") as f:
        resp = requests.put(_url(settings, remote_path), data=f, auth=_auth(settings), timeout=HTTP_TIMEOUT)
    if resp.status_code not in (200, 201, 204):
        raise Exception(f"上传失败 {remote_path}: HTTP {resp.status_code}")


def _get_file(settings: Dict[str, Any], remote_path: str, local_path: str):
    """下载单个文件"""
    with requests.get(_url(settings, remote_path), auth=_auth(settings), timeout=HTTP_TIMEOUT, stream=True) as resp:
        if resp.status_code != 200:
            raise RuntimeError(f"下载失败 {remote_path}: HTTP {resp.status_code}")
        Path(local_path).parent.mkdir(parents=True, exist_ok=True)
        size = 0
        with open(local_path, "wb") as f:
            for chunk in resp.iter_content(64 * 1024):
                size += len(chunk)
                if size > MAX_REMOTE_FILE:
                    raise ValueError('远程文件超过大小限制')
                f.write(chunk)


def _is_local_meta(name: str) -> bool:
    return name.casefold() == '.amber-sync-meta.json'


def _sync_files(root: Path, *, verify_legacy=False):
    from .sync_common import should_include_dir, should_include_file
    for directory, dirs, files in os.walk(root):
        dirs[:] = [name for name in dirs if should_include_dir(name) and not name.startswith('.amber-restore-')]
        for name in files:
            if not verify_legacy and _is_local_meta(name):
                continue
            path = Path(directory) / name
            if name != COMPLETE_MARKER and should_include_file(name):
                if not path.resolve().is_relative_to(root.resolve()):
                    raise ValueError('配置文件超出同步目录')
                yield path


def _completed_version(settings, remote_dir):
    return COMPLETE_MARKER in _list_remote_dir(settings, remote_dir)


def _prune_remote_versions(settings, remote_path: str, current: str):
    limit = int(settings.get('max_backups', 0))
    if limit <= 0:
        return
    names = sorted({item.rstrip('/') for item in _list_remote_dir(settings, remote_path)
                    if re.fullmatch(r'amber_config_[0-9]{8}_[0-9]{6}(?:_[0-9]{6})?', item.rstrip('/'))}, reverse=True)
    complete = [name for name in names if _completed_version(settings, remote_path + name + '/')]
    keep = {current.rstrip('/').split('/')[-1], *complete[:limit]}
    for name in complete:
        if name not in keep:
            _delete(settings, remote_path + name + '/')


def _delete(settings: Dict[str, Any], remote_path: str):
    """删除远程文件或目录"""
    resp = requests.delete(_url(settings, remote_path), auth=_auth(settings), timeout=HTTP_TIMEOUT)
    return resp.status_code in (200, 204)


def _ensure_remote_dirs(settings: Dict[str, Any], remote_path: str):
    """逐级创建远程目录"""
    parts = remote_path.strip("/").split("/")
    current = ""
    for part in parts:
        if not part:
            continue
        current = current.rstrip("/") + f"/{part}/"
        _mkcol(settings, current)


# ========== 核心功能 ==========

def _get_client(settings: Optional[Dict[str, Any]] = None) -> Optional[Any]:
    if not is_webdav_available():
        return None
    if settings is None:
        settings = get_webdav_settings()
    if not settings.get("server_url") or not settings.get("username"):
        return None
    options = {
        'webdav_hostname': settings["server_url"],
        'webdav_login': settings["username"],
        'webdav_password': settings.get("password", ""),
        'webdav_timeout': 30,
    }
    return Client(options)


def test_connection(settings: Optional[Dict[str, Any]] = None) -> Tuple[bool, str]:
    if not is_webdav_available():
        return False, "WebDAV 模块不可用"
    try:
        if settings is None:
            settings = get_webdav_settings()
        client = _get_client(settings)
        if client is None:
            return False, "配置不完整"
        client.list("/")
        return True, "连接成功"
    except WebDavException as e:
        return False, f"WebDAV 错误: {e}"
    except Exception as e:
        return False, str(e)


def _upload_dir_to_remote(settings: Dict[str, Any], config_dir: Path, remote_base: str) -> Tuple[int, List[str]]:
    """将本地目录上传到指定的远程路径"""
    from .sync_common import should_include_dir, should_include_file
    uploaded = 0
    errors = []

    for root, dirs, files in os.walk(config_dir):
        dirs[:] = [d for d in dirs if should_include_dir(d)]

        rel_dir = Path(root).relative_to(config_dir)
        remote_dir = remote_base
        if rel_dir.parts:
            remote_dir += rel_dir.as_posix() + "/"
            _mkcol(settings, remote_dir)

        for file in files:
            if _is_local_meta(file) or not should_include_file(file):
                continue
            local_file = Path(root) / file
            remote_file = remote_dir + file
            try:
                _put_file(settings, remote_file, str(local_file))
                uploaded += 1
            except Exception as e:
                errors.append(f"{str(local_file.relative_to(config_dir)).replace('\\', '/')}: {e}")

    return uploaded, errors


def preview_upload(root=None):
    from .backup import ChangePreview
    root = root or store.get_espanso_config_dir()
    plan = ChangePreview()
    for source in sorted(_sync_files(root)):
        if source.stat().st_size > MAX_REMOTE_FILE:
            raise ValueError('有文件超过云端恢复大小上限')
        plan.add(source.relative_to(root).as_posix(), None, source.read_bytes())
    return plan.result()


def upload_config(revision=None) -> Tuple[bool, str]:
    """上传配置到 WebDAV（带版本的目录结构）"""
    if not is_webdav_available():
        return False, "WebDAV 模块不可用"

    try:
        settings = get_webdav_settings()
        if not settings.get("server_url") or not settings.get("username"):
            return False, "配置不完整"

        remote_path = _remote_root(settings)

        config_dir = Path(store.get_espanso_config_dir())
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")

        # 创建带时间戳的版本目录
        version_dir = f"{remote_path}amber_config_{timestamp}/"
        # Upload a fixed snapshot, then publish the completion manifest last.
        with tempfile.TemporaryDirectory(prefix='amber-webdav-upload-') as temp:
            snapshot = Path(temp)
            hashes = {}
            for source in _sync_files(config_dir):
                relative = source.relative_to(config_dir)
                target = snapshot / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
                hashes[relative.as_posix()] = hashlib.sha256(target.read_bytes()).hexdigest()
            if revision and preview_upload(snapshot)['revision'] != revision:
                return False, '本地文件已变化，请重新确认上传内容'
            _ensure_remote_dirs(settings, remote_path)
            _mkcol(settings, version_dir)
            uploaded, errors = _upload_dir_to_remote(settings, snapshot, version_dir)
            if errors:
                preview = '；'.join(errors[:3])
                return False, f"上传部分失败（成功 {uploaded} 个，失败 {len(errors)} 个）: {preview}"
            if uploaded == 0:
                return False, "没有可上传的配置文件"
            marker = snapshot / COMPLETE_MARKER
            marker.write_text(json.dumps({'schema': 1, 'files': hashes}), encoding='utf-8')
            _put_file(settings, version_dir + COMPLETE_MARKER, str(marker))

        try:
            _prune_remote_versions(settings, remote_path, version_dir)
        except Exception:
            return True, f'已上传 {uploaded} 个文件；旧版本清理失败，请稍后检查云端'

        return True, f"已上传 {uploaded} 个文件到 {version_dir}"

    except Exception as e:
        return False, f"上传失败: {e}"


def download_config(overwrite: bool = False, version: str = "", *, preview=False, revision=None) -> Tuple[bool, Any]:
    """从 WebDAV 下载配置（从指定版本目录，默认最新）"""
    if not is_webdav_available():
        return False, "WebDAV 模块不可用"

    try:
        settings = get_webdav_settings()
        client = _get_client(settings)
        if client is None:
            return False, "配置不完整"

        remote_path = _remote_root(settings)

        # 未指定版本时自动选最新的
        if not version:
            try:
                items = _list_remote_dir(settings, remote_path)
                versions = sorted([i.rstrip("/") for i in items if _is_valid_version_name(i.rstrip("/")) and _completed_version(settings, remote_path + i.rstrip("/") + "/")], reverse=True)
                if not versions:
                    return False, "云端没有找到任何版本"
                version = versions[0]
            except Exception:
                return False, "无法获取云端版本列表"

        if not _is_valid_version_name(version):
            return False, "远程版本名称不合法"
        source_dir = f"{remote_path}{version}/"
        print(f"[WebDAV 恢复] source_dir={source_dir}")

        config_dir = Path(store.get_espanso_config_dir())
        print(f"[WebDAV 恢复] config_dir={config_dir}")

        # Do not touch live configuration until the entire version is verified.
        from . import backup
        with tempfile.TemporaryDirectory(prefix='amber-webdav-download-') as temp:
            stage = Path(temp)
            errors: List[str] = []
            downloaded = _download_dir_recursive(settings, client, source_dir, stage, errors)
            if errors:
                return False, f"下载部分失败: {'；'.join(errors[:3])}"
            marker = stage / COMPLETE_MARKER
            if not marker.is_file() or marker.stat().st_size > 1024 * 1024:
                return False, '远程版本缺少完整性标记，无法安全恢复；请从原设备重新上传'
            manifest = json.loads(marker.read_text(encoding='utf-8'))
            actual = {path.relative_to(stage).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                      for path in _sync_files(stage, verify_legacy=True)}
            if not actual or manifest.get('schema') != 1 or manifest.get('files') != actual:
                return False, '远程版本不完整或文件摘要不匹配'
            # Old manifests include the originating machine's baseline. Verify
            # it above, then leave it out of both restore and deletion plans.
            writes = []
            targets = set()
            for name in actual:
                if _is_local_meta(Path(name).name):
                    continue
                source = stage / name
                target = (config_dir / name).resolve()
                if not target.is_relative_to(config_dir.resolve()):
                    raise ValueError('恢复路径超出配置目录')
                if _is_local_meta(target.name) or target in targets:
                    raise ValueError('恢复目标无效或重复')
                targets.add(target)
                if name == '.amber-config.json' or source.suffix.lower() in ('.yml', '.yaml'):
                    backup._validate_member_content(name, source.read_bytes())
                if overwrite or not target.exists():
                    writes.append((target, source))
            if not targets:
                return False, '云端版本未包含可恢复的配置'
            previous = list(_sync_files(config_dir))
            if overwrite:
                writes.extend((path, None) for path in previous
                              if path.resolve() not in targets)
            if preview or revision:
                plan = backup.preview_writes(config_dir, writes)
                if preview:
                    return True, {**plan, 'version': version}
                if plan['revision'] != revision:
                    return False, '云端或本地内容已变化，请重新预览'
            snapshot = backup.get_backup_dir() / f"amber_before_webdav_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.zip"
            with zipfile.ZipFile(snapshot, 'w', zipfile.ZIP_DEFLATED) as zf:
                for path in previous:
                    zf.write(path, path.relative_to(config_dir).as_posix())
            backup._restore_files_transactionally(writes, config_dir)

        store.clear_config_cache()
        return True, f"已从 {version} 下载 {downloaded} 个文件"

    except Exception as e:
        return False, f"下载失败: {e}"


def _list_remote_dir(settings: Dict[str, Any], remote_dir: str) -> List[str]:
    """用 PROPFIND 列出远程目录内容（兼容坚果云），返回子项名称列表"""
    url = _url(settings, remote_dir)
    resp = requests.request(
        'PROPFIND', url, auth=_auth(settings), headers={'Depth': '1'}, timeout=HTTP_TIMEOUT,
    )
    if resp.status_code != 207:
        raise RuntimeError(f"列出远程目录失败 {remote_dir}: HTTP {resp.status_code}")
    if len(resp.content) > MAX_PROPFIND_RESPONSE:
        raise RuntimeError("远程目录响应过大")

    items = []
    root = ET.fromstring(resp.text)
    ns = {'d': 'DAV:'}
    dir_name = remote_dir.rstrip('/').split('/')[-1]
    for response in root.findall('.//d:response', ns):
        href = response.find('d:href', ns)
        if href is None or href.text is None:
            continue
        name = unquote(href.text.rstrip('/').split('/')[-1])
        # 跳过当前目录自身
        if not name or name == dir_name:
            continue
        # 判断是否为目录（href 以 / 结尾，或有 collection resourcetype）
        is_dir = href.text.endswith('/')
        rt = response.find('.//d:resourcetype/d:collection', ns)
        if rt is not None:
            is_dir = True
        safe_name = _validate_remote_item_name(name)
        items.append(safe_name + '/' if is_dir else safe_name)
    return items


def _validate_remote_item_name(name: str) -> str:
    if (
        not name or name in ('.', '..') or '/' in name or '\\' in name
        or name.endswith((' ', '.'))
        or any(ord(char) < 32 or char in '<>:"|?*' for char in name)
        or Path(name).stem.rstrip(' .').upper() in WINDOWS_RESERVED_NAMES
    ):
        raise ValueError(f"远程目录包含不安全名称: {name!r}")
    return name


def _is_valid_version_name(name: str) -> bool:
    try:
        return _validate_remote_item_name(name).startswith('amber_config_')
    except ValueError:
        return False


def _download_dir_recursive(
    settings: Dict, client: Any, remote_dir: str, local_dir: Path, errors: List[str], budget=None, depth=0
) -> int:
    """递归下载远程目录"""
    from .sync_common import should_include_dir, should_include_file
    if depth > 32:
        raise ValueError('远程目录层级过深')
    if budget is None:
        budget = [0, 0]
    local_dir.mkdir(parents=True, exist_ok=True)
    downloaded = 0

    items = _list_remote_dir(settings, remote_dir)
    if not items:
        print(f"[WebDAV 下载] {remote_dir} 为空或无法列出")
        return 0

    for item in items:
        name = _validate_remote_item_name(item.rstrip('/'))
        budget[0] += 1
        if budget[0] > 10000:
            raise ValueError('远程文件数量超过限制')
        remote_item = remote_dir + item
        local_item = local_dir / item.rstrip("/")

        if item.endswith("/"):
            if should_include_dir(name):
                downloaded += _download_dir_recursive(settings, client, remote_item, local_item, errors, budget, depth + 1)
        else:
            if item == "amber-config.json" or not should_include_file(name):
                continue
            try:
                _get_file(settings, remote_item, str(local_item))
                budget[1] += local_item.stat().st_size
                if budget[1] > MAX_REMOTE_TOTAL:
                    raise ValueError('远程版本总大小超过限制')
                downloaded += 1
            except Exception as e:
                errors.append(f"{remote_item}: {e}")
                return downloaded

    return downloaded


def list_remote_backups() -> Tuple[bool, Any]:
    """列出远程文件（用 PROPFIND 直接请求，兼容坚果云）"""
    try:
        settings = get_webdav_settings()
        if not settings.get("server_url") or not settings.get("username"):
            return False, "配置不完整"

        remote_path = _remote_root(settings)

        url = _url(settings, remote_path)
        resp = requests.request(
            'PROPFIND', url, auth=_auth(settings), headers={'Depth': '1'}, timeout=HTTP_TIMEOUT,
        )
        if resp.status_code != 207:
            return False, f"列出远程备份失败: HTTP {resp.status_code}"
        if len(resp.content) > MAX_PROPFIND_RESPONSE:
            return False, "远程目录响应过大"

        items = []
        root = ET.fromstring(resp.text)
        ns = {'d': 'DAV:'}
        for response in root.findall('.//d:response', ns):
            href = response.find('d:href', ns)
            if href is None or href.text is None:
                continue
            name = unquote(href.text.rstrip('/').split('/')[-1])
            if not name or name == remote_path.rstrip('/').split('/')[-1]:
                continue
            if not _is_valid_version_name(name):
                continue
            if not _completed_version(settings, f"{remote_path}{name}/"):
                continue
            items.append({
                "name": name,
                "path": f"{remote_path}{name}"
            })

        items.sort(key=lambda x: x["name"], reverse=True)
        return True, items

    except Exception as e:
        print(f"[WebDAV] list_remote_backups 失败: {e}")
        return False, str(e)


def delete_remote_backup(remote_file: str) -> Tuple[bool, str]:
    """删除远程文件"""
    if not is_webdav_available():
        return False, "WebDAV 模块不可用"

    try:
        settings = get_webdav_settings()
        remote_path = _remote_root(settings)
        name = unquote(remote_file.rstrip('/').split('/')[-1])
        if not _is_valid_version_name(name):
            return False, "远程备份路径不合法"
        safe_remote = f"{remote_path}{name}/"
        if _delete(settings, safe_remote):
            return True, "已删除"
        else:
            return False, "删除失败"
    except Exception as e:
        return False, str(e)


def sync_with_webdav() -> Tuple[bool, str]:
    """与 WebDAV 同步"""
    return upload_config()


def check_remote_conflict(settings: Optional[Dict[str, Any]] = None) -> Tuple[bool, Dict[str, Any]]:
    """
    检查 WebDAV 远程是否有更新的版本（可能是其他设备上传的）
    返回: (has_conflict, { remote_version, local_hash, remote_hash })
    """
    try:
        if settings is None:
            settings = get_webdav_settings()

        from .sync_common import compute_config_hash, get_last_sync_hash
        config_dir = Path(store.get_espanso_config_dir())
        local_hash = compute_config_hash(config_dir)
        last_sync_hash = get_last_sync_hash('webdav')

        # 获取远程最新版本

        try:
            ok, backups = list_remote_backups()
            if not ok or not isinstance(backups, list):
                return False, {'error': '无法获取远程版本列表'}

            versions = [b['name'] for b in backups if b['name'].startswith('amber_config_')]
            if not versions:
                return False, {'no_remote': True}

            latest_remote = sorted(versions, reverse=True)[0]
        except Exception:
            return False, {'error': '获取远程版本失败'}

        # 如果本地有变更（和上次同步时不同）且远程也有新版本（和上次同步时不同）
        # 说明两边都改了，存在冲突
        local_changed = (local_hash != last_sync_hash) if last_sync_hash else False

        return local_changed, {
            'local_hash': local_hash[:16],
            'last_sync_hash': last_sync_hash[:16] if last_sync_hash else '',
            'latest_remote_version': latest_remote,
            'local_changed': local_changed,
        }
    except Exception as e:
        return False, {'error': str(e)}
