"""应用内公告：拉取 Autumn-one/notify 仓库 README.md 并跟踪未读状态。

采用与更新器一致的漏斗式镜像级联：镜像前缀 + 完整 raw 地址逐个尝试，
直连 GitHub 兜底。启动时固定拉取一次，之后每 20 分钟轮询一次；
公告内容写入本地缓存，未读指纹持久化到应用设置。
"""
from __future__ import annotations

import hashlib
import json
import queue
import threading
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import urlsplit

from . import app_logging, http_client, store

logger = app_logging.get_logger("announcement")

SOURCE_URL = "https://raw.githubusercontent.com/Autumn-one/notify/main/README.md"
SOURCE_PAGE = "https://github.com/Autumn-one/notify"
POLL_SECONDS = 20 * 60
FETCH_TIMEOUT_SECONDS = 12
FETCH_MIRROR_TIMEOUT_SECONDS = 3
MAX_CONTENT_SIZE = 256 * 1024
USER_AGENT = "Amber-Announcement/1"
SEEN_HASH_SETTING = "announcement_seen_hash"
CACHE_FILE_NAME = "announcement-cache.json"

# 2026-09-18 实测：列表内镜像均支持 raw.githubusercontent.com 前缀拼接拉取仓库
# 源码文件；ghfast.top 当时不可达，保留在末位由级联自动跳过，直连 GitHub 最后兜底。
MIRRORS = (
    "https://cdn.gh-proxy.org/",
    "https://gh-proxy.com/",
    "https://v4.gh-proxy.org/",
    "https://gh-proxy.org/",
    "https://v6.gh-proxy.org/",
    "https://proxy.gitwarp.top/",
    "https://ghfast.top/",
)

