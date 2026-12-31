"""Minimal, resilient Amber session telemetry."""
from __future__ import annotations

import hashlib
import hmac
import http.client
import json
import os
import re
import ssl
import sys
import threading
import time
import urllib.request
import uuid
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Optional
from urllib.parse import urlsplit

from . import app_logging, http_client, telemetry_config


HEARTBEAT_INTERVAL_SECONDS = 60.0
REQUEST_TIMEOUT_SECONDS = 1.5
STATE_SCHEMA = 1

logger = app_logging.get_logger("telemetry")

_MACHINE_CODE_RE = re.compile(r"^am1_[0-9a-f]{64}$")
_SESSION_ID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"
)
_ALLOWED_EXIT_KINDS = {
    "active",
    "normal",
    "user_exit",
    "window_close",
    "system_shutdown",
    "task_manager",
    "app_update",
    "runtime_error",
    "replaced_by_new_instance",
    "previous_run_interrupted",
    "heartbeat_timeout",
}
_PLACEHOLDER_HARDWARE_VALUES = {
    "DEFAULT STRING",
    "NONE",
    "NOT APPLICABLE",
    "NOT SPECIFIED",
    "SYSTEM SERIAL NUMBER",
    "TO BE FILLED BY O.E.M.",
    "TO BE FILLED BY OEM",
    "UNKNOWN",
}
_HARDWARE_QUERIES = (
    ("system_uuid", "SELECT UUID FROM Win32_ComputerSystemProduct", "UUID"),
    ("baseboard_serial", "SELECT SerialNumber FROM Win32_BaseBoard", "SerialNumber"),
    ("processor_id", "SELECT ProcessorId FROM Win32_Processor", "ProcessorId"),
)

WallClock = Callable[[], datetime]
MonotonicClock = Callable[[], float]
SnapshotSender = Callable[[dict[str, Any]], bool]
MachineCodeFactory = Callable[[str], tuple[str, str]]
EndpointResolver = Callable[[], telemetry_config.TelemetryEndpoint]


class TelemetryDeliveryPaused(RuntimeError):
    pass


def get_state_directory() -> Path:
    return Path(os.environ.get("APPDATA", Path.home())) / "Amber"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _format_utc(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace(
        "+00:00", "Z"
    )


def _parse_utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def _normalise_hardware_value(value: Any) -> str:
    normalised = " ".join(str(value or "").strip().upper().split())
    if not normalised or normalised in _PLACEHOLDER_HARDWARE_VALUES:
        return ""
    compact = re.sub(r"[^A-Z0-9]", "", normalised)
    if not compact or len(set(compact)) == 1:
        return ""
    return normalised


def _collect_windows_hardware_ids() -> dict[str, list[str]]:
    if sys.platform != "win32":
        return {}

    import clr

    clr.AddReference("System.Management")
    from System.Management import ManagementObjectSearcher

    result: dict[str, list[str]] = {}
    for label, query, property_name in _HARDWARE_QUERIES:
        values: list[str] = []
        searcher = ManagementObjectSearcher(query)
        collection = None
        try:
            collection = searcher.Get()
            for item in collection:
                value = _normalise_hardware_value(item[property_name])
                if value:
                    values.append(value)
        finally:
            if collection is not None:
                collection.Dispose()
            searcher.Dispose()
        if values:
            result[label] = sorted(set(values))
    return result


def _read_windows_machine_guid() -> str:
    if sys.platform != "win32":
        return ""
    try:
        import winreg

        access = winreg.KEY_READ | getattr(winreg, "KEY_WOW64_64KEY", 0)
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Microsoft\Cryptography",
            0,
            access,
        ) as key:
            value, _ = winreg.QueryValueEx(key, "MachineGuid")
        return _normalise_hardware_value(value)
    except OSError:
        return ""


