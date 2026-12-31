"""
数据存储模块
负责管理应用的配置文件 (.amber-config.json)
包括：
1. 软件自身配置 (app_settings)
2. Espanso扩展配置 (extensions) - 标签、Trigger元数据等
"""
import json
import os
import shutil
import threading
import re
from copy import deepcopy
from functools import wraps
from pathlib import Path
from typing import List, Dict, Any, Optional
from datetime import datetime

# 配置文件读写锁
_config_lock = threading.RLock()
# 内存缓存，避免频繁读文件
_config_cache: Optional[Dict[str, Any]] = None
_secrets_lock = threading.RLock()
_secrets_cache: Optional[Dict[str, Any]] = None
# 延迟保存：批量操作时只更新内存，最后统一写盘
_defer_depth = 0
_defer_dirty = False


def _normalize_config(config: Any) -> Dict[str, Any]:
    """补齐可恢复的配置结构，避免旧版或损坏数据触发 KeyError。"""
    if not isinstance(config, dict):
        config = {}

    app_settings = config.get("app_settings")
    if not isinstance(app_settings, dict):
        app_settings = {}
        config["app_settings"] = app_settings

    app_settings.setdefault("editor_theme", "monokai")
    app_settings.setdefault("show_on_startup", True)
    app_settings.setdefault("close_action", "minimize_to_tray")
    app_settings.setdefault("emmet_config", {
        "html": {"snippets": {"vue": "template>div.container+script+style"}}
    })

    extensions = config.get("extensions")
    if not isinstance(extensions, dict):
        extensions = {}
        config["extensions"] = extensions
    if not isinstance(extensions.get("tags"), list):
        extensions["tags"] = get_default_tags()
    if not isinstance(extensions.get("triggers"), dict):
        extensions["triggers"] = {}
    return config


def get_espanso_config_dir() -> Path:
    """获取Espanso配置目录（根目录）"""
    return Path(os.path.expandvars(r"%APPDATA%\espanso"))


def get_amber_data_dir() -> Path:
    """获取不参与 Espanso 同步的 Amber 本地数据目录。"""
    app_data = os.environ.get("APPDATA")
    base = Path(app_data) if app_data else Path.home() / ".config"
    return base / "Amber"


def get_secrets_file() -> Path:
    return get_amber_data_dir() / "secrets.json"


def _load_secrets() -> Dict[str, Any]:
    global _secrets_cache
    with _secrets_lock:
        if _secrets_cache is not None:
            return _secrets_cache
        path = get_secrets_file()
        try:
            data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
            _secrets_cache = data if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError):
            _secrets_cache = {}
        return _secrets_cache


def _save_secrets(secrets: Dict[str, Any]) -> bool:
    global _secrets_cache
    path = get_secrets_file()
    tmp_path = path.with_suffix(".json.tmp")
    with _secrets_lock:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(tmp_path, "w", encoding="utf-8") as file:
                json.dump(secrets, file, ensure_ascii=False, indent=2)
                file.flush()
                os.fsync(file.fileno())
            os.replace(tmp_path, path)
            _secrets_cache = secrets
            return True
        except Exception as error:
            print(f"保存本地凭据失败: {error}")
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
            return False


def get_secret(section: str, key: str, default: Any = None) -> Any:
    section_data = _load_secrets().get(section, {})
    return section_data.get(key, default) if isinstance(section_data, dict) else default


def set_secret(section: str, key: str, value: Any) -> bool:
    with _secrets_lock:
        secrets = deepcopy(_load_secrets())
        section_data = secrets.setdefault(section, {})
        if not isinstance(section_data, dict):
            section_data = {}
            secrets[section] = section_data
        if value in (None, ""):
            section_data.pop(key, None)
            if not section_data:
                secrets.pop(section, None)
        else:
            section_data[key] = value
        return _save_secrets(secrets)


def _migrate_inline_secrets(config: Dict[str, Any]) -> bool:
    migrated = False
    app_settings = config.get("app_settings", {})
    for config_key, secret_section in (("git_sync", "git"), ("webdav_sync", "webdav")):
        settings = app_settings.get(config_key)
        if not isinstance(settings, dict) or not settings.get("password"):
            continue
        if set_secret(secret_section, "password", settings["password"]):
            settings.pop("password", None)
            migrated = True
    return migrated


