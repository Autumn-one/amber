"""
配置备份和恢复模块
支持导出/导入应用配置和 Espanso 配置
"""
import os
import hashlib
import difflib
import json
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path
from pathlib import PurePosixPath
from datetime import datetime
from typing import Dict, Any, Optional, Tuple
import yaml
from . import build_info, store


MAX_BACKUP_FILE_SIZE = 64 * 1024 * 1024
MAX_BACKUP_TOTAL_SIZE = 512 * 1024 * 1024
ALLOWED_ROOT_FILES = {".amber-config.json", "default.yml", "default.yaml"}
ALLOWED_DIRECTORIES = {"match", "config"}
WINDOWS_RESERVED_NAMES = {
    'CON', 'PRN', 'AUX', 'NUL',
    *(f'COM{i}' for i in range(1, 10)),
    *(f'LPT{i}' for i in range(1, 10)),
}


def _is_zip_symlink(file_info: zipfile.ZipInfo) -> bool:
    mode = (file_info.external_attr >> 16) & 0xFFFF
    return stat.S_ISLNK(mode)


def _safe_member_target(file_name: str, espanso_dir: Path) -> Path:
    normalized = file_name.replace('\\', '/')
    member = PurePosixPath(normalized)
    parts = member.parts
    if (
        not parts
        or member.is_absolute()
        or any(part in ('', '.', '..') for part in parts)
        or ':' in parts[0]
    ):
        raise ValueError(f"备份包含不安全路径: {file_name}")
    for part in parts:
        if (
            any(ord(char) < 32 or char in '<>:"|?*' for char in part)
            or part.endswith((' ', '.'))
            or Path(part).stem.rstrip(' .').upper() in WINDOWS_RESERVED_NAMES
        ):
            raise ValueError(f"备份包含不安全路径: {file_name}")

    if len(parts) == 1:
        if parts[0] not in ALLOWED_ROOT_FILES:
            raise ValueError(f"备份包含不支持的文件: {file_name}")
    else:
        if parts[0] not in ALLOWED_DIRECTORIES or Path(parts[-1]).suffix.lower() not in ('.yml', '.yaml'):
            raise ValueError(f"备份包含不支持的文件: {file_name}")

    root = espanso_dir.resolve()
    target = root.joinpath(*parts).resolve()
    if not target.is_relative_to(root):
        raise ValueError(f"备份路径超出 Espanso 目录: {file_name}")
    return target


def _validate_member_content(file_name: str, content: bytes) -> None:
    if file_name == '.amber-config.json':
        data = json.loads(content.decode('utf-8-sig'))
        if not isinstance(data, dict):
            raise ValueError("Amber 配置顶层必须是对象")
        for section in ('app_settings', 'extensions'):
            if section in data and not isinstance(data[section], dict):
                raise ValueError(f'Amber 配置 {section} 必须是对象')
        app = data.get('app_settings', {})
        for section in ('editor_settings', 'emmet_config', 'git_sync', 'webdav_sync', 'sync', 'auto_backup'):
            if section in app and not isinstance(app[section], dict):
                raise ValueError(f'Amber 配置 {section} 必须是对象')
        extensions = data.get('extensions', {})
        if 'tags' in extensions and (not isinstance(extensions['tags'], list)
                or any(not isinstance(tag, dict) or not isinstance(tag.get('id'), str)
                       or not isinstance(tag.get('name'), str) for tag in extensions['tags'])):
            raise ValueError('Amber 标签结构无效')
        if 'triggers' in extensions and (not isinstance(extensions['triggers'], dict)
                or any(not isinstance(item, dict) for item in extensions['triggers'].values())):
            raise ValueError('Amber 触发词元数据结构无效')
    elif Path(file_name).suffix.lower() in ('.yml', '.yaml'):
        from . import espanso
        espanso.parse_document(content.decode('utf-8-sig'))


def _read_metadata(zf: zipfile.ZipFile):
    if '_metadata.json' not in zf.namelist():
        return None
    info = zf.getinfo('_metadata.json')
    if info.file_size > 1024 * 1024:
        raise ValueError('备份元数据过大')
    with zf.open(info) as source:
        content = source.read(1024 * 1024 + 1)
    if len(content) > 1024 * 1024:
        raise ValueError('备份元数据过大')
    metadata = json.loads(content)
    if not isinstance(metadata, dict):
        raise ValueError('备份元数据格式无效')
    return metadata


def _atomic_write_bytes(target_path: Path, content: bytes) -> None:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    temp_name = None
    try:
        with tempfile.NamedTemporaryFile(
            mode='wb', delete=False, dir=target_path.parent,
            prefix=f'.{target_path.name}.', suffix='.tmp',
        ) as temp_file:
            temp_file.write(content)
            temp_file.flush()
            os.fsync(temp_file.fileno())
            temp_name = temp_file.name
        os.replace(temp_name, target_path)
    finally:
        if temp_name and os.path.exists(temp_name):
            os.unlink(temp_name)


