"""
自动同步模块
统一定时调度，读取全局 sync 设置
"""
import threading
from typing import Optional
from . import store

_sync_timer: Optional[threading.Timer] = None
_running = False
# 使已经开始执行、因 cancel 无法中断的旧回调失效。
_generation = 0
_state_lock = threading.RLock()


def _get_sync_config() -> dict:
    config = store.load_config()
    return config.get("app_settings", {}).get("sync", {})


def _sync_tick(generation: Optional[int] = None):
    """定时器回调"""
    with _state_lock:
        active_generation = _generation if generation is None else generation
        if not _running or active_generation != _generation:
            return

    try:
        from . import sync_events
        results = sync_events.sync_all(force=False)
        for method, (success, msg) in results.items():
            print(f"[自动同步] {method}: {'成功' if success else '失败'} - {msg}")
    except Exception as e:
        print(f"[自动同步] 异常: {e}")

    _schedule_next(active_generation)


def _schedule_next(generation: Optional[int] = None):
    with _state_lock:
        active_generation = _generation if generation is None else generation
        _schedule_next_locked(active_generation)


def _schedule_next_locked(generation: int):
    global _sync_timer
    if not _running or generation != _generation:
        return
    sync_config = _get_sync_config()
    try:
        interval_minutes = max(1, int(sync_config.get("sync_interval", 30)))
    except (TypeError, ValueError):
        interval_minutes = 30
    interval = interval_minutes * 60
    previous = _sync_timer
    timer = threading.Timer(
        interval,
        lambda token=generation: _sync_tick(token),
    )
    timer.daemon = True
    _sync_timer = timer
    if previous:
        previous.cancel()
    timer.start()
    print(f"[自动同步] 下次同步在 {interval // 60} 分钟后")


def start():
    global _running, _generation
    with _state_lock:
        if _running:
            return
        sync_config = _get_sync_config()
        if not sync_config.get("auto_sync", False):
            print("[自动同步] 未启用定时同步")
            return
        _running = True
        _generation += 1
        _schedule_next_locked(_generation)
        print("[自动同步] 已启动")


def stop():
    global _running, _sync_timer, _generation
    with _state_lock:
        _running = False
        _generation += 1
        if _sync_timer:
            _sync_timer.cancel()
            _sync_timer = None
        print("[自动同步] 已停止")


def restart():
    with _state_lock:
        stop()
        start()
