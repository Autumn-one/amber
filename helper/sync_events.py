"""
同步事件模块
统一调度 Git / WebDAV 同步。
- notify_change(): 数据变更时调用，防抖后触发同步
- sync_all(force): 手动/自动触发所有已启用的同步
"""
import threading
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict, Any, Tuple

_debounce_timer: Optional[threading.Timer] = None
_debounce_lock = threading.Lock()
_debounce_generation = 0
_DEBOUNCE_SECONDS = 5

# 同步历史（内存，最近 50 条）
_sync_history: List[Dict[str, Any]] = []
_history_lock = threading.Lock()
_MAX_HISTORY = 50
_sync_run_lock = threading.Lock()


def _add_history(sync_type: str, success: bool, message: str):
    with _history_lock:
        _sync_history.insert(0, {
            'time': datetime.now().isoformat(),
            'type': sync_type,
            'success': success,
            'message': message,
        })
        if len(_sync_history) > _MAX_HISTORY:
            _sync_history[:] = _sync_history[:_MAX_HISTORY]


def get_sync_history() -> List[Dict[str, Any]]:
    with _history_lock:
        return list(_sync_history)


def _get_sync_settings() -> Dict[str, Any]:
    """获取统一同步设置"""
    from . import store
    config = store.load_config()
    app = config.get("app_settings", {})
    return app.get("sync", {
        "auto_sync": False,
        "sync_interval": 30,
        "sync_on_change": True,
    })


def _is_git_enabled() -> bool:
    from . import store
    config = store.load_config()
    git = config.get("app_settings", {}).get("git_sync", {})
    return git.get("enabled", False)


def _is_webdav_enabled() -> bool:
    from . import store
    config = store.load_config()
    webdav = config.get("app_settings", {}).get("webdav_sync", {})
    return webdav.get("enabled", False)


def _is_git_ready() -> bool:
    try:
        from . import git_sync
        return git_sync.is_git_available() and git_sync.is_repo_initialized()
    except Exception:
        return False


def _is_webdav_ready() -> bool:
    try:
        from . import webdav_sync
        if not webdav_sync.is_webdav_available():
            return False
        s = webdav_sync.get_webdav_settings()
        return bool(s.get("server_url") and s.get("username"))
    except Exception:
        return False


def sync_all(force: bool = False, *, change_generation: Optional[int] = None) -> Dict[str, Tuple[bool, str]]:
    """
    执行所有已启用的同步。
    """
    from . import store
    from .sync_common import compute_config_hash, get_last_sync_hash, set_last_sync_hash

    if not _sync_run_lock.acquire(blocking=False):
        return {'sync': (False, '已有同步任务正在进行')}

    try:
        if change_generation is not None:
            # A restore may have invalidated this callback before lock acquisition.
            with _debounce_lock:
                if change_generation != _debounce_generation:
                    return {}
        results: Dict[str, Tuple[bool, str]] = {}
        config_dir = Path(store.get_espanso_config_dir())
        current_hash = compute_config_hash(config_dir)
        print(f"[sync_all] initial hash={current_hash[:16]}")

        # Git 同步（可能通过 pull 改变本地文件）
        if _is_git_enabled() and _is_git_ready():
            try:
                from . import git_sync
                last_hash = get_last_sync_hash('git')
                print(f"[sync_all] git last={last_hash[:16] if last_hash else '(empty)'}, match={current_hash == last_hash}")

                if force or current_hash != last_hash:
                    success, msg = git_sync.sync_with_remote()
                else:
                    success, msg = git_sync.pull_changes()
                    msg = msg or "无变更，已检查远程"
                results['git'] = (success, msg)
                _add_history('Git', success, msg)

                if success:
                    current_hash = compute_config_hash(config_dir)
                    set_last_sync_hash('git', current_hash)
                print(f"[sync_all] git done, success={success}, hash now={current_hash[:16]}")
            except Exception as e:
                results['git'] = (False, str(e))
                _add_history('Git', False, str(e))

        # WebDAV 同步（用 Git 操作后的最新哈希）
        if _is_webdav_enabled() and _is_webdav_ready():
            try:
                from . import webdav_sync
                last_hash = get_last_sync_hash('webdav')
                print(f"[sync_all] webdav last={last_hash[:16] if last_hash else '(empty)'}, match={current_hash == last_hash}")

                if not force and current_hash == last_hash:
                    success, msg = True, "内容无变化，跳过上传"
                else:
                    success, msg = webdav_sync.upload_config()
                results['webdav'] = (success, msg)
                _add_history('WebDAV', success, msg)
                if success:
                    set_last_sync_hash('webdav', current_hash)
            except Exception as e:
                results['webdav'] = (False, str(e))
                _add_history('WebDAV', False, str(e))

        return results
    finally:
        _sync_run_lock.release()


def notify_change():
    """数据变更通知，防抖后触发同步"""
    sync_settings = _get_sync_settings()
    if not sync_settings.get("sync_on_change", True):
        return
    if not (_is_git_enabled() or _is_webdav_enabled()):
        return

    with _debounce_lock:
        _schedule_change_locked()


def _schedule_change_locked():
    global _debounce_timer, _debounce_generation
    if _debounce_timer:
        _debounce_timer.cancel()
    _debounce_generation += 1
    generation = _debounce_generation
    _debounce_timer = threading.Timer(_DEBOUNCE_SECONDS, lambda: _on_change_sync(generation))
    _debounce_timer.daemon = True
    _debounce_timer.start()


def restore_locally(operation, *args, baselines=('git', 'webdav'), **kwargs):
    """Serialize changes to the local tree. A Git pull does not upload WebDAV."""
    from . import store, espanso
    from .sync_common import compute_config_hash, set_last_sync_hash
    with _sync_run_lock, espanso._yaml_access_lock:
        success, message = operation(*args, **kwargs)
        if success:
            if 'webdav' in baselines:
                cleanup()
            store.clear_config_cache()
            current_hash = compute_config_hash(Path(store.get_espanso_config_dir()))
            for sync_type in baselines:
                set_last_sync_hash(sync_type, current_hash)
        return success, message


def _on_change_sync(generation):
    global _debounce_timer
    with _debounce_lock:
        if generation != _debounce_generation:
            return
        _debounce_timer = None
    try:
        results = sync_all(force=False, change_generation=generation)
        if 'sync' in results:  # Busy. Coalesce with any newer notification.
            with _debounce_lock:
                if generation == _debounce_generation:
                    _schedule_change_locked()
            return
        for method, (success, msg) in results.items():
            print(f"[变更同步] {method}: {'成功' if success else '失败'} - {msg}")
    except Exception as e:
        print(f"[变更同步] 异常: {e}")


def cleanup():
    global _debounce_timer, _debounce_generation
    with _debounce_lock:
        _debounce_generation += 1
        if _debounce_timer:
            _debounce_timer.cancel()
            _debounce_timer = None