def _remove_empty_parents(target_path: Path, root: Path) -> None:
    parent = target_path.parent
    while parent != root and parent.is_relative_to(root):
        try:
            parent.rmdir()
        except OSError:
            break
        parent = parent.parent


def _restore_files_transactionally(
    writes: list[tuple[Path, bytes | Path | None]], espanso_dir: Path
) -> None:
    if not writes:
        return

    root_existed = espanso_dir.exists()
    espanso_dir.mkdir(parents=True, exist_ok=True)
    transaction_dir = Path(tempfile.mkdtemp(prefix='.amber-restore-', dir=espanso_dir))
    originals: dict[Path, Path] = {}
    new_targets = {target for target, _content in writes if not target.exists()}
    attempted: list[Path] = []
    preserve_transaction = False

    try:
        for index, (target_path, _content) in enumerate(writes):
            if target_path.exists():
                snapshot = transaction_dir / f'{index}.original'
                shutil.copy2(target_path, snapshot)
                originals[target_path] = snapshot

        try:
            for target_path, content in writes:
                attempted.append(target_path)
                if content is None:
                    target_path.unlink(missing_ok=True)
                else:
                    _atomic_write_bytes(target_path, content.read_bytes() if isinstance(content, Path) else content)
        except Exception as write_error:
            rollback_errors = []
            for target_path in reversed(attempted):
                try:
                    snapshot = originals.get(target_path)
                    if snapshot is not None and snapshot.exists():
                        os.replace(snapshot, target_path)
                    else:
                        target_path.unlink(missing_ok=True)
                except Exception as rollback_error:
                    rollback_errors.append(f'{target_path}: {rollback_error}')

            for target_path in reversed(attempted):
                if target_path in new_targets:
                    _remove_empty_parents(target_path, espanso_dir)
            if not root_existed:
                try:
                    espanso_dir.rmdir()
                except OSError:
                    pass

            if rollback_errors:
                preserve_transaction = True
                details = '; '.join(rollback_errors)
                raise RuntimeError(
                    f'{write_error}; 回滚失败，原文件保留在 {transaction_dir}: {details}'
                ) from write_error
            raise
    finally:
        if not preserve_transaction:
            shutil.rmtree(transaction_dir, ignore_errors=True)


def get_backup_dir() -> Path:
    """获取备份目录"""
    backup_dir = store.get_espanso_config_dir() / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    return backup_dir


def export_config(output_path: Optional[str] = None) -> Tuple[bool, str]:
    """
    导出所有配置到 ZIP 文件
    包含：
    1. Amber 应用配置 (.amber-config.json)
    2. Espanso match 目录下的所有 YAML 文件
    3. Espanso config 目录下的配置文件

    返回: (成功与否, 输出文件路径或错误信息)
    """
    try:
        espanso_dir = store.get_espanso_config_dir()

        # 生成输出文件名
        if not output_path:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            backup_dir = get_backup_dir()
            output_path = str(backup_dir / f"amber_backup_{timestamp}.zip")

        output = Path(output_path)
        output.parent.mkdir(parents=True, exist_ok=True)
        temp_output = output.with_name(f'.{output.name}.{os.getpid()}.tmp')

        # 先生成完整 ZIP，再原子替换，避免留下半成品备份。
        with zipfile.ZipFile(temp_output, 'w', zipfile.ZIP_DEFLATED) as zf:
            # 1. 导出 Amber 配置
            amber_config = store.get_config_file()
            if amber_config.exists():
                zf.write(amber_config, ".amber-config.json")

            # 2. 导出 Espanso match 目录
            match_dir = espanso_dir / "match"
            if match_dir.exists():
                for file in match_dir.rglob("*.yml"):
                    rel_path = file.relative_to(espanso_dir)
                    zf.write(file, str(rel_path))
                for file in match_dir.rglob("*.yaml"):
                    rel_path = file.relative_to(espanso_dir)
                    zf.write(file, str(rel_path))

            # 3. 导出 Espanso config 目录（如果存在）
            config_dir = espanso_dir / "config"
            if config_dir.exists():
                for file in config_dir.rglob("*.yml"):
                    rel_path = file.relative_to(espanso_dir)
                    zf.write(file, str(rel_path))
                for file in config_dir.rglob("*.yaml"):
                    rel_path = file.relative_to(espanso_dir)
                    zf.write(file, str(rel_path))

            # 4. Include both supported spellings of the legacy root config.
            for name in ('default.yml', 'default.yaml'):
                default_config = espanso_dir / name
                if default_config.is_file():
                    zf.write(default_config, name)

            # 5. 创建元数据文件
            metadata = {
                "version": "1.0",
                "created_at": datetime.now().isoformat(),
                "app_version": build_info.get_app_info()["version"],
                "platform": os.name
            }
            zf.writestr("_metadata.json", json.dumps(metadata, indent=2))

        os.replace(temp_output, output)
        return True, str(output)

    except Exception as e:
        if 'temp_output' in locals() and temp_output.exists():
            temp_output.unlink()
        return False, str(e)