def _migrate_legacy_sync_settings(config: Dict[str, Any]) -> bool:
    app_settings = config.setdefault("app_settings", {})
    providers = [
        settings
        for key in ("git_sync", "webdav_sync")
        if isinstance((settings := app_settings.get(key)), dict)
    ]
    migrated = False

    sync_settings = app_settings.get("sync")
    if not isinstance(sync_settings, dict):
        enabled_legacy = [settings for settings in providers if settings.get("auto_sync") is True]
        intervals = [
            int(settings["sync_interval"])
            for settings in enabled_legacy
            if isinstance(settings.get("sync_interval"), (int, float))
            and not isinstance(settings.get("sync_interval"), bool)
            and settings["sync_interval"] > 0
        ]
        sync_settings = {
            "auto_sync": bool(enabled_legacy),
            "sync_interval": min(intervals) if intervals else 30,
            "sync_on_change": True,
        }
        app_settings["sync"] = sync_settings
        migrated = True
    else:
        for key, default in (
            ("auto_sync", False),
            ("sync_interval", 30),
            ("sync_on_change", True),
        ):
            if key not in sync_settings:
                sync_settings[key] = default
                migrated = True

    for settings in providers:
        for key in ("auto_sync", "sync_interval"):
            if key in settings:
                settings.pop(key)
                migrated = True
    return migrated


def get_config_file() -> Path:
    """
    获取配置文件路径
    位置: %APPDATA%/espanso/.amber-config.json
    """
    return get_espanso_config_dir() / ".amber-config.json"


def get_legacy_tags_file() -> Path:
    """旧的标签配置文件路径 (用于迁移)"""
    return get_espanso_config_dir() / ".amber-tags.json"


def get_default_tags() -> List[Dict[str, Any]]:
    """获取默认标签列表"""
    return [
        {
            "id": generate_tag_id(),
            "name": "默认",
            "color": "#6366f1",
            "description": "默认标签",
            "createdAt": datetime.now().isoformat()
        },
        {
            "id": generate_tag_id(),
            "name": "代码片段",
            "color": "#ef4444",
            "description": "代码相关的triggers",
            "createdAt": datetime.now().isoformat()
        },
        {
            "id": generate_tag_id(),
            "name": "文本模板",
            "color": "#22c55e",
            "description": "文本模板",
            "createdAt": datetime.now().isoformat()
        },
        {
            "id": generate_tag_id(),
            "name": "常用回复",
            "color": "#3b82f6",
            "description": "常用回复内容",
            "createdAt": datetime.now().isoformat()
        },
        {
            "id": generate_tag_id(),
            "name": "个人信息",
            "color": "#f59e0b",
            "description": "个人信息相关",
            "createdAt": datetime.now().isoformat()
        },
    ]


def get_default_config() -> Dict[str, Any]:
    """获取默认配置结构"""
    return {
        "app_settings": {
            "editor_theme": "monokai",
            "show_on_startup": True,  # 启动时是否显示主窗口
            "close_action": "minimize_to_tray",  # minimize_to_tray | exit
            "sync": {
                "auto_sync": False,
                "sync_interval": 30,
                "sync_on_change": True,
            },
            "emmet_config": {
                "html": {
                    "snippets": {
                        "vue": "template>div.container+script+style"
                    }
                }
            }
        },
        "extensions": {
            "tags": get_default_tags(),
            "triggers": {}  # 格式: { "trigger_id": { "tags": [], "editor_mode": "..." } }
        }
    }


def synchronized_config(func):
    """Keep read-modify-save operations together, including nested batch calls."""
    @wraps(func)
    def locked(*args, **kwargs):
        with _config_lock:
            return func(*args, **kwargs)
    return locked


