from __future__ import annotations

import hashlib
import zipfile
from concurrent.futures import Future
from pathlib import Path
from threading import Event, Thread
from types import SimpleNamespace
from unittest.mock import patch

from Api import Api
from _test_support import IsolatedEspansoTestCase
from helper import installer


class FakeThread:
    instances = []

    def __init__(self, target, **_kwargs):
        self.target = target
        self.started = False
        self.instances.append(self)

    def start(self):
        self.started = True


class FakeResponse:
    def __init__(self, chunks, content_length=0, url="https://github.com/espanso/espanso/releases/download/test/installer.exe"):
        self.chunks = iter(chunks)
        self.headers = {'Content-Length': str(content_length)} if content_length else {}
        self.url = url

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, _size=-1):
        return next(self.chunks, b'')

    def geturl(self):
        return self.url


class InstallerTests(IsolatedEspansoTestCase):
    def setUp(self) -> None:
        super().setUp()
        with installer._install_lock:
            installer._install_state.update({
                'stage': 'idle', 'progress': 0, 'message': '', 'error': '',
                'speed': '', 'downloaded': 0, 'total': 0, 'source': '',
            })
        FakeThread.instances.clear()

    def test_duplicate_install_request_is_rejected(self) -> None:
        with patch.object(installer.threading, "Thread", FakeThread):
            self.assertTrue(installer.start_install())
            self.assertFalse(installer.start_install())
        self.assertEqual(len(FakeThread.instances), 1)
        self.assertTrue(FakeThread.instances[0].started)

    def test_api_reports_duplicate_install_request(self) -> None:
        with patch.object(installer, "start_install", return_value=False):
            result = Api().start_core_install()
        self.assertFalse(result["success"])
        self.assertIn("进行中", result["error"])

    def test_api_round_trips_download_mirror_settings(self) -> None:
        api = Api()
        saved = api.save_core_download_settings({
            "mirrors": ["https://mirror.example/prefix"],
        })
        loaded = api.get_core_download_settings()

        self.assertTrue(saved["success"])
        self.assertTrue(loaded["success"])
        self.assertEqual(loaded["mirrors"], ["https://mirror.example/prefix/"])
        self.assertEqual(loaded["defaults"], installer.DEFAULT_DOWNLOAD_MIRRORS)

    def test_truncated_download_fails_and_removes_partial_file(self) -> None:
        destination = self.root_dir / "installer.exe"
        response = FakeResponse([b"abc"], content_length=10)
        tls_context = object()
        with (
            patch.object(installer.http_client, "get_ssl_context", return_value=tls_context),
            patch.object(installer.urllib.request, "urlopen", return_value=response) as urlopen,
        ):
            self.assertFalse(installer._download_file(
                "https://github.com/espanso/espanso/releases/download/test/installer.exe",
                str(destination), expected_size=10,
            ))
        self.assertFalse(destination.exists())
        self.assertEqual(urlopen.call_args.kwargs["context"], tls_context)
        self.assertEqual(
            urlopen.call_args.kwargs["timeout"], installer.DOWNLOAD_SOCKET_TIMEOUT_SECONDS,
        )

    def test_low_speed_monitor_requires_five_stable_seconds_below_200_kib(self) -> None:
        monitor = installer._DownloadSpeedMonitor(started_at=0.0)

        speed, too_slow = monitor.observe(int(199 * 1024 * 4.99), 4.99)
        self.assertFalse(too_slow)
        speed, too_slow = monitor.observe(199 * 1024 * 5, 5.0)

        self.assertTrue(too_slow)
        self.assertLess(speed, installer.DOWNLOAD_LOW_SPEED_LIMIT_BYTES_PER_SECOND)

        boundary = installer._DownloadSpeedMonitor(started_at=0.0)
        speed, too_slow = boundary.observe(200 * 1024 * 5, 5.0)
        self.assertFalse(too_slow)
        self.assertEqual(speed, installer.DOWNLOAD_LOW_SPEED_LIMIT_BYTES_PER_SECOND)

        recovered = installer._DownloadSpeedMonitor(started_at=0.0)
        recovered.observe(100 * 1024 * 2, 2.0)
        recovered.observe(700 * 1024, 3.0)
        recovered.observe(800 * 1024, 4.0)
        _speed, too_slow = recovered.observe(int(1199 * 1024), 7.99)
        self.assertFalse(too_slow)
        _speed, too_slow = recovered.observe(1200 * 1024, 8.0)
        self.assertTrue(too_slow)

    def test_low_speed_download_is_aborted_and_partial_file_removed(self) -> None:
        destination = self.root_dir / "installer.exe"
        response = FakeResponse([b"abc", b""], content_length=3)
        slow_speeds = []

        with (
            patch.object(installer.http_client, "get_ssl_context", return_value=object()),
            patch.object(installer.urllib.request, "urlopen", return_value=response),
            patch.object(
                installer._DownloadSpeedMonitor,
                "observe",
                return_value=(100 * 1024, True),
            ),
        ):
            ok = installer._download_file(
                "https://github.com/espanso/espanso/releases/download/test/installer.exe",
                str(destination),
                expected_size=3,
                slow_cb=slow_speeds.append,
            )

        self.assertFalse(ok)
        self.assertFalse(destination.exists())
        self.assertEqual(slow_speeds, [100 * 1024])

    def test_asset_digest_is_verified(self) -> None:
        destination = self.root_dir / "installer.exe"
        destination.write_bytes(b"verified")
        digest = "sha256:" + hashlib.sha256(b"verified").hexdigest()
        self.assertTrue(installer._verify_asset_digest(str(destination), digest))
        self.assertFalse(installer._verify_asset_digest(str(destination), "sha256:" + "0" * 64))
        self.assertFalse(installer._verify_asset_digest(str(destination), "md5:invalid"))
        self.assertFalse(installer._verify_asset_digest(str(destination), ""))

    def test_non_github_download_url_is_rejected_before_open(self) -> None:
        destination = self.root_dir / "installer.exe"
        with patch.object(installer.urllib.request, "urlopen") as urlopen:
            self.assertFalse(installer._download_file("http://example.test/installer.exe", str(destination)))
        urlopen.assert_not_called()

    def test_unsafe_asset_name_is_not_selected_for_execution(self) -> None:
        release = {"assets": [
            {"name": "../Espanso-Win-Installer.exe", "browser_download_url": "https://example.test"},
        ]}
        asset = installer._find_windows_asset(
            release, installer.KNOWN_WINDOWS_INSTALLER_ASSET_NAMES,
        )
        self.assertIsNone(asset)

    def test_pinned_fallback_has_trusted_hash_and_size(self) -> None:
        release = installer._fallback_release()
        asset = installer._find_windows_asset(
            release, installer.KNOWN_WINDOWS_INSTALLER_ASSET_NAMES,
        )

        self.assertEqual(release["tag_name"], "v2.4.0")
        self.assertIsNotNone(asset)
        self.assertEqual(asset["size"], 7280544)
        self.assertEqual(
            asset["digest"],
            "sha256:2301f98fe5516720528606318b6a05f9f5d142eaaca9e0e397337015d288b415",
        )

    def test_pinned_fallback_has_trusted_portable_asset(self) -> None:
        release = installer._fallback_release()
        asset = installer._find_windows_asset(
            release, installer.KNOWN_WINDOWS_PORTABLE_ASSET_NAMES,
        )

        self.assertIsNotNone(asset)
        self.assertEqual(asset["name"], "Espanso-Win-Portable-x86_64.zip")
        self.assertEqual(asset["size"], 7749701)
        self.assertEqual(
            asset["digest"],
            "sha256:fb45d1be883b5b3bc68446b5e7ccfd46b1caea77be41d28f05e589f8c12edbee",
        )

    def test_asset_without_digest_or_official_url_is_rejected(self) -> None:
        base = {
            "name": "Espanso-Win-Installer-x86_64.exe",
            "size": 7280544,
            "digest": "sha256:" + "1" * 64,
            "browser_download_url": (
                "https://github.com/espanso/espanso/releases/download/"
                "v2.4.0/Espanso-Win-Installer-x86_64.exe"
            ),
        }
        no_digest = {**base, "digest": ""}
        wrong_repository = {
            **base,
            "browser_download_url": (
                "https://github.com/example/espanso/releases/download/"
                "v2.4.0/Espanso-Win-Installer-x86_64.exe"
            ),
        }

        self.assertIsNone(installer._find_windows_asset(
            {"assets": [no_digest]}, installer.KNOWN_WINDOWS_INSTALLER_ASSET_NAMES,
        ))
        self.assertIsNone(installer._find_windows_asset(
            {"assets": [wrong_repository]}, installer.KNOWN_WINDOWS_INSTALLER_ASSET_NAMES,
        ))

    def test_mirror_download_requires_official_release_url(self) -> None:
        destination = self.root_dir / "installer.exe"
        with patch.object(installer.urllib.request, "urlopen") as urlopen:
            ok, source = installer._download_with_mirrors(
                "https://example.test/Espanso-Win-Installer-x86_64.exe",
                str(destination),
            )
        self.assertFalse(ok)
        self.assertEqual(source, "")
        urlopen.assert_not_called()

    def test_mirror_settings_are_normalized_and_deduplicated(self) -> None:
        ok, message = installer.save_download_mirrors([
            "https://mirror.example/prefix",
            "https://mirror.example/prefix/",
            "",
        ])

        self.assertTrue(ok, message)
        self.assertEqual(installer.get_download_mirrors(), ["https://mirror.example/prefix/"])

    def test_default_mirror_funnel_order_and_direct_fallback(self) -> None:
        expected = [
            "https://v6.gh-proxy.org/",
            "https://cdn.gh-proxy.org/",
            "https://axisnow.gh-proxy.org/",
            "https://proxy.gitwarp.top/",
            "https://ghfast.top/",
            "https://gh-proxy.org/",
            "https://v4.gh-proxy.org/",
        ]
        self.assertEqual(installer.DEFAULT_DOWNLOAD_MIRRORS, expected)

        release_asset = installer.PINNED_WINDOWS_RELEASE["assets"][0]["browser_download_url"]
        candidates = installer._download_candidates(release_asset)
        self.assertEqual(candidates[:-1], [prefix + release_asset for prefix in expected])
        self.assertEqual(candidates[-1], release_asset)

    def test_mirror_funnel_stops_after_first_success(self) -> None:
        destination = self.root_dir / "installer.exe"
        release_asset = installer.PINNED_WINDOWS_RELEASE["assets"][0]["browser_download_url"]
        sources = []
        with patch.object(
            installer,
            "_download_file",
            side_effect=[False, False, True],
        ) as download:
            ok, source = installer._download_with_mirrors(
                release_asset,
                str(destination),
                expected_size=installer.PINNED_WINDOWS_RELEASE["assets"][0]["size"],
                source_cb=lambda *args: sources.append(args),
            )

        self.assertTrue(ok)
        self.assertEqual(source, "axisnow.gh-proxy.org")
        self.assertEqual(download.call_count, 3)
        self.assertEqual(sources, [
            ("v6.gh-proxy.org", 1, 8),
            ("cdn.gh-proxy.org", 2, 8),
            ("axisnow.gh-proxy.org", 3, 8),
        ])

    def test_funnel_retries_last_slow_source_without_cutoff_when_others_fail(self) -> None:
        destination = self.root_dir / "installer.exe"
        release_asset = installer.PINNED_WINDOWS_RELEASE["assets"][0]["browser_download_url"]
        attempts = []
        sources = []

        def fake_download(
            url, _destination, _progress_cb=None, _expected_size=0,
            enforce_low_speed=True, slow_cb=None,
        ):
            attempts.append((url, enforce_low_speed))
            if len(attempts) == 1:
                slow_cb(100 * 1024)
                return False
            if len(attempts) <= 8:
                return False
            return url == attempts[0][0] and not enforce_low_speed

        with patch.object(installer, "_download_file", side_effect=fake_download):
            ok, source = installer._download_with_mirrors(
                release_asset,
                str(destination),
                expected_size=installer.PINNED_WINDOWS_RELEASE["assets"][0]["size"],
                source_cb=lambda *args: sources.append(args),
            )

        self.assertTrue(ok)
        self.assertEqual(source, "v6.gh-proxy.org")
        self.assertEqual(len(attempts), 9)
        self.assertFalse(attempts[7][1])
        self.assertEqual(attempts[-1], (attempts[0][0], False))
        self.assertEqual(sources[-1], ("v6.gh-proxy.org", 9, 9))

    def test_switching_download_source_resets_progress_details(self) -> None:
        installer._set_state(
            "downloading", 50, "downloading",
            downloaded=10, total=20, speed="1 KB/s", source="first",
        )
        installer._set_state(
            "downloading", 20, "retrying",
            downloaded=0, total=20, speed="", source="second",
        )

        state = installer.get_install_state()
        self.assertEqual(state["downloaded"], 0)
        self.assertEqual(state["speed"], "")
        self.assertEqual(state["source"], "")

    def test_progress_state_update_can_skip_noisy_log_entry(self) -> None:
        with patch.object(installer.logger, "info") as info:
            installer._set_state(
                "downloading", 42, "progress",
                downloaded=5, total=10, speed="1 MB/s", source="mirror",
                log_state=False,
            )

        state = installer.get_install_state()
        self.assertEqual(state["progress"], 42)
        self.assertEqual(state["downloaded"], 5)
        self.assertEqual(state["source"], "")
        info.assert_not_called()

    def test_ensure_running_returns_immediately_when_already_running(self) -> None:
        with (
            patch.object(installer, "is_espanso_running", return_value=True),
            patch.object(installer.subprocess, "Popen") as popen,
        ):
            result = installer.ensure_running()

        self.assertEqual(result, (True, "核心服务运行中"))
        popen.assert_not_called()

    def test_concurrent_ensure_running_reuses_one_start_result(self) -> None:
        launch_entered = Event()
        waiter_entered = Event()
        release_launch = Event()
        running_checks = iter([False, True])
        process = SimpleNamespace(pid=42, poll=lambda: None, returncode=None)
        results = []

        class TrackingFuture(Future):
            def result(self, timeout=None):
                waiter_entered.set()
                return super().result(timeout=timeout)

        def launch(*_args, **_kwargs):
            launch_entered.set()
            if not release_launch.wait(5):
                raise TimeoutError("test did not release startup")
            return process

        def invoke():
            results.append(installer.ensure_running(timeout_seconds=2))

        with (
            patch.object(installer, "Future", TrackingFuture),
            patch.object(
                installer,
                "get_espanso_executable",
                return_value=r"C:\Espanso\espansod.exe",
            ),
            patch.object(
                installer,
                "is_espanso_running",
                side_effect=lambda: next(running_checks),
            ),
            patch.object(installer, "_check_process_running", return_value=False),
            patch.object(installer.subprocess, "Popen", side_effect=launch) as popen,
            patch.object(installer.time, "sleep"),
        ):
            leader = Thread(target=invoke)
            follower = Thread(target=invoke)
            leader.start()
            try:
                self.assertTrue(launch_entered.wait(5))
                follower.start()
                self.assertTrue(waiter_entered.wait(5))
            finally:
                release_launch.set()
                leader.join(5)
                if follower.ident is not None:
                    follower.join(5)

        self.assertFalse(leader.is_alive())
        self.assertFalse(follower.is_alive())
        self.assertEqual(
            results,
            [(True, "核心服务已启动"), (True, "核心服务已启动")],
        )
        popen.assert_called_once()
        with installer._ensure_running_lock:
            self.assertIsNone(installer._ensure_running_future)

    def test_concurrent_ensure_running_reuses_start_failure(self) -> None:
        launch_entered = Event()
        waiter_entered = Event()
        release_launch = Event()
        results = []

        class TrackingFuture(Future):
            def result(self, timeout=None):
                waiter_entered.set()
                return super().result(timeout=timeout)

        def launch(*_args, **_kwargs):
            launch_entered.set()
            if not release_launch.wait(5):
                raise TimeoutError("test did not release startup")
            raise OSError("access denied")

        def invoke():
            results.append(installer.ensure_running(timeout_seconds=2))

        with (
            patch.object(installer, "Future", TrackingFuture),
            patch.object(
                installer,
                "get_espanso_executable",
                return_value=r"C:\Espanso\espansod.exe",
            ),
            patch.object(installer, "is_espanso_running", return_value=False),
            patch.object(installer.subprocess, "Popen", side_effect=launch) as popen,
        ):
            leader = Thread(target=invoke)
            follower = Thread(target=invoke)
            leader.start()
            try:
                self.assertTrue(launch_entered.wait(5))
                follower.start()
                self.assertTrue(waiter_entered.wait(5))
            finally:
                release_launch.set()
                leader.join(5)
                if follower.ident is not None:
                    follower.join(5)

        self.assertFalse(leader.is_alive())
        self.assertFalse(follower.is_alive())
        self.assertEqual(
            results,
            [(False, "启动失败: access denied"), (False, "启动失败: access denied")],
        )
        popen.assert_called_once()
        with installer._ensure_running_lock:
            self.assertIsNone(installer._ensure_running_future)

    def test_ensure_running_preserves_start_timeout_result(self) -> None:
        process = SimpleNamespace(pid=42, poll=lambda: None, returncode=None)
        with (
            patch.object(
                installer,
                "get_espanso_executable",
                return_value=r"C:\Espanso\espansod.exe",
            ),
            patch.object(installer, "is_espanso_running", return_value=False),
            patch.object(installer, "_check_process_running", return_value=False),
            patch.object(installer.subprocess, "Popen", return_value=process),
            patch.object(installer.time, "sleep"),
        ):
            result = installer.ensure_running(timeout_seconds=2)

        self.assertEqual(result, (False, "启动超时"))

    def test_ensure_running_waits_beyond_default_timeout_for_first_run_wizard(self) -> None:
        callbacks = []
        running_checks = iter([False] * 13 + [True])
        process = SimpleNamespace(pid=42, poll=lambda: None, returncode=None)

        with (
            patch.object(installer, "get_espanso_executable", return_value=r"C:\Espanso\espansod.exe"),
            patch.object(installer, "is_espanso_running", side_effect=lambda: next(running_checks)),
            patch.object(installer, "_check_process_running", return_value=True),
            patch.object(installer.subprocess, "Popen", return_value=process) as popen,
            patch.object(installer.time, "sleep"),
        ):
            ok, message = installer.ensure_running(
                timeout_seconds=30,
                wait_callback=lambda *args: callbacks.append(args),
            )

        self.assertTrue(ok, message)
        self.assertEqual(callbacks[-1], (12, 30, True))
        self.assertEqual(popen.call_args.args[0], [r"C:\Espanso\espansod.exe", "start"])
        self.assertEqual(popen.call_args.kwargs["stdout"], installer.subprocess.DEVNULL)
        self.assertEqual(popen.call_args.kwargs["stderr"], installer.subprocess.DEVNULL)
        if installer.sys.platform == "win32":
            self.assertTrue(
                popen.call_args.kwargs["creationflags"] & installer.subprocess.CREATE_NO_WINDOW
            )

    def test_ensure_running_reports_closed_first_run_wizard_early(self) -> None:
        process = SimpleNamespace(pid=42, poll=lambda: None, returncode=None)
        bootstrap_states = iter(
            [True] + [False] * installer.ESPANSO_BOOTSTRAP_EXIT_GRACE_SECONDS
        )

        with (
            patch.object(installer, "get_espanso_executable", return_value=r"C:\Espanso\espansod.exe"),
            patch.object(installer, "is_espanso_running", return_value=False),
            patch.object(
                installer,
                "_check_process_running",
                side_effect=lambda: next(bootstrap_states),
            ),
            patch.object(installer.subprocess, "Popen", return_value=process),
            patch.object(installer.time, "sleep"),
        ):
            ok, message = installer.ensure_running(timeout_seconds=30)

        self.assertFalse(ok)
        self.assertIn("初始设置窗口已关闭", message)

    def test_ensure_running_can_wait_without_launching_duplicate_process(self) -> None:
        running_checks = iter([False, False, True])
        with (
            patch.object(installer, "get_espanso_executable", return_value=r"C:\Espanso\espansod.exe"),
            patch.object(installer, "is_espanso_running", side_effect=lambda: next(running_checks)),
            patch.object(installer, "_check_process_running", return_value=True),
            patch.object(installer.subprocess, "Popen") as popen,
            patch.object(installer.time, "sleep"),
        ):
            ok, message = installer.ensure_running(
                timeout_seconds=10,
                launch_if_needed=False,
            )

        self.assertTrue(ok, message)
        popen.assert_not_called()

    def test_runtime_directory_parser_accepts_prefixed_output(self) -> None:
        runtime = self.root_dir / "runtime"
        runtime.mkdir()
        with patch.object(
            installer,
            "_run_espanso_setup_command",
            return_value=(True, f"Runtime: {runtime}"),
        ):
            self.assertEqual(
                installer._discover_runtime_dir(r"C:\Espanso\espansod.exe"),
                runtime.resolve(),
            )

    def test_silent_first_run_sets_verified_preferences_without_modifying_path(self) -> None:
        runtime = self.root_dir / "runtime"
        runtime.mkdir()
        startup = self.root_dir / "Startup" / "espanso.lnk"
        commands = []

        def run_command(_executable, args, timeout=30):
            commands.append((list(args), timeout))
            return True, "ok"

        with (
            patch.object(installer, "get_espanso_executable", return_value=r"C:\Espanso\espansod.exe"),
            patch.object(installer, "get_espanso_version", return_value="espanso 2.4.0"),
            patch.object(installer, "_discover_runtime_dir", return_value=runtime),
            patch.object(installer, "_espanso_startup_shortcut", return_value=startup),
            patch.object(installer, "_check_process_running", return_value=False),
            patch.object(installer, "_run_espanso_setup_command", side_effect=run_command),
            patch.object(installer, "ensure_running", return_value=(True, "started")) as ensure,
        ):
            status, message = installer._complete_first_run_silently()

        self.assertEqual(status, installer.SILENT_SETUP_COMPLETE, message)
        for key in installer.SILENT_SETUP_KVS_VALUES:
            self.assertEqual((runtime / "kvs" / key).read_text(encoding="ascii"), "true")
        self.assertEqual(commands, [(["service", "register"], 30)])
        self.assertFalse(any("env-path" in args for args, _timeout in commands))
        self.assertEqual(ensure.call_args.kwargs["timeout_seconds"], 60)

    def test_silent_first_run_rolls_back_preferences_and_registration_on_start_failure(self) -> None:
        runtime = self.root_dir / "runtime"
        kvs = runtime / "kvs"
        kvs.mkdir(parents=True)
        (kvs / "has_completed_wizard").write_text("false", encoding="ascii")
        (kvs / "has_displayed_welcome").write_text("false", encoding="ascii")
        startup = self.root_dir / "Startup" / "espanso.lnk"
        commands = []

        def run_command(_executable, args, timeout=30):
            commands.append((list(args), timeout))
            return True, "ok"

        with (
            patch.object(installer, "get_espanso_executable", return_value=r"C:\Espanso\espansod.exe"),
            patch.object(installer, "get_espanso_version", return_value="2.4.0"),
            patch.object(installer, "_discover_runtime_dir", return_value=runtime),
            patch.object(installer, "_espanso_startup_shortcut", return_value=startup),
            patch.object(installer, "_check_process_running", return_value=False),
            patch.object(installer, "_run_espanso_setup_command", side_effect=run_command),
            patch.object(installer, "ensure_running", return_value=(False, "failed")),
        ):
            status, _message = installer._complete_first_run_silently()

        self.assertEqual(status, installer.SILENT_SETUP_FALLBACK)
        self.assertEqual((kvs / "has_completed_wizard").read_text(encoding="ascii"), "false")
        self.assertEqual((kvs / "has_displayed_welcome").read_text(encoding="ascii"), "false")
        self.assertFalse((kvs / "has_selected_auto_start_option").exists())
        self.assertEqual(commands, [
            (["service", "register"], 30),
            (["service", "unregister"], 30),
        ])

    def test_silent_setup_version_gate_covers_verified_2_4_line(self) -> None:
        for version, expected in (
            ("2.4.0", True),
            ("2.4.1", True),
            ("2.9.0", True),
            ("2.3.9", False),
            ("3.0.0", False),
            ("", False),
            ("unknown", False),
        ):
            self.assertIs(
                installer._is_silent_setup_supported(version), expected, version,
            )

    def test_silent_first_run_unknown_version_uses_official_fallback_without_writes(self) -> None:
        runtime = self.root_dir / "runtime"
        runtime.mkdir()
        with (
            patch.object(installer, "get_espanso_executable", return_value=r"C:\Espanso\espansod.exe"),
            patch.object(installer, "get_espanso_version", return_value="3.0.0"),
            patch.object(installer, "_discover_runtime_dir") as runtime_dir,
            patch.object(installer, "_run_espanso_setup_command") as command,
        ):
            status, _message = installer._complete_first_run_silently()

        self.assertEqual(status, installer.SILENT_SETUP_FALLBACK)
        runtime_dir.assert_not_called()
        command.assert_not_called()
        self.assertFalse((runtime / "kvs").exists())

    def test_silent_first_run_preserves_completed_user_preferences(self) -> None:
        runtime = self.root_dir / "runtime"
        kvs = runtime / "kvs"
        kvs.mkdir(parents=True)
        (kvs / "has_completed_wizard").write_text("true", encoding="ascii")
        (kvs / "has_selected_auto_start_option").write_text("false", encoding="ascii")

        with (
            patch.object(installer, "get_espanso_executable", return_value=r"C:\Espanso\espansod.exe"),
            patch.object(installer, "get_espanso_version", return_value="2.4.0"),
            patch.object(installer, "_discover_runtime_dir", return_value=runtime),
            patch.object(installer, "_run_espanso_setup_command") as command,
            patch.object(installer, "ensure_running") as ensure,
        ):
            status, _message = installer._complete_first_run_silently()

        self.assertEqual(status, installer.SILENT_SETUP_NOT_NEEDED)
        self.assertEqual(
            (kvs / "has_selected_auto_start_option").read_text(encoding="ascii"),
            "false",
        )
        command.assert_not_called()
        ensure.assert_not_called()

    def test_existing_official_setup_wait_does_not_launch_duplicate_process(self) -> None:
        with (
            patch.object(
                installer,
                "_complete_first_run_silently",
                return_value=(installer.SILENT_SETUP_BLOCKED, "already open"),
            ),
            patch.object(installer, "ensure_running", return_value=(True, "started")) as ensure,
        ):
            ok, message = installer._finish_espanso_setup()

        self.assertTrue(ok, message)
        self.assertFalse(ensure.call_args.kwargs["launch_if_needed"])

    def _write_portable_zip(self, path, members) -> None:
        with zipfile.ZipFile(path, "w") as archive:
            for name, content in members:
                if content is None:
                    archive.writestr(name.rstrip("/") + "/", "")
                else:
                    archive.writestr(name, content)

    def test_portable_archive_deploys_without_markers_or_launcher_cruft(self) -> None:
        archive = self.root_dir / "portable.zip"
        self._write_portable_zip(archive, [
            ("espanso-portable/espansod.exe", b"daemon"),
            ("espanso-portable/espanso.cmd", b"shim"),
            ("espanso-portable/icon.ico", b"icon"),
            ("espanso-portable/vcruntime140.dll", b"dll"),
            ("espanso-portable/.espanso", None),
            ("espanso-portable/.espanso-runtime", None),
            ("espanso-portable/START_ESPANSO.bat", b"start"),
            ("espanso-portable/README.txt", b"readme"),
        ])
        install_dir = self.root_dir / "Programs" / "Espanso"

        with patch.object(installer, "_portable_install_dir", return_value=install_dir):
            self.assertTrue(installer._install_portable_archive(str(archive)))

        self.assertTrue((install_dir / "espansod.exe").is_file())
        self.assertTrue((install_dir / "espanso.cmd").is_file())
        self.assertFalse((install_dir / ".espanso").exists())
        self.assertFalse((install_dir / ".espanso-runtime").exists())
        self.assertFalse((install_dir / "START_ESPANSO.bat").exists())
        self.assertFalse((install_dir / "README.txt").exists())

    def test_portable_archive_rejects_path_traversal(self) -> None:
        archive = self.root_dir / "portable.zip"
        self._write_portable_zip(archive, [
            ("espanso-portable/espansod.exe", b"daemon"),
            ("espanso-portable/../evil.txt", b"evil"),
        ])
        install_dir = self.root_dir / "Programs" / "Espanso"

        with patch.object(installer, "_portable_install_dir", return_value=install_dir):
            self.assertFalse(installer._install_portable_archive(str(archive)))

        self.assertFalse((self.root_dir / "Programs" / "evil.txt").exists())
        self.assertFalse((self.root_dir / "evil.txt").exists())
        self.assertFalse(install_dir.exists())

    def test_portable_archive_requires_daemon_binary(self) -> None:
        archive = self.root_dir / "portable.zip"
        self._write_portable_zip(archive, [
            ("espanso-portable/README.txt", b"readme"),
        ])
        install_dir = self.root_dir / "Programs" / "Espanso"

        with patch.object(installer, "_portable_install_dir", return_value=install_dir):
            self.assertFalse(installer._install_portable_archive(str(archive)))
        self.assertFalse(install_dir.exists())

    def test_portable_archive_restores_existing_dir_on_failure(self) -> None:
        install_dir = self.root_dir / "Programs" / "Espanso"
        install_dir.mkdir(parents=True)
        (install_dir / "old-marker.txt").write_text("keep", encoding="utf-8")
        archive = self.root_dir / "portable.zip"
        self._write_portable_zip(archive, [
            ("espanso-portable/espansod.exe", b"daemon"),
            ("espanso-portable/sub/nested.dll", b"dll"),
        ])
        original_rename = Path.rename

        def fail_staging_rename(self_path, target):
            if ".amber-espanso-" in str(self_path):
                raise OSError("locked")
            return original_rename(self_path, target)

        with (
            patch.object(installer, "_portable_install_dir", return_value=install_dir),
            patch.object(installer.Path, "rename", fail_staging_rename),
        ):
            self.assertFalse(installer._install_portable_archive(str(archive)))

        self.assertTrue((install_dir / "old-marker.txt").is_file())

    def test_portable_asset_is_preferred_and_installer_never_runs(self) -> None:
        portable_members = [
            ("espanso-portable/espansod.exe", b"daemon"),
            ("espanso-portable/espanso.cmd", b"shim"),
            ("espanso-portable/.espanso", None),
        ]
        release = {"assets": [
            {
                "name": "Espanso-Win-Portable-x86_64.zip",
                "browser_download_url": (
                    "https://github.com/espanso/espanso/releases/download/"
                    "v9.9.9/Espanso-Win-Portable-x86_64.zip"
                ),
                "size": 10,
                "digest": "sha256:" + "1" * 64,
            },
            {
                "name": "Espanso-Win-Installer-x86_64.exe",
                "browser_download_url": (
                    "https://github.com/espanso/espanso/releases/download/"
                    "v9.9.9/Espanso-Win-Installer-x86_64.exe"
                ),
                "size": 10,
                "digest": "sha256:" + "2" * 64,
            },
        ]}
        install_dir = self.root_dir / "Programs" / "Espanso"
        installed_checks = iter([False, True])

        def fake_download(url, destination, *_args, **_kwargs):
            if url.endswith(".zip"):
                self._write_portable_zip(Path(destination), portable_members)
            else:
                Path(destination).write_bytes(b"installer")
            return True, "test-mirror"

        with (
            patch.object(installer, "is_espanso_installed", side_effect=lambda: next(installed_checks)),
            patch.object(installer, "get_latest_release", return_value=(True, release)),
            patch.object(installer, "_download_with_mirrors", side_effect=fake_download),
            patch.object(installer, "_verify_asset_digest", return_value=True),
            patch.object(installer, "_portable_install_dir", return_value=install_dir),
            patch.object(installer.subprocess, "run") as run,
            patch.object(installer.subprocess, "Popen") as popen,
            patch.object(installer.os, "startfile", create=True) as startfile,
            patch.object(installer, "_init_paths"),
            patch.object(installer, "_finish_espanso_setup", return_value=(True, "started")),
        ):
            installer._install_thread()

        state = installer.get_install_state()
        self.assertEqual(state["stage"], "done", state.get("error"))
        self.assertTrue((install_dir / "espansod.exe").is_file())
        self.assertFalse((install_dir / ".espanso").exists())
        run.assert_not_called()
        popen.assert_not_called()
        startfile.assert_not_called()

    def test_tampered_fallback_installer_is_never_executed(self) -> None:
        def fake_download(_url, destination, *_args, **_kwargs):
            with open(destination, "wb") as file:
                file.write(b"tampered")
            return True, "test-mirror"

        with (
            patch.object(installer, "is_espanso_installed", return_value=False),
            patch.object(installer, "get_latest_release", return_value=(False, {"error": "offline"})),
            patch.object(installer, "_download_with_mirrors", side_effect=fake_download),
            patch.object(installer.subprocess, "run") as run,
        ):
            installer._install_thread()

        self.assertEqual(installer.get_install_state()["stage"], "error")
        self.assertIn("完整性校验失败", installer.get_install_state()["error"])
        run.assert_not_called()

    def test_verified_fallback_uses_inno_silent_flags(self) -> None:
        installed_checks = iter([False, True, True])

        with (
            patch.object(installer, "is_espanso_installed", side_effect=lambda: next(installed_checks)),
            patch.object(installer, "get_latest_release", return_value=(False, {"error": "offline"})),
            patch.object(installer, "_download_with_mirrors", return_value=(True, "test-mirror")),
            patch.object(installer, "_verify_asset_digest", return_value=True) as verify,
            patch.object(installer.subprocess, "run", return_value=SimpleNamespace(returncode=0)) as run,
            patch.object(installer, "_init_paths"),
            patch.object(installer, "_finish_espanso_setup", return_value=(True, "started")) as finish,
            patch.object(installer, "_set_state", wraps=installer._set_state) as set_state,
        ):
            installer._install_thread()

        command = run.call_args.args[0]
        self.assertEqual(command[1:], ['/VERYSILENT', '/NORESTART', '/SUPPRESSMSGBOXES'])
        self.assertTrue(verify.call_args.args[1].startswith("sha256:"))
        visible_messages = "\n".join(
            str(call.args[2]) for call in set_state.call_args_list if len(call.args) >= 3
        )
        self.assertNotIn("test-mirror", visible_messages)
        finish.assert_called_once_with()
        self.assertEqual(installer.get_install_state()["stage"], "done")

    def test_incomplete_first_run_setup_reports_recoverable_error(self) -> None:
        installed_checks = iter([False, True, True])

        with (
            patch.object(installer, "is_espanso_installed", side_effect=lambda: next(installed_checks)),
            patch.object(installer, "get_latest_release", return_value=(False, {"error": "offline"})),
            patch.object(installer, "_download_with_mirrors", return_value=(True, "test-mirror")),
            patch.object(installer, "_verify_asset_digest", return_value=True),
            patch.object(
                installer.subprocess,
                "run",
                return_value=SimpleNamespace(returncode=0),
            ),
            patch.object(installer, "_init_paths"),
            patch.object(
                installer,
                "_finish_espanso_setup",
                return_value=(False, "Espanso 初始设置窗口已关闭，服务尚未启动"),
            ),
        ):
            installer._install_thread()

        state = installer.get_install_state()
        self.assertEqual(state["stage"], "error")
        self.assertIn("初始设置", state["error"])
        self.assertIn("重新检测", state["error"])


if __name__ == "__main__":
    import unittest

    unittest.main()
