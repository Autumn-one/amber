"""Mirror-backed remote endpoint configuration for Amber telemetry."""
from __future__ import annotations

import ipaddress
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Optional, Sequence
from urllib.parse import urlsplit

from . import app_logging, http_client
from .telemetry_registry import (
    REGISTRY_ASSET_NAME,
    normalise_app_id,
    normalise_repositories,
    release_tag,
)


CONFIG_SCHEMA = 1
REGISTRY_CONFIG_SCHEMA = 2
CACHE_SCHEMA = 1
CONFIG_REFRESH_SECONDS = 300.0
CONFIG_RETRY_SECONDS = 60.0
CONFIG_TIMEOUT_SECONDS = 2.5
ERROR_LOG_INTERVAL_SECONDS = 300.0
MAX_CONFIG_BYTES = 16 * 1024
DEFAULT_CONFIG_MIRRORS = ("https://gh-proxy.com/",)

logger = app_logging.get_logger("telemetry.config")

_REPOSITORY_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_CHANNEL_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")
_FINGERPRINT_RE = re.compile(r"^[0-9a-f]{64}$")
_TOKEN_RE = re.compile(r"^[\x21-\x7e]{1,4096}$")

ConfigFetcher = Callable[[str, float], dict[str, Any]]
MonotonicClock = Callable[[], float]
RepositoryProber = Callable[[str, float], str]


@dataclass(frozen=True)
class TelemetryEndpoint:
    enabled: bool
    service_url: str = ""
    ingest_token: str = ""
    tls_sha256: str = ""
    revision: str = ""
    app_id: str = ""
    channel: str = ""
    generation: int = 0

    @property
    def label(self) -> str:
        if not self.enabled:
            return "disabled"
        return urlsplit(self.service_url).netloc


@dataclass(frozen=True)
class TelemetryRepositorySource:
    repository: str
    canonical_url: str
    candidates: tuple[str, ...]


@dataclass(frozen=True)
class TelemetryConfigSource:
    canonical_url: str
    candidates: tuple[str, ...]
    repositories: tuple[TelemetryRepositorySource, ...] = ()
    expected_app_id: str = ""
    expected_channel: str = ""


class TelemetryConfigFetchError(RuntimeError):
    def __init__(self, kind: str, message: str, status: int = 0) -> None:
        super().__init__(message)
        self.kind = kind
        self.status = status


DISABLED_ENDPOINT = TelemetryEndpoint(enabled=False)


def _is_loopback_host(hostname: str) -> bool:
    host = hostname.rstrip(".").casefold()
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _normalise_service_url(value: Any) -> tuple[str, bool]:
    url = str(value or "").strip().rstrip("/")
    if not url or len(url) > 2048:
        raise ValueError("telemetry service_url is missing or too long")
    try:
        parsed = urlsplit(url)
        port = parsed.port
    except ValueError as error:
        raise ValueError("telemetry service_url has an invalid port") from error
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or parsed.path not in ("", "/")
        or (port is not None and not 1 <= port <= 65535)
    ):
        raise ValueError("telemetry service_url must be an HTTP(S) origin")

    loopback = _is_loopback_host(parsed.hostname)
    if parsed.scheme != "https" and not loopback:
        raise ValueError("public telemetry service_url must use HTTPS")
    return url, loopback


def _normalise_fingerprint(value: Any) -> str:
    fingerprint = str(value or "").strip().lower().replace(":", "").replace(" ", "")
    if fingerprint and not _FINGERPRINT_RE.fullmatch(fingerprint):
        raise ValueError("telemetry tls_sha256 must be a SHA-256 fingerprint")
    return fingerprint