def load_config() -> Dict[str, Any]:
    """
    加载配置（线程安全，带内存缓存）
    """
    global _config_cache

    with _config_lock:
        # 有缓存直接返回
        if _config_cache is not None:
            return _config_cache

        config_file = get_config_file()
        legacy_file = get_legacy_tags_file()

        # 1. 如果新配置文件存在，直接加载
        if config_file.exists():
            try:
                with open(config_file, 'r', encoding='utf-8') as f:
                    raw = f.read().strip()
                    if not raw:
                        raise ValueError("配置文件为空")
                    config = _normalize_config(json.loads(raw))

                _config_cache = config
                migrated = _migrate_inline_secrets(config)
                migrated = _migrate_legacy_sync_settings(config) or migrated
                if migrated and not save_config(config):
                    raise OSError("无法持久化配置迁移")
                return config
            except Exception as e:
                print(f"加载配置失败: {e}")
                # 尝试从备份恢复
                backup_file = config_file.with_suffix('.json.bak')
                if backup_file.exists():
                    try:
                        with open(backup_file, 'r', encoding='utf-8') as f:
                            config = _normalize_config(json.load(f))
                        print("从备份恢复配置成功")
                        _config_cache = config
                        _migrate_inline_secrets(config)
                        _migrate_legacy_sync_settings(config)
                        # 恢复主文件
                        if not save_config(config):
                            raise OSError("无法恢复配置文件")
                        return config
                    except Exception:
                        pass
                # 都失败了才用默认配置
                config = get_default_config()
                _config_cache = config
                return config

        return _initialize_config(legacy_file)


def _initialize_config(legacy_file: Path):
    global _config_cache
    # 2. 如果旧配置文件存在，进行迁移
    if legacy_file.exists():
        try:
            print("检测到旧版本配置，正在迁移...")
            with open(legacy_file, 'r', encoding='utf-8') as f:
                old_data = json.load(f)
            
            new_config = get_default_config()
            
            # 迁移标签
            if "tags" in old_data:
                new_config["extensions"]["tags"] = old_data["tags"]
            
            # 迁移Trigger关联信息
            triggers_map = {}
            
            # 迁移 triggerTags
            if "triggerTags" in old_data:
                for tid, tags in old_data["triggerTags"].items():
                    if tid not in triggers_map:
                        triggers_map[tid] = {}
                    triggers_map[tid]["tags"] = tags
            
            # 迁移 triggerEditorModes
            if "triggerEditorModes" in old_data:
                for tid, mode in old_data["triggerEditorModes"].items():
                    if tid not in triggers_map:
                        triggers_map[tid] = {}
                    triggers_map[tid]["editor_mode"] = mode
            
            new_config["extensions"]["triggers"] = triggers_map
            
            # 保存新配置
            # The old file can only be retired after the replacement is on disk,
            # including when the first read happens inside a deferred batch.
            if not save_config(new_config, immediate=True):
                raise OSError("旧标签配置迁移写入失败")
            
            # 备份旧文件
            shutil.move(str(legacy_file), str(legacy_file) + ".bak")
            
            _config_cache = new_config
            return new_config
        except OSError:
            raise
        except Exception as e:
            print(f"迁移配置失败: {e}")
            config = get_default_config()
            _config_cache = config
            return config

    # 3. 都不存在，创建默认配置
    default_config = get_default_config()
    save_config(default_config)
    _config_cache = default_config
    return default_config


def clear_config_cache():
    """清除配置缓存，下次 load_config 会重新读文件"""
    global _config_cache
    with _config_lock:
        _config_cache = None


def save_config(config: Dict[str, Any], *, immediate=False) -> bool:
    """保存配置（线程安全，先写临时文件再原子替换）"""
    global _config_cache, _defer_dirty

    config_file = get_config_file()
    tmp_file = config_file.with_suffix('.json.tmp')
    bak_file = config_file.with_suffix('.json.bak')

    with _config_lock:
        config = _normalize_config(config)

        # 延迟保存模式：只更新内存缓存，不写盘
        if _defer_depth > 0 and not immediate:
            _config_cache = config
            _defer_dirty = True
            return True

        try:
            config_file.parent.mkdir(parents=True, exist_ok=True)
            # 先写到临时文件
            with open(tmp_file, 'w', encoding='utf-8') as f:
                json.dump(config, f, ensure_ascii=False, indent=2)

            # 备份当前文件
            if config_file.exists():
                shutil.copy2(str(config_file), str(bak_file))

            # 原子替换
            tmp_file.replace(config_file)

            # 更新缓存
            _config_cache = config
            return True
        except Exception as e:
            print(f"保存配置失败: {e}")
            _config_cache = None
            # 清理临时文件
            if tmp_file.exists():
                try:
                    tmp_file.unlink()
                except Exception:
                    pass
            return False


