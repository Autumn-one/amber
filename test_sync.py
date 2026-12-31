from __future__ import annotations

from threading import Event, Thread
from types import SimpleNamespace
from unittest.mock import Mock, patch
from defusedxml.common import EntitiesForbidden

from _test_support import IsolatedEspansoTestCase
from helper import auto_sync, git_sync, sync_common, sync_events, webdav_sync


class FakeTimer:
    instances = []

    def __init__(self, interval, callback):
        self.interval = interval
        self.callback = callback
        self.daemon = False
        self.started = False
        self.cancelled = False
        self.__class__.instances.append(self)

    def start(self):
        self.started = True

    def cancel(self):
        self.cancelled = True


class AutoSyncSchedulerTests(IsolatedEspansoTestCase):
    def setUp(self) -> None:
        super().setUp()
        FakeTimer.instances.clear()
        with auto_sync._state_lock:
            auto_sync._sync_timer = None
            auto_sync._running = False
            auto_sync._generation = 0

    def tearDown(self) -> None:
        with auto_sync._state_lock:
            timer = auto_sync._sync_timer
            auto_sync._sync_timer = None
            auto_sync._running = False
            auto_sync._generation += 1
        if timer:
            timer.cancel()
        super().tearDown()

    def test_tick_schedules_exactly_one_successor(self) -> None:
        with (
            patch.object(auto_sync.threading, "Timer", FakeTimer),
            patch.object(
                auto_sync,
                "_get_sync_config",
                return_value={"auto_sync": True, "sync_interval": 15},
            ),
            patch.object(sync_events, "sync_all", return_value={}) as sync_all,
        ):
            auto_sync.start()
            first = FakeTimer.instances[0]
            first.callback()

        self.assertEqual(len(FakeTimer.instances), 2)
        self.assertTrue(first.cancelled)
        self.assertTrue(FakeTimer.instances[1].started)
        self.assertIs(auto_sync._sync_timer, FakeTimer.instances[1])
        sync_all.assert_called_once_with(force=False)

    def test_restart_while_tick_runs_keeps_only_new_generation_timer(self) -> None:
        entered = Event()
        release = Event()

        def blocking_sync(*, force=False):
            entered.set()
            self.assertTrue(release.wait(5))
            return {}

        with (
            patch.object(auto_sync.threading, "Timer", FakeTimer),
            patch.object(
                auto_sync,
                "_get_sync_config",
                return_value={"auto_sync": True, "sync_interval": 30},
            ),
            patch.object(sync_events, "sync_all", side_effect=blocking_sync),
        ):
            auto_sync.start()
            stale_timer = FakeTimer.instances[0]
            worker = Thread(target=stale_timer.callback)
            worker.start()
            self.assertTrue(entered.wait(5))

            auto_sync.restart()
            current_timer = FakeTimer.instances[1]
            release.set()
            worker.join(5)

        self.assertFalse(worker.is_alive())
        self.assertEqual(len(FakeTimer.instances), 2)
        self.assertTrue(stale_timer.cancelled)
        self.assertTrue(current_timer.started)
        self.assertFalse(current_timer.cancelled)
        self.assertIs(auto_sync._sync_timer, current_timer)

    def test_stopped_generation_does_not_sync_or_reschedule(self) -> None:
        with (
            patch.object(auto_sync.threading, "Timer", FakeTimer),
            patch.object(
                auto_sync,
                "_get_sync_config",
                return_value={"auto_sync": True, "sync_interval": 30},
            ),
            patch.object(sync_events, "sync_all") as sync_all,
        ):
            auto_sync.start()
            stale_timer = FakeTimer.instances[0]
            auto_sync.stop()
            stale_timer.callback()

        self.assertEqual(len(FakeTimer.instances), 1)
        self.assertTrue(stale_timer.cancelled)
        self.assertIsNone(auto_sync._sync_timer)
        sync_all.assert_not_called()


