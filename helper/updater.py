"""GitHub Releases update feed, download, and install lifecycle."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
import urllib.request
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import unquote, urlsplit

from . import app_logging, build_info, http_client

logger = app_logging.get_logger("updater")

FEED_SCHEMA = 1
FEED_ASSET_NAME = "amber-feed.json"
DEFAULT_CHANNEL = "beta"
DEFAULT_POLL_SECONDS = 600
DEFAULT_NPM_PACKAGE = "autumn-amber-updates"
DEFAULT_DOWNLOAD_MIRRORS = (
    "https://proxy.gitwarp.top/",
    "https://ghfast.top/",
    "https://gh-proxy.org/",
    "https://v4.gh-proxy.org/",
    "https://v6.gh-proxy.org/",
    "https://cdn.gh-proxy.org/",
    "https://gh-proxy.com/",
)
MAX_FEED_SIZE = 512 * 1024
MAX_NPM_METADATA_SIZE = 512 * 1024
MAX_INSTALLER_SIZE = 250 * 1024 * 1024
USER_AGENT = "Amber-Updater/1"
FEED_TIMEOUT_SECONDS = 12
FEED_MIRROR_TIMEOUT_SECONDS = 3
DOWNLOAD_SOCKET_TIMEOUT_SECONDS = 20
DOWNLOAD_CHUNK_SIZE = 64 * 1024
DOWNLOAD_RATE_WINDOW_SECONDS = 30
DOWNLOAD_MIN_MIRROR_RATE_BYTES_PER_SECOND = 64 * 1024

_REPOSITORY = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_CHANNEL = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")
_NPM_PACKAGE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,213}$")
_TAG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_SHA256 = re.compile(r"^[0-9a-fA-F]{64}$")
_SEMVER = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$"
)
_ACTIVE_DOWNLOAD_STAGES = {"downloading", "verifying", "ready", "installing"}

_state_lock = threading.RLock()
_worker_lock = threading.Lock()
_feed_probe_lock = threading.Lock()
_stop_event = threading.Event()
_wake_event = threading.Event()
_active_feed_mirror_probes: dict[
    str, tuple[threading.Thread, threading.Event]
] = {}
_poll_thread: Optional[threading.Thread] = None
_download_thread: Optional[threading.Thread] = None
_latest_feed: Optional[dict[str, Any]] = None
_last_logged_message_id = ""
_last_logged_update_version = ""
_last_logged_check_error = ""
_configuration_cache: Optional[dict[str, Any]] = None
_available_callback: Optional[Callable[[], None]] = None
_ready_callback: Optional[Callable[[], None]] = None

_state: dict[str, Any] = {
    "configured": False,
    "stage": "disabled",
    "message": "未配置更新源",
    "error": "",
    "check_error": "",
    "current_version": "unknown",
    "repository": "",
    "channel": DEFAULT_CHANNEL,
    "feed_url": "",
    "last_checked_at": "",
    "update_available": False,
    "latest": None,
    "broadcast": None,
    "progress": 0,
    "downloaded": 0,
    "total": 0,
    "source": "",
    "installer_path": "",
    "package_version": "",
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _normalise_repository(value: Any) -> str:
    repository = str(value or "").strip().strip("/")
    if not _REPOSITORY.fullmatch(repository) or ".." in repository:
        return ""
    return repository


def _normalise_channel(value: Any) -> str:
    channel = str(value or DEFAULT_CHANNEL).strip().lower()
    return channel if _CHANNEL.fullmatch(channel) else DEFAULT_CHANNEL


def _normalise_npm_package(value: Any) -> str:
    package = str(value or "").strip().lower()
    return package if _NPM_PACKAGE.fullmatch(package) else ""


def _normalise_mirror(value: Any) -> str:
    mirror = str(value or "").strip()
    if not mirror:
        return ""
    try:
        parsed = urlsplit(mirror)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
            or (parsed.port not in (None, 443))
        ):
            return ""
    except (TypeError, ValueError):
        return ""
    return mirror.rstrip("/") + "/"


def _configuration() -> dict[str, Any]:
    global _configuration_cache
    if _configuration_cache is not None:
        return deepcopy(_configuration_cache)
    info = build_info.get_app_info()
    repository = _normalise_repository(info.get("update_repository"))
    channel = _normalise_channel(info.get("update_channel"))
    npm_package = _normalise_npm_package(
        info.get("update_npm_package", DEFAULT_NPM_PACKAGE)
    )
    try:
        poll_seconds = int(info.get("update_poll_seconds", DEFAULT_POLL_SECONDS))
    except (TypeError, ValueError):
        poll_seconds = DEFAULT_POLL_SECONDS
    poll_seconds = min(max(poll_seconds, 10), 3600)

    raw_mirrors = info.get("update_mirrors")
    if isinstance(raw_mirrors, str):
        raw_mirrors = re.split(r"[;,\r\n]+", raw_mirrors)
    if not isinstance(raw_mirrors, list):
        raw_mirrors = list(DEFAULT_DOWNLOAD_MIRRORS)
    mirrors = []
    for value in raw_mirrors:
        mirror = _normalise_mirror(value)
        if mirror and mirror not in mirrors:
            mirrors.append(mirror)

    feed_url = (
        f"https://github.com/{repository}/releases/download/"
        f"amber-{channel}-feed/{FEED_ASSET_NAME}"
        if repository else ""
    )
    _configuration_cache = {
        "repository": repository,
        "channel": channel,
        "npm_package": npm_package,
        "poll_seconds": poll_seconds,
        "mirrors": mirrors,
        "feed_url": feed_url,
        "current_version": str(info.get("version", "unknown")),
    }
    return deepcopy(_configuration_cache)


def _set_state(**values: Any) -> None:
    with _state_lock:
        _state.update(values)


def set_ready_callback(callback: Optional[Callable[[], None]]) -> None:
    global _ready_callback
    with _state_lock:
        _ready_callback = callback


def set_available_callback(callback: Optional[Callable[[], None]]) -> None:
    global _available_callback
    with _state_lock:
        _available_callback = callback


def _notify_available() -> None:
    with _state_lock:
        callback = _available_callback
    if callback is None:
        return
    try:
        callback()
    except Exception:
        logger.exception("Update available callback failed")


def _notify_ready() -> None:
    with _state_lock:
        callback = _ready_callback
    if callback is None:
        return
    try:
        callback()
    except Exception:
        logger.exception("Update ready callback failed")


def get_status() -> dict[str, Any]:
    config = _configuration()
    with _state_lock:
        _state.update(
            configured=bool(config["repository"]),
            repository=config["repository"],
            channel=config["channel"],
            feed_url=config["feed_url"],
            current_version=config["current_version"],
        )
        return deepcopy(_state)


def _parse_semver(value: str) -> Optional[tuple[tuple[int, int, int], Optional[list[str]]]]:
    if len(str(value or '')) > 256:
        return None
    match = _SEMVER.fullmatch(str(value or "").strip())
    if not match:
        return None
    core = (int(match.group(1)), int(match.group(2)), int(match.group(3)))
    prerelease = match.group(4).split(".") if match.group(4) else None
    if prerelease and any(part.isdigit() and len(part) > 1 and part.startswith('0') for part in prerelease):
        return None
    return core, prerelease


def compare_versions(left: str, right: str) -> int:
    """Return -1, 0, or 1 using SemVer precedence."""
    parsed_left = _parse_semver(left)
    parsed_right = _parse_semver(right)
    if parsed_left is None or parsed_right is None:
        raise ValueError("版本号必须符合 SemVer")
    left_core, left_pre = parsed_left
    right_core, right_pre = parsed_right
    if left_core != right_core:
        return -1 if left_core < right_core else 1
    if left_pre is None or right_pre is None:
        if left_pre is None and right_pre is None:
            return 0
        return 1 if left_pre is None else -1

    for left_part, right_part in zip(left_pre, right_pre):
        if left_part == right_part:
            continue
        left_numeric = left_part.isdigit()
        right_numeric = right_part.isdigit()
        if left_numeric and right_numeric:
            return -1 if int(left_part) < int(right_part) else 1
        if left_numeric != right_numeric:
            return -1 if left_numeric else 1
        return -1 if left_part < right_part else 1
    if len(left_pre) == len(right_pre):
        return 0
    return -1 if len(left_pre) < len(right_pre) else 1


def _is_safe_https_url(url: str) -> bool:
    try:
        parsed = urlsplit(url)
        return bool(
            parsed.scheme == "https"
            and parsed.hostname
            and not parsed.username
            and not parsed.password
            and parsed.port in (None, 443)
        )
    except (TypeError, ValueError):
        return False


def _is_github_asset_redirect(url: str) -> bool:
    if not _is_safe_https_url(url):
        return False
    host = (urlsplit(url).hostname or "").casefold()
    return host == "github.com" or host.endswith(".githubusercontent.com")


def _is_allowed_feed_response(response_url: str, request_url: str) -> bool:
    if _is_github_asset_redirect(response_url):
        return True
    if not _is_safe_https_url(response_url):
        return False
    response_host = (urlsplit(response_url).hostname or "").casefold()
    request_host = (urlsplit(request_url).hostname or "").casefold()
    return bool(response_host and response_host == request_host)


def _github_candidates(url: str, mirrors: list[str]) -> list[tuple[str, str]]:
    candidates = []
    for mirror in mirrors:
        candidates.append((
            mirror.rstrip("/") + "/" + url,
            urlsplit(mirror).hostname or mirror,
        ))
    candidates.append((url, "GitHub"))
    return candidates


def _validate_installer_url(url: str, repository: str, tag: str, name: str) -> bool:
    if not _is_safe_https_url(url):
        return False
    parsed = urlsplit(url)
    if parsed.query or parsed.fragment or (parsed.hostname or "").casefold() != "github.com":
        return False
    parts = [unquote(part) for part in parsed.path.split("/") if part]
    expected_repo = repository.split("/", 1)
    return bool(
        len(parts) == 6
        and [part.casefold() for part in parts[:2]]
        == [part.casefold() for part in expected_repo]
        and parts[2:4] == ["releases", "download"]
        and parts[4] == tag
        and parts[5] == name
    )


def _npm_installer_url(package: str, version: str, name: str) -> str:
    return f"https://unpkg.com/{package}@{version}/{name}"


def _validate_npm_distribution(
    value: Any,
    expected_package: str,
    installer_name: str,
) -> Optional[dict[str, str]]:
    if value is None:
        return None
    if not isinstance(value, dict) or not expected_package:
        raise ValueError("npm 更新源未配置")
    package = _normalise_npm_package(value.get("package"))
    version = str(value.get("version", "")).strip()
    url = str(value.get("url", "")).strip()
    if package != expected_package:
        raise ValueError("npm 更新包与当前构建不匹配")
    if _parse_semver(version) is None:
        raise ValueError("npm 更新包版本无效")
    if url != _npm_installer_url(package, version, installer_name):
        raise ValueError("npm 安装包地址无效")
    return {"package": package, "version": version, "url": url}


def _parse_timestamp(value: Any) -> Optional[datetime]:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def validate_feed(
    payload: Any,
    repository: str,
    channel: str,
    npm_package: str = "",
) -> dict[str, Any]:
    if not isinstance(payload, dict) or payload.get("schema") != FEED_SCHEMA:
        raise ValueError("更新清单格式不受支持")
    if _normalise_repository(payload.get("repository")).casefold() != repository.casefold():
        raise ValueError("更新清单仓库与当前构建不匹配")
    payload_channel = str(payload.get("channel", "")).strip().lower()
    if not _CHANNEL.fullmatch(payload_channel) or payload_channel != channel:
        raise ValueError("更新清单频道与当前构建不匹配")

    latest = payload.get("latest")
    if latest is not None:
        if not isinstance(latest, dict) or _parse_semver(str(latest.get("version", ""))) is None:
            raise ValueError("更新版本号无效")
        tag = str(latest.get("tag", ""))
        if not _TAG.fullmatch(tag):
            raise ValueError("更新标签无效")
        version = str(latest['version'])
        if tag != f'v{version}':
            raise ValueError('更新版本号与标签不一致')
        installer = latest.get("installer")
        if not isinstance(installer, dict):
            raise ValueError("更新安装包信息缺失")
        name = str(installer.get("name", ""))
        url = str(installer.get("url", ""))
        digest = str(installer.get("sha256", ""))
        try:
            size = int(installer.get("size", 0))
        except (TypeError, ValueError):
            size = 0
        if Path(name).name != name or not name.casefold().endswith(".exe"):
            raise ValueError("更新安装包文件名不安全")
        if name != f'Amber-Setup-{version}.exe':
            raise ValueError('更新版本号与安装包文件名不一致')
        if not _SHA256.fullmatch(digest):
            raise ValueError("更新安装包摘要无效")
        if size <= 0 or size > MAX_INSTALLER_SIZE:
            raise ValueError("更新安装包大小无效")
        if not _validate_installer_url(url, repository, tag, name):
            raise ValueError("更新安装包必须来自当前 GitHub Release")
        npm = _validate_npm_distribution(
            installer.get("npm"), npm_package, name,
        )
        if npm and npm['version'] != version:
            raise ValueError('更新版本号与 npm 版本不一致')
        latest = {
            "version": str(latest["version"]),
            "tag": tag,
            "name": str(latest.get("name", ""))[:200],
            "notes": str(latest.get("notes", ""))[:20000],
            "published_at": str(latest.get("published_at", ""))[:64],
            "installer": {
                "name": name,
                "url": url,
                "sha256": digest.casefold(),
                "size": size,
                "npm": npm,
            },
        }

    broadcast = payload.get("message")
    if broadcast is not None:
        if not isinstance(broadcast, dict):
            raise ValueError("推送消息格式无效")
        message_id = str(broadcast.get("id", "")).strip()
        title = str(broadcast.get("title", "")).strip()
        body = str(broadcast.get("body", "")).strip()
        level = str(broadcast.get("level", "info")).strip().lower()
        if not message_id or len(message_id) > 128 or not title or len(title) > 120:
            raise ValueError("推送消息标识或标题无效")
        if not body or len(body) > 5000 or level not in {"info", "warning", "error"}:
            raise ValueError("推送消息正文或级别无效")
        expires_at = str(broadcast.get("expires_at", ""))[:64]
        expiry = _parse_timestamp(expires_at) if expires_at else None
        if expiry and expiry <= datetime.now(timezone.utc):
            broadcast = None
        else:
            broadcast = {
                "id": message_id,
                "title": title,
                "body": body,
                "level": level,
                "published_at": str(broadcast.get("published_at", ""))[:64],
                "expires_at": expires_at,
            }

    return {
        "schema": FEED_SCHEMA,
        "repository": repository,
        "channel": channel,
        "generated_at": str(payload.get("generated_at", ""))[:64],
        "latest": latest,
        "message": broadcast,
    }


def _fetch_feed_candidate(
    url: str,
    source: str,
    config: dict[str, Any],
    timeout_seconds: int = FEED_TIMEOUT_SECONDS,
    abandoned: Optional[threading.Event] = None,
) -> dict[str, Any]:
    if not _is_safe_https_url(url):
        raise ValueError("更新清单地址不安全")
    host = urlsplit(url).hostname or ""
    started = time.monotonic()
    logger.info(
        "Update feed request started source=%s host=%s timeout=%ss",
        source,
        host,
        timeout_seconds,
    )
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
            "Cache-Control": "no-cache",
        },
    )
    with urllib.request.urlopen(
        request,
        timeout=timeout_seconds,
        context=http_client.get_ssl_context(),
    ) as response:  # nosec B310 - validated HTTPS candidate and constrained redirect
        response_url = response.geturl()
        if not _is_allowed_feed_response(response_url, url):
            raise ValueError("更新清单重定向目标不安全")
        length = int(response.headers.get("Content-Length", 0) or 0)
        if length > MAX_FEED_SIZE:
            raise ValueError("更新清单超过大小限制")
        raw = response.read(MAX_FEED_SIZE + 1)
    if len(raw) > MAX_FEED_SIZE:
        raise ValueError("更新清单超过大小限制")
    if abandoned is not None and abandoned.is_set():
        raise TimeoutError(f"更新镜像 {source} 已超过探测时限")
    logger.info(
        "Update feed request completed source=%s host=%s final_host=%s bytes=%s elapsed=%.2fs",
        source,
        host,
        urlsplit(response_url).hostname or "",
        len(raw),
        time.monotonic() - started,
    )
    return validate_feed(
        json.loads(raw.decode("utf-8")),
        config["repository"],
        config["channel"],
        config.get("npm_package", ""),
    )


def _fetch_npm_json(url: str, source: str) -> dict[str, Any]:
    if not _is_safe_https_url(url):
        raise ValueError("npm 更新地址不安全")
    host = urlsplit(url).hostname or ""
    if host not in {"registry.npmjs.org", "unpkg.com"}:
        raise ValueError("npm 更新主机不受信任")
    started = time.monotonic()
    logger.info("Npm update request started source=%s host=%s", source, host)
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    with urllib.request.urlopen(
        request,
        timeout=FEED_TIMEOUT_SECONDS,
        context=http_client.get_ssl_context(),
    ) as response:  # nosec B310 - exact HTTPS hosts and bounded response
        final_url = response.geturl()
        final_host = (urlsplit(final_url).hostname or "").casefold()
        if final_host != host.casefold():
            raise ValueError("npm 更新重定向目标不安全")
        length = int(response.headers.get("Content-Length", 0) or 0)
        if length > MAX_NPM_METADATA_SIZE:
            raise ValueError("npm 更新元数据超过大小限制")
        raw = response.read(MAX_NPM_METADATA_SIZE + 1)
    if len(raw) > MAX_NPM_METADATA_SIZE:
        raise ValueError("npm 更新元数据超过大小限制")
    logger.info(
        "Npm update request completed source=%s host=%s bytes=%s elapsed=%.2fs",
        source,
        host,
        len(raw),
        time.monotonic() - started,
    )
    payload = json.loads(raw.decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("npm 更新元数据格式无效")
    return payload


def _validate_npm_manifest(
    payload: Any,
    package: str,
    package_version: str,
    config: dict[str, Any],
) -> dict[str, Any]:
    if (
        not isinstance(payload, dict)
        or payload.get("schema") != 1
        or payload.get("app") != "Amber"
        or payload.get("platform") != "win-x64"
    ):
        raise ValueError("npm 更新清单身份无效")
    version = str(payload.get("version", "")).strip()
    if _parse_semver(version) is None:
        raise ValueError("npm 更新版本无效")
    name = str(payload.get("file", "")).strip()
    expected_name = f"Amber-Setup-{version}.exe"
    if name != expected_name:
        raise ValueError("npm 安装包文件名与版本不匹配")
    digest = str(payload.get("sha256", "")).strip().casefold()
    try:
        size = int(payload.get("size", 0))
    except (TypeError, ValueError):
        size = 0
    if not _SHA256.fullmatch(digest) or size <= 0 or size > MAX_INSTALLER_SIZE:
        raise ValueError("npm 安装包校验信息无效")
    repository = config["repository"]
    tag = f"v{version}"
    source_release = str(payload.get("source_release", "")).strip()
    if source_release != f"https://github.com/{repository}/releases/tag/{tag}":
        raise ValueError("npm 更新清单的 GitHub Release 不匹配")
    manifest_package = payload.get("npm_package")
    manifest_package_version = payload.get("npm_version")
    if manifest_package is not None and manifest_package != package:
        raise ValueError("npm 更新清单包名不匹配")
    if manifest_package_version is not None and manifest_package_version != package_version:
        raise ValueError("npm 更新清单包版本不匹配")
    github_url = (
        f"https://github.com/{repository}/releases/download/{tag}/{name}"
    )
    return {
        "version": version,
        "tag": tag,
        "name": f"Amber {version}",
        "notes": "",
        "published_at": "",
        "installer": {
            "name": name,
            "url": github_url,
            "sha256": digest,
            "size": size,
            "npm": {
                "package": package,
                "version": package_version,
                "url": _npm_installer_url(package, package_version, name),
            },
        },
    }


def _fetch_npm_release(config: dict[str, Any]) -> dict[str, Any]:
    package = config.get("npm_package", "")
    if not package:
        raise RuntimeError("npm 更新源未配置")
    tag = "latest" if config["channel"] == "stable" else config["channel"]
    metadata = _fetch_npm_json(
        f"https://registry.npmjs.org/{package}/{tag}", "npm-registry",
    )
    if _normalise_npm_package(metadata.get("name")) != package:
        raise ValueError("npm registry 返回了其他包")
    package_version = str(metadata.get("version", "")).strip()
    if _parse_semver(package_version) is None:
        raise ValueError("npm registry 包版本无效")
    manifest = _fetch_npm_json(
        f"https://unpkg.com/{package}@{package_version}/manifest.json",
        "npm-unpkg",
    )
    return _validate_npm_manifest(manifest, package, package_version, config)


# Keep a stalled DNS/TLS probe from holding the serial fallback loop.
def _fetch_feed_mirror_candidate(
    url: str,
    source: str,
    config: dict[str, Any],
    timeout_seconds: int,
) -> dict[str, Any]:
    outcome = queue.Queue(maxsize=1)
    abandoned = threading.Event()

    def probe() -> None:
        try:
            result = _fetch_feed_candidate(
                url, source, config, timeout_seconds, abandoned,
            )
            item = (True, result)
        except Exception as error:
            item = (False, error)
        try:
            outcome.put_nowait(item)
        except queue.Full:
            pass
        finally:
            current = threading.current_thread()
            with _feed_probe_lock:
                active = _active_feed_mirror_probes.get(source)
                if active is not None and active[0] is current:
                    _active_feed_mirror_probes.pop(source, None)

    with _feed_probe_lock:
        active = _active_feed_mirror_probes.get(source)
        if active is not None and active[0].is_alive():
            raise TimeoutError(f"更新镜像 {source} 的上一探测尚未结束")
        worker = threading.Thread(
            target=probe,
            name=f"amber-feed-probe-{source}",
            daemon=True,
        )
        _active_feed_mirror_probes[source] = (worker, abandoned)
    try:
        worker.start()
    except RuntimeError:
        with _feed_probe_lock:
            active = _active_feed_mirror_probes.get(source)
            if active is not None and active[0] is worker:
                _active_feed_mirror_probes.pop(source, None)
        logger.warning(
            "Update feed probe thread unavailable; using socket timeout source=%s",
            source,
        )
        return _fetch_feed_candidate(url, source, config, timeout_seconds)

    try:
        succeeded, result = outcome.get(timeout=timeout_seconds)
    except queue.Empty as error:
        abandoned.set()
        raise TimeoutError(
            f"更新镜像 {source} 探测超过 {timeout_seconds} 秒",
        ) from error
    if succeeded:
        return result
    if isinstance(result, Exception):
        raise result
    raise RuntimeError(f"更新镜像 {source} 返回了无效结果")


def _fetch_feed(config: dict[str, Any]) -> dict[str, Any]:
    cache_buster = int(time.time())
    last_error: Optional[Exception] = None
    for candidate, source in _github_candidates(config["feed_url"], config["mirrors"]):
        separator = "&" if urlsplit(candidate).query else "?"
        url = f"{candidate}{separator}amber_ts={cache_buster}"
        timeout_seconds = (
            FEED_TIMEOUT_SECONDS
            if candidate == config["feed_url"]
            else FEED_MIRROR_TIMEOUT_SECONDS
        )
        candidate_started = time.monotonic()
        try:
            if candidate == config["feed_url"]:
                return _fetch_feed_candidate(url, source, config, timeout_seconds)
            return _fetch_feed_mirror_candidate(
                url, source, config, timeout_seconds,
            )
        except Exception as error:
            last_error = error
            logger.info(
                "Update feed request failed source=%s timeout=%ss elapsed=%.2fs error_type=%s",
                source,
                timeout_seconds,
                time.monotonic() - candidate_started,
                type(error).__name__,
            )
    try:
        latest = _fetch_npm_release(config)
        return {
            "schema": FEED_SCHEMA,
            "repository": config["repository"],
            "channel": config["channel"],
            "generated_at": _utc_now(),
            "latest": latest,
            "message": None,
        }
    except Exception as npm_error:
        if last_error is None:
            raise RuntimeError(f"npm 更新检查失败: {npm_error}") from npm_error
        raise RuntimeError(
            f"GitHub 和 npm 更新检查均失败: GitHub={last_error}; npm={npm_error}"
        ) from npm_error


def _download_candidates(
    installer: dict[str, Any],
    mirrors: list[str],
) -> list[tuple[str, str]]:
    candidates: list[tuple[str, str]] = []
    npm = installer.get("npm")
    if isinstance(npm, dict) and npm.get("url"):
        candidates.append((str(npm["url"]), "npm-unpkg"))
    candidates.extend(_github_candidates(installer["url"], mirrors))
    return candidates


def _check_once() -> None:
    global _latest_feed, _last_logged_message_id
    global _last_logged_update_version, _last_logged_check_error
    config = _configuration()
    if not config["repository"]:
        _set_state(
            configured=False, stage="disabled", message="未配置更新源",
            update_available=False, latest=None, broadcast=None,
        )
        return

    with _state_lock:
        active_stage = _state["stage"]
    if active_stage not in _ACTIVE_DOWNLOAD_STAGES:
        _set_state(stage="checking", message="正在检查更新", error="")
    try:
        feed = _fetch_feed(config)
        _latest_feed = feed
        latest = feed.get("latest")
        broadcast = feed.get("message")
        available = False
        if latest and _parse_semver(config["current_version"]):
            available = compare_versions(config["current_version"], latest["version"]) < 0

        with _state_lock:
            stage = _state["stage"]
            package_version = str(_state.get("package_version", ""))
        values: dict[str, Any] = {
            "configured": True,
            "check_error": "",
            "last_checked_at": _utc_now(),
            "update_available": available,
            "latest": deepcopy(latest),
            "broadcast": deepcopy(broadcast),
        }
        active_package_matches = bool(
            available
            and latest
            and package_version == latest["version"]
        )
        preserve_active_stage = stage == "installing" or (
            stage in _ACTIVE_DOWNLOAD_STAGES and active_package_matches
        )
        if not preserve_active_stage:
            values.update(
                stage="available" if available else "up_to_date",
                message=(
                    f"发现新版本 {latest['version']}"
                    if available and latest else "已是最新版本"
                ),
                error="",
                progress=0,
                downloaded=0,
                total=0,
                source="",
                installer_path="",
                package_version="",
            )
        _set_state(**values)
        _last_logged_check_error = ""
        newly_available = bool(
            available
            and latest
            and latest["version"] != _last_logged_update_version
        )
        if newly_available:
            _last_logged_update_version = latest["version"]
            logger.info(
                "Update available current=%s latest=%s channel=%s",
                config["current_version"], latest["version"], config["channel"],
            )
        if broadcast and broadcast["id"] != _last_logged_message_id:
            _last_logged_message_id = broadcast["id"]
            logger.info("Release message received id=%s level=%s", broadcast["id"], broadcast["level"])
        if available and latest:
            start_download()
            if newly_available:
                _notify_available()
    except Exception as error:
        if str(error) != _last_logged_check_error:
            _last_logged_check_error = str(error)
            logger.warning("Update check failed: %s", error)
        with _state_lock:
            stage = _state["stage"]
        values = {"check_error": str(error), "last_checked_at": _utc_now()}
        if stage not in _ACTIVE_DOWNLOAD_STAGES:
            values.update(stage="error", message="检查更新失败", error=str(error))
        _set_state(**values)


def _poll_loop() -> None:
    while not _stop_event.is_set():
        _check_once()
        interval = _configuration()["poll_seconds"]
        _wake_event.wait(interval)
        _wake_event.clear()


def start() -> bool:
    global _poll_thread
    config = _configuration()
    if not config["repository"]:
        get_status()
        return False
    with _worker_lock:
        if _poll_thread and _poll_thread.is_alive():
            return True
        _stop_event.clear()
        _wake_event.clear()
        _poll_thread = threading.Thread(
            target=_poll_loop, name="amber-update-poller", daemon=True,
        )
        _poll_thread.start()
    logger.info(
        "Updater started repository=%s channel=%s interval=%ss",
        config["repository"], config["channel"], config["poll_seconds"],
    )
    return True


def request_check() -> bool:
    if not _configuration()["repository"]:
        get_status()
        return False
    start()
    _wake_event.set()
    return True


def _download_file(
    url: str,
    destination: Path,
    expected_size: int,
    source: str,
    enforce_minimum_rate: bool = True,
) -> bool:
    host = urlsplit(url).hostname or ""
    started = time.monotonic()
    downloaded = 0
    try:
        if not _is_safe_https_url(url):
            raise ValueError("下载地址不安全")
        logger.info(
            "Update download connection started source=%s host=%s timeout=%ss expected_bytes=%s",
            source,
            host,
            DOWNLOAD_SOCKET_TIMEOUT_SECONDS,
            expected_size,
        )
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(
            request,
            timeout=DOWNLOAD_SOCKET_TIMEOUT_SECONDS,
            context=http_client.get_ssl_context(),
        ) as response:  # nosec B310 - HTTPS plus trusted digest
            if not _is_allowed_feed_response(response.geturl(), url):
                raise ValueError("下载重定向目标不安全")
            content_length = int(response.headers.get("Content-Length", 0) or 0)
            if content_length > MAX_INSTALLER_SIZE:
                raise ValueError("安装包超过大小限制")
            logger.info(
                "Update download connected source=%s host=%s final_host=%s content_bytes=%s elapsed=%.2fs",
                source,
                host,
                urlsplit(response.geturl()).hostname or "",
                content_length or expected_size,
                time.monotonic() - started,
            )
            rate_window_started = time.monotonic()
            rate_window_downloaded = 0
            last_progress = -1
            with destination.open("wb") as output:
                while True:
                    chunk = response.read(DOWNLOAD_CHUNK_SIZE)
                    if not chunk:
                        break
                    downloaded += len(chunk)
                    if downloaded > MAX_INSTALLER_SIZE:
                        raise ValueError("安装包超过大小限制")
                    output.write(chunk)
                    now = time.monotonic()
                    rate_window_elapsed = now - rate_window_started
                    if enforce_minimum_rate and rate_window_elapsed >= DOWNLOAD_RATE_WINDOW_SECONDS:
                        window_bytes = downloaded - rate_window_downloaded
                        bytes_per_second = window_bytes / rate_window_elapsed
                        if bytes_per_second < DOWNLOAD_MIN_MIRROR_RATE_BYTES_PER_SECOND:
                            raise TimeoutError(
                                "下载速度持续过低: "
                                f"{bytes_per_second / 1024:.1f} KB/s"
                            )
                        rate_window_started = now
                        rate_window_downloaded = downloaded
                    progress = min(90, 5 + int(downloaded / expected_size * 85))
                    if progress != last_progress:
                        _set_state(
                            stage="downloading", message="正在下载安装包",
                            progress=progress, downloaded=downloaded,
                            total=expected_size, source="",
                        )
                        last_progress = progress
        if downloaded != expected_size:
            raise ValueError(f"下载大小不匹配: {downloaded}/{expected_size}")
        logger.info(
            "Update download completed source=%s host=%s bytes=%s elapsed=%.2fs",
            source,
            host,
            downloaded,
            time.monotonic() - started,
        )
        return True
    except Exception as error:
        logger.warning(
            "Update download failed source=%s host=%s elapsed=%.2fs downloaded_bytes=%s "
            "expected_bytes=%s error_type=%s error=%s",
            source,
            host,
            time.monotonic() - started,
            downloaded,
            expected_size,
            type(error).__name__,
            error,
        )
        destination.unlink(missing_ok=True)
        return False


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _download_worker(latest: dict[str, Any], config: dict[str, Any]) -> None:
    installer = latest["installer"]
    update_dir = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Amber" / "updates"
    update_dir.mkdir(parents=True, exist_ok=True)
    final_path = update_dir / installer["name"]
    partial_path = final_path.with_suffix(final_path.suffix + ".part")
    partial_path.unlink(missing_ok=True)

    try:
        if final_path.is_file():
            _set_state(
                stage="verifying", message="正在校验已下载的安装包", error="",
                progress=94, downloaded=installer["size"], total=installer["size"],
                source="", installer_path="", package_version=latest["version"],
            )
            if (
                final_path.stat().st_size == installer["size"]
                and _sha256(final_path).casefold() == installer["sha256"].casefold()
            ):
                _set_state(
                    stage="ready", message=f"版本 {latest['version']} 已准备安装",
                    progress=100, downloaded=installer["size"], total=installer["size"],
                    installer_path=str(final_path), package_version=latest["version"],
                    error="",
                )
                logger.info(
                    "Cached update verified version=%s path=%s",
                    latest["version"],
                    final_path,
                )
                _notify_ready()
                return
            final_path.unlink(missing_ok=True)

        _set_state(
            stage="downloading", message="正在准备下载", error="",
            progress=5, downloaded=0, total=installer["size"], source="",
            installer_path="", package_version=latest["version"],
        )
        downloaded = False
        candidates = _download_candidates(installer, config["mirrors"])
        for index, (candidate, source) in enumerate(candidates):
            if _download_file(
                candidate,
                partial_path,
                installer["size"],
                source,
                enforce_minimum_rate=index < len(candidates) - 1,
            ):
                downloaded = True
                break
        if not downloaded:
            raise RuntimeError("全部下载源均失败")

        _set_state(stage="verifying", message="正在校验安装包", progress=94)
        if _sha256(partial_path).casefold() != installer["sha256"].casefold():
            raise RuntimeError("安装包 SHA-256 校验失败")
        os.replace(partial_path, final_path)
        for old in update_dir.glob("Amber-Setup-*.exe"):
            if old != final_path:
                old.unlink(missing_ok=True)
        _set_state(
            stage="ready", message=f"版本 {latest['version']} 已准备安装",
            progress=100, downloaded=installer["size"], total=installer["size"],
            installer_path=str(final_path), package_version=latest["version"],
            error="",
        )
        logger.info("Update download verified version=%s path=%s", latest["version"], final_path)
        _notify_ready()
    except Exception as error:
        partial_path.unlink(missing_ok=True)
        _set_state(
            stage="error", message="更新下载失败", error=str(error), progress=0,
            installer_path="", package_version=latest["version"],
        )
        logger.error("Update download failed: %s", error)


def start_download() -> bool:
    global _download_thread
    config = _configuration()
    with _state_lock:
        latest = deepcopy(_state.get("latest"))
        available = bool(_state.get("update_available"))
        stage = _state.get("stage")
    if not config["repository"] or not latest or not available:
        return False
    if stage in {"downloading", "verifying", "ready", "installing"}:
        return False
    with _worker_lock:
        if _download_thread and _download_thread.is_alive():
            return False
        _set_state(
            stage="downloading", message="正在准备下载", error="", progress=0,
            downloaded=0, total=latest["installer"]["size"], source="",
            installer_path="", package_version=latest["version"],
        )
        _download_thread = threading.Thread(
            target=_download_worker,
            args=(latest, config),
            name="amber-update-download",
            daemon=True,
        )
        _download_thread.start()
    return True


def _installed_copy() -> bool:
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return False
    try:
        import winreg

        key_path = (
            "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\"
            "{0D785DE8-6541-4BC7-A0FC-34B69D8B50A8}_is1"
        )
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            install_location = str(winreg.QueryValueEx(key, "InstallLocation")[0])
        return os.path.normcase(os.path.realpath(install_location)) == os.path.normcase(
            os.path.realpath(str(Path(sys.executable).parent))
        )
    except (ImportError, OSError):
        return False


def _installer_helper_script() -> str:
    return r"""