def generate_tag_id() -> str:
    """生成唯一的标签ID"""
    import uuid
    return f"tag_{uuid.uuid4().hex[:8]}"


def begin_batch():
    """开始批量操作（延迟写盘）"""
    global _defer_depth, _defer_dirty
    _config_lock.acquire()
    if _defer_depth == 0:
        _defer_dirty = False
    _defer_depth += 1


def end_batch():
    """结束批量操作（如果有变更则写盘一次）"""
    global _defer_depth, _defer_dirty
    if _defer_depth <= 0:
        raise RuntimeError("end_batch() 缺少对应的 begin_batch()")
    try:
        _defer_depth -= 1
        if _defer_depth == 0 and _defer_dirty and _config_cache is not None:
            _defer_dirty = False
            if not save_config(_config_cache):
                raise OSError('触发词元数据无法保存，请检查磁盘空间或目录权限')
    finally:
        _config_lock.release()


# ==================== 标签管理接口 ====================

@synchronized_config
def get_all_tags() -> List[Dict[str, Any]]:
    """获取所有标签"""
    config = load_config()
    tags = config["extensions"].get("tags", [])
    return tags if _defer_depth else deepcopy(tags)


def get_tag_by_id(tag_id: str) -> Optional[Dict[str, Any]]:
    """根据ID获取标签"""
    tags = get_all_tags()
    for tag in tags:
        if tag.get("id") == tag_id:
            return tag
    return None


def get_tag_by_name(name: str) -> Optional[Dict[str, Any]]:
    """根据名称获取标签"""
    tags = get_all_tags()
    for tag in tags:
        if tag.get("name") == name:
            return tag
    return None


def get_default_tag_id() -> str:
    """获取默认标签ID"""
    default_tag = get_tag_by_name("默认")
    if not default_tag:
        tag = create_tag("默认", "#6366f1", "默认标签")
        return tag["id"]
    return default_tag["id"]


@synchronized_config
def create_tag(name: str, color: str = "#6366f1", description: str = "") -> Dict[str, Any]:
    """创建新标签"""
    name = name.strip()
    if not name:
        raise ValueError("标签名称不能为空")
    if not _is_valid_tag_color(color):
        raise ValueError("标签颜色必须是 #RRGGBB 格式")
    existing_tag = next((tag for tag in get_all_tags() if tag.get("name", "").casefold() == name.casefold()), None)
    if existing_tag:
        return existing_tag

    config = load_config()
    new_tag = {
        "id": generate_tag_id(),
        "name": name,
        "color": color,
        "description": description,
        "createdAt": datetime.now().isoformat()
    }
    
    config["extensions"]["tags"].append(new_tag)
    
    if save_config(config):
        return new_tag
    else:
        raise Exception("保存标签失败")


@synchronized_config
def update_tag(tag_id: str, name: Optional[str] = None, color: Optional[str] = None, description: Optional[str] = None) -> bool:
    """更新标签"""
    config = load_config()
    tags_list = config["extensions"]["tags"]

    for tag in tags_list:
        if tag["id"] == tag_id:
            if color is not None and not _is_valid_tag_color(color):
                return False
            if name is not None:
                name = name.strip()
                if not name or (tag.get("name") == "默认" and name != "默认"):
                    return False
                # 检查重名
                for other in tags_list:
                    if other["id"] != tag_id and other["name"].casefold() == name.casefold():
                        return False
                tag["name"] = name
            if color is not None:
                tag["color"] = color
            if description is not None:
                tag["description"] = description
            tag["updatedAt"] = datetime.now().isoformat()
            
            return save_config(config)
    return False