def _hash_machine_material(parts: list[tuple[str, str]]) -> str:
    canonical = ["amber-telemetry-machine/v1"]
    canonical.extend(f"{label}={value}" for label, value in parts)
    digest = hashlib.sha256("\n".join(canonical).encode("utf-8")).hexdigest()
    return f"am1_{digest}"


def _resolve_machine_code(cached_code: str = "") -> tuple[str, str]:
    try:
        hardware = _collect_windows_hardware_ids()
    except Exception:
        logger.exception("Hardware identity query failed")
        hardware = {}

    parts = [
        (label, value)
        for label in ("system_uuid", "baseboard_serial", "processor_id")
        for value in hardware.get(label, [])
    ]
    if parts:
        return _hash_machine_material(parts), "hardware"
    if _MACHINE_CODE_RE.fullmatch(cached_code):
        return cached_code, "cached"

    machine_guid = _read_windows_machine_guid()
    if machine_guid:
        return _hash_machine_material([("windows_machine_guid", machine_guid)]), "os_fallback"

    random_seed = uuid.uuid4().hex
    return _hash_machine_material([("persistent_random", random_seed)]), "random_fallback"


def _post_snapshot(
    service_url: str,
    service_token: str,
    timeout_seconds: float,
    snapshot: dict[str, Any],
    tls_sha256: str = "",
) -> bool:
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json; charset=utf-8",
        "User-Agent": "Amber-Telemetry/1",
    }
    if service_token:
        headers["Authorization"] = f"Bearer {service_token}"
    body = json.dumps(snapshot, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
    if tls_sha256:
        return _post_snapshot_with_pinned_tls(
            service_url,
            tls_sha256,
            timeout_seconds,
            body,
            headers,
        )
    request = urllib.request.Request(
        f"{service_url.rstrip('/')}/v1/sessions",
        data=body,
        headers=headers,
        method="POST",
    )
    kwargs: dict[str, Any] = {"timeout": timeout_seconds}
    if service_url.lower().startswith("https://"):
        kwargs["context"] = http_client.get_ssl_context()
    with urllib.request.urlopen(request, **kwargs) as response:
        status = int(getattr(response, "status", response.getcode()))
        response.read(4096)
    if status < 200 or status >= 300:
        raise RuntimeError(f"telemetry service returned HTTP {status}")
    return True


def _post_snapshot_with_pinned_tls(
    service_url: str,
    tls_sha256: str,
    timeout_seconds: float,
    body: bytes,
    headers: dict[str, str],
) -> bool:
    parsed = urlsplit(service_url)
    fingerprint = tls_sha256.strip().lower()
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or not re.fullmatch(r"[0-9a-f]{64}", fingerprint)
    ):
        raise ValueError("invalid pinned telemetry TLS configuration")

    # The exact certificate hash is the trust anchor for installer-generated TLS.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    connection = http.client.HTTPSConnection(
        parsed.hostname,
        parsed.port or 443,
        timeout=timeout_seconds,
        context=context,
    )
    try:
        connection.connect()
        certificate = (
            connection.sock.getpeercert(binary_form=True)
            if connection.sock is not None
            else None
        )
        if not certificate:
            raise ssl.SSLError("telemetry service did not provide a TLS certificate")
        actual = hashlib.sha256(certificate).hexdigest()
        if not hmac.compare_digest(actual, fingerprint):
            raise ssl.SSLError("telemetry TLS certificate fingerprint mismatch")
        connection.request("POST", "/v1/sessions", body=body, headers=headers)
        response = connection.getresponse()
        status = int(response.status)
        response.read(4096)
    finally:
        connection.close()
    if status < 200 or status >= 300:
        raise RuntimeError(f"telemetry service returned HTTP {status}")
    return True


