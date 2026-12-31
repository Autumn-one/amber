from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from helper import espanso, store, system


class IsolatedEspansoTestCase(unittest.TestCase):
    """把所有 Espanso/Amber 文件访问限制到单个测试临时目录。"""

    def setUp(self) -> None:
        super().setUp()
        self._temp_dir = tempfile.TemporaryDirectory(prefix="amber_test_")
        self.root_dir = Path(self._temp_dir.name)
        self.config_dir = self.root_dir / "espanso"
        self.match_dir = self.config_dir / "match"
        self.app_config_dir = self.config_dir / "config"
        self.match_dir.mkdir(parents=True)
        self.app_config_dir.mkdir(parents=True)

        self._patchers = [
            patch.object(system, 'get_espanso_packages_dir', return_value=None),
            patch.object(espanso, "get_espanso_conf_dir", return_value=str(self.config_dir)),
            patch.object(store, "get_espanso_config_dir", return_value=self.config_dir),
            patch.object(store, "get_amber_data_dir", return_value=self.root_dir / "Amber"),
        ]
        for patcher in self._patchers:
            patcher.start()

        self._reset_store()

    def tearDown(self) -> None:
        self._reset_store()
        for patcher in reversed(self._patchers):
            patcher.stop()
        self._temp_dir.cleanup()
        super().tearDown()

    @staticmethod
    def _reset_store() -> None:
        store._config_cache = None
        store._secrets_cache = None
        store._defer_depth = 0
        store._defer_dirty = False

    def write_match_file(self, name: str, matches: list[dict], **extra) -> Path:
        path = self.match_dir / name
        data = {**extra, "matches": matches}
        self.assertTrue(espanso.save_yaml_file(path, data))
        return path
