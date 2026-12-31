from __future__ import annotations

import subprocess
from types import SimpleNamespace
from unittest.mock import patch, Mock

from _test_support import IsolatedEspansoTestCase
from helper import installer, store, system


class SystemIntegrationTests(IsolatedEspansoTestCase):
    def test_restart_timeout_is_not_reported_as_success(self):
        process = Mock()
        process.wait.side_effect = subprocess.TimeoutExpired('restart', 10)
        with patch.object(system, '_get_espanso_executable', return_value='espanso.exe'), \
             patch.object(system.subprocess, 'Popen', return_value=process):
            self.assertFalse(system.restart_espanso()[0])

    def test_frozen_autostart_command_quotes_path_with_spaces(self) -> None:
        executable = r"C:\Program Files\Amber\Amber.exe"
        with (
            patch.object(system.sys, "frozen", True, create=True),
            patch.object(system.sys, "executable", executable),
        ):
            command = system._build_windows_autostart_command()
        self.assertEqual(command, subprocess.list2cmdline([executable]))
        self.assertTrue(command.startswith('"'))

    def test_dev_autostart_command_uses_repository_main_not_working_directory(self) -> None:
        python = self.root_dir / "Python Runtime" / "python.exe"
        python.parent.mkdir(parents=True)
        python.write_bytes(b"")
        pythonw = python.with_name("pythonw.exe")
        pythonw.write_bytes(b"")
        source_root = self.root_dir / "source"
        expected_main = source_root / "main.py"
        with (
            patch.object(system.sys, "frozen", False, create=True),
            patch.object(system.sys, "executable", str(python)),
            patch.object(system, "__file__", str(source_root / "helper" / "system.py")),
        ):
            command = system._build_windows_autostart_command()
        self.assertEqual(command, subprocess.list2cmdline([str(pythonw.resolve()), str(expected_main.resolve())]))

    def test_commands_use_discovered_absolute_executable_without_shell(self) -> None:
        completed = SimpleNamespace(returncode=0, stdout="running", stderr="")
        with (
            patch.object(system, "_get_espanso_executable", return_value=r"C:\Espanso\espanso.exe"),
            patch.object(system.subprocess, "run", return_value=completed) as run,
        ):
            success, output = system.run_espanso_command("status")
        self.assertTrue(success)
        self.assertEqual(output, "running")
        self.assertEqual(run.call_args.args[0], [r"C:\Espanso\espanso.exe", "status"])
        self.assertNotIn("shell", run.call_args.kwargs)

    def test_config_path_falls_back_when_cli_returns_error(self) -> None:
        completed = SimpleNamespace(returncode=0, stdout="", stderr="")
        with (
            patch.object(system, "_get_espanso_executable", return_value=r"C:\Espanso\espanso.exe"),
            patch.object(system, "_default_espanso_config_path", return_value=r"C:\fallback"),
            patch.object(system.subprocess, "run", return_value=completed),
        ):
            self.assertEqual(system.get_espanso_config_path(), r"C:\fallback")

    def test_version_accepts_stderr_output_even_with_nonzero_exit(self) -> None:
        completed = SimpleNamespace(returncode=1, stdout="", stderr="espanso 2.3.0\n")
        with (
            patch.object(system, "_get_espanso_executable", return_value=r"C:\Espanso\espanso.exe"),
            patch.object(system.subprocess, "run", return_value=completed),
        ):
            self.assertEqual(system.get_espanso_version(), "2.3.0")

    def test_old_daemon_cache_resolves_to_sibling_cli(self) -> None:
        install_dir = self.root_dir / "Engine"
        install_dir.mkdir()
        daemon = install_dir / "espansod.exe"
        cli = install_dir / "espanso.cmd"
        daemon.write_bytes(b"")
        cli.write_bytes(b"")
        config = store.load_config()
        config["app_settings"]["espanso_paths"] = {"exe_path": str(daemon)}
        self.assertTrue(store.save_config(config))
        # espansod.exe 本身就是完整 CLI（espanso.cmd 只是转发 shim，且其
        # stdout 经 Python subprocess 捕获为空），因此优先解析到 espansod.exe
        self.assertEqual(installer.get_espanso_executable(), str(daemon))

        with (
            patch.object(installer, "is_espanso_running", side_effect=[False, True]),
            patch.object(installer.subprocess, "Popen") as popen,
            patch.object(installer.time, "sleep"),
        ):
            success, _ = installer.ensure_running()
        self.assertTrue(success)
        self.assertEqual(popen.call_args.args[0], [str(daemon), "start"])


if __name__ == "__main__":
    import unittest

    unittest.main()