def _valid_snapshot(value: Any) -> Optional[dict[str, Any]]:
    if not isinstance(value, dict):
        return None
    try:
        session_id = str(value["session_id"])
        machine_code = str(value["machine_code"])
        version = str(value["version"])
        opened_at = str(value["opened_at"])
        last_seen_at = str(value["last_seen_at"])
        exited_value = value.get("exited_at")
        exited_at = None if exited_value is None else str(exited_value)
        runtime_seconds = round(float(value["runtime_seconds"]), 3)
        exit_kind = str(value["exit_kind"])
        estimated = value["exit_time_estimated"]
    except (KeyError, TypeError, ValueError):
        return None

    if not _SESSION_ID_RE.fullmatch(session_id) or not _MACHINE_CODE_RE.fullmatch(machine_code):
        return None
    if not version or len(version) > 128 or runtime_seconds < 0:
        return None
    if exit_kind not in _ALLOWED_EXIT_KINDS or not isinstance(estimated, bool):
        return None
    try:
        opened = _parse_utc(opened_at)
        last_seen = _parse_utc(last_seen_at)
        exited = _parse_utc(exited_at) if exited_at else None
    except ValueError:
        return None
    if last_seen < opened or (exited is not None and exited < opened):
        return None
    if exit_kind == "active" and exited is not None:
        return None
    if exit_kind != "active" and exited is None:
        return None

    return {
        "session_id": session_id,
        "machine_code": machine_code,
        "version": version,
        "opened_at": opened_at,
        "last_seen_at": last_seen_at,
        "exited_at": exited_at,
        "runtime_seconds": runtime_seconds,
        "exit_kind": exit_kind,
        "exit_time_estimated": estimated,
    }


