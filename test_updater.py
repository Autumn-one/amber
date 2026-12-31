from __future__ import annotations

import hashlib
import base64
import json
import os
import tempfile
import threading
import time
import unittest
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

from Api import Api
from helper import updater


REPOSITORY = "example/amber"
CHANNEL = "beta"


def feed_payload(data: bytes = b"installer") -> dict:
    return {
        "schema": 1,
        "repository": REPOSITORY,
        "channel": CHANNEL,
        "generated_at": "2026-08-22T00:00:00+00:00",
        "latest": {
            "version": "0.2.0-beta.1",
            "tag": "v0.2.0-beta.1",
            "name": "Amber 0.2.0 beta 1",
            "notes": "Beta notes",
            "published_at": "2026-08-22T00:00:00+00:00",
            "installer": {
                "name": "Amber-Setup-0.2.0-beta.1.exe",
                "url": (
                    "https://github.com/example/amber/releases/download/"
                    "v0.2.0-beta.1/Amber-Setup-0.2.0-beta.1.exe"
                ),
                "sha256": hashlib.sha256(data).hexdigest(),
                "size": len(data),
            },
        },
        "message": {
            "id": "message-1",
            "title": "公测通知",
            "body": "请更新到最新公测版本。",
            "level": "info",
            "published_at": "2026-08-22T00:00:00+00:00",
            "expires_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
        },
    }


def build_config() -> dict:
    return {
        "version": "0.1.0",
        "update_repository": REPOSITORY,
        "update_channel": CHANNEL,
        "update_npm_package": "example-amber-updates",
        "update_poll_seconds": 15,
        "update_mirrors": ["https://mirror.example/"],
    }


class VersionTests(unittest.TestCase):
    def test_semver_precedence(self) -> None:
        self.assertLess(updater.compare_versions("0.1.0", "0.2.0"), 0)
        self.assertLess(updater.compare_versions("1.0.0-beta.2", "1.0.0-beta.10"), 0)
        self.assertLess(updater.compare_versions("1.0.0-beta.10", "1.0.0"), 0)
        self.assertEqual(updater.compare_versions("1.2.3+one", "1.2.3+two"), 0)

    def test_invalid_versions_are_rejected(self) -> None:
        for value in ("1", "1.2", "01.2.3", "latest", "", '1.0.0-beta.01', '9' * 5000 + '.0.0'):
            with self.assertRaises(ValueError):
                updater.compare_versions(value, "1.0.0")