$ErrorActionPreference = 'Stop'
$parentPid = [int]$env:AMBER_UPDATE_PARENT_PID
$installer = $env:AMBER_UPDATE_INSTALLER
$installerLog = $env:AMBER_UPDATE_INSTALLER_LOG
$helperLog = $env:AMBER_UPDATE_HELPER_LOG
try {
    $parent = Get-Process -Id $parentPid -ErrorAction SilentlyContinue
    if ($null -ne $parent -and -not $parent.WaitForExit(60000)) {
        throw "Amber process $parentPid did not exit within 60 seconds"
    }
    # Keep the PowerShell helper hidden, but let Inno show its real install progress.
    $arguments = @(
        '/SILENT', '/SUPPRESSMSGBOXES', '/NORESTART',
        '/CLOSEAPPLICATIONS', '/UPDATE=1', ('/LOG="' + $installerLog + '"')
    )
    Remove-Item Env:AMBER_UPDATE_PARENT_PID, Env:AMBER_UPDATE_INSTALLER,
        Env:AMBER_UPDATE_INSTALLER_LOG, Env:AMBER_UPDATE_HELPER_LOG
    $child = Start-Process -FilePath $installer -ArgumentList $arguments `
        -WorkingDirectory (Split-Path -Parent $installer) -PassThru
    Add-Content -LiteralPath $helperLog -Value (
        (Get-Date -Format o) + " installer_pid=" + $child.Id
    )
} catch {
    Add-Content -LiteralPath $helperLog -Value (
        (Get-Date -Format o) + " error=" + $_.Exception.Message
    )
    exit 1
}
"""


def launch_installer() -> tuple[bool, str]:
    with _state_lock:
        path = Path(str(_state.get("installer_path", "")))
        latest = deepcopy(_state.get("latest"))
        stage = _state.get("stage")
        package_version = str(_state.get("package_version", ""))
    if stage != "ready" or not latest:
        return False, "更新安装包尚未准备完成"
    if package_version != latest["version"] or not path.is_file():
        _set_state(
            stage="error", message="安装包状态无效", error="安装包版本或文件不匹配",
            progress=0, installer_path="",
        )
        return False, "更新安装包尚未准备完成"
    if not _installed_copy():
        return False, "自动安装仅支持通过 Amber 安装器安装的版本"
    installer = latest["installer"]
    if path.stat().st_size != installer["size"] or _sha256(path) != installer["sha256"]:
        path.unlink(missing_ok=True)
        _set_state(
            stage="error", message="安装包校验失败", error="安装前复验失败",
            progress=0, installer_path="",
        )
        return False, "安装包校验失败，请重新下载"
    try:
        log_directory = app_logging.get_log_directory()
        log_directory.mkdir(parents=True, exist_ok=True)
        installer_log = log_directory / "update-installer.log"
        helper_log = log_directory / "update-installer-helper.log"
        helper_environment = os.environ.copy()
        helper_environment.update({
            "AMBER_UPDATE_PARENT_PID": str(os.getpid()),
            "AMBER_UPDATE_INSTALLER": str(path),
            "AMBER_UPDATE_INSTALLER_LOG": str(installer_log),
            "AMBER_UPDATE_HELPER_LOG": str(helper_log),
        })
        encoded_script = base64.b64encode(
            _installer_helper_script().encode("utf-16le")
        ).decode("ascii")
        system_root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
        powershell = (
            system_root / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
        )
        creationflags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
        process = subprocess.Popen(
            [
                str(powershell), "-NoLogo", "-NoProfile", "-NonInteractive",
                "-WindowStyle", "Hidden", "-EncodedCommand", encoded_script,
            ],
            cwd=str(path.parent),
            env=helper_environment,
            close_fds=True,
            creationflags=creationflags,
        )
        _set_state(stage="installing", message="正在打开安装进度", progress=100)
        logger.info(
            "Update installer helper launched version=%s helper_pid=%s parent_pid=%s "
            "path=%s installer_log=%s",
            latest["version"],
            process.pid,
            os.getpid(),
            path,
            installer_log,
        )
        return True, "更新安装程序已启动"
    except OSError as error:
        _set_state(stage="error", message="无法启动更新安装程序", error=str(error))
        return False, str(error)


def stop() -> None:
    global _poll_thread
    _stop_event.set()
    _wake_event.set()
    with _feed_probe_lock:
        for _worker, abandoned in _active_feed_mirror_probes.values():
            abandoned.set()
    thread = _poll_thread
    if thread and thread is not threading.current_thread():
        thread.join(timeout=3)
    _poll_thread = None


def _reset_for_tests() -> None:
    global _latest_feed, _last_logged_message_id, _download_thread
    global _last_logged_update_version, _last_logged_check_error, _configuration_cache
    global _available_callback, _ready_callback
    stop()
    _latest_feed = None
    _last_logged_message_id = ""
    _last_logged_update_version = ""
    _last_logged_check_error = ""
    _configuration_cache = None
    _available_callback = None
    _ready_callback = None
    _download_thread = None
    with _state_lock:
        _state.clear()
        _state.update(
            configured=False, stage="disabled", message="未配置更新源",
            error="", check_error="", current_version="unknown", repository="",
            channel=DEFAULT_CHANNEL, feed_url="", last_checked_at="",
            update_available=False, latest=None, broadcast=None, progress=0,
            downloaded=0, total=0, source="", installer_path="", package_version="",
        )