def parse_remote_config(
    payload: Any,
    expected_app_id: str = "",
    expected_channel: str = "",
    minimum_generation: int = 0,
) -> TelemetryEndpoint:
    if not isinstance(payload, dict) or payload.get("schema") not in (
        CONFIG_SCHEMA,
        REGISTRY_CONFIG_SCHEMA,
    ):
        raise ValueError("unsupported telemetry configuration schema")
    schema = int(payload["schema"])
    if any(payload.get(key) for key in ("admin_token", "management_token")):
        raise ValueError("telemetry configuration must not contain an admin token")
    if not isinstance(payload.get("enabled"), bool):
        raise ValueError("telemetry enabled must be a boolean")

    app_id = ""
    channel = ""
    generation = 0
    if schema == REGISTRY_CONFIG_SCHEMA:
        app_id = normalise_app_id(payload.get("app_id"))
        channel = str(payload.get("channel", "")).strip().lower()
        if not _CHANNEL_RE.fullmatch(channel):
            raise ValueError("telemetry registry channel is invalid")
        generation_value = payload.get("generation")
        if (
            isinstance(generation_value, bool)
            or not isinstance(generation_value, int)
            or generation_value < 1
        ):
            raise ValueError("telemetry registry generation must be a positive integer")
        generation = generation_value
        if expected_app_id and app_id != expected_app_id:
            raise ValueError("telemetry registry app_id does not match this application")
        if expected_channel and channel != expected_channel:
            raise ValueError("telemetry registry channel does not match this build")
        if generation < minimum_generation:
            raise ValueError("telemetry registry configuration rollback rejected")
    elif expected_app_id or expected_channel:
        raise ValueError("central telemetry registry requires schema 2")

    revision = str(payload.get("revision", "")).strip()
    if len(revision) > 128:
        raise ValueError("telemetry revision is too long")
    if not payload["enabled"]:
        return TelemetryEndpoint(
            enabled=False,
            revision=revision,
            app_id=app_id,
            channel=channel,
            generation=generation,
        )

    service_url, loopback = _normalise_service_url(payload.get("service_url"))
    ingest_token = str(payload.get("ingest_token", "")).strip()
    if ingest_token and not _TOKEN_RE.fullmatch(ingest_token):
        raise ValueError("telemetry ingest_token contains unsupported characters")
    if not loopback and not ingest_token:
        raise ValueError("public telemetry configuration requires an ingest_token")

    tls_sha256 = _normalise_fingerprint(payload.get("tls_sha256"))
    if tls_sha256 and not service_url.lower().startswith("https://"):
        raise ValueError("telemetry tls_sha256 requires HTTPS")
    return TelemetryEndpoint(
        enabled=True,
        service_url=service_url,
        ingest_token=ingest_token,
        tls_sha256=tls_sha256,
        revision=revision,
        app_id=app_id,
        channel=channel,
        generation=generation,
    )


def _normalise_config_url(value: Any) -> str:
    url = str(value or "").strip()
    if not url or len(url) > 4096:
        raise ValueError("telemetry config URL is missing or too long")
    try:
        parsed = urlsplit(url)
        port = parsed.port
    except ValueError as error:
        raise ValueError("telemetry config URL has an invalid port") from error
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.fragment
        or (port is not None and not 1 <= port <= 65535)
    ):
        raise ValueError("telemetry config URL is invalid")
    if parsed.scheme != "https" and not _is_loopback_host(parsed.hostname):
        raise ValueError("remote telemetry config must use HTTPS")
    return url


def _normalise_repository(value: Any) -> str:
    repository = str(value or "").strip().strip("/")
    if not _REPOSITORY_RE.fullmatch(repository) or ".." in repository:
        return ""
    return repository


def _normalise_channel(value: Any) -> str:
    channel = str(value or "beta").strip().lower()
    return channel if _CHANNEL_RE.fullmatch(channel) else "beta"


def _normalise_mirror(value: Any) -> str:
    mirror = str(value or "").strip()
    if not mirror:
        return ""
    try:
        parsed = urlsplit(mirror)
        port = parsed.port
    except ValueError:
        return ""
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or port not in (None, 443)
    ):
        return ""
    return mirror.rstrip("/") + "/"


def _normalise_mirrors(values: Any) -> tuple[str, ...]:
    if isinstance(values, str):
        values = re.split(r"[;,\r\n]+", values)
    if not isinstance(values, Sequence):
        return ()
    mirrors: list[str] = []
    for value in values:
        mirror = _normalise_mirror(value)
        if mirror and mirror not in mirrors:
            mirrors.append(mirror)
    return tuple(mirrors)