class ChangePreview:
    """Bind confirmation to both input versions without returning settings or binary data."""
    def __init__(self):
        self.files = []
        self.fingerprint = hashlib.sha256()
        self.remaining = 64000

    def add(self, name, before, after, *, overwrite=True):
        self.fingerprint.update(json.dumps([name, *(
            hashlib.sha256(data).hexdigest() if data is not None else None
            for data in (before, after))]).encode())
        action = ('保留' if before == after or (before is not None and not overwrite) else
                  '新增' if before is None else
                  '删除' if after is None else '覆盖')
        diff = ''
        if action != '保留' and self.remaining and name.lower().endswith(('.yaml', '.yml')):
            if len(before or b'') + len(after or b'') <= 128000:
                a, b = ((x or b'').decode('utf-8-sig', errors='replace').splitlines() for x in (before, after))
                lines = difflib.unified_diff(a, b, '当前', '目标', lineterm='')
                diff = '\n'.join(lines)
                if len(diff) > self.remaining:
                    diff = diff[:self.remaining] + '\n… 差异过长，已截断'
                self.remaining = max(0, self.remaining - len(diff))
        self.files.append({'name': name, 'action': action, 'diff': diff})

    def result(self):
        return {'files': sorted(self.files, key=lambda f: (f['action'] == '保留', f['name'])),
                'revision': self.fingerprint.hexdigest()}


def preview_writes(root, writes, retained=(), *, overwrite=True):
    plan = ChangePreview()
    plan.fingerprint.update(b'overwrite' if overwrite else b'keep')
    for path, source in sorted(writes, key=lambda pair: str(pair[0])):
        plan.add(path.relative_to(root.resolve()).as_posix(),
                 path.read_bytes() if path.exists() else None, source.read_bytes() if source else None,
                 overwrite=overwrite)
    for name in sorted(retained):
        plan.files.append({'name': name, 'action': '保留', 'diff': ''})
    return plan.result()


