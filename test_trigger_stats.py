from __future__ import annotations

import sqlite3
from contextlib import closing
from unittest.mock import patch

from Api import Api
from _test_support import IsolatedEspansoTestCase
from helper import store, trigger_stats, espanso


class TriggerStatsTests(IsolatedEspansoTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.db_path = self.config_dir / "stats.db"
        with closing(sqlite3.connect(self.db_path)) as connection:
            connection.executescript("""
                CREATE TABLE triggers (id INTEGER PRIMARY KEY, name TEXT NOT NULL);
                CREATE TABLE expansions (id INTEGER PRIMARY KEY, trigger_id INTEGER, timestamp TEXT);
                INSERT INTO triggers (id, name) VALUES (1, ':one'), (2, ':two');
                INSERT INTO expansions (id, trigger_id, timestamp) VALUES
                    (1, 1, '2026-01-01 10:00:00'),
                    (2, 1, '2026-01-02 10:00:00'),
                    (3, 2, '2026-01-03 10:00:00');
            """)
            connection.commit()

    def test_queries_return_expected_counts(self) -> None:
        stats = trigger_stats.get_all_stats()
        self.assertEqual(stats[':one']['count'], 2)
        self.assertEqual(stats[':two']['count'], 1)
        self.assertEqual(trigger_stats.get_trigger_count(':one'), 2)
        self.assertEqual(trigger_stats.get_top_triggers(1)[0]['trigger'], ':one')
        self.assertEqual(trigger_stats.get_stats_summary(), {
            'enabled': True,
            'total_expansions': 3,
            'unique_triggers': 2,
        })

    def test_reading_stats_does_not_create_wal_files(self) -> None:
        trigger_stats.get_all_stats()
        self.assertFalse(self.db_path.with_name('stats.db-wal').exists())
        self.assertFalse(self.db_path.with_name('stats.db-shm').exists())

    def test_connection_rejects_writes(self) -> None:
        connection = trigger_stats._connect_readonly()
        try:
            with self.assertRaises(sqlite3.OperationalError):
                connection.execute("INSERT INTO triggers (name) VALUES (':blocked')")
        finally:
            connection.close()

    def test_stats_toggle_preserves_other_options_and_notifies_on_success(self):
        api = Api()
        self.assertTrue(espanso.set_espanso_option('stats', {'enabled': False, 'other': 42}))
        with patch.object(api, '_on_data_changed') as changed:
            self.assertTrue(api.set_stats_enabled('yes')['success'])
            self.assertEqual(espanso.get_espanso_option('stats'), {'enabled': True, 'other': 42})
            with patch.object(espanso, 'set_espanso_option', return_value=False):
                self.assertFalse(api.set_stats_enabled(False)['success'])
            changed.assert_called_once()

    def test_legacy_stars_are_read_only_until_a_toggle_or_rename(self):
        api = Api()
        store.set_app_setting('trigger_stars', {':old': True})
        self.write_match_file('base.yml', [{'trigger': ':old', 'replace': 'hello'}])
        row = api.get_triggers()[0]
        with patch.object(store, 'save_config') as save:
            self.assertTrue(api.get_triggers()[0]['starred'])
            self.assertFalse(store.get_trigger_star('missing'))
            save.assert_not_called()
        self.assertNotIn('missing', store.load_config()['extensions']['triggers'])
        self.assertTrue(api.update_trigger(row['id'], {**row, 'trigger': ':new'})['success'])
        self.assertTrue(api.get_triggers()[0]['starred'])
        self.assertTrue(api.undo_edit(api.list_edits()[0]['id'])['success'])
        self.assertTrue(api.save_file_content('base.yml', "matches: [{trigger: ':other', replace: hello}]")['success'])
        self.assertTrue(api.get_triggers()[0]['starred'])
        self.assertTrue(api.undo_edit(api.list_edits()[0]['id'])['success'])
        self.assertFalse(api.toggle_trigger_star(row['id'])['starred'])
        self.assertFalse(api.get_triggers()[0]['starred'])

    def test_undo_respects_a_star_added_after_an_edit(self):
        api = Api()
        self.write_match_file('base.yml', [{'trigger': ':x', 'replace': 'initial'}])
        row = api.get_triggers()[0]
        self.assertTrue(api.update_trigger(row['id'], {**row, 'replace': 'next'})['success'])
        self.assertTrue(api.toggle_trigger_star(row['id'])['starred'])
        self.assertFalse(api.undo_edit(api.list_edits()[0]['id'])['success'])
        self.assertTrue(api.get_triggers()[0]['starred'])

    def test_star_toggle_reports_persistence_failure_without_mutating_cache(self) -> None:
        self.write_match_file('base.yml', [{'trigger': ':one', 'replace': 'one'}])
        trigger_id = espanso.get_all_triggers()[0]['id']
        original_config = store.load_config()

        with patch("Api.store.save_config", return_value=False):
            result = Api().toggle_trigger_star(trigger_id)

        self.assertFalse(result["success"])
        self.assertEqual(result["error"], "保存失败")
        self.assertNotIn('starred', original_config['extensions']['triggers'][trigger_id])

        persisted = Api().toggle_trigger_star(trigger_id)
        self.assertTrue(persisted["success"])
        store.clear_config_cache()
        self.assertTrue(store.get_trigger_star(trigger_id))


if __name__ == "__main__":
    import unittest

    unittest.main()
