from __future__ import annotations

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from helper import dependencies


class DependencyTests(unittest.TestCase):
    def test_frozen_app_does_not_try_to_run_itself_as_pip(self) -> None:
        with (
            patch.object(dependencies.sys, "frozen", True, create=True),
            patch.object(dependencies.subprocess, "run") as run,
        ):
            success, message = dependencies.install_package("example>=1")
        self.assertFalse(success)
        self.assertIn("发布版", message)
        run.assert_not_called()

    def test_development_install_prefers_uv_for_current_interpreter(self) -> None:
        completed = SimpleNamespace(returncode=0, stdout="", stderr="")
        uv_executable = r"C:\tools\uv.exe"
        with (
            patch.object(dependencies.sys, "frozen", False, create=True),
            patch.object(dependencies.shutil, "which", return_value=uv_executable),
            patch.object(dependencies.importlib.util, "find_spec") as find_pip,
            patch.object(dependencies.subprocess, "run", return_value=completed) as run,
        ):
            success, message = dependencies.install_package("example>=1")

        self.assertTrue(success, message)
        find_pip.assert_not_called()
        run.assert_called_once_with(
            [
                uv_executable,
                "pip",
                "install",
                "--python",
                dependencies.sys.executable,
                "example>=1",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
        )

    def test_development_install_falls_back_to_current_python_pip(self) -> None:
        completed = SimpleNamespace(returncode=0, stdout="", stderr="")
        with (
            patch.object(dependencies.sys, "frozen", False, create=True),
            patch.object(dependencies.shutil, "which", return_value=None),
            patch.object(dependencies.importlib.util, "find_spec", return_value=object()),
            patch.object(dependencies.subprocess, "run", return_value=completed) as run,
        ):
            success, message = dependencies.install_package("example>=1")

        self.assertTrue(success, message)
        self.assertEqual(
            run.call_args.args[0],
            [dependencies.sys.executable, "-m", "pip", "install", "example>=1"],
        )

    def test_development_install_reports_when_uv_and_pip_are_unavailable(self) -> None:
        with (
            patch.object(dependencies.sys, "frozen", False, create=True),
            patch.object(dependencies.shutil, "which", return_value=None),
            patch.object(dependencies.importlib.util, "find_spec", return_value=None),
            patch.object(dependencies.subprocess, "run") as run,
        ):
            success, message = dependencies.install_package("example>=1")

        self.assertFalse(success)
        self.assertIn("uv", message)
        self.assertIn("pip", message)
        run.assert_not_called()

    def test_missing_git_executable_disables_git_without_starting_installer(self) -> None:
        with (
            patch.object(dependencies, "_find_git_executable", return_value=None),
            patch.object(dependencies, "check_package", return_value=True),
            patch.object(dependencies.subprocess, "run") as run,
        ):
            status = dependencies.get_optional_dependencies()

        git_status = status["gitpython"]
        self.assertFalse(git_status["installed"])
        self.assertEqual(git_status["display_name"], "Git for Windows")
        self.assertEqual(git_status["install_method"], "external")
        self.assertIn("Git for Windows", git_status["reason"])
        self.assertTrue(status["webdavclient3"]["installed"])
        run.assert_not_called()

    def test_existing_git_executable_is_activated(self) -> None:
        git_executable = Path(r"C:\Program Files\Git\cmd\git.exe")
        with (
            patch.object(dependencies, "_find_git_executable", return_value=git_executable),
            patch.object(
                dependencies,
                "_activate_git_runtime",
                return_value=(True, "activated"),
            ) as activate,
            patch.object(dependencies, "check_package", return_value=True),
        ):
            status = dependencies.get_optional_dependencies()

        self.assertTrue(status["gitpython"]["installed"])
        self.assertEqual(status["gitpython"]["runtime_path"], str(git_executable))
        activate.assert_called_once_with(git_executable)

    def test_install_dependency_never_installs_missing_git(self) -> None:
        with (
            patch.object(dependencies, "_find_git_executable", return_value=None),
            patch.object(dependencies, "check_package", return_value=True),
            patch.object(dependencies, "install_package") as pip_install,
            patch.object(dependencies.subprocess, "run") as run,
        ):
            success, message = dependencies.install_dependency("gitpython")

        self.assertFalse(success)
        self.assertIn("保持关闭", message)
        pip_install.assert_not_called()
        run.assert_not_called()

    def test_install_all_does_not_install_missing_git(self) -> None:
        dependency_status = {
            "gitpython": {"installed": False, "package_spec": ""},
            "webdavclient3": {"installed": True, "package_spec": "webdavclient3>=3.14.6"},
        }
        with (
            patch.object(
                dependencies,
                "get_optional_dependencies",
                return_value=dependency_status,
            ),
            patch.object(dependencies, "install_package") as pip_install,
            patch.object(dependencies.subprocess, "run") as run,
        ):
            results = dependencies.install_all_missing()

        self.assertFalse(results["gitpython"][0])
        self.assertIn("保持关闭", results["gitpython"][1])
        self.assertTrue(results["webdavclient3"][0])
        pip_install.assert_not_called()
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