class SyncCoordinatorTests(IsolatedEspansoTestCase):
    def test_stale_change_callbacks_cannot_displace_a_new_timer_or_retry_after_cleanup(self):
        FakeTimer.instances.clear()
        self.addCleanup(sync_events.cleanup)
        with (patch.object(sync_events.threading, 'Timer', FakeTimer),
              patch.object(sync_events, '_get_sync_settings', return_value={}),
              patch.object(sync_events, '_is_git_enabled', return_value=True)):
            sync_events.notify_change()
            first = FakeTimer.instances[-1]
            sync_events.notify_change()
            second = FakeTimer.instances[-1]
            first.callback()
            self.assertIs(sync_events._debounce_timer, second)
            with sync_events._sync_run_lock:
                second.callback()
            retry = FakeTimer.instances[-1]
            self.assertIsNot(retry, second)
            self.assertTrue(retry.started)
            with patch.object(sync_events, 'sync_all', return_value={}) as run:
                retry.callback()
                self.assertEqual(run.call_count, 1)
                sync_events.notify_change()
                cancelled = FakeTimer.instances[-1]
                sync_events.cleanup()
                cancelled.callback()
                self.assertEqual(run.call_count, 1)
                self.assertIsNone(sync_events._debounce_timer)


    def test_manual_git_operations_update_only_their_own_baseline(self):
        from Api import Api
        api = Api()
        sync_common.set_last_sync_hash('webdav', 'previous')
        with (patch.object(sync_events, "notify_change") as notify,
              patch.object(auto_sync, "restart") as restart,
              patch("helper.auto_backup.restart") as backup_restart):
            for operation, call in [('pull_changes', api.git_pull),
                                    ('sync_with_remote', api.git_sync_with_remote),
                                    ('resolve_conflict', lambda: api.resolve_git_conflict('local'))]:
                sync_common.set_last_sync_hash('git', 'old')
                with patch.object(git_sync, operation, return_value=(False, 'failure')):
                    self.assertFalse(call()['success'])
                self.assertEqual(sync_common.get_last_sync_hash('git'), 'old')
                def apply(*args):
                    self.assertTrue(sync_events._sync_run_lock.locked())
                    return True, 'ok'
                with patch.object(git_sync, operation, side_effect=apply):
                    self.assertTrue(call()['success'])
                self.assertEqual(sync_common.get_last_sync_hash('git'), sync_common.compute_config_hash(self.config_dir))
                self.assertEqual(sync_common.get_last_sync_hash('webdav'), 'previous')
            with patch.object(git_sync, 'restore_to_commit', return_value=(True, 'ok')):
                self.assertTrue(api.restore_git_commit('a' * 40)['success'])
            self.assertEqual(sync_common.get_last_sync_hash('webdav'), sync_common.compute_config_hash(self.config_dir))
            self.assertEqual(restart.call_count, 4)
            self.assertEqual(backup_restart.call_count, 4)
            notify.assert_not_called()


    def test_providers_recheck_dependencies_after_an_initial_import_failure(self):
        with (patch.object(git_sync, 'GIT_AVAILABLE', False),
              patch.object(git_sync, 'is_git_available', return_value=True) as available):
            self.assertFalse(git_sync.is_repo_initialized())
            available.assert_called_once()
        with (patch.object(webdav_sync, 'WEBDAV_AVAILABLE', False),
              patch.object(webdav_sync, 'is_webdav_available', return_value=True) as available,
              patch.object(webdav_sync, 'get_webdav_settings', return_value={})):
            self.assertIn('配置不完整', webdav_sync.upload_config()[1])
            available.assert_called_once()


    def test_config_hash_prunes_ignored_subtrees_but_tracks_real_files(self):
        def snapshot():
            return sync_common.compute_config_hash(self.config_dir)

        path = self.write_match_file('base.yml', [])
        before = snapshot()
        for name in sync_common.EXCLUDE_DIRS:
            ignored = self.config_dir / name / 'sub' / 'change.yml'
            ignored.parent.mkdir(parents=True)
            ignored.write_text('ignored')
            self.assertEqual(snapshot(), before, name)
        path.write_text('matches: [] # updated')
        changed = snapshot()
        self.assertNotEqual(changed, before)
        path.rename(self.match_dir / 'changed.yml')
        self.assertNotEqual(snapshot(), changed)


    def test_change_notification_is_not_scheduled_without_enabled_provider(self) -> None:
        with (
            patch.object(sync_events, "_get_sync_settings", return_value={"sync_on_change": True}),
            patch.object(sync_events, "_is_git_enabled", return_value=False),
            patch.object(sync_events, "_is_webdav_enabled", return_value=False),
            patch.object(sync_events.threading, "Timer") as timer,
        ):
            sync_events.notify_change()
        timer.assert_not_called()

    def test_force_uploads_webdav_even_when_hash_is_unchanged(self) -> None:
        with (
            patch.object(sync_events, "_is_git_enabled", return_value=False),
            patch.object(sync_events, "_is_webdav_enabled", return_value=True),
            patch.object(sync_events, "_is_webdav_ready", return_value=True),
            patch.object(sync_common, "compute_config_hash", return_value="same"),
            patch.object(sync_common, "get_last_sync_hash", return_value="same"),
            patch.object(sync_common, "set_last_sync_hash") as set_hash,
            patch.object(webdav_sync, "upload_config", return_value=(True, "uploaded")) as upload,
        ):
            result = sync_events.sync_all(force=True)

        self.assertEqual(result["webdav"], (True, "uploaded"))
        upload.assert_called_once_with()
        set_hash.assert_called_once_with("webdav", "same")

    def test_automatic_sync_skips_unchanged_webdav_upload(self) -> None:
        with (
            patch.object(sync_events, "_is_git_enabled", return_value=False),
            patch.object(sync_events, "_is_webdav_enabled", return_value=True),
            patch.object(sync_events, "_is_webdav_ready", return_value=True),
            patch.object(sync_common, "compute_config_hash", return_value="same"),
            patch.object(sync_common, "get_last_sync_hash", return_value="same"),
            patch.object(webdav_sync, "upload_config") as upload,
        ):
            result = sync_events.sync_all(force=False)

        self.assertTrue(result["webdav"][0])
        upload.assert_not_called()

    def test_failed_git_sync_does_not_advance_hash(self) -> None:
        with (
            patch.object(sync_events, "_is_git_enabled", return_value=True),
            patch.object(sync_events, "_is_git_ready", return_value=True),
            patch.object(sync_events, "_is_webdav_enabled", return_value=False),
            patch.object(sync_common, "compute_config_hash", return_value="local"),
            patch.object(sync_common, "get_last_sync_hash", return_value="old"),
            patch.object(sync_common, "set_last_sync_hash") as set_hash,
            patch.object(git_sync, "sync_with_remote", return_value=(False, "push failed")),
        ):
            result = sync_events.sync_all(force=False)

        self.assertEqual(result["git"], (False, "push failed"))
        set_hash.assert_not_called()

    def test_sync_metadata_updates_preserve_other_providers(self) -> None:
        sync_common.set_last_sync_hash("git", "git-hash")
        sync_common.set_last_sync_hash("webdav", "webdav-hash")
        self.assertEqual(sync_common.get_last_sync_hash("git"), "git-hash")
        self.assertEqual(sync_common.get_last_sync_hash("webdav"), "webdav-hash")


