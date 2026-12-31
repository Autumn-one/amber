from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from helper import single_instance


class SingleInstanceIdentityTests(unittest.TestCase):
    def test_frozen_instance_requires_exact_executable_path(self) -> None:
        processes = {42: (1, "Amber.exe")}
        with (
            patch.object(single_instance.sys, "frozen", True, create=True),
            patch.object(single_instance, "_current_process_image_path", return_value=r"C:\Apps\Amber\Amber.exe"),
        ):
            self.assertTrue(single_instance._is_expected_amber_process(42, processes, {
                "executable_path": r"C:\Apps\Amber\Amber.exe", "command_line": "",
            }))
            self.assertFalse(single_instance._is_expected_amber_process(42, processes, {
                "executable_path": r"D:\Other\Amber.exe", "command_line": "",
            }))

    def test_dev_instance_requires_same_project_python_and_main_command(self) -> None:
        root = Path(r"C:\work\espanso-gui2")
        python = root / ".venv" / "Scripts" / "python.exe"
        processes = {42: (1, "python.exe")}
        with (
            patch.object(single_instance.sys, "frozen", False, create=True),
            patch.object(single_instance, "_current_process_image_path", return_value=str(python)),
            patch.object(single_instance, "_project_root", return_value=root),
        ):
            self.assertTrue(single_instance._is_expected_amber_process(42, processes, {
                "executable_path": str(python),
                "command_line": f'"{python}" -X utf8 main.py',
            }))
            self.assertFalse(single_instance._is_expected_amber_process(42, processes, {
                "executable_path": r"C:\other\.venv\Scripts\python.exe",
                "command_line": "python main.py",
            }))
            self.assertFalse(single_instance._is_expected_amber_process(42, processes, {
                "executable_path": str(python),
                "command_line": "python worker.py",
            }))

    def test_terminate_rechecks_identity_before_taskkill(self) -> None:
        processes = {42: (1, "Amber.exe")}
        with (
            patch.object(single_instance, "_is_expected_amber_process", return_value=False),
            patch.object(single_instance.subprocess, "run") as run,
        ):
            self.assertFalse(single_instance._terminate_pid(42, set(), processes))
        run.assert_not_called()

    def test_stale_reused_lock_pid_is_never_terminated(self) -> None:
        current_pid = 100
        processes = {current_pid: (1, "python.exe"), 42: (1, "notepad.exe")}
        with (
            patch.object(single_instance.sys, "platform", "win32"),
            patch.object(single_instance.os, "getpid", return_value=current_pid),
            patch.object(single_instance, "_snapshot_parents_and_exe", return_value=processes),
            patch.object(single_instance, "_protected_pids", return_value={current_pid}),
            patch.object(single_instance, "_read_lock_pid", return_value=42),
            patch.object(single_instance, "_is_expected_amber_process", return_value=False),
            patch.object(single_instance, "_find_running_pids", return_value=[]),
            patch.object(single_instance, "_terminate_pid") as terminate,
            patch.object(single_instance, "_write_lock_pid") as write_lock,
            patch.object(single_instance.atexit, "register"),
        ):
            replaced = single_instance.ensure_single_instance()
        self.assertFalse(replaced)
        terminate.assert_not_called()
        write_lock.assert_called_once_with(current_pid)

    def test_verified_previous_instance_is_terminated(self) -> None:
        current_pid = 100
        processes = {current_pid: (1, "python.exe"), 42: (1, "python.exe")}
        with (
            patch.object(single_instance.sys, "platform", "win32"),
            patch.object(single_instance.os, "getpid", return_value=current_pid),
            patch.object(single_instance, "_snapshot_parents_and_exe", return_value=processes),
            patch.object(single_instance, "_protected_pids", return_value={current_pid}),
            patch.object(single_instance, "_read_lock_pid", return_value=42),
            patch.object(single_instance, "_is_expected_amber_process", return_value=True),
            patch.object(single_instance, "_terminate_pid", return_value=True) as terminate,
            patch.object(single_instance, "_write_lock_pid"),
            patch.object(single_instance.atexit, "register"),
            patch.object(single_instance.time, "sleep"),
        ):
            replaced = single_instance.ensure_single_instance()
        self.assertTrue(replaced)
        terminate.assert_called_once_with(42, {current_pid}, processes)

    def test_lock_write_is_atomic(self) -> None:
        with tempfile.TemporaryDirectory(prefix="amber_lock_test_") as temp:
            lock_path = Path(temp) / "amber-gui.pid"
            with patch.object(single_instance, "_lock_path", return_value=lock_path):
                single_instance._write_lock_pid(123)
            self.assertEqual(lock_path.read_text(encoding="utf-8"), "123")
            self.assertFalse(lock_path.with_suffix(".tmp").exists())


if __name__ == "__main__":
    unittest.main()
