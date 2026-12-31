from __future__ import annotations

import os
from unittest.mock import patch

from Api import Api
from _test_support import IsolatedEspansoTestCase
from helper import auto_backup, backup, store


class FakeTimer:
    instances: list["FakeTimer"] = []

    def __init__(self, interval, callback):
        self.interval = interval
        self.callback = callback
        self.daemon = False
        self.started = False
        self.cancelled = False
        self.instances.append(self)

    def start(self):
        self.started = True

    def cancel(self):
        self.cancelled = True


class AutoBackupTests(IsolatedEspansoTestCase):
    def test_exception_rearms_timer_but_stale_callback_does_not(self):
        self._save_settings(enabled=True)
        with patch.object(auto_backup.threading, 'Timer', FakeTimer), \
             patch.object(auto_backup, 'run_backup_now', side_effect=OSError('disk')) as run:
            auto_backup.start()
            old = FakeTimer.instances[-1]
            old.callback()
            self.assertEqual(len(FakeTimer.instances), 2)
            auto_backup.restart()
            count = len(FakeTimer.instances)
            old.callback()
            self.assertEqual(len(FakeTimer.instances), count)
            self.assertEqual(run.call_count, 1)

    def test_restart_during_callback_does_not_schedule_twice(self):
        self._save_settings(enabled=True)
        with patch.object(auto_backup.threading, 'Timer', FakeTimer):
            auto_backup.start()
            with patch.object(auto_backup, 'run_backup_now', side_effect=lambda: (auto_backup.restart(), (True, 'ok'))[1]):
                FakeTimer.instances[-1].callback()
            self.assertEqual(len(FakeTimer.instances), 2)

    def setUp(self) -> None:
        super().setUp()
        auto_backup.stop()
        FakeTimer.instances.clear()

    def tearDown(self) -> None:
        auto_backup.stop()
        super().tearDown()

    def _save_settings(self, **settings) -> None:
        config = store.load_config()
        config["app_settings"]["auto_backup"] = {
            "enabled": False,
            "interval": 60,
            "max_backups": 10,
            **settings,
        }
        self.assertTrue(store.save_config(config))

    def test_disabled_scheduler_does_not_create_timer(self) -> None:
        self._save_settings(enabled=False)
        with patch.object(auto_backup.threading, "Timer", FakeTimer):
            auto_backup.start()
        self.assertFalse(auto_backup.is_running())
        self.assertEqual(FakeTimer.instances, [])

    def test_enabled_scheduler_uses_configured_interval_and_restart_cancels_old_timer(self) -> None:
        self._save_settings(enabled=True, interval=30)
        with patch.object(auto_backup.threading, "Timer", FakeTimer):
            auto_backup.start()
            first = FakeTimer.instances[-1]
            self.assertEqual(first.interval, 30 * 60)
            self.assertTrue(first.started)

            auto_backup.restart()
            self.assertTrue(first.cancelled)
            self.assertEqual(len(FakeTimer.instances), 2)

    def test_run_backup_now_prunes_only_managed_backup_files(self) -> None:
        self._save_settings(enabled=True, max_backups=2)
        backup_dir = backup.get_backup_dir()
        for index in range(4):
            path = backup_dir / f"amber_auto_backup_20260101_00000{index}.zip"
            path.write_bytes(b"old")
            os.utime(path, (index + 1, index + 1))
        custom = backup_dir / "keep-custom.zip"
        custom.write_bytes(b"custom")
        manual = backup_dir / 'amber_backup_manual.zip'
        manual.write_bytes(b'manual')

        success, message = auto_backup.run_backup_now()
        self.assertTrue(success, message)
        self.assertEqual(len(list(backup_dir.glob("amber_auto_backup_*.zip"))), 2)
        self.assertTrue(custom.exists())
        self.assertTrue(manual.exists())

    def test_app_settings_update_restarts_scheduler(self) -> None:
        with patch.object(auto_backup, "restart") as restart:
            result = Api().update_app_settings({
                "auto_backup": {"enabled": True, "interval": 60, "max_backups": 10}
            })
        self.assertTrue(result["success"])
        restart.assert_called_once_with()


if __name__ == "__main__":
    import unittest

    unittest.main()