_state_lock = threading.RLock()
_state: dict[str, Any] = {
    "content": "",
    "content_hash": "",
    "fetched_at": "",
    "source": "",
    "error": "",
    "loading": False,
}
_fetch_lock = threading.Lock()
_worker_lock = threading.Lock()
_poll_thread: Optional[threading.Thread] = None
_stop_event = threading.Event()
_wake_event = threading.Event()
_change_callback: Optional[Callable[[], None]] = None
_seen_hash_cache: Optional[str] = None


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _hash_content(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _cache_file() -> Path:
    return store.get_amber_data_dir() / CACHE_FILE_NAME


def _load_cache() -> None:
    try:
        path = _cache_file()
        if not path.is_file():
            return
        payload = json.loads(path.read_text(encoding="utf-8"))
        content = str(payload.get("content", ""))
        content_hash = str(payload.get("content_hash", ""))
        if not content_hash or content_hash != _hash_content(content):
            return
        with _state_lock:
            _state.update(
                content=content,
                content_hash=content_hash,
                fetched_at=str(payload.get("fetched_at", "")),
                source=str(payload.get("source", "")),
            )
    except Exception:
        logger.exception("Announcement cache load failed")


def _save_cache() -> None:
    try:
        with _state_lock:
            payload = {
                "content": _state["content"],
                "content_hash": _state["content_hash"],
                "fetched_at": _state["fetched_at"],
                "source": _state["source"],
            }
        path = _cache_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    except Exception:
        logger.exception("Announcement cache save failed")


def _seen_hash() -> str:
    global _seen_hash_cache
    with _state_lock:
        if _seen_hash_cache is not None:
            return _seen_hash_cache
    try:
        value = str(store.get_app_setting(SEEN_HASH_SETTING, "") or "")
    except Exception:
        logger.exception("Announcement seen-hash load failed")
        value = ""
    with _state_lock:
        if _seen_hash_cache is None:
            _seen_hash_cache = value
        return _seen_hash_cache


def _has_new_locked() -> bool:
    return bool(_state["content_hash"]) and _state["content_hash"] != _seen_hash()


def get_status() -> dict[str, Any]:
    with _state_lock:
        status = dict(_state)
        status["has_new"] = _has_new_locked()
    status["source_page"] = SOURCE_PAGE
    status["poll_seconds"] = POLL_SECONDS
    return status


def _is_allowed_response(response_url: str, request_url: str) -> bool:
    parsed = urlsplit(response_url)
    if parsed.scheme != "https":
        return False
    response_host = (parsed.hostname or "").casefold()
    request_host = (urlsplit(request_url).hostname or "").casefold()
    if not response_host:
        return False
    if response_host == request_host:
        return True
    return bool(
        response_host == "raw.githubusercontent.com"
        or response_host.endswith(".githubusercontent.com")
    )


def _fetch_candidate(url: str, source: str, timeout_seconds: int) -> str:
    if urlsplit(url).scheme != "https":
        raise ValueError("公告地址不安全")
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/markdown, text/plain, */*",
            "Cache-Control": "no-cache",
        },
    )
    with urllib.request.urlopen(
        request,
        timeout=timeout_seconds,
        context=http_client.get_ssl_context(),
    ) as response:  # nosec B310 - 已校验 https 候选并限制重定向目标
        response_url = response.geturl()
        if not _is_allowed_response(response_url, url):
            raise ValueError("公告请求的重定向目标不安全")
        length = int(response.headers.get("Content-Length", 0) or 0)
        if length > MAX_CONTENT_SIZE:
            raise ValueError("公告内容超过大小限制")
        raw = response.read(MAX_CONTENT_SIZE + 1)
    if len(raw) > MAX_CONTENT_SIZE:
        raise ValueError("公告内容超过大小限制")
    logger.info(
        "Announcement request completed source=%s final_host=%s bytes=%s",
        source,
        urlsplit(response_url).hostname or "",
        len(raw),
    )
    return raw.decode("utf-8-sig")


# 与更新器一致：镜像探测放在守护线程里，避免卡住的 DNS/TLS 握手拖住串行级联。
def _fetch_mirror_candidate(url: str, source: str, timeout_seconds: int) -> str:
    outcome: queue.Queue = queue.Queue(maxsize=1)

    def probe() -> None:
        try:
            item: tuple[bool, Any] = (True, _fetch_candidate(url, source, timeout_seconds))
        except Exception as error:
            item = (False, error)
        try:
            outcome.put_nowait(item)
        except queue.Full:
            pass

    worker = threading.Thread(
        target=probe,
        name=f"amber-announcement-probe-{source}",
        daemon=True,
    )
    worker.start()
    try:
        succeeded, result = outcome.get(timeout=timeout_seconds)
    except queue.Empty as error:
        raise TimeoutError(f"公告镜像 {source} 探测超过 {timeout_seconds} 秒") from error
    if succeeded:
        return str(result)
    if isinstance(result, Exception):
        raise result
    raise RuntimeError(f"公告镜像 {source} 返回了无效结果")


def _candidates() -> list[tuple[str, str]]:
    candidates = [
        (
            mirror.rstrip("/") + "/" + SOURCE_URL,
            urlsplit(mirror).hostname or mirror,
        )
        for mirror in MIRRORS
    ]
    candidates.append((SOURCE_URL, "GitHub"))
    return candidates


def _fetch_with_cascade() -> tuple[str, str]:
    cache_buster = int(time.time())
    last_error: Optional[Exception] = None
    for candidate, source in _candidates():
        separator = "&" if urlsplit(candidate).query else "?"
        url = f"{candidate}{separator}amber_ts={cache_buster}"
        is_direct = candidate == SOURCE_URL
        timeout_seconds = (
            FETCH_TIMEOUT_SECONDS if is_direct else FETCH_MIRROR_TIMEOUT_SECONDS
        )
        started = time.monotonic()
        try:
            if is_direct:
                return _fetch_candidate(url, source, timeout_seconds), source
            return _fetch_mirror_candidate(url, source, timeout_seconds), source
        except Exception as error:
            last_error = error
            logger.info(
                "Announcement request failed source=%s timeout=%ss elapsed=%.2fs error_type=%s",
                source,
                timeout_seconds,
                time.monotonic() - started,
                type(error).__name__,
            )
    raise RuntimeError(f"所有公告源均不可用: {last_error}")


def _check_once_locked() -> None:
    with _state_lock:
        _state["loading"] = True
        previous_hash = _state["content_hash"]
    try:
        try:
            content, source = _fetch_with_cascade()
        except Exception as error:
            with _state_lock:
                _state["error"] = str(error)
            logger.warning("Announcement fetch failed: %s", error)
            return
        content_hash = _hash_content(content)
        with _state_lock:
            _state.update(
                content=content,
                content_hash=content_hash,
                fetched_at=_utc_now(),
                source=source,
                error="",
            )
            has_new = _has_new_locked()
        _save_cache()
        if has_new and content_hash != previous_hash:
            _notify_change()
    finally:
        with _state_lock:
            _state["loading"] = False


def _check_once() -> None:
    # 轮询入口：手动刷新正在进行时跳过本次，避免重复抓取。
    if not _fetch_lock.acquire(blocking=False):
        return
    try:
        _check_once_locked()
    finally:
        _fetch_lock.release()


def refresh() -> dict[str, Any]:
    """手动刷新：等待进行中的抓取结束后强制再走一次镜像级联。"""
    with _fetch_lock:
        _check_once_locked()
    return get_status()


def mark_seen(expected_hash: Optional[str] = None) -> dict[str, Any]:
    """把当前公告指纹记为已读（前端在公告页停留满 2 秒后调用）。"""
    global _seen_hash_cache
    with _state_lock:
        content_hash = _state["content_hash"]
    if expected_hash is not None and expected_hash != content_hash:
        return get_status()
    if not content_hash:
        return get_status()
    try:
        if not store.set_app_setting(SEEN_HASH_SETTING, content_hash):
            return get_status()
    except Exception:
        logger.exception("Announcement seen-hash save failed")
        return get_status()
    with _state_lock:
        _seen_hash_cache = content_hash
    return get_status()


def set_change_callback(callback: Optional[Callable[[], None]]) -> None:
    global _change_callback
    with _state_lock:
        _change_callback = callback


def _notify_change() -> None:
    with _state_lock:
        callback = _change_callback
    if callback is None:
        return
    try:
        callback()
    except Exception:
        logger.exception("Announcement change callback failed")


def _poll_loop() -> None:
    while not _stop_event.is_set():
        try:
            _check_once()
        except Exception:
            logger.exception("Announcement poll iteration failed")
        _wake_event.wait(POLL_SECONDS)
        _wake_event.clear()


def start() -> bool:
    global _poll_thread
    with _worker_lock:
        if _poll_thread and _poll_thread.is_alive():
            return True
        _stop_event.clear()
        _wake_event.clear()
        _load_cache()
        _poll_thread = threading.Thread(
            target=_poll_loop,
            name="amber-announcement-poller",
            daemon=True,
        )
        _poll_thread.start()
    logger.info("Announcement poller started interval=%ss", POLL_SECONDS)
    return True


def stop() -> None:
    global _poll_thread
    _stop_event.set()
    _wake_event.set()
    thread = _poll_thread
    if thread and thread is not threading.current_thread():
        thread.join(timeout=3)
    _poll_thread = None


def _reset_for_tests() -> None:
    global _change_callback, _seen_hash_cache
    stop()
    with _state_lock:
        _state.update(
            content="",
            content_hash="",
            fetched_at="",
            source="",
            error="",
            loading=False,
        )
        _seen_hash_cache = None
        _change_callback = None
