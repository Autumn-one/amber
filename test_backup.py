from __future__ import annotations

import json
import zipfile
from unittest.mock import patch

from _test_support import IsolatedEspansoTestCase
from helper import backup, store


class BackupTests(IsolatedEspansoTestCase):
    def _write_zip(self, name: str, members: dict[str, bytes | str]):
        path = self.config_dir.parent / name
        with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as archive:
            for member_name, content in members.items():
                archive.writestr(member_name, content)
        return path

    def test_export_and_import_round_trip(self) -> None:
        self.write_match_file("base.yaml", [{"trigger": ":backup", "replace": "ok"}])
        self.assertTrue(store.save_config(store.get_default_config()))
        output = self.config_dir.parent / "round-trip.zip"

        success, result = backup.export_config(str(output))
        self.assertTrue(success, result)
        (self.match_dir / "base.yaml").unlink()
        store.get_config_file().unlink()

        success, message = backup.import_config(str(output), overwrite=True)
        self.assertTrue(success, message)
        self.assertTrue((self.match_dir / "base.yaml").is_file())
        self.assertTrue(store.get_config_file().is_file())

    def test_import_rejects_traversal_before_writing_safe_members(self) -> None:
        archive = self._write_zip("traversal.zip", {
            "match/good.yml": "matches: []\n",
            "../escaped.yml": "matches: []\n",
        })

        success, message = backup.import_config(str(archive), overwrite=True)
        self.assertFalse(success)
        self.assertIn("不安全路径", message)
        self.assertFalse((self.match_dir / "good.yml").exists())
        self.assertFalse((self.config_dir.parent / "escaped.yml").exists())

    def test_import_rejects_backslash_traversal_and_unknown_files(self) -> None:
        for name, member in (
            ("backslash.zip", "match\\..\\..\\escaped.yml"),
            ("unknown.zip", "match/payload.exe"),
            ("reserved.zip", "match/NUL.yml"),
        ):
            with self.subTest(member=member):
                archive = self._write_zip(name, {member: b"payload"})
                success, _ = backup.import_config(str(archive), overwrite=True)
                self.assertFalse(success)

    def test_import_rejects_invalid_config_without_partial_restore(self) -> None:
        archive = self._write_zip("invalid.zip", {
            "match/good.yml": "matches: []\n",
            ".amber-config.json": "{invalid",
        })

        success, _ = backup.import_config(str(archive), overwrite=True)
        self.assertFalse(success)
        self.assertFalse((self.match_dir / "good.yml").exists())

    def test_import_rolls_back_prior_writes_when_a_later_write_fails(self) -> None:
        existing = self.match_dir / "existing.yml"
        existing.write_text("matches:\n  - trigger: :old\n", encoding="utf-8")
        original_content = existing.read_bytes()
        added = self.match_dir / "added.yml"
        archive = self._write_zip("write-failure.zip", {
            "match/existing.yml": "matches:\n  - trigger: :new\n",
            "match/added.yml": "matches: []\n",
        })
        real_write = backup._atomic_write_bytes
        write_count = 0

        def fail_second_write(target_path, content):
            nonlocal write_count
            write_count += 1
            if write_count == 2:
                raise OSError("injected write failure")
            real_write(target_path, content)

        with patch("helper.backup._atomic_write_bytes", side_effect=fail_second_write):
            success, message = backup.import_config(str(archive), overwrite=True)

        self.assertFalse(success)
        self.assertIn("injected write failure", message)
        self.assertEqual(existing.read_bytes(), original_content)
        self.assertFalse(added.exists())
        self.assertEqual(list(self.config_dir.glob(".amber-restore-*")), [])

    def test_delete_backup_rejects_same_prefix_sibling_directory(self) -> None:
        sibling = self.config_dir / "backups-elsewhere"
        sibling.mkdir()
        outside = sibling / "outside.zip"
        outside.write_bytes(b"not a zip")

        success, message = backup.delete_backup(str(outside))
        self.assertFalse(success)
        self.assertEqual(message, "无效的备份路径")
        self.assertTrue(outside.exists())

    def test_import_accepts_valid_amber_config_only(self) -> None:
        config = store.get_default_config()
        archive = self._write_zip("amber-only.zip", {
            ".amber-config.json": json.dumps(config, ensure_ascii=False),
        })
        success, message = backup.import_config(str(archive), overwrite=True)
        self.assertTrue(success, message)
        self.assertTrue(store.get_config_file().exists())


if __name__ == "__main__":
    import unittest

    unittest.main()
