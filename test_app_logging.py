from __future__ import annotations

import tempfile
import tomllib
import unittest
from pathlib import Path

from helper import app_logging


class AppLoggingTests(unittest.TestCase):
    def setUp(self) -> None:
        app_logging.shutdown()
        self._temp_dir = tempfile.TemporaryDirectory(prefix="amber_log_test_")
        self.log_dir = Path(self._temp_dir.name)

    def tearDown(self) -> None:
        app_logging.shutdown()
        self._temp_dir.cleanup()

    def test_dedicated_writer_flushes_and_redacts_secrets(self) -> None:
        path = app_logging.configure(self.log_dir)
        writer = app_logging._listener._thread
        app_logging.get_logger("test").info(
            "password=hunter2 token:abc123 url=https://user:private@example.test/path"
        )
        app_logging.flush()

        content = path.read_text(encoding="utf-8")
        self.assertEqual(writer.name, "amber-log-writer")
        self.assertIn("password=<redacted>", content)
        self.assertIn("token:<redacted>", content)
        self.assertIn("https://<redacted>@example.test/path", content)
        self.assertNotIn("hunter2", content)
        self.assertNotIn("abc123", content)
        self.assertNotIn("private", content)

    def test_diagnostics_include_build_identity_and_log_tail(self) -> None:
        app_logging.configure(self.log_dir)
        app_logging.get_logger("test").warning("diagnostic marker")

        diagnostics = app_logging.diagnostics_text()
        project_version = tomllib.loads(
            (Path(__file__).resolve().parent / "pyproject.toml").read_text(encoding="utf-8")
        )["project"]["version"]

        self.assertIn("Amber diagnostics", diagnostics)
        self.assertIn(f'"version": "{project_version}"', diagnostics)
        self.assertIn("diagnostic marker", diagnostics)


if __name__ == "__main__":
    unittest.main()