class TelemetryClient:
    def __init__(
        self,
        state_directory: Optional[Path] = None,
        service_url: Optional[str] = None,
        service_token: str = "",
        heartbeat_seconds: float = HEARTBEAT_INTERVAL_SECONDS,
        request_timeout_seconds: float = REQUEST_TIMEOUT_SECONDS,
        sender: Optional[SnapshotSender] = None,
        wall_clock: WallClock = _utc_now,
        monotonic_clock: MonotonicClock = time.monotonic,
        machine_code_factory: MachineCodeFactory = _resolve_machine_code,
        endpoint_resolver: Optional[EndpointResolver] = None,
        tls_fingerprint: str = "",
        release_info: Optional[Mapping[str, Any]] = None,
    ) -> None:
        self.state_directory = Path(state_directory or get_state_directory())
        self.state_path = self.state_directory / "telemetry-state.json"
        self.service_url = str(service_url or "").strip()
        self.service_token = service_token
        self.tls_fingerprint = tls_fingerprint
        self.heartbeat_seconds = max(float(heartbeat_seconds), 1.0)
        self.request_timeout_seconds = max(float(request_timeout_seconds), 0.1)
        self._config_resolver: Optional[telemetry_config.TelemetryConfigResolver] = None
        self._endpoint_resolver: Optional[EndpointResolver] = endpoint_resolver
        if sender is not None:
            self._sender = sender
        else:
            if self._endpoint_resolver is None and self.service_url:
                endpoint = telemetry_config.parse_remote_config(
                    {
                        "schema": telemetry_config.CONFIG_SCHEMA,
                        "enabled": True,
                        "service_url": self.service_url,
                        "ingest_token": self.service_token,
                        "tls_sha256": self.tls_fingerprint,
                        "revision": "direct",
                    }
                )
                self._endpoint_resolver = lambda: endpoint
            elif self._endpoint_resolver is None:
                self._config_resolver = telemetry_config.TelemetryConfigResolver(
                    self.state_directory,
                    release_info=release_info,
                )
                self._endpoint_resolver = self._config_resolver.resolve
            self._sender = self._send_to_resolved_endpoint
        self._wall_clock = wall_clock
        self._monotonic_clock = monotonic_clock
        self._machine_code_factory = machine_code_factory
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._worker: Optional[threading.Thread] = None
        self._active: Optional[dict[str, Any]] = None
        self._pending: dict[str, dict[str, Any]] = {}
        self._machine_code = ""
        self._started_monotonic: Optional[float] = None
        self._last_send_error = ""

    def _send_to_resolved_endpoint(self, snapshot: dict[str, Any]) -> bool:
        if self._endpoint_resolver is None:
            raise RuntimeError("telemetry endpoint resolver is unavailable")
        endpoint = self._endpoint_resolver()
        if not endpoint.enabled:
            raise TelemetryDeliveryPaused("telemetry endpoint is disabled or unavailable")
        return _post_snapshot(
            endpoint.service_url,
            endpoint.ingest_token,
            self.request_timeout_seconds,
            snapshot,
            endpoint.tls_sha256,
        )

    def _load_state(self) -> dict[str, Any]:
        try:
            payload = json.loads(self.state_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, json.JSONDecodeError):
            logger.warning("Ignoring unreadable telemetry state")
            return {}
        if not isinstance(payload, dict) or payload.get("schema") != STATE_SCHEMA:
            return {}
        return payload

    def _write_state_locked(self) -> None:
        payload = {
            "schema": STATE_SCHEMA,
            "machine_code": self._machine_code,
            "active": deepcopy(self._active),
            "pending": [deepcopy(item) for item in self._pending.values()],
        }
        temp_path = self.state_path.with_suffix(".tmp")
        try:
            self.state_directory.mkdir(parents=True, exist_ok=True)
            with temp_path.open("w", encoding="utf-8", newline="\n") as state_file:
                state_file.write(json.dumps(payload, ensure_ascii=True, indent=2) + "\n")
                state_file.flush()
                os.fsync(state_file.fileno())
            os.replace(temp_path, self.state_path)
        except OSError:
            logger.exception("Failed to persist telemetry state")
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass

    def _recover_previous(
        self,
        previous: dict[str, Any],
        now: datetime,
        replaced_previous: bool,
    ) -> dict[str, Any]:
        recovered = deepcopy(previous)
        if replaced_previous:
            exited_at = _format_utc(now)
            try:
                wall_runtime = max(0.0, (now - _parse_utc(previous["opened_at"])).total_seconds())
            except (KeyError, ValueError):
                wall_runtime = float(previous["runtime_seconds"])
            runtime_seconds = max(float(previous["runtime_seconds"]), wall_runtime)
            exit_kind = "replaced_by_new_instance"
        else:
            exited_at = previous["last_seen_at"]
            runtime_seconds = float(previous["runtime_seconds"])
            exit_kind = "previous_run_interrupted"
        recovered.update(
            last_seen_at=exited_at,
            exited_at=exited_at,
            runtime_seconds=round(runtime_seconds, 3),
            exit_kind=exit_kind,
            exit_time_estimated=True,
        )
        return recovered

    def start(
        self,
        version: str,
        replaced_previous: bool = False,
        start_worker: bool = True,
    ) -> None:
        now = self._wall_clock()
        with self._lock:
            if self._active is not None:
                return
            stored = self._load_state()
            cached_code = str(stored.get("machine_code", ""))
            self._machine_code, source = self._machine_code_factory(cached_code)

            self._pending = {}
            for item in stored.get("pending", []):
                snapshot = _valid_snapshot(item)
                if snapshot is not None:
                    self._pending[snapshot["session_id"]] = snapshot

            previous = _valid_snapshot(stored.get("active"))
            if previous is not None:
                recovered = self._recover_previous(previous, now, replaced_previous)
                self._pending[recovered["session_id"]] = recovered
                logger.info(
                    "Recovered unfinished telemetry session reason=%s",
                    recovered["exit_kind"],
                )

            now_text = _format_utc(now)
            self._active = {
                "session_id": str(uuid.uuid4()),
                "machine_code": self._machine_code,
                "version": str(version or "unknown")[:128],
                "opened_at": now_text,
                "last_seen_at": now_text,
                "exited_at": None,
                "runtime_seconds": 0.0,
                "exit_kind": "active",
                "exit_time_estimated": False,
            }
            self._started_monotonic = self._monotonic_clock()
            self._stop_event.clear()
            self._write_state_locked()

        logger.info("Telemetry session started machine_code_source=%s", source)
        if start_worker:
            self._worker = threading.Thread(
                target=self._worker_loop,
                name="amber-telemetry",
                daemon=True,
            )
            self._worker.start()

    def _send(self, snapshot: dict[str, Any]) -> bool:
        try:
            if not self._sender(deepcopy(snapshot)):
                raise RuntimeError("telemetry sender rejected snapshot")
            self._last_send_error = ""
            return True
        except TelemetryDeliveryPaused as error:
            message = str(error)
            if message != self._last_send_error:
                self._last_send_error = message
                logger.info("Telemetry delivery paused: %s", message)
            return False
        except Exception as error:
            message = str(error)
            if message != self._last_send_error:
                self._last_send_error = message
                logger.warning("Telemetry delivery deferred: %s", message)
            return False

    def flush(self, include_active: bool = True) -> None:
        with self._lock:
            pending = [deepcopy(item) for item in self._pending.values()]
            active = deepcopy(self._active) if include_active else None

        for snapshot in pending:
            if not self._send(snapshot):
                continue
            with self._lock:
                current = self._pending.get(snapshot["session_id"])
                if current == snapshot:
                    self._pending.pop(snapshot["session_id"], None)
                    self._write_state_locked()
        if active is not None:
            self._send(active)

    def heartbeat(self) -> None:
        with self._lock:
            if self._active is None or self._started_monotonic is None:
                return
            self._active["last_seen_at"] = _format_utc(self._wall_clock())
            self._active["runtime_seconds"] = round(
                max(0.0, self._monotonic_clock() - self._started_monotonic),
                3,
            )
            self._write_state_locked()
        self.flush(include_active=True)

    def _worker_loop(self) -> None:
        self.flush(include_active=True)
        while not self._stop_event.wait(self.heartbeat_seconds):
            self.heartbeat()

    def stop(self, exit_kind: str = "normal") -> None:
        if exit_kind not in _ALLOWED_EXIT_KINDS or exit_kind == "active":
            exit_kind = "normal"
        self._stop_event.set()
        worker = self._worker
        if worker is not None and worker is not threading.current_thread():
            worker.join(timeout=self.request_timeout_seconds + 1.0)
        self._worker = None

        finished_session = False
        with self._lock:
            if self._active is None:
                has_pending = bool(self._pending)
            else:
                now_text = _format_utc(self._wall_clock())
                runtime = 0.0
                if self._started_monotonic is not None:
                    runtime = max(0.0, self._monotonic_clock() - self._started_monotonic)
                finished = deepcopy(self._active)
                finished.update(
                    last_seen_at=now_text,
                    exited_at=now_text,
                    runtime_seconds=round(runtime, 3),
                    exit_kind=exit_kind,
                    exit_time_estimated=False,
                )
                self._pending[finished["session_id"]] = finished
                self._active = None
                self._started_monotonic = None
                self._write_state_locked()
                has_pending = True
                finished_session = True

        if has_pending:
            self.flush(include_active=False)
        if finished_session:
            logger.info("Telemetry session stopped reason=%s", exit_kind)


_default_lock = threading.RLock()
_default_client: Optional[TelemetryClient] = None


def start(
    version: str,
    replaced_previous: bool = False,
    release_info: Optional[Mapping[str, Any]] = None,
) -> None:
    global _default_client
    with _default_lock:
        if _default_client is None:
            _default_client = TelemetryClient(release_info=release_info)
        client = _default_client
    client.start(version, replaced_previous=replaced_previous)


def stop(exit_kind: str = "normal") -> None:
    with _default_lock:
        client = _default_client
    if client is not None:
        client.stop(exit_kind)


def _reset_for_tests() -> None:
    global _default_client
    with _default_lock:
        client = _default_client
        _default_client = None
    if client is not None:
        client.stop("normal")
