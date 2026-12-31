from __future__ import annotations

import json
from unittest.mock import patch

from _test_support import IsolatedEspansoTestCase
from helper import espanso, store


class StoreMigrationTests(IsolatedEspansoTestCase):
    def test_failed_legacy_migration_inside_batch_keeps_original_for_retry(self):
        legacy = store.get_legacy_tags_file()
        legacy.write_text(json.dumps({'triggerTags': {'a': ['work']}}))
        store.begin_batch()
        try:
            with patch.object(store, 'save_config', return_value=False):
                with self.assertRaises(OSError):
                    store.load_config()
        finally:
            store.end_batch()
        self.assertTrue(legacy.exists())
        self.assertIsNone(store._config_cache)
        self.assertEqual(store.load_config()['extensions']['triggers']['a']['tags'], ['work'])
        self.assertTrue(store.get_config_file().exists())
        self.assertFalse(legacy.exists())

    def test_concurrent_initialization_and_setting_updates_do_not_lose_keys(self):
        from concurrent.futures import ThreadPoolExecutor
        names = [f'key{i}' for i in range(12)]
        with ThreadPoolExecutor(max_workers=6) as pool:
            self.assertTrue(all(pool.map(lambda key: store.set_app_setting(key, key), names)))
        store.clear_config_cache()
        actual = store.get_app_settings()
        self.assertTrue(all(actual[name] == name for name in names))
        actual.clear()
        self.assertIn(names[0], store.get_app_settings())


    def test_failed_save_invalidates_mutated_cache(self) -> None:
        original_theme = store.load_config()["app_settings"]["editor_theme"]

        with patch("helper.store.Path.replace", side_effect=OSError("injected replace failure")):
            self.assertFalse(store.save_editor_theme("dracula"))

        self.assertIsNone(store._config_cache)
        self.assertEqual(store.get_editor_theme(), original_theme)

    def test_partial_config_is_normalized(self) -> None:
        store.get_config_file().write_text('{"extensions": {}}', encoding="utf-8")
        config = store.load_config()

        self.assertIsInstance(config["app_settings"], dict)
        self.assertTrue(config["extensions"]["tags"])
        self.assertEqual(config["extensions"]["triggers"], {})

    def test_invalid_primary_config_recovers_from_backup_without_deadlock(self) -> None:
        config_file = store.get_config_file()
        config_file.write_text("{invalid", encoding="utf-8")
        backup = config_file.with_suffix(".json.bak")
        expected = store.get_default_config()
        expected["app_settings"]["theme"] = "dark"
        backup.write_text(json.dumps(expected, ensure_ascii=False), encoding="utf-8")

        loaded = store.load_config()
        self.assertEqual(loaded["app_settings"]["theme"], "dark")
        self.assertEqual(json.loads(config_file.read_text(encoding="utf-8"))["app_settings"]["theme"], "dark")

    def test_store_creates_missing_parent_directory(self) -> None:
        nested = self.config_dir / "missing" / "espanso"
        from unittest.mock import patch

        self._reset_store()
        with patch.object(store, "get_espanso_config_dir", return_value=nested):
            self.assertTrue(store.save_config(store.get_default_config()))
            self.assertTrue((nested / ".amber-config.json").is_file())

    def test_reading_triggers_assigns_default_tag_in_one_batch(self) -> None:
        self.write_match_file("base.yml", [{"trigger": ":plain", "replace": "text"}])
        triggers = espanso.get_all_triggers()

        self.assertEqual(len(triggers), 1)
        self.assertEqual(len(triggers[0]["tag_ids"]), 1)
        self.assertTrue(store.get_config_file().is_file())

    def test_inline_sync_passwords_migrate_out_of_synchronized_config(self) -> None:
        config = store.get_default_config()
        config["app_settings"]["git_sync"] = {"username": "git-user", "password": "git-secret"}
        config["app_settings"]["webdav_sync"] = {"username": "dav-user", "password": "dav-secret"}
        store.get_config_file().write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")

        loaded = store.load_config()
        self.assertNotIn("password", loaded["app_settings"]["git_sync"])
        self.assertNotIn("password", loaded["app_settings"]["webdav_sync"])
        self.assertEqual(store.get_secret("git", "password"), "git-secret")
        self.assertEqual(store.get_secret("webdav", "password"), "dav-secret")

        persisted = json.loads(store.get_config_file().read_text(encoding="utf-8"))
        self.assertNotIn("password", persisted["app_settings"]["git_sync"])
        self.assertNotIn("password", persisted["app_settings"]["webdav_sync"])

    def test_legacy_provider_schedules_migrate_to_unified_sync_settings(self) -> None:
        config = store.get_default_config()
        config["app_settings"].pop("sync")
        config["app_settings"]["git_sync"] = {
            "enabled": True,
            "auto_sync": True,
            "sync_interval": 60,
        }
        config["app_settings"]["webdav_sync"] = {
            "enabled": True,
            "auto_sync": True,
            "sync_interval": 15,
        }
        store.get_config_file().write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")

        loaded = store.load_config()
        self.assertEqual(loaded["app_settings"]["sync"], {
            "auto_sync": True,
            "sync_interval": 15,
            "sync_on_change": True,
        })
        self.assertNotIn("auto_sync", loaded["app_settings"]["git_sync"])
        self.assertNotIn("sync_interval", loaded["app_settings"]["git_sync"])
        self.assertNotIn("auto_sync", loaded["app_settings"]["webdav_sync"])
        self.assertNotIn("sync_interval", loaded["app_settings"]["webdav_sync"])

        persisted = json.loads(store.get_config_file().read_text(encoding="utf-8"))
        self.assertEqual(persisted["app_settings"]["sync"], loaded["app_settings"]["sync"])

    def test_existing_unified_sync_settings_take_precedence_over_legacy_fields(self) -> None:
        config = store.get_default_config()
        config["app_settings"]["sync"] = {
            "auto_sync": False,
            "sync_interval": 120,
            "sync_on_change": False,
        }
        config["app_settings"]["git_sync"] = {
            "enabled": True,
            "auto_sync": True,
            "sync_interval": 5,
        }
        store.get_config_file().write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")

        loaded = store.load_config()
        self.assertEqual(loaded["app_settings"]["sync"], {
            "auto_sync": False,
            "sync_interval": 120,
            "sync_on_change": False,
        })
        self.assertNotIn("auto_sync", loaded["app_settings"]["git_sync"])
        self.assertNotIn("sync_interval", loaded["app_settings"]["git_sync"])


if __name__ == "__main__":
    import unittest

    unittest.main()