class FeedValidationTests(unittest.TestCase):
    def test_download_redirect_hosts_are_constrained(self):
        self.assertFalse(updater._is_allowed_feed_response('https://untrusted.example/payload', 'https://github.com/example/amber'))
        self.assertTrue(updater._is_allowed_feed_response('https://release-assets.githubusercontent.com/payload', 'https://github.com/example/amber'))
        self.assertTrue(updater._is_allowed_feed_response('https://unpkg.com/pkg/file', 'https://unpkg.com/pkg'))

    def test_feed_rejects_inconsistent_release_identity(self):
        for field, value in [('version', '9.9.9'), ('tag', 'v9.9.9')]:
            payload = feed_payload()
            payload['latest'][field] = value
            with self.assertRaisesRegex(ValueError, '不一致'):
                updater.validate_feed(payload, REPOSITORY, CHANNEL)
        payload = feed_payload()
        payload['latest']['installer']['name'] = 'Amber-Setup-0.1.0.exe'
        with self.assertRaisesRegex(ValueError, '不一致'):
            updater.validate_feed(payload, REPOSITORY, CHANNEL)
        payload = feed_payload()
        name = payload['latest']['installer']['name']
        payload['latest']['installer']['npm'] = {
            'package': 'amber-updates', 'version': '0.1.0',
            'url': f'https://unpkg.com/amber-updates@0.1.0/{name}'}
        with self.assertRaisesRegex(ValueError, '不一致'):
            updater.validate_feed(payload, REPOSITORY, CHANNEL, 'amber-updates')

    def test_valid_feed_is_normalised(self) -> None:
        result = updater.validate_feed(feed_payload(), REPOSITORY, CHANNEL)

        self.assertEqual(result["latest"]["version"], "0.2.0-beta.1")
        self.assertEqual(result["message"]["id"], "message-1")
        self.assertEqual(result["latest"]["installer"]["sha256"], hashlib.sha256(b"installer").hexdigest())

    def test_feed_cannot_redirect_updates_to_another_repository(self) -> None:
        payload = feed_payload()
        payload["latest"]["installer"]["url"] = (
            "https://github.com/attacker/repo/releases/download/"
            "v0.2.0-beta.1/Amber-Setup-0.2.0-beta.1.exe"
        )

        with self.assertRaisesRegex(ValueError, "当前 GitHub Release"):
            updater.validate_feed(payload, REPOSITORY, CHANNEL)

    def test_feed_rejects_invalid_digest_and_repository(self) -> None:
        payload = feed_payload()
        payload["latest"]["installer"]["sha256"] = "not-a-digest"
        with self.assertRaisesRegex(ValueError, "摘要"):
            updater.validate_feed(payload, REPOSITORY, CHANNEL)

        payload = feed_payload()
        payload["repository"] = "other/amber"
        with self.assertRaisesRegex(ValueError, "仓库"):
            updater.validate_feed(payload, REPOSITORY, CHANNEL)

    def test_expired_message_is_not_returned(self) -> None:
        payload = feed_payload()
        payload["message"]["expires_at"] = (
            datetime.now(timezone.utc) - timedelta(seconds=1)
        ).isoformat()

        result = updater.validate_feed(payload, REPOSITORY, CHANNEL)
        self.assertIsNone(result["message"])

    def test_feed_accepts_only_the_configured_unpkg_distribution(self) -> None:
        payload = feed_payload()
        installer = payload["latest"]["installer"]
        installer["npm"] = {
            "package": "example-amber-updates",
            "version": "0.2.0-beta.1",
            "url": (
                "https://unpkg.com/example-amber-updates@0.2.0-beta.1/"
                "Amber-Setup-0.2.0-beta.1.exe"
            ),
        }

        result = updater.validate_feed(
            payload, REPOSITORY, CHANNEL, "example-amber-updates",
        )

        self.assertEqual(
            result["latest"]["installer"]["npm"]["package"],
            "example-amber-updates",
        )
        payload["latest"]["installer"]["npm"]["url"] = (
            "https://attacker.example/Amber-Setup-0.2.0-beta.1.exe"
        )
        with self.assertRaisesRegex(ValueError, "npm 安装包地址"):
            updater.validate_feed(
                payload, REPOSITORY, CHANNEL, "example-amber-updates",
            )

        payload = feed_payload()
        payload["latest"]["installer"]["npm"] = {
            "package": "other-updates",
            "version": "0.2.0-beta.1",
            "url": (
                "https://unpkg.com/other-updates@0.2.0-beta.1/"
                "Amber-Setup-0.2.0-beta.1.exe"
            ),
        }
        with self.assertRaisesRegex(ValueError, "npm 更新包"):
            updater.validate_feed(
                payload, REPOSITORY, CHANNEL, "example-amber-updates",
            )