def import_config(zip_path: str, overwrite: bool = False, *, preview=False, revision=None) -> Tuple[bool, Any]:
    """
    从 ZIP 文件导入配置

    参数:
        zip_path: ZIP 文件路径
        overwrite: 是否覆盖现有文件

    返回: (成功与否, 消息或错误信息)
    """
    try:
        import hashlib

        espanso_dir = store.get_espanso_config_dir()

        if not os.path.exists(zip_path):
            return False, "备份文件不存在"

        # 验证 ZIP 文件
        if not zipfile.is_zipfile(zip_path):
            return False, "无效的备份文件格式"

        new_files = []  # 新增的文件
        updated_files = []  # 修改的文件
        skipped_files = []  # 跳过的文件（已存在且相同）
        pending_writes = []

        def get_file_hash(file_path):
            """计算文件 SHA256 哈希"""
            sha256_hash = hashlib.sha256()
            with open(file_path, "rb") as f:
                for byte_block in iter(lambda: f.read(4096), b""):
                    sha256_hash.update(byte_block)
            return sha256_hash.hexdigest()

        with tempfile.TemporaryDirectory(prefix='amber-import-') as temp, zipfile.ZipFile(zip_path, 'r') as zf:
            # 检查元数据
            if "_metadata.json" in zf.namelist():
                metadata = _read_metadata(zf)
                print(f"导入备份版本: {metadata.get('version')}, 创建于: {metadata.get('created_at')}")

            validated_members = []
            seen_targets = set()
            total_size = 0
            for file_info in zf.infolist():
                # 跳过元数据文件
                if file_info.filename == "_metadata.json":
                    continue

                # 跳过目录
                if file_info.filename.endswith('/'):
                    continue

                if _is_zip_symlink(file_info):
                    return False, f"备份包含符号链接: {file_info.filename}"
                if file_info.file_size > MAX_BACKUP_FILE_SIZE:
                    return False, f"备份文件过大: {file_info.filename}"
                total_size += file_info.file_size
                if total_size > MAX_BACKUP_TOTAL_SIZE:
                    return False, "备份解压后总大小超过限制"

                target_path = _safe_member_target(file_info.filename, espanso_dir)
                target_key = os.path.normcase(str(target_path))
                if target_key in seen_targets:
                    return False, f"备份包含重复目标: {file_info.filename}"
                seen_targets.add(target_key)

                # 读取备份文件内容
                with zf.open(file_info) as source:
                    backup_content = source.read()
                _validate_member_content(file_info.filename.replace('\\', '/'), backup_content)
                staged = Path(temp) / str(len(validated_members))
                staged.write_bytes(backup_content)
                validated_members.append((file_info.filename, target_path, staged))

            # 所有成员通过校验后才开始写入，避免失败时只恢复一部分。
            for member_name, target_path, backup_content in validated_members:
                # 检查文件是否存在
                if target_path.exists():
                    if overwrite:
                        # 计算现有文件和备份文件的哈希
                        existing_hash = get_file_hash(target_path)
                        backup_hash = get_file_hash(backup_content)

                        # 如果内容相同，跳过
                        if existing_hash == backup_hash:
                            skipped_files.append(member_name)
                            continue
                        else:
                            # 内容不同，属于更新
                            pending_writes.append((target_path, backup_content))
                            updated_files.append(member_name)
                    else:
                        # 不覆盖，跳过已存在的文件
                        skipped_files.append(member_name)
                else:
                    # 文件不存在，属于新增
                    pending_writes.append((target_path, backup_content))
                    new_files.append(member_name)

            if preview or revision:
                candidates = [espanso_dir / name for name in ALLOWED_ROOT_FILES]
                for folder in ALLOWED_DIRECTORIES:
                    candidates.extend(p for p in (espanso_dir / folder).rglob('*') if p.suffix.lower() in ('.yml', '.yaml'))
                retained = [p.relative_to(espanso_dir).as_posix() for p in candidates
                            if p.is_file() and os.path.normcase(str(p.resolve())) not in seen_targets]
                plan = preview_writes(espanso_dir, [(target, source) for _, target, source in validated_members],
                                      retained, overwrite=overwrite)
                if preview:
                    return True, plan
                if revision != plan['revision']:
                    return False, '备份或本地内容已变化，请重新预览'
            if pending_writes and overwrite:
                snapshot = get_backup_dir() / f'amber_before_restore_{datetime.now().strftime("%Y%m%d_%H%M%S_%f")}.zip'
                saved, details = export_config(str(snapshot))
                if not saved:
                    raise RuntimeError(f'无法创建恢复前备份: {details}')
            _restore_files_transactionally(pending_writes, espanso_dir)

        # 生成详细的消息
        changes = []
        if new_files:
            changes.append(f"新增 {len(new_files)} 个文件")
        if updated_files:
            changes.append(f"更新 {len(updated_files)} 个文件")

        if not changes:
            message = "配置已是最新，无需恢复"
        else:
            message = "成功恢复配置：" + "、".join(changes)

        if skipped_files and not overwrite:
            message += f"（跳过 {len(skipped_files)} 个已存在的文件）"

        store.clear_config_cache()
        return True, message

    except Exception as e:
        return False, str(e)


def list_backups() -> list:
    """列出所有备份文件"""
    backup_dir = get_backup_dir()
    backups = []

    for file in backup_dir.glob("*.zip"):
        try:
            stat = file.stat()
            backups.append({
                "name": file.name,
                "path": str(file),
                "size": stat.st_size,
                "created_at": datetime.fromtimestamp(stat.st_mtime).isoformat()
            })
        except:
            pass

    # 按时间倒序排列
    backups.sort(key=lambda x: x["created_at"], reverse=True)
    return backups


def delete_backup(backup_path: str) -> Tuple[bool, str]:
    """删除备份文件"""
    try:
        path = Path(backup_path).resolve()
        if not path.is_file():
            return False, "文件不存在"

        # 安全检查：确保是在备份目录内
        backup_dir = get_backup_dir().resolve()
        if path.parent != backup_dir or path.suffix.lower() != '.zip':
            return False, "无效的备份路径"

        path.unlink()
        return True, "备份已删除"
    except Exception as e:
        return False, str(e)


def get_backup_info(zip_path: str) -> Dict[str, Any]:
    """获取备份文件信息"""
    try:
        if not os.path.exists(zip_path):
            return {"success": False, "error": "文件不存在"}

        if not zipfile.is_zipfile(zip_path):
            return {"success": False, "error": "无效的 ZIP 文件"}

        with zipfile.ZipFile(zip_path, 'r') as zf:
            files = []
            metadata = None

            for file_info in zf.infolist():
                if file_info.filename == "_metadata.json":
                    metadata = _read_metadata(zf)
                else:
                    files.append({
                        "name": file_info.filename,
                        "size": file_info.file_size
                    })

            return {
                "success": True,
                "metadata": metadata,
                "files": files,
                "total_files": len(files)
            }
    except Exception as e:
        return {"success": False, "error": str(e)}