def _is_valid_tag_color(color: Any) -> bool:
    return isinstance(color, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", color) is not None


@synchronized_config
def delete_tag(tag_id: str) -> bool:
    """删除标签"""
    config = load_config()
    tags_list = config["extensions"]["tags"]

    if any(tag.get("id") == tag_id and tag.get("name") == "默认" for tag in tags_list):
        return False
    
    # 删除标签定义
    config["extensions"]["tags"] = [t for t in tags_list if t["id"] != tag_id]
    
    if len(config["extensions"]["tags"]) == len(tags_list):
        return False # 未找到
        
    # 清理引用
    triggers_map = config["extensions"]["triggers"]
    for meta in triggers_map.values():
        if "tags" in meta and tag_id in meta["tags"]:
            meta["tags"].remove(tag_id)
            
    return save_config(config)


# ==================== Trigger扩展数据接口 ====================

def _get_trigger_meta(config: Dict[str, Any], trigger_id: str) -> Dict[str, Any]:
    """获取Trigger的元数据对象 (内部帮助函数)"""
    if "triggers" not in config["extensions"]:
        config["extensions"]["triggers"] = {}
    
    if trigger_id not in config["extensions"]["triggers"]:
        config["extensions"]["triggers"][trigger_id] = {}
        
    return config["extensions"]["triggers"][trigger_id]


def get_trigger_tags(trigger_id: str) -> List[str]:
    """获取Trigger关联的标签ID列表"""
    config = load_config()
    triggers_map = config["extensions"].get("triggers", {})
    meta = triggers_map.get(trigger_id, {})
    return meta.get("tags", [])


def has_trigger_tags(trigger_id: str) -> bool:
    return 'tags' in load_config()['extensions']['triggers'].get(trigger_id, {})


def get_trigger_star(trigger_id: str, legacy_text: str = '') -> bool:
    config = load_config()
    existing = config['extensions']['triggers'].get(trigger_id, {})
    if 'starred' in existing:
        return bool(existing['starred'])
    legacy = config['app_settings'].get('trigger_stars')
    return bool(isinstance(legacy, dict) and legacy.get(legacy_text))


@synchronized_config
def set_trigger_star(trigger_id: str, starred: bool) -> bool:
    config = load_config()
    if not _defer_depth:
        config = deepcopy(config)
    _get_trigger_meta(config, trigger_id)['starred'] = starred
    return save_config(config)


def get_trigger_tag_objects(trigger_id: str) -> List[Dict[str, Any]]:
    """获取Trigger关联的标签完整对象"""
    tag_ids = get_trigger_tags(trigger_id)
    return [t for t in [get_tag_by_id(tid) for tid in tag_ids] if t]


@synchronized_config
def set_trigger_tags(trigger_id: str, tag_ids: List[str]) -> bool:
    """设置Trigger的标签关联"""
    config = load_config()
    
    # 验证标签存在性
    valid_ids = [t["id"] for t in config["extensions"]["tags"]]
    clean_ids = [tid for tid in tag_ids if tid in valid_ids]
    
    meta = _get_trigger_meta(config, trigger_id)
    meta["tags"] = clean_ids
    
    # 如果meta为空，清理key (可选，这里暂时保留结构)
    
    return save_config(config)


@synchronized_config
def add_trigger_tag(trigger_id: str, tag_id: str) -> bool:
    """添加标签关联"""
    if not get_tag_by_id(tag_id):
        return False
    tags = list(get_trigger_tags(trigger_id))
    if tag_id not in tags:
        tags.append(tag_id)
        return set_trigger_tags(trigger_id, tags)
    return True


@synchronized_config
def remove_trigger_tag(trigger_id: str, tag_id: str) -> bool:
    """移除标签关联"""
    if not get_tag_by_id(tag_id):
        return False
    tags = list(get_trigger_tags(trigger_id))
    if tag_id in tags:
        tags.remove(tag_id)
        return set_trigger_tags(trigger_id, tags)
    return True


def get_trigger_editor_mode(trigger_id: str) -> str:
    """获取Trigger的编辑器模式"""
    config = load_config()
    triggers_map = config["extensions"].get("triggers", {})
    meta = triggers_map.get(trigger_id, {})
    return meta.get("editor_mode", "text/plain")


@synchronized_config
def set_trigger_editor_mode(trigger_id: str, mode: str) -> bool:
    """设置Trigger的编辑器模式"""
    config = load_config()
    meta = _get_trigger_meta(config, trigger_id)
    
    if mode and mode != "text/plain":
        meta["editor_mode"] = mode
    else:
        if "editor_mode" in meta:
            del meta["editor_mode"]
            
    return save_config(config)


def get_trigger_times(trigger_id: str) -> Dict[str, Optional[str]]:
    """获取Trigger的时间信息"""
    config = load_config()
    triggers_map = config["extensions"].get("triggers", {})
    meta = triggers_map.get(trigger_id, {})
    return {
        "created_at": meta.get("created_at"),
        "updated_at": meta.get("updated_at")
    }


@synchronized_config
def set_trigger_times(trigger_id: str, created_at: Optional[str] = None, updated_at: Optional[str] = None) -> bool:
    """设置Trigger的时间信息"""
    config = load_config()
    meta = _get_trigger_meta(config, trigger_id)
    
    if created_at:
        meta["created_at"] = created_at
    if updated_at:
        meta["updated_at"] = updated_at
        
    return save_config(config)


def touch_trigger_updated_at(trigger_id: str) -> bool:
    """更新Trigger的更新时间为当前时间"""
    return set_trigger_times(trigger_id, updated_at=datetime.now().isoformat())


@synchronized_config
def get_tag_statistics() -> List[Dict[str, Any]]:
    """获取标签统计数据"""
    config = load_config()
    tags_list = config["extensions"].get("tags", [])
    triggers_map = config["extensions"].get("triggers", {})
    
    stats = {}
    for meta in triggers_map.values():
        for tag_id in meta.get("tags", []):
            stats[tag_id] = stats.get(tag_id, 0) + 1
            
    result = []
    for tag in tags_list:
        t = tag.copy()
        t["count"] = stats.get(tag["id"], 0)
        result.append(t)
        
    return result


@synchronized_config
def cleanup_orphaned_data(valid_trigger_ids: List[str]) -> bool:
    """清理孤立的扩展数据 (删除Trigger后调用)"""
    config = load_config()
    triggers_map = config["extensions"].get("triggers", {})
    
    keys_to_remove = []
    for tid in triggers_map.keys():
        if tid not in valid_trigger_ids:
            keys_to_remove.append(tid)
            
    if not keys_to_remove:
        return True
        
    for tid in keys_to_remove:
        del triggers_map[tid]
        
    return save_config(config)


def get_emmet_config() -> Dict[str, Any]:
    """获取 Emmet 配置"""
    config = load_config()
    return config["app_settings"].get("emmet_config", {})


@synchronized_config
def save_emmet_config(emmet_config: Dict[str, Any]) -> bool:
    """保存 Emmet 配置"""
    config = load_config()
    config["app_settings"]["emmet_config"] = emmet_config
    return save_config(config)


def get_editor_theme() -> str:
    """获取编辑器主题"""
    return get_editor_settings()['theme']


def save_editor_theme(theme: str) -> bool:
    """保存编辑器主题"""
    return save_editor_settings({'theme': theme})



def migrate_trigger_id(old_id: str, new_id: str) -> bool:
    """
    迁移Trigger的扩展数据到新的ID
    当Trigger的ID（例如：触发词）发生变化时调用
    """
    return remap_trigger_ids({old_id: new_id})


def require_saved(success):
    if not success:
        raise OSError('触发词元数据保存失败')


def remap_trigger_ids(id_map: Dict[str, str], removed_ids: Optional[List[str]] = None) -> bool:
    """按条目身份批量迁移元数据，避免重复触发词 ID 变化时相互覆盖。"""
    removed = set(removed_ids or [])
    effective_map = {old: new for old, new in id_map.items() if old != new}
    if not effective_map and not removed:
        return True

    with _config_lock:
        config = load_config()
        triggers_map = config["extensions"].setdefault("triggers", {})
        snapshots = {
            old_id: deepcopy(triggers_map[old_id])
            for old_id in effective_map
            if old_id in triggers_map
        }

        for old_id in set(effective_map) | removed:
            triggers_map.pop(old_id, None)

        for old_id, new_id in effective_map.items():
            if old_id in snapshots:
                triggers_map[new_id] = snapshots[old_id]

        require_saved(save_config(config))
        return True


# ==================== 应用设置管理 ====================

@synchronized_config
def get_app_settings() -> Dict[str, Any]:
    """获取所有应用设置"""
    config = load_config()
    return deepcopy(config.get("app_settings", {}))


@synchronized_config
def update_app_settings(settings: Dict[str, Any]) -> bool:
    """更新应用设置"""
    config = load_config()
    config["app_settings"].update(settings)
    return save_config(config)


def get_app_setting(key: str, default: Any = None) -> Any:
    """获取单个应用设置"""
    config = load_config()
    return config["app_settings"].get(key, default)


@synchronized_config
def set_app_setting(key: str, value: Any) -> bool:
    """设置单个应用设置"""
    config = load_config()
    config["app_settings"][key] = value
    return save_config(config)


# 编辑器设置
def get_editor_settings() -> Dict[str, Any]:
    """获取编辑器设置"""
    config = load_config()
    default_settings = {
        "theme": "monokai",
        "fontSize": 14,
        "fontFamily": "Consolas, Monaco, Courier New, monospace",
        "tabSize": 4,
        "insertSpaces": True,
        "lineNumbers": True,
        "wordWrap": True,
        "cursorBlinking": "blink",
        "cursorStyle": "line",
        "renderWhitespace": "none",
        "minimap": False,
        "bracketPairColorization": True,
        "autoClosingBrackets": "always",
        "autoClosingQuotes": "always",
        "formatOnSave": False,
        "rulers": [],
    }
    default_settings['theme'] = config['app_settings'].get('editor_theme', 'monokai')
    return {**default_settings, **config['app_settings'].get('editor_settings', {})}


@synchronized_config
def save_editor_settings(settings: Dict[str, Any]) -> bool:
    """保存编辑器设置"""
    config = load_config()
    config["app_settings"]["editor_settings"] = {**get_editor_settings(), **settings}
    config['app_settings']['editor_theme'] = config['app_settings']['editor_settings']['theme']
    return save_config(config)


# ==================== 快捷键设置 ====================

def get_hotkey_settings() -> Dict[str, str]:
    """获取快捷键设置"""
    config = load_config()
    default_hotkeys = {
        "showMainWindow": "",
        "quickAddTrigger": "",
    }
    return config["app_settings"].get("hotkey_settings", default_hotkeys)


@synchronized_config
def save_hotkey_settings(hotkeys: Dict[str, str]) -> bool:
    """保存快捷键设置"""
    config = load_config()
    config["app_settings"]["hotkey_settings"] = hotkeys
    return save_config(config)


def get_hotkey_suppress() -> bool:
    """获取快捷键是否全局优先（拦截其他应用）"""
    config = load_config()
    return config["app_settings"].get("hotkey_suppress", True)


@synchronized_config
def save_hotkey_suppress(suppress: bool) -> bool:
    """保存快捷键全局优先设置"""
    config = load_config()
    config["app_settings"]["hotkey_suppress"] = suppress
    return save_config(config)


# ==================== 窗口状态管理 ====================

def get_window_state() -> Dict[str, Any]:
    """获取窗口状态"""
    config = load_config()
    default_state = {
        "x": None,
        "y": None,
        "width": 1200,
        "height": 800,
        "maximized": False
    }
    return config["app_settings"].get("window_state", default_state)


@synchronized_config
def save_window_state(state: Dict[str, Any]) -> bool:
    """保存窗口状态"""
    config = load_config()
    config["app_settings"]["window_state"] = state
    return save_config(config)


# ==================== 启动设置 ====================

def get_show_on_startup() -> bool:
    """获取启动时是否显示主窗口"""
    config = load_config()
    return config["app_settings"].get("show_on_startup", True)


@synchronized_config
def set_show_on_startup(show: bool) -> bool:
    """设置启动时是否显示主窗口"""
    config = load_config()
    config["app_settings"]["show_on_startup"] = show
    return save_config(config)
