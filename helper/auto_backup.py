"""Amber 自动备份调度与保留策略。"""
from __future__ import annotations

import threading
from pathlib import Path
from datetime import datetime
from typing import Any

from . import backup, store

_timer: threading.Timer | None = None
_running = False
_generation = 0
_state_lock = threading.RLock()
_run_lock = threading.Lock()


def _get_settings() -> dict[str, Any]:
    raw = store.load_config().get("app_settings", {}).get("auto_backup", {})
    if not isinstance(raw, dict):
        raw = {}
    try:
        interval = max(1, int(raw.get("interval", 60)))
    except (TypeError, ValueError):
        interval = 60
    try:
        max_backups = min(1000, max(1, int(raw.get("max_backups", 10))))
    except (TypeError, ValueError):
        max_backups = 10
    return {
        "enabled": bool(raw.get("enabled", False)),
        "interval": interval,
        "max_backups": max_backups,
    }


def _prune_backups(max_backups: int) -> int:
    backup_dir = backup.get_backup_dir()
    candidates = sorted(
        (
            path for path in backup_dir.glob("amber_auto_backup_*.zip")
            if path.is_file()
        ),
        key=lambda path: path.stat().st_mtime_ns,
        reverse=True,
    )
    removed = 0
    for path in candidates[max_backups:]:
        success, _ = backup.delete_backup(str(path))
        if success:
            removed += 1
    return removed


def run_backup_now() -> tuple[bool, str]:
    """创建一次备份并执行保留策略；重入时明确返回忙碌。"""
    if not _run_lock.acquire(blocking=False):
        return False, "自动备份正在进行"
    try:
        target = backup.get_backup_dir() / f"amber_auto_backup_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.zip"
        success, result = backup.export_config(str(target))
        if not success:
            return False, result
        settings = _get_settings()
        removed = _prune_backups(settings["max_backups"])
        suffix = f"，已清理 {removed} 个旧备份" if removed else ""
        return True, f"自动备份已创建: {Path(result).name}{suffix}"
    finally:
        _run_lock.release()


def _schedule_locked(generation: int | None = None) -> None:
    global _timer
    if not _running or (generation is not None and generation != _generation):
        return
    settings = _get_settings()
    interval_seconds = settings["interval"] * 60
    if _timer:
        _timer.cancel()
    token = _generation
    _timer = threading.Timer(interval_seconds, lambda: _tick(token))
    _timer.daemon = True
    _timer.start()
    print(f"[自动备份] 下次备份在 {settings['interval']} 分钟后")


def _tick(generation: int | None = None) -> None:
    global _timer
    with _state_lock:
        token = _generation if generation is None else generation
        if not _running or token != _generation:
            return
        _timer = None

    try:
        success, message = run_backup_now()
        print(f"[自动备份] {'成功' if success else '失败'}: {message}")
    except Exception as exc:
        print(f'[自动备份] 失败: {exc}')
    finally:
        with _state_lock:
            _schedule_locked(token)


def start() -> None:
    global _running, _generation
    with _state_lock:
        if _running:
            return
        if not _get_settings()["enabled"]:
            print("[自动备份] 未启用")
            return
        _running = True
        _generation += 1
        _schedule_locked()
        print("[自动备份] 已启动")


def stop() -> None:
    global _running, _timer, _generation
    with _state_lock:
        _running = False
        _generation += 1
        if _timer:
            _timer.cancel()
            _timer = None


def restart() -> None:
    with _state_lock:
        stop()
        start()


def is_running() -> bool:
    with _state_lock:
        return _running