def build_config_source(
    release_info: Optional[Mapping[str, Any]] = None,
    environment: Optional[Mapping[str, str]] = None,
    config_url: Optional[str] = None,
    mirrors: Any = None,
) -> Optional[TelemetryConfigSource]:
    environment = os.environ if environment is None else environment
    release_info = {} if release_info is None else release_info
    explicit_url = str(
        config_url or environment.get("AMBER_TELEMETRY_CONFIG_URL", "")
    ).strip()

    if explicit_url:
        canonical_url = _normalise_config_url(explicit_url)
        explicit_mirrors = _normalise_mirrors(
            mirrors
            if mirrors is not None
            else environment.get("AMBER_TELEMETRY_CONFIG_MIRRORS", "")
        )
        candidates = tuple(
            _normalise_config_url(prefix + canonical_url) for prefix in explicit_mirrors
        ) or (canonical_url,)
        repository_source = TelemetryRepositorySource("", canonical_url, candidates)
        return TelemetryConfigSource(
            canonical_url,
            candidates,
            repositories=(repository_source,),
        )

    registry_values = release_info.get("telemetry_registry_repositories")
    registry_app_value = release_info.get("telemetry_app_id")
    if registry_values or registry_app_value:
        try:
            repositories = normalise_repositories(registry_values)
            app_id = normalise_app_id(registry_app_value)
        except ValueError:
            return None
        channel = _normalise_channel(release_info.get("update_channel"))
        configured_mirrors = _normalise_mirrors(
            mirrors if mirrors is not None else release_info.get("update_mirrors")
        )
        if not configured_mirrors:
            configured_mirrors = DEFAULT_CONFIG_MIRRORS

        repository_sources: list[TelemetryRepositorySource] = []
        all_candidates: list[str] = []
        tag = release_tag(app_id, channel)
        for repository in repositories:
            canonical_url = _normalise_config_url(
                f"https://github.com/{repository}/releases/download/"
                f"{tag}/{REGISTRY_ASSET_NAME}"
            )
            candidates = tuple(
                _normalise_config_url(prefix + canonical_url)
                for prefix in configured_mirrors
            )
            repository_sources.append(
                TelemetryRepositorySource(repository, canonical_url, candidates)
            )
            all_candidates.extend(candidates)
        return TelemetryConfigSource(
            repository_sources[0].canonical_url,
            tuple(all_candidates),
            repositories=tuple(repository_sources),
            expected_app_id=app_id,
            expected_channel=channel,
        )

    return None


def _http_failure_kind(status: int) -> str:
    if status in (404, 410):
        return "not_found"
    if status in (408, 425, 429) or status >= 500:
        return "transient"
    if status in (401, 403):
        return "access_denied"
    return "http_error"


def _fetch_failure_kind(error: Exception) -> str:
    if isinstance(error, TelemetryConfigFetchError):
        return error.kind
    if isinstance(error, urllib.error.HTTPError):
        return _http_failure_kind(int(error.code))
    if isinstance(error, (urllib.error.URLError, TimeoutError, OSError)):
        return "network"
    if isinstance(error, (ValueError, UnicodeDecodeError, json.JSONDecodeError)):
        return "integrity"
    return "unknown"