class UpdaterLifecycleTests(unittest.TestCase):
    def setUp(self) -> None:
        updater._reset_for_tests()

    def tearDown(self) -> None:
        updater._reset_for_tests()

    def test_check_exposes_update_and_queues_silent_download(self) -> None:
        feed = updater.validate_feed(feed_payload(), REPOSITORY, CHANNEL)
        available_callback = Mock()
        with (
            patch.object(updater.build_info, "get_app_info", return_value=build_config()),
            patch.object(updater, "_fetch_feed", return_value=feed),
            patch.object(updater, "start_download", return_value=True) as start_download,
        ):
            updater.set_available_callback(available_callback)
            updater._check_once()
            status = updater.get_status()

        self.assertEqual(status["stage"], "available")
        self.assertTrue(status["update_available"])
        self.assertEqual(status["latest"]["version"], "0.2.0-beta.1")
        self.assertEqual(status["broadcast"]["id"], "message-1")
        start_download.assert_called_once_with()
        available_callback.assert_called_once_with()

        updater._check_once()
        available_callback.assert_called_once_with()

    def test_check_does_not_download_when_current_version_is_latest(self) -> None:
        feed = updater.validate_feed(feed_payload(), REPOSITORY, CHANNEL)
        config = {**build_config(), "version": "0.2.0-beta.1"}
        with (
            patch.object(updater.build_info, "get_app_info", return_value=config),
            patch.object(updater, "_fetch_feed", return_value=feed),
            patch.object(updater, "start_download", return_value=True) as start_download,
        ):
            updater._check_once()
            status = updater.get_status()

        self.assertEqual(status["stage"], "up_to_date")
        self.assertFalse(status["update_available"])
        start_download.assert_not_called()

    def test_unconfigured_build_does_not_start_network_worker(self) -> None:
        with patch.object(
            updater.build_info,
            "get_app_info",
            return_value={"version": "0.1.0", "update_repository": ""},
        ):
            self.assertFalse(updater.start())
            self.assertFalse(updater.request_check())
            self.assertEqual(updater.get_status()["stage"], "disabled")

    def test_default_poll_interval_is_ten_minutes(self) -> None:
        info = {
            "version": "0.1.0",
            "update_repository": REPOSITORY,
            "update_channel": CHANNEL,
            "update_mirrors": [],
        }
        with patch.object(updater.build_info, "get_app_info", return_value=info):
            config = updater._configuration()

        self.assertEqual(updater.DEFAULT_POLL_SECONDS, 600)
        self.assertEqual(config["poll_seconds"], 600)

    def test_feed_check_uses_mirror_before_github(self) -> None:
        raw = json.dumps(feed_payload(), ensure_ascii=False).encode("utf-8")
        response = MagicMock()
        response.geturl.return_value = (
            "https://mirror.example/https://github.com/example/amber/releases/download/"
            "amber-beta-feed/amber-feed.json?amber_ts=123"
        )
        response.headers = {"Content-Length": str(len(raw))}
        response.read.return_value = raw
        response.__enter__.return_value = response
        config = {
            "feed_url": (
                "https://github.com/example/amber/releases/download/"
                "amber-beta-feed/amber-feed.json"
            ),
            "mirrors": ["https://mirror.example/"],
            "repository": REPOSITORY,
            "channel": CHANNEL,
        }

        with (
            patch.object(updater.time, "time", return_value=123),
            patch.object(updater.urllib.request, "urlopen", return_value=response) as urlopen,
        ):
            result = updater._fetch_feed(config)

        request = urlopen.call_args.args[0]
        self.assertEqual(
            request.full_url,
            "https://mirror.example/https://github.com/example/amber/releases/download/"
            "amber-beta-feed/amber-feed.json?amber_ts=123",
        )
        self.assertEqual(result["latest"]["version"], "0.2.0-beta.1")

    def test_feed_check_times_out_mirror_quickly_and_falls_back_to_github(self) -> None:
        raw = json.dumps(feed_payload(), ensure_ascii=False).encode("utf-8")
        response = MagicMock()
        response.geturl.return_value = (
            "https://github.com/example/amber/releases/download/"
            "amber-beta-feed/amber-feed.json?amber_ts=123"
        )
        response.headers = {"Content-Length": str(len(raw))}
        response.read.return_value = raw
        response.__enter__.return_value = response
        config = {
            "feed_url": (
                "https://github.com/example/amber/releases/download/"
                "amber-beta-feed/amber-feed.json"
            ),
            "mirrors": ["https://mirror.example/"],
            "repository": REPOSITORY,
            "channel": CHANNEL,
        }

        with (
            patch.object(updater.time, "time", return_value=123),
            patch.object(
                updater.urllib.request,
                "urlopen",
                side_effect=[TimeoutError("mirror timed out"), response],
            ) as urlopen,
            self.assertLogs("amber.updater", level="INFO") as captured,
        ):
            result = updater._fetch_feed(config)

        attempted_urls = [call.args[0].full_url for call in urlopen.call_args_list]
        attempted_timeouts = [call.kwargs["timeout"] for call in urlopen.call_args_list]
        self.assertEqual(len(attempted_urls), 2)
        self.assertTrue(attempted_urls[0].startswith("https://mirror.example/https://github.com/"))
        self.assertTrue(attempted_urls[1].startswith("https://github.com/"))
        self.assertEqual(attempted_timeouts, [
            updater.FEED_MIRROR_TIMEOUT_SECONDS,
            updater.FEED_TIMEOUT_SECONDS,
        ])
        self.assertLess(
            updater.FEED_MIRROR_TIMEOUT_SECONDS,
            updater.FEED_TIMEOUT_SECONDS,
        )
        self.assertIn(
            "Update feed request failed source=mirror.example timeout=3s",
            "\n".join(captured.output),
        )
        self.assertEqual(result["repository"], REPOSITORY)

    def test_feed_check_enforces_mirror_wall_clock_deadline(self) -> None:
        slow_released = threading.Event()
        slow_finished = threading.Event()
        expected = {"repository": REPOSITORY, "latest": None}
        attempted_sources: list[str] = []
        config = {
            "feed_url": (
                "https://github.com/example/amber/releases/download/"
                "amber-beta-feed/amber-feed.json"
            ),
            "mirrors": ["https://slow.example/", "https://fast.example/"],
            "repository": REPOSITORY,
            "channel": CHANNEL,
        }

        def fake_fetch(_url, source, _config, _timeout, abandoned=None):
            attempted_sources.append(source)
            if source == "slow.example":
                try:
                    slow_released.wait(0.5)
                    if abandoned is not None and abandoned.is_set():
                        raise TimeoutError("slow mirror abandoned")
                finally:
                    slow_finished.set()
            return expected

        self.addCleanup(slow_released.set)
        with (
            patch.object(updater, "FEED_MIRROR_TIMEOUT_SECONDS", 0.05),
            patch.object(updater, "_fetch_feed_candidate", side_effect=fake_fetch),
        ):
            started = time.monotonic()
            result = updater._fetch_feed(config)
            elapsed = time.monotonic() - started

        slow_released.set()
        self.assertTrue(slow_finished.wait(1))
        self.assertIs(result, expected)
        self.assertEqual(attempted_sources[:2], ["slow.example", "fast.example"])
        self.assertLess(elapsed, 0.3)

    def test_feed_check_rejects_unconfigured_redirect_host(self) -> None:
        response = MagicMock()
        response.geturl.return_value = "https://updates.example/amber-feed.json"
        response.headers = {}
        response.__enter__.return_value = response
        config = {
            "feed_url": (
                "https://github.com/example/amber/releases/download/"
                "amber-beta-feed/amber-feed.json"
            ),
            "mirrors": [],
            "repository": REPOSITORY,
            "channel": CHANNEL,
        }

        with patch.object(updater.urllib.request, "urlopen", return_value=response):
            with patch.object(
                updater, "_fetch_npm_release", side_effect=RuntimeError("npm unavailable"),
            ):
                with self.assertRaisesRegex(RuntimeError, "GitHub 和 npm"):
                    updater._fetch_feed(config)

    def test_feed_check_falls_back_to_npm_manifest(self) -> None:
        latest = updater.validate_feed(feed_payload(), REPOSITORY, CHANNEL)["latest"]
        config = {
            "feed_url": (
                "https://github.com/example/amber/releases/download/"
                "amber-beta-feed/amber-feed.json"
            ),
            "mirrors": [],
            "repository": REPOSITORY,
            "channel": CHANNEL,
            "npm_package": "example-amber-updates",
        }
        with (
            patch.object(updater.urllib.request, "urlopen", side_effect=OSError("github down")),
            patch.object(updater, "_fetch_npm_release", return_value=latest),
        ):
            result = updater._fetch_feed(config)

        self.assertEqual(result["latest"]["version"], latest["version"])
        self.assertIsNone(result["message"])

    def test_npm_release_uses_registry_tag_and_validates_manifest(self) -> None:
        data = b"installer"
        manifest = {
            "schema": 1,
            "app": "Amber",
            "platform": "win-x64",
            "version": "0.2.0-beta.1",
            "build_id": "0.2.0-beta.1+gabc",
            "file": "Amber-Setup-0.2.0-beta.1.exe",
            "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "source_release": "https://github.com/example/amber/releases/tag/v0.2.0-beta.1",
        }
        config = {
            "repository": REPOSITORY,
            "channel": CHANNEL,
            "npm_package": "example-amber-updates",
        }
        with patch.object(
            updater,
            "_fetch_npm_json",
            side_effect=[
                {"name": "example-amber-updates", "version": "0.0.1-beta.1"},
                manifest,
            ],
        ) as fetch_json:
            latest = updater._fetch_npm_release(config)

        self.assertEqual(
            fetch_json.call_args_list[0].args[0],
            "https://registry.npmjs.org/example-amber-updates/beta",
        )
        self.assertEqual(
            latest["installer"]["npm"]["url"],
            "https://unpkg.com/example-amber-updates@0.0.1-beta.1/"
            "Amber-Setup-0.2.0-beta.1.exe",
        )

        manifest["source_release"] = (
            "https://github.com/attacker/amber/releases/tag/v0.2.0-beta.1"
        )
        with self.assertRaisesRegex(ValueError, "GitHub Release"):
            updater._validate_npm_manifest(
                manifest,
                "example-amber-updates",
                "0.0.1-beta.1",
                config,
            )

    def test_npm_metadata_rejects_untrusted_host(self) -> None:
        with self.assertRaisesRegex(ValueError, "主机不受信任"):
            updater._fetch_npm_json(
                "https://attacker.example/manifest.json", "untrusted",
            )

    def test_download_uses_mirror_then_direct_and_verifies_digest(self) -> None:
        data = b"verified installer bytes"
        feed = updater.validate_feed(feed_payload(data), REPOSITORY, CHANNEL)
        attempts: list[str] = []

        def fake_download(
            url: str,
            destination: Path,
            _size: int,
            _source: str,
            enforce_minimum_rate: bool,
        ) -> bool:
            attempts.append(url)
            self.assertEqual(enforce_minimum_rate, len(attempts) == 1)
            if len(attempts) == 1:
                return False
            destination.write_bytes(data)
            return True

        with tempfile.TemporaryDirectory(prefix="amber_update_test_") as directory:
            with (
                patch.dict(os.environ, {"LOCALAPPDATA": directory}),
                patch.object(updater, "_download_file", side_effect=fake_download),
            ):
                updater._download_worker(feed["latest"], {
                    "mirrors": ["https://mirror.example/"],
                })
                status = updater.get_status()

            self.assertEqual(status["stage"], "ready")
            self.assertTrue(Path(status["installer_path"]).is_file())
            self.assertTrue(attempts[0].startswith("https://mirror.example/https://github.com/"))
            self.assertTrue(attempts[1].startswith("https://github.com/"))

    def test_download_prefers_npm_before_github_candidates(self) -> None:
        data = b"verified installer bytes"
        payload = feed_payload(data)
        payload["latest"]["installer"]["npm"] = {
            "package": "example-amber-updates",
            "version": "0.2.0-beta.1",
            "url": (
                "https://unpkg.com/example-amber-updates@0.2.0-beta.1/"
                "Amber-Setup-0.2.0-beta.1.exe"
            ),
        }
        latest = updater.validate_feed(
            payload, REPOSITORY, CHANNEL, "example-amber-updates",
        )["latest"]
        attempts: list[str] = []

        def fake_download(url, destination, *_args, **_kwargs):
            attempts.append(url)
            if len(attempts) < 3:
                return False
            destination.write_bytes(data)
            return True

        with tempfile.TemporaryDirectory(prefix="amber_update_npm_test_") as directory:
            with (
                patch.dict(os.environ, {"LOCALAPPDATA": directory}),
                patch.object(updater, "_download_file", side_effect=fake_download),
            ):
                updater._download_worker(latest, {"mirrors": ["https://mirror.example/"]})

        self.assertTrue(attempts[0].startswith("https://unpkg.com/"))
        self.assertTrue(attempts[1].startswith("https://mirror.example/"))
        self.assertTrue(attempts[2].startswith("https://github.com/"))

    def test_download_reuses_a_verified_cached_installer(self) -> None:
        data = b"verified installer bytes"
        latest = updater.validate_feed(feed_payload(data), REPOSITORY, CHANNEL)["latest"]
        ready_callback = Mock()

        with tempfile.TemporaryDirectory(prefix="amber_update_cache_test_") as directory:
            update_dir = Path(directory) / "Amber" / "updates"
            update_dir.mkdir(parents=True)
            cached_installer = update_dir / latest["installer"]["name"]
            cached_installer.write_bytes(data)
            with (
                patch.dict(os.environ, {"LOCALAPPDATA": directory}),
                patch.object(updater, "_download_file") as download_file,
            ):
                updater.set_ready_callback(ready_callback)
                updater._download_worker(latest, {"mirrors": []})
                status = updater.get_status()

            download_file.assert_not_called()
            ready_callback.assert_called_once_with()
            self.assertEqual(status["stage"], "ready")
            self.assertEqual(status["package_version"], latest["version"])
            self.assertEqual(status["downloaded"], len(data))
            self.assertEqual(Path(status["installer_path"]), cached_installer)

    def test_ready_package_is_not_downloaded_again(self) -> None:
        latest = updater.validate_feed(feed_payload(), REPOSITORY, CHANNEL)["latest"]
        updater._set_state(
            stage="ready",
            update_available=True,
            latest=latest,
            package_version=latest["version"],
        )
        with patch.object(
            updater.build_info,
            "get_app_info",
            return_value=build_config(),
        ):
            self.assertFalse(updater.start_download())

    def test_default_mirrors_use_requested_order(self) -> None:
        self.assertEqual(updater.DEFAULT_DOWNLOAD_MIRRORS, (
            "https://proxy.gitwarp.top/",
            "https://ghfast.top/",
            "https://gh-proxy.org/",
            "https://v4.gh-proxy.org/",
            "https://v6.gh-proxy.org/",
            "https://cdn.gh-proxy.org/",
            "https://gh-proxy.com/",
        ))

    def test_download_uses_shared_tls_and_short_socket_timeout(self) -> None:
        data = b"installer"
        url = (
            "https://github.com/example/amber/releases/download/"
            "v0.2.0-beta.1/Amber-Setup-0.2.0-beta.1.exe"
        )
        response = MagicMock()
        response.geturl.return_value = url
        response.headers = {"Content-Length": str(len(data))}
        response.read.side_effect = [data, b""]
        response.__enter__.return_value = response
        tls_context = object()

        with tempfile.TemporaryDirectory(prefix="amber_update_tls_test_") as directory:
            destination = Path(directory) / "update.exe"
            with (
                patch.object(updater.http_client, "get_ssl_context", return_value=tls_context),
                patch.object(updater.urllib.request, "urlopen", return_value=response) as urlopen,
            ):
                self.assertTrue(
                    updater._download_file(url, destination, len(data), "GitHub")
                )

        self.assertEqual(urlopen.call_args.kwargs["context"], tls_context)
        self.assertEqual(
            urlopen.call_args.kwargs["timeout"], updater.DOWNLOAD_SOCKET_TIMEOUT_SECONDS,
        )
        status = updater.get_status()
        self.assertEqual(status["source"], "")
        self.assertEqual(status["message"], "正在下载安装包")

    def test_download_rejects_a_mirror_with_sustained_low_throughput(self) -> None:
        chunk = b"x" * updater.DOWNLOAD_CHUNK_SIZE
        data = chunk * 4
        clock = [0.0]

        class SlowResponse:
            headers = {"Content-Length": str(len(data))}

            def __init__(self):
                self.remaining = 4

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            @staticmethod
            def geturl():
                return "https://mirror.example/update.exe"

            def read(self, _size):
                if not self.remaining:
                    return b""
                self.remaining -= 1
                clock[0] += 11.0
                return chunk

        with tempfile.TemporaryDirectory(prefix="amber_update_slow_test_") as directory:
            destination = Path(directory) / "update.exe"
            with (
                patch.object(updater.time, "monotonic", side_effect=lambda: clock[0]),
                patch.object(updater.urllib.request, "urlopen", return_value=SlowResponse()),
                self.assertLogs("amber.updater", level="WARNING") as captured,
            ):
                self.assertFalse(
                    updater._download_file(
                        "https://mirror.example/update.exe",
                        destination,
                        len(data),
                        "mirror.example",
                    )
                )

            self.assertFalse(destination.exists())
            self.assertIn("下载速度持续过低", "\n".join(captured.output))

    def test_direct_github_download_remains_the_slow_network_fallback(self) -> None:
        chunk = b"x" * updater.DOWNLOAD_CHUNK_SIZE
        data = chunk * 4
        clock = [0.0]

        class SlowResponse:
            headers = {"Content-Length": str(len(data))}

            def __init__(self):
                self.remaining = 4

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            @staticmethod
            def geturl():
                return (
                    "https://github.com/example/amber/releases/download/"
                    "v0.2.0/update.exe"
                )

            def read(self, _size):
                if not self.remaining:
                    return b""
                self.remaining -= 1
                clock[0] += 11.0
                return chunk

        with tempfile.TemporaryDirectory(prefix="amber_update_direct_test_") as directory:
            destination = Path(directory) / "update.exe"
            with (
                patch.object(updater.time, "monotonic", side_effect=lambda: clock[0]),
                patch.object(updater.urllib.request, "urlopen", return_value=SlowResponse()),
            ):
                self.assertTrue(
                    updater._download_file(
                        "https://github.com/example/amber/releases/download/"
                        "v0.2.0/update.exe",
                        destination,
                        len(data),
                        "GitHub",
                        False,
                    )
                )

            self.assertEqual(destination.read_bytes(), data)

    def test_digest_mismatch_never_becomes_ready(self) -> None:
        data = b"expected"
        feed = updater.validate_feed(feed_payload(data), REPOSITORY, CHANNEL)
        ready_callback = Mock()

        def fake_download(
            _url: str,
            destination: Path,
            _size: int,
            _source: str,
            enforce_minimum_rate: bool,
        ) -> bool:
            self.assertFalse(enforce_minimum_rate)
            destination.write_bytes(b"tampered")
            return True

        with tempfile.TemporaryDirectory(prefix="amber_update_test_") as directory:
            with (
                patch.dict(os.environ, {"LOCALAPPDATA": directory}),
                patch.object(updater, "_download_file", side_effect=fake_download),
            ):
                updater.set_ready_callback(ready_callback)
                updater._download_worker(feed["latest"], {"mirrors": []})

        self.assertEqual(updater.get_status()["stage"], "error")
        self.assertIn("SHA-256", updater.get_status()["error"])
        ready_callback.assert_not_called()

    def test_launch_requires_installed_copy_and_verified_file(self) -> None:
        data = b"installer"
        latest = updater.validate_feed(feed_payload(data), REPOSITORY, CHANNEL)["latest"]
        with tempfile.TemporaryDirectory(prefix="amber_update_test_") as directory:
            path = Path(directory) / latest["installer"]["name"]
            path.write_bytes(data)
            updater._set_state(
                stage="ready",
                latest=latest,
                installer_path=str(path),
                package_version=latest["version"],
            )
            with patch.object(updater, "_installed_copy", return_value=False):
                ok, message = updater.launch_installer()
            self.assertFalse(ok)
            self.assertIn("安装器安装", message)

            process = Mock()
            with (
                patch.object(updater, "_installed_copy", return_value=True),
                patch.object(updater.subprocess, "Popen", return_value=process) as popen,
            ):
                ok, _message = updater.launch_installer()
            self.assertTrue(ok)
            command = popen.call_args.args[0]
            self.assertTrue(str(command[0]).endswith("powershell.exe"))
            encoded = command[command.index("-EncodedCommand") + 1]
            helper_script = base64.b64decode(encoded).decode("utf-16le")
            self.assertIn("WaitForExit(60000)", helper_script)
            self.assertIn("'/SILENT'", helper_script)
            self.assertNotIn("'/VERYSILENT'", helper_script)
            self.assertNotIn("-WindowStyle Hidden", helper_script)
            self.assertIn("'/UPDATE=1'", helper_script)
            self.assertIn("-WindowStyle", command)
            self.assertIn("Hidden", command)
            environment = popen.call_args.kwargs["env"]
            self.assertEqual(environment["AMBER_UPDATE_INSTALLER"], str(path))
            self.assertEqual(environment["AMBER_UPDATE_PARENT_PID"], str(os.getpid()))
            self.assertTrue(environment["AMBER_UPDATE_INSTALLER_LOG"].endswith(
                "update-installer.log"
            ))
            self.assertEqual(updater.get_status()["stage"], "installing")
            self.assertEqual(updater.get_status()["message"], "正在打开安装进度")

    def test_api_queues_updater_actions(self) -> None:
        api = Api()
        with (
            patch.object(updater, "request_check", return_value=True),
            patch.object(updater, "start_download", return_value=True),
        ):
            self.assertTrue(api.check_app_update()["success"])
            self.assertTrue(api.start_app_update_download()["success"])

    def test_status_api_reads_progress_without_network(self) -> None:
        updater._set_state(
            configured=True,
            stage="downloading",
            progress=47,
            downloaded=12_345,
            total=67_890,
        )
        with (
            patch.object(updater, "_fetch_feed") as fetch_feed,
            patch.object(updater.urllib.request, "urlopen") as urlopen,
        ):
            result = Api().get_app_update_status()

        self.assertTrue(result["success"])
        self.assertEqual(result["stage"], "downloading")
        self.assertEqual(result["progress"], 47)
        self.assertEqual(result["downloaded"], 12_345)
        self.assertEqual(result["total"], 67_890)
        fetch_feed.assert_not_called()
        urlopen.assert_not_called()


if __name__ == "__main__":
    unittest.main()
