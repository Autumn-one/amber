from __future__ import annotations

import json
import os
import sys
import tomllib
from pathlib import Path
from unittest.mock import patch

from Api import Api
from _test_support import IsolatedEspansoTestCase
from helper import build_info


class AppInfoTests(IsolatedEspansoTestCase):
    def test_source_info_uses_pyproject_and_git_identity(self) -> None:
        project_version = tomllib.loads(
            (Path(__file__).resolve().parent / "pyproject.toml").read_text(encoding="utf-8")
        )["project"]["version"]

        def fake_git(*arguments: str) -> str:
            if arguments[:2] == ("rev-parse", "--short=12"):
                return "abc123def456"
            if arguments[:2] == ("branch", "--show-current"):
                return "main"
            if arguments and arguments[0] == "status":
                return " M changed.py"
            return ""

        with (
            patch.object(build_info, "_git", side_effect=fake_git),
            patch.dict(os.environ, {
                "AMBER_GITHUB_REPOSITORY": "example/amber",
                "AMBER_UPDATE_CHANNEL": "beta",
                "AMBER_UPDATE_NPM_PACKAGE": "example-amber-updates",
                "AMBER_UPDATE_POLL_SECONDS": "15",
                "AMBER_UPDATE_MIRRORS": "https://mirror.example/",
            }),
        ):
            info = build_info.get_app_info()

        self.assertEqual(info["version"], project_version)
        self.assertEqual(info["commit"], "abc123def456")
        self.assertTrue(info["dirty"])
        self.assertEqual(info["build_id"], f"{project_version}+gabc123def456.dirty")
        self.assertIn("Espanso", info["description"])
        self.assertEqual(info["update_repository"], "example/amber")
        self.assertEqual(info["update_npm_package"], "example-amber-updates")
        self.assertEqual(info["update_mirrors"], ["https://mirror.example/"])

    def test_frozen_info_reads_bundled_build_identity(self) -> None:
        payload = {
            "app": "Amber", "version": "1.2.3", "commit": "fedcba987654",
            "branch": "main", "dirty": False, "build_id": "1.2.3+gfedcba987654",
            "built_at_utc": "2026-01-01T00:00:00+00:00", "description": "test",
            "repository_url": "https://example.test/repo", "license": "MIT",
        }
        (self.root_dir / "build-info.json").write_text(json.dumps(payload), encoding="utf-8")

        with (
            patch.object(sys, "frozen", True, create=True),
            patch.object(sys, "_MEIPASS", str(self.root_dir), create=True),
        ):
            info = build_info.get_app_info()

        self.assertEqual(info["version"], "1.2.3")
        self.assertEqual(info["repository_url"], "https://example.test/repo")
        self.assertTrue(info["frozen"])

    def test_api_exposes_app_info(self) -> None:
        with patch.object(build_info, "get_app_info", return_value={"version": "2.0.0"}):
            result = Api().get_app_info()
        self.assertTrue(result["success"])
        self.assertEqual(result["version"], "2.0.0")


if __name__ == "__main__":
    import unittest

    unittest.main()
