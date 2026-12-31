from __future__ import annotations

import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

from helper import telemetry_config


LOCAL_CONFIG = {
    "schema": 1,
    "enabled": True,
    "service_url": "http://127.0.0.1:8787",
    "ingest_token": "",
    "tls_sha256": "",
    "revision": "local-test",
}

REGISTRY_CONFIG = {
    "schema": 2,
    "app_id": "amber",
    "channel": "beta",
    "generation": 10,
    "enabled": True,
    "service_url": "http://127.0.0.1:8787",
    "ingest_token": "",
    "tls_sha256": "",
    "revision": "registry-test",
}


class ManualMonotonic:
    def __init__(self) -> None:
        self.value = 100.0

    def __call__(self) -> float:
        return self.value

    def advance(self, seconds: float) -> None:
        self.value += seconds


class TelemetryConfigTests(unittest.TestCase):
    def test_registry_source_uses_channel_asset_through_configured_mirrors(self) -> None:
        source = telemetry_config.build_config_source(
            release_info={
                "telemetry_app_id": "amber",
                "telemetry_registry_repositories": ["Autumn-one/amber"],
                "update_channel": "beta",
                "update_mirrors": [
                    "https://mirror-one.example/",
                    "https://mirror-two.example/base",
                ],
            },
            environment={},
        )

        self.assertIsNotNone(source)
        assert source is not None
        canonical = (
            "https://github.com/Autumn-one/amber/releases/download/"
            "telemetry-config-amber-beta/endpoint.json"
        )
        self.assertEqual(source.canonical_url, canonical)
        self.assertEqual(
            source.candidates,
            (
                "https://mirror-one.example/" + canonical,
                "https://mirror-two.example/base/" + canonical,
            ),
        )
        self.assertNotIn(canonical, source.candidates)

    def test_missing_release_repository_disables_remote_source(self) -> None:
        self.assertIsNone(
            telemetry_config.build_config_source(
                release_info={"update_channel": "beta"},
                environment={},
            )
        )

    def test_registry_source_uses_finite_repository_funnel(self) -> None:
        source = telemetry_config.build_config_source(
            release_info={
                "telemetry_app_id": "amber",
                "telemetry_registry_repositories": [
                    "Autumn-one/amber",
                ],
                "update_channel": "beta",
                "update_mirrors": ["https://mirror.example/"],
            },
            environment={},
        )

        self.assertIsNotNone(source)
        assert source is not None
        self.assertEqual(len(source.repositories), 1)
        self.assertEqual(source.expected_app_id, "amber")
        self.assertEqual(source.expected_channel, "beta")
        self.assertEqual(
            source.repositories[0].canonical_url,
            "https://github.com/Autumn-one/amber/releases/download/"
            "telemetry-config-amber-beta/endpoint.json",
        )
        self.assertIn("Autumn-one/amber", source.candidates[-1])

    def test_valid_public_config_requires_token_and_accepts_tls_pin(self) -> None:
        endpoint = telemetry_config.parse_remote_config(
            {
                "schema": 1,
                "enabled": True,
                "service_url": "https://telemetry.example.com:8787/",
                "ingest_token": "client-token",
                "tls_sha256": "AA:" * 31 + "AA",
                "revision": "production-1",
            }
        )

        self.assertTrue(endpoint.enabled)
        self.assertEqual(endpoint.service_url, "https://telemetry.example.com:8787")
        self.assertEqual(endpoint.ingest_token, "client-token")
        self.assertEqual(endpoint.tls_sha256, "aa" * 32)
        self.assertEqual(endpoint.label, "telemetry.example.com:8787")

    def test_config_fetch_rejects_public_http_redirect(self) -> None:
        class RedirectedResponse:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def getcode(self):
                return self.status

            def geturl(self):
                return "http://untrusted.example/endpoint.json"

            def read(self, _limit):
                return b'{"schema":1,"enabled":false}'

        with (
            patch.object(
                telemetry_config.urllib.request,
                "urlopen",
                return_value=RedirectedResponse(),
            ),
            self.assertRaisesRegex(ValueError, "must use HTTPS"),
        ):
            telemetry_config.fetch_remote_config(
                "https://mirror.example/https://github.com/example/repo/config.json",
                1.0,
            )

    def test_repository_page_fallback_handles_api_rate_limit(self) -> None:
        class AvailableResponse:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def getcode(self):
                return self.status

            def read(self, _limit):
                return b"x"

        api_request = urllib.request.Request("https://api.github.com/rate-limited")
        api_error = urllib.error.HTTPError(
            api_request.full_url,
            403,
            "rate limited",
            {},
            None,
        )
        with patch.object(
            telemetry_config.urllib.request,
            "urlopen",
            side_effect=(api_error, AvailableResponse()),
        ):
            self.assertEqual(
                telemetry_config.probe_public_repository("example/repository", 1.0),
                "available",
            )

    def test_disabled_config_does_not_require_endpoint_fields(self) -> None:
        endpoint = telemetry_config.parse_remote_config(
            {"schema": 1, "enabled": False, "revision": "paused"}
        )
        self.assertFalse(endpoint.enabled)
        self.assertEqual(endpoint.service_url, "")
        self.assertEqual(endpoint.revision, "paused")

    def test_registry_config_requires_matching_identity_and_generation(self) -> None:
        endpoint = telemetry_config.parse_remote_config(
            REGISTRY_CONFIG,
            expected_app_id="amber",
            expected_channel="beta",
            minimum_generation=10,
        )
        self.assertEqual(endpoint.app_id, "amber")
        self.assertEqual(endpoint.channel, "beta")
        self.assertEqual(endpoint.generation, 10)

        with self.assertRaisesRegex(ValueError, "app_id"):
            telemetry_config.parse_remote_config(
                REGISTRY_CONFIG,
                expected_app_id="other-app",
                expected_channel="beta",
            )
        with self.assertRaisesRegex(ValueError, "rollback"):
            telemetry_config.parse_remote_config(
                REGISTRY_CONFIG,
                expected_app_id="amber",
                expected_channel="beta",
                minimum_generation=11,
            )

    def test_unsafe_or_privileged_config_is_rejected(self) -> None:
        invalid_configs = [
            {**LOCAL_CONFIG, "schema": 2},
            {**LOCAL_CONFIG, "enabled": "yes"},
            {**LOCAL_CONFIG, "service_url": "http://telemetry.example.com:8787"},
            {**LOCAL_CONFIG, "service_url": "https://user:password@example.com"},
            {**LOCAL_CONFIG, "service_url": "https://example.com/path"},
            {
                **LOCAL_CONFIG,
                "service_url": "https://example.com",
                "ingest_token": "",
            },
            {**LOCAL_CONFIG, "tls_sha256": "not-a-fingerprint"},
            {**LOCAL_CONFIG, "admin_token": "must-never-be-distributed"},
        ]
        for payload in invalid_configs:
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                telemetry_config.parse_remote_config(payload)

    def test_remote_refresh_is_throttled_and_atomically_cached(self) -> None:
        with tempfile.TemporaryDirectory(prefix="amber-telemetry-config-") as temp:
            calls: list[str] = []
            clock = ManualMonotonic()
            payload = dict(LOCAL_CONFIG)

            def fetcher(url: str, _timeout: float) -> dict:
                calls.append(url)
                return dict(payload)

            resolver = telemetry_config.TelemetryConfigResolver(
                Path(temp),
                config_url="https://example.com/telemetry.json",
                refresh_seconds=30,
                fetcher=fetcher,
                monotonic_clock=clock,
                environment={},
            )
            first = resolver.resolve()
            second = resolver.resolve()
            self.assertEqual(first, second)
            self.assertEqual(len(calls), 1)

            payload["revision"] = "local-test-2"
            clock.advance(31)
            third = resolver.resolve()
            self.assertEqual(third.revision, "local-test-2")
            self.assertEqual(len(calls), 2)

            cache = json.loads(
                (Path(temp) / "telemetry-endpoint-cache.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertEqual(cache["cache_schema"], 1)
            self.assertEqual(cache["source_url"], "https://example.com/telemetry.json")
            self.assertEqual(cache["config"]["revision"], "local-test-2")

    def test_fetch_failure_uses_last_valid_persistent_cache(self) -> None:
        with tempfile.TemporaryDirectory(prefix="amber-telemetry-config-") as temp:
            directory = Path(temp)
            first = telemetry_config.TelemetryConfigResolver(
                directory,
                config_url="https://example.com/telemetry.json",
                fetcher=lambda _url, _timeout: dict(LOCAL_CONFIG),
                environment={},
            )
            self.assertTrue(first.resolve().enabled)

            def fail(_url: str, _timeout: float) -> dict:
                raise OSError("network unavailable")

            second = telemetry_config.TelemetryConfigResolver(
                directory,
                config_url="https://example.com/telemetry.json",
                fetcher=fail,
                environment={},
            )
            cached = second.resolve()
            self.assertTrue(cached.enabled)
            self.assertEqual(cached.service_url, LOCAL_CONFIG["service_url"])

    def test_failed_mirror_falls_through_to_next_mirror(self) -> None:
        with tempfile.TemporaryDirectory(prefix="amber-telemetry-config-") as temp:
            attempts: list[str] = []

            def fetcher(url: str, _timeout: float) -> dict:
                attempts.append(url)
                if "mirror-one.example" in url:
                    raise OSError("first mirror unavailable")
                return dict(REGISTRY_CONFIG)

            resolver = telemetry_config.TelemetryConfigResolver(
                Path(temp),
                release_info={
                    "telemetry_app_id": "amber",
                    "telemetry_registry_repositories": ["Autumn-one/amber"],
                    "update_channel": "beta",
                    "update_mirrors": [
                        "https://mirror-one.example/",
                        "https://mirror-two.example/",
                    ],
                },
                fetcher=fetcher,
                environment={},
            )
            endpoint = resolver.resolve()

            self.assertTrue(endpoint.enabled)
            self.assertEqual(len(attempts), 2)
            self.assertIn("mirror-one.example", attempts[0])
            self.assertIn("mirror-two.example", attempts[1])

    def test_network_failure_uses_next_repository_without_absence_probe(self) -> None:
        with tempfile.TemporaryDirectory(prefix="amber-telemetry-config-") as temp:
            attempts: list[str] = []
            probes: list[str] = []

            def fetcher(url: str, _timeout: float) -> dict:
                attempts.append(url)
                if "example/primary/" in url:
                    raise OSError("network unavailable")
                return dict(REGISTRY_CONFIG)

            resolver = telemetry_config.TelemetryConfigResolver(
                Path(temp),
                release_info={
                    "telemetry_app_id": "amber",
                    "telemetry_registry_repositories": [
                        "example/primary",
                        "example/backup",
                    ],
                    "update_channel": "beta",
                    "update_mirrors": ["https://mirror.example/"],
                },
                fetcher=fetcher,
                repository_prober=lambda repository, _timeout: (
                    probes.append(repository) or "unknown"
                ),
                environment={},
            )
            endpoint = resolver.resolve()

            self.assertEqual(endpoint.generation, 10)
            self.assertEqual(len(attempts), 2)
            self.assertIn("example/backup/", attempts[1])
            self.assertEqual(probes, [])

    def test_all_mirror_404_uses_authoritative_repository_probe(self) -> None:
        with tempfile.TemporaryDirectory(prefix="amber-telemetry-config-") as temp:
            probes: list[str] = []

            def missing(_url: str, _timeout: float) -> dict:
                raise telemetry_config.TelemetryConfigFetchError(
                    "not_found", "HTTP 404", 404
                )

            resolver = telemetry_config.TelemetryConfigResolver(
                Path(temp),
                release_info={
                    "telemetry_app_id": "amber",
                    "telemetry_registry_repositories": [
                        "example/primary",
                        "example/backup",
                    ],
                    "update_channel": "beta",
                    "update_mirrors": ["https://mirror.example/"],
                },
                fetcher=missing,
                repository_prober=lambda repository, _timeout: (
                    probes.append(repository) or "unavailable"
                ),
                environment={},
            )

            self.assertEqual(resolver.resolve(), telemetry_config.DISABLED_ENDPOINT)
            self.assertEqual(
                probes,
                ["example/primary", "example/backup"],
            )

    def test_registry_fallback_cannot_roll_back_cached_generation(self) -> None:
        with tempfile.TemporaryDirectory(prefix="amber-telemetry-config-") as temp:
            directory = Path(temp)
            first = telemetry_config.TelemetryConfigResolver(
                directory,
                release_info={
                    "telemetry_app_id": "amber",
                    "telemetry_registry_repositories": [
                        "example/primary",
                        "example/backup",
                    ],
                    "update_channel": "beta",
                    "update_mirrors": ["https://mirror.example/"],
                },
                fetcher=lambda _url, _timeout: dict(REGISTRY_CONFIG),
                environment={},
            )
            self.assertEqual(first.resolve().generation, 10)

            older = {**REGISTRY_CONFIG, "generation": 9, "revision": "older"}
            second = telemetry_config.TelemetryConfigResolver(
                directory,
                release_info={
                    "telemetry_app_id": "amber",
                    "telemetry_registry_repositories": [
                        "example/primary",
                        "example/backup",
                    ],
                    "update_channel": "beta",
                    "update_mirrors": ["https://mirror.example/"],
                },
                fetcher=lambda _url, _timeout: dict(older),
                environment={},
            )
            self.assertEqual(second.resolve().generation, 10)

    def test_failure_without_cache_returns_disabled_endpoint(self) -> None:
        with tempfile.TemporaryDirectory(prefix="amber-telemetry-config-") as temp:
            resolver = telemetry_config.TelemetryConfigResolver(
                Path(temp),
                config_url="https://example.com/telemetry.json",
                fetcher=lambda _url, _timeout: (_ for _ in ()).throw(OSError("offline")),
                environment={},
            )
            self.assertEqual(resolver.resolve(), telemetry_config.DISABLED_ENDPOINT)

    def test_changing_failure_details_are_rate_limited(self) -> None:
        with tempfile.TemporaryDirectory(prefix="amber-telemetry-config-") as temp:
            clock = ManualMonotonic()
            failures = iter((OSError("offline-one"), OSError("offline-two")))

            def fail(_url: str, _timeout: float) -> dict:
                raise next(failures)

            resolver = telemetry_config.TelemetryConfigResolver(
                Path(temp),
                config_url="https://example.com/telemetry.json",
                fetcher=fail,
                monotonic_clock=clock,
                environment={},
            )
            with patch.object(telemetry_config.logger, "warning") as warning:
                resolver.resolve()
                clock.advance(61)
                resolver.resolve()
            self.assertEqual(warning.call_count, 1)

    def test_environment_endpoint_bypasses_remote_fetch(self) -> None:
        with tempfile.TemporaryDirectory(prefix="amber-telemetry-config-") as temp:
            fetched: list[bool] = []
            resolver = telemetry_config.TelemetryConfigResolver(
                Path(temp),
                fetcher=lambda _url, _timeout: fetched.append(True) or {},
                environment={
                    "AMBER_TELEMETRY_URL": "http://localhost:18787",
                    "AMBER_TELEMETRY_TOKEN": "local-token",
                },
            )
            endpoint = resolver.resolve()
            self.assertEqual(endpoint.service_url, "http://localhost:18787")
            self.assertEqual(endpoint.ingest_token, "local-token")
            self.assertEqual(fetched, [])


if __name__ == "__main__":
    unittest.main()