class WebDavTests(IsolatedEspansoTestCase):
    settings = {
        "server_url": "https://dav.example.test",
        "username": "user",
        "password": "secret",
        "remote_path": "/Amber/",
    }

    def test_single_file_upload_failure_is_reported(self) -> None:
        self.write_match_file("base.yml", [{"trigger": ":x", "replace": "x"}])
        with (
            patch.object(webdav_sync, "WEBDAV_AVAILABLE", True),
            patch.object(webdav_sync, "get_webdav_settings", return_value=self.settings),
            patch.object(webdav_sync, "_ensure_remote_dirs"),
            patch.object(webdav_sync, "_mkcol"),
            patch.object(webdav_sync, "_put_file", side_effect=RuntimeError("network")),
        ):
            success, message = webdav_sync.upload_config()

        self.assertFalse(success)
        self.assertIn("上传部分失败", message)
        self.assertIn("base.yml", message)

    def test_remote_path_encodes_decoded_names_once_and_preserves_server_prefix(self):
        settings = {**self.settings, "server_url": "https://dav.example.test/dav/", "remote_path": "Amber//子 目录"}
        root = webdav_sync._remote_root(settings)
        self.assertEqual(root, "/Amber/子 目录/")
        self.assertEqual(webdav_sync._url(settings, root + "#a%20b.yml"),
                         "https://dav.example.test/dav/Amber/%E5%AD%90%20%E7%9B%AE%E5%BD%95/%23a%2520b.yml")
        with patch.object(webdav_sync, "_mkcol") as mkdir:
            webdav_sync._ensure_remote_dirs(settings, root)
            self.assertEqual([args.args[1] for args in mkdir.call_args_list], ['/Amber/', root])

    def test_http_upload_has_timeout(self) -> None:
        local = self.config_dir / "payload.yml"
        local.write_text("matches: []\n", encoding="utf-8")
        response = SimpleNamespace(status_code=201)
        with patch.object(webdav_sync.requests, "put", return_value=response) as put:
            webdav_sync._put_file(self.settings, "/Amber/payload.yml", str(local))
        self.assertEqual(put.call_args.kwargs["timeout"], webdav_sync.HTTP_TIMEOUT)

    def test_propfind_decodes_unicode_and_rejects_unsafe_names(self) -> None:
        def response_for(href: str):
            xml = (
                '<d:multistatus xmlns:d="DAV:"><d:response>'
                f'<d:href>{href}</d:href><d:propstat><d:prop><d:resourcetype />'
                '</d:prop></d:propstat></d:response></d:multistatus>'
            )
            return SimpleNamespace(status_code=207, text=xml, content=xml.encode())

        with patch.object(
            webdav_sync.requests, "request",
            return_value=response_for("/Amber/version/%E6%B5%8B%E8%AF%95.yml"),
        ):
            self.assertEqual(webdav_sync._list_remote_dir(self.settings, "/Amber/version/"), ["测试.yml"])

        with patch.object(
            webdav_sync.requests, "request",
            return_value=response_for("/Amber/version/%2E%2E"),
        ):
            with self.assertRaises(ValueError):
                webdav_sync._list_remote_dir(self.settings, "/Amber/version/")

    def test_propfind_rejects_xml_entities(self) -> None:
        xml = (
            '<!DOCTYPE x [<!ENTITY payload "boom">]>'
            '<d:multistatus xmlns:d="DAV:"><d:response>'
            '<d:href>/Amber/version/&payload;</d:href>'
            '</d:response></d:multistatus>'
        )
        response = SimpleNamespace(status_code=207, text=xml, content=xml.encode())
        with patch.object(webdav_sync.requests, "request", return_value=response):
            with self.assertRaises(EntitiesForbidden):
                webdav_sync._list_remote_dir(self.settings, "/Amber/version/")

    def test_partial_download_is_reported_as_failure(self) -> None:
        with (
            patch.object(webdav_sync, "WEBDAV_AVAILABLE", True),
            patch.object(webdav_sync, "get_webdav_settings", return_value=self.settings),
            patch.object(webdav_sync, "_get_client", return_value=Mock()),
            patch.object(webdav_sync, "_list_remote_dir", return_value=["broken.yml"]),
            patch.object(webdav_sync, "_get_file", side_effect=RuntimeError("network")),
        ):
            success, message = webdav_sync.download_config(True, "amber_config_20260101_000000")

        self.assertFalse(success)
        self.assertIn("下载部分失败", message)

    def test_remote_delete_is_confined_to_configured_backup_root(self) -> None:
        with (
            patch.object(webdav_sync, "WEBDAV_AVAILABLE", True),
            patch.object(webdav_sync, "get_webdav_settings", return_value=self.settings),
            patch.object(webdav_sync, "_delete", return_value=True) as delete,
        ):
            success, _ = webdav_sync.delete_remote_backup("/other/amber_config_20260101_000000")
        self.assertTrue(success)
        delete.assert_called_once_with(self.settings, "/Amber/amber_config_20260101_000000/")

        success, _ = webdav_sync.delete_remote_backup("/Amber/../other")
        self.assertFalse(success)


if __name__ == "__main__":
    import unittest

    unittest.main()