def fetch_remote_config(url: str, timeout_seconds: float) -> dict[str, Any]:
    request_url = _normalise_config_url(url)
    request = urllib.request.Request(
        request_url,
        headers={
            "Accept": "application/json",
            "Cache-Control": "no-cache",
            "User-Agent": "Amber-Telemetry-Config/1",
        },
    )
    kwargs: dict[str, Any] = {"timeout": timeout_seconds}
    if request_url.lower().startswith("https://"):
        kwargs["context"] = http_client.get_ssl_context()
    try:
        with urllib.request.urlopen(request, **kwargs) as response:
            _normalise_config_url(response.geturl())
            status = int(getattr(response, "status", response.getcode()))
            if status < 200 or status >= 300:
                raise TelemetryConfigFetchError(
                    _http_failure_kind(status),
                    f"telemetry config returned HTTP {status}",
                    status,
                )
            content = response.read(MAX_CONFIG_BYTES + 1)
    except urllib.error.HTTPError as error:
        status = int(error.code)
        raise TelemetryConfigFetchError(
            _http_failure_kind(status),
            f"telemetry config returned HTTP {status}",
            status,
        ) from error
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise TelemetryConfigFetchError(
            "network",
            f"telemetry config network failure: {error}",
        ) from error
    if len(content) > MAX_CONFIG_BYTES:
        raise ValueError("telemetry configuration exceeds the size limit")
    try:
        payload = json.loads(content.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("telemetry configuration is not valid UTF-8 JSON") from error
    if not isinstance(payload, dict):
        raise ValueError("telemetry configuration must be a JSON object")
    return payload


def probe_public_repository(repository: str, timeout_seconds: float) -> str:
    repository = _normalise_repository(repository)
    if not repository:
        return "unknown"

    def probe(url: str, accept: str, user_agent: str) -> int:
        request = urllib.request.Request(
            url,
            headers={"Accept": accept, "User-Agent": user_agent},
        )
        try:
            with urllib.request.urlopen(
                request,
                timeout=timeout_seconds,
                context=http_client.get_ssl_context(),
            ) as response:
                status = int(getattr(response, "status", response.getcode()))
                response.read(1)
            return status
        except urllib.error.HTTPError as error:
            return int(error.code)
        except (urllib.error.URLError, TimeoutError, OSError):
            return 0

    api_status = probe(
        f"https://api.github.com/repos/{repository}",
        "application/vnd.github+json",
        "Amber-Telemetry-Repository-Probe/1",
    )
    if 200 <= api_status < 300:
        return "available"
    if api_status in (404, 410):
        return "unavailable"

    page_status = probe(
        f"https://github.com/{repository}",
        "text/html",
        "Mozilla/5.0 Amber-Telemetry-Repository-Probe/1",
    )
    if 200 <= page_status < 300:
        return "available"
    if page_status in (404, 410):
        return "unavailable"
    return "unknown"


class TelemetryConfigResolver:
    def __init__(
        self,
        state_directory: Path,
        release_info: Optional[Mapping[str, Any]] = None,
        config_url: Optional[str] = None,
        mirrors: Any = None,
        refresh_seconds: float = CONFIG_REFRESH_SECONDS,
        retry_seconds: float = CONFIG_RETRY_SECONDS,
        timeout_seconds: float = CONFIG_TIMEOUT_SECONDS,
        fetcher: ConfigFetcher = fetch_remote_config,
        repository_prober: RepositoryProber = probe_public_repository,
        monotonic_clock: MonotonicClock = time.monotonic,
        environment: Optional[Mapping[str, str]] = None,
    ) -> None:
        environment = os.environ if environment is None else environment
        self.cache_path = Path(state_directory) / "telemetry-endpoint-cache.json"
        self.source = build_config_source(
            release_info=release_info,
            environment=environment,
            config_url=config_url,
            mirrors=mirrors,
        )
        self.config_url = self.source.canonical_url if self.source else ""
        self.refresh_seconds = max(float(refresh_seconds), 30.0)
        self.retry_seconds = max(float(retry_seconds), 10.0)
        self.timeout_seconds = min(max(float(timeout_seconds), 0.2), 10.0)
        self._fetcher = fetcher
        self._repository_prober = repository_prober
        self._monotonic_clock = monotonic_clock
        self._lock = threading.Lock()
        self._endpoint: Optional[TelemetryEndpoint] = None
        self._cache_loaded = False
        self._next_refresh = 0.0
        self._last_error = ""
        self._last_error_logged_at = float("-inf")
        self._last_identity: Optional[tuple[Any, ...]] = None
        self._fixed_endpoint = self._endpoint_from_environment(environment)

    @staticmethod
    def _endpoint_from_environment(
        environment: Mapping[str, str],
    ) -> Optional[TelemetryEndpoint]:
        service_url = str(environment.get("AMBER_TELEMETRY_URL", "")).strip()
        if not service_url:
            return None
        return parse_remote_config(
            {
                "schema": CONFIG_SCHEMA,
                "enabled": True,
                "service_url": service_url,
                "ingest_token": environment.get("AMBER_TELEMETRY_TOKEN", ""),
                "tls_sha256": environment.get("AMBER_TELEMETRY_TLS_SHA256", ""),
                "revision": "environment",
            }
        )

    def _load_cache(self) -> Optional[TelemetryEndpoint]:
        if not self.config_url:
            return None
        try:
            content = self.cache_path.read_bytes()
            if len(content) > MAX_CONFIG_BYTES * 2:
                raise ValueError("cache exceeds the size limit")
            cached = json.loads(content.decode("utf-8-sig"))
            if (
                not isinstance(cached, dict)
                or cached.get("cache_schema") != CACHE_SCHEMA
                or cached.get("source_url") != self.config_url
            ):
                raise ValueError("cache metadata does not match")
            return self._parse_payload(cached.get("config"))
        except FileNotFoundError:
            return None
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as error:
            logger.warning("Ignoring invalid telemetry endpoint cache: %s", error)
            return None

    def _write_cache(self, payload: dict[str, Any], repository: str = "") -> None:
        if not self.config_url:
            return
        cached = {
            "cache_schema": CACHE_SCHEMA,
            "source_url": self.config_url,
            "source_repository": repository,
            "config": payload,
        }
        temp_path = self.cache_path.with_suffix(".tmp")
        try:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            with temp_path.open("w", encoding="utf-8", newline="\n") as cache_file:
                cache_file.write(json.dumps(cached, ensure_ascii=True, indent=2) + "\n")
                cache_file.flush()
                os.fsync(cache_file.fileno())
            if os.name != "nt":
                os.chmod(temp_path, 0o600)
            os.replace(temp_path, self.cache_path)
        except OSError:
            logger.exception("Failed to persist telemetry endpoint cache")
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass

    def _record_endpoint(self, endpoint: TelemetryEndpoint, source: str) -> None:
        identity = (
            endpoint.enabled,
            endpoint.service_url,
            endpoint.ingest_token,
            endpoint.tls_sha256,
            endpoint.revision,
            endpoint.app_id,
            endpoint.channel,
            endpoint.generation,
        )
        if identity != self._last_identity:
            logger.info(
                "Telemetry endpoint selected source=%s enabled=%s endpoint=%s "
                "revision=%s generation=%s",
                source,
                endpoint.enabled,
                endpoint.label,
                endpoint.revision or "unspecified",
                endpoint.generation,
            )
            self._last_identity = identity

    @staticmethod
    def _source_label(url: str) -> str:
        return urlsplit(url).netloc or "configured-mirror"

    def _parse_payload(self, payload: Any) -> TelemetryEndpoint:
        minimum_generation = self._endpoint.generation if self._endpoint else 0
        return parse_remote_config(
            payload,
            expected_app_id=self.source.expected_app_id if self.source else "",
            expected_channel=self.source.expected_channel if self.source else "",
            minimum_generation=minimum_generation,
        )

    def resolve(self, force: bool = False) -> TelemetryEndpoint:
        with self._lock:
            if self._fixed_endpoint is not None:
                self._record_endpoint(self._fixed_endpoint, "environment")
                return self._fixed_endpoint

            now = self._monotonic_clock()
            if self._endpoint is not None and not force and now < self._next_refresh:
                return self._endpoint
            if self.source is None:
                self._next_refresh = now + self.refresh_seconds
                return DISABLED_ENDPOINT

            if not self._cache_loaded:
                self._cache_loaded = True
                cached_endpoint = self._load_cache()
                if cached_endpoint is not None:
                    self._endpoint = cached_endpoint
                    self._record_endpoint(cached_endpoint, "cache")

            errors: list[str] = []
            repository_sources = self.source.repositories or (
                TelemetryRepositorySource(
                    "",
                    self.source.canonical_url,
                    self.source.candidates,
                ),
            )
            for repository_source in repository_sources:
                failure_kinds: list[str] = []
                for candidate in repository_source.candidates:
                    try:
                        payload = self._fetcher(candidate, self.timeout_seconds)
                        endpoint = self._parse_payload(payload)
                    except Exception as error:
                        kind = _fetch_failure_kind(error)
                        failure_kinds.append(kind)
                        detail = str(error) or error.__class__.__name__
                        label = repository_source.repository or self._source_label(candidate)
                        errors.append(
                            f"{label} via {self._source_label(candidate)} "
                            f"[{kind}]: {detail[:140]}"
                        )
                        continue

                    self._endpoint = endpoint
                    self._last_error = ""
                    self._next_refresh = now + self.refresh_seconds
                    self._write_cache(payload, repository_source.repository)
                    source_label = self._source_label(candidate)
                    if repository_source.repository:
                        source_label = f"{repository_source.repository} via {source_label}"
                    self._record_endpoint(endpoint, source_label)
                    return endpoint

                if (
                    repository_source.repository
                    and failure_kinds
                    and all(kind == "not_found" for kind in failure_kinds)
                ):
                    repository_status = self._repository_prober(
                        repository_source.repository,
                        self.timeout_seconds,
                    )
                    if repository_status == "unavailable":
                        classification = "repository_not_publicly_available"
                    elif repository_status == "available":
                        classification = "release_asset_missing_or_mirror_stale"
                    else:
                        classification = "repository_status_unconfirmed"
                    errors.append(
                        f"{repository_source.repository} [{classification}]"
                    )

            message = "; ".join(errors) or "no telemetry configuration mirrors"
            if (
                not self._last_error
                or (
                    message != self._last_error
                    and now - self._last_error_logged_at >= ERROR_LOG_INTERVAL_SECONDS
                )
            ):
                logger.warning(
                    "Telemetry config refresh failed; using last valid config: %s",
                    message,
                )
                self._last_error = message
                self._last_error_logged_at = now
            self._next_refresh = now + self.retry_seconds
            return self._endpoint or DISABLED_ENDPOINT
