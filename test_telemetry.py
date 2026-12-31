from __future__ import annotations

import hashlib
import json
import ssl
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from helper import telemetry, telemetry_config


MACHINE_CODE = "am1_" + "a" * 64
SNAPSHOT_KEYS = {
    "session_id",
    "machine_code",
    "version",
    "opened_at",
    "last_seen_at",
    "exited_at",
    "runtime_seconds",
    "exit_kind",
    "exit_time_estimated",
}


class ManualClock:
    def __init__(self) -> None:
        self.now = datetime(2026, 8, 28, 0, 0, tzinfo=timezone.utc)
        self.monotonic_value = 100.0

    def wall(self) -> datetime:
        return self.now

    def monotonic(self) -> float:
        return self.monotonic_value

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)
        self.monotonic_value += seconds


def machine_code_factory(_cached: str) -> tuple[str, str]:
    return MACHINE_CODE, "hardware"


class TelemetryTests(unittest.TestCase):
    def test_default_heartbeat_interval_is_one_minute(self) -> None:
        self.assertEqual(telemetry.HEARTBEAT_INTERVAL_SECONDS, 60.0)

    def make_client(self, directory: Path, clock: ManualClock, sent: list[dict], succeed=True):
        def sender(snapshot: dict) -> bool:
            sent.append(snapshot)
            return succeed

        return telemetry.TelemetryClient(
            state_directory=directory,
            sender=sender,
            wall_clock=clock.wall,
            monotonic_clock=clock.monotonic,
            machine_code_factory=machine_code_factory,
        )

    def test_machine_code_uses_only_hashed_board_and_cpu_material(self) -> None:
        hardware = {
            "system_uuid": ["SYSTEM-UUID-123"],
            "baseboard_serial": ["BOARD-SERIAL-456"],
            "processor_id": ["CPU-ID-789"],
        }
        with (
            patch.object(telemetry, "_collect_windows_hardware_ids", return_value=hardware),
            patch.object(telemetry, "_read_windows_machine_guid") as machine_guid,
        ):
            first, source = telemetry._resolve_machine_code()
            second, _ = telemetry._resolve_machine_code()

        self.assertEqual(first, second)
        self.assertEqual(source, "hardware")
        self.assertRegex(first, r"^am1_[0-9a-f]{64}$")
        self.assertFalse(any(raw in first for values in hardware.values() for raw in values))
        machine_guid.assert_not_called()
        self.assertEqual(
            [label for label, _query, _property in telemetry._HARDWARE_QUERIES],
            ["system_uuid", "baseboard_serial", "processor_id"],
        )

    def test_cached_machine_code_is_used_when_hardware_is_temporarily_unavailable(self) -> None:
        with (
            patch.object(telemetry, "_collect_windows_hardware_ids", return_value={}),
            patch.object(telemetry, "_read_windows_machine_guid") as machine_guid,
        ):
            code, source = telemetry._resolve_machine_code(MACHINE_CODE)
        self.assertEqual(code, MACHINE_CODE)
        self.assertEqual(source, "cached")
        machine_guid.assert_not_called()

    def test_resolved_endpoint_is_used_for_each_delivery(self) -> None:
        with tempfile.TemporaryDirectory(prefix="amber-telemetry-") as temp:
            endpoint = telemetry_config.TelemetryEndpoint(
                enabled=True,
                service_url="https://telemetry.example.com:8787",
                ingest_token="write-token",
                tls_sha256="a" * 64,
            )
            with patch.object(telemetry, "_post_snapshot", return_value=True) as post:
                client = telemetry.TelemetryClient(
                    state_directory=Path(temp),
                    endpoint_resolver=lambda: endpoint,
                    machine_code_factory=machine_code_factory,
                )
                client.start("1.0.0", start_worker=False)
                client.flush()

            post.assert_called_once()
            args = post.call_args.args
            self.assertEqual(args[0], endpoint.service_url)
            self.assertEqual(args[1], endpoint.ingest_token)
            self.assertEqual(args[4], endpoint.tls_sha256)

    def test_disabled_endpoint_pauses_without_discarding_finished_session(self) -> None:
        with tempfile.TemporaryDirectory(prefix="amber-telemetry-") as temp:
            directory = Path(temp)
            client = telemetry.TelemetryClient(
                state_directory=directory,
                endpoint_resolver=lambda: telemetry_config.DISABLED_ENDPOINT,
                machine_code_factory=machine_code_factory,
            )
            client.start("1.0.0", start_worker=False)
            with self.assertLogs("amber.telemetry", level="INFO") as captured:
                client.stop("normal")

            state = json.loads(
                (directory / "telemetry-state.json").read_text(encoding="utf-8")
            )
            self.assertEqual(len(state["pending"]), 1)
            messages = "\n".join(captured.output)
            self.assertIn("Telemetry delivery paused", messages)
            self.assertNotIn("WARNING", messages)

    def test_pinned_tls_checks_certificate_before_posting(self) -> None:
        certificate = b"self-signed-certificate"
        fingerprint = hashlib.sha256(certificate).hexdigest()

        class FakeSocket:
            def getpeercert(self, binary_form=False):
                return certificate if binary_form else {}

        class FakeResponse:
            status = 204

            def read(self, _limit):
                return b""

        class FakeConnection:
            def __init__(self):
                self.sock = FakeSocket()
                self.request_args = None
                self.closed = False

            def connect(self):
                return None

            def request(self, *args, **kwargs):
                self.request_args = (args, kwargs)

            def getresponse(self):
                return FakeResponse()

            def close(self):
                self.closed = True

        connection = FakeConnection()
        with patch.object(
            telemetry.http.client,
            "HTTPSConnection",
            return_value=connection,
        ):
            sent = telemetry._post_snapshot(
                "https://127.0.0.1:8787",
                "write-token",
                1.0,
                {"session_id": "test"},
                fingerprint,
            )

        self.assertTrue(sent)
        self.assertEqual(connection.request_args[0][0:2], ("POST", "/v1/sessions"))
        self.assertEqual(
            connection.request_args[1]["headers"]["Authorization"],
            "Bearer write-token",
        )
        self.assertTrue(connection.closed)

        with (
            patch.object(
                telemetry.http.client,
                "HTTPSConnection",
                return_value=FakeConnection(),
            ),
            self.assertRaisesRegex(ssl.SSLError, "fingerprint mismatch"),
        ):
            telemetry._post_snapshot(
                "https://127.0.0.1:8787",
                "write-token",
                1.0,
                {"session_id": "test"},
                "0" * 64,
            )

    def test_session_state_is_flushed_before_atomic_replace(self) -> None:
        with tempfile.TemporaryDirectory(prefix="amber-telemetry-") as temp:
            client = self.make_client(Path(temp), ManualClock(), [])
            with patch.object(telemetry.os, "fsync") as fsync:
                client.start("1.0.0", start_worker=False)
            fsync.assert_called_once()
            client.stop("normal")

    def test_graceful_session_records_version_times_and_runtime(self) -> None:
        with tempfile.TemporaryDirectory(prefix="amber-telemetry-") as temp:
            clock = ManualClock()
            sent: list[dict] = []
            client = self.make_client(Path(temp), clock, sent)
            client.start("0.1.1-beta.9", start_worker=False)
            client.flush()
            clock.advance(12.345)
            client.heartbeat()
            clock.advance(7.655)
            client.stop("user_exit")

            final = sent[-1]
            self.assertEqual(set(final), SNAPSHOT_KEYS)
            self.assertEqual(final["machine_code"], MACHINE_CODE)
            self.assertEqual(final["version"], "0.1.1-beta.9")
            self.assertEqual(final["runtime_seconds"], 20.0)
            self.assertEqual(final["exit_kind"], "user_exit")
            self.assertFalse(final["exit_time_estimated"])
            self.assertEqual(final["opened_at"], "2026-08-28T00:00:00.000Z")
            self.assertEqual(final["exited_at"], "2026-08-28T00:00:20.000Z")

            state = json.loads((Path(temp) / "telemetry-state.json").read_text(encoding="utf-8"))
            self.assertIsNone(state["active"])
            self.assertEqual(state["pending"], [])

    def test_failed_delivery_is_durable_and_retried_on_next_start(self) -> None:
        with tempfile.TemporaryDirectory(prefix="amber-telemetry-") as temp:
            directory = Path(temp)
            clock = ManualClock()
            failed: list[dict] = []
            first = self.make_client(directory, clock, failed, succeed=False)
            first.start("1.0.0", start_worker=False)
            clock.advance(5)
            first.stop("user_exit")

            state = json.loads((directory / "telemetry-state.json").read_text(encoding="utf-8"))
            self.assertIsNone(state["active"])
            self.assertEqual(len(state["pending"]), 1)

            delivered: list[dict] = []
            second = self.make_client(directory, clock, delivered)
            second.start("1.0.0", start_worker=False)
            second.flush()
            self.assertEqual(delivered[0]["exit_kind"], "user_exit")
            self.assertEqual(delivered[1]["exit_kind"], "active")
            second.stop("normal")

    def test_interrupted_run_uses_last_heartbeat_as_estimated_exit(self) -> None:
        with tempfile.TemporaryDirectory(prefix="amber-telemetry-") as temp:
            directory = Path(temp)
            clock = ManualClock()
            first = self.make_client(directory, clock, [], succeed=False)
            first.start("1.0.0", start_worker=False)
            clock.advance(30)
            first.heartbeat()
            clock.advance(120)

            delivered: list[dict] = []
            second = self.make_client(directory, clock, delivered)
            second.start("1.0.0", replaced_previous=False, start_worker=False)
            second.flush()

            recovered = delivered[0]
            self.assertEqual(recovered["exit_kind"], "previous_run_interrupted")
            self.assertTrue(recovered["exit_time_estimated"])
            self.assertEqual(recovered["runtime_seconds"], 30.0)
            self.assertEqual(recovered["exited_at"], "2026-08-28T00:00:30.000Z")
            second.stop("normal")

    def test_replaced_run_uses_new_instance_time_as_estimated_exit(self) -> None:
        with tempfile.TemporaryDirectory(prefix="amber-telemetry-") as temp:
            directory = Path(temp)
            clock = ManualClock()
            first = self.make_client(directory, clock, [], succeed=False)
            first.start("1.0.0", start_worker=False)
            clock.advance(45)
            first.heartbeat()
            clock.advance(5)

            delivered: list[dict] = []
            second = self.make_client(directory, clock, delivered)
            second.start("1.0.0", replaced_previous=True, start_worker=False)
            second.flush()

            recovered = delivered[0]
            self.assertEqual(recovered["exit_kind"], "replaced_by_new_instance")
            self.assertTrue(recovered["exit_time_estimated"])
            self.assertEqual(recovered["runtime_seconds"], 50.0)
            self.assertEqual(recovered["exited_at"], "2026-08-28T00:00:50.000Z")
            second.stop("normal")


if __name__ == "__main__":
    unittest.main()
