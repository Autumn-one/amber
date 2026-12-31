import json
import zipfile
from unittest.mock import patch

from _test_support import IsolatedEspansoTestCase
from helper import backup
from helper import sync_events, sync_common, auto_backup, auto_sync
from Api import Api


class RestoreValidationTests(IsolatedEspansoTestCase):
    def test_oversized_metadata_rejected_by_preview_and_import(self):
        archive = self.root_dir / 'oversized.zip'
        with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as zf:
            zf.writestr('_metadata.json', '{"padding":"' + 'x' * (1024 * 1024) + '"}')
        self.assertFalse(backup.get_backup_info(str(archive))['success'])
        self.assertFalse(backup.import_config(str(archive), True)[0])

    def test_restore_does_not_notify_and_updates_both_sync_baselines(self):
        with patch.object(backup, 'import_config', return_value=(True, 'unchanged')), \
             patch.object(sync_events, 'notify_change') as notify, \
             patch.object(auto_backup, 'restart') as restart_backup, \
             patch.object(auto_sync, 'restart') as restart_sync:
            self.assertTrue(Api().import_config('unused.zip', True)['success'])
        notify.assert_not_called()
        restart_backup.assert_called_once()
        restart_sync.assert_called_once()
        expected = sync_common.compute_config_hash(self.config_dir)
        self.assertEqual(sync_common.get_last_sync_hash('git'), expected)
        self.assertEqual(sync_common.get_last_sync_hash('webdav'), expected)

    def test_invalid_sections_rejected_before_any_write(self):
        original = self.write_match_file('base.yml', [{'trigger': ':before', 'replace': 'before'}]).read_bytes()
        archive = self.root_dir / 'invalid.zip'
        for config in [{'app_settings': 'bad'}, {'extensions': []}, {'extensions': {'tags': 'bad'}}]:
            with zipfile.ZipFile(archive, 'w') as zf:
                zf.writestr('match/base.yml', 'matches: []')
                zf.writestr('.amber-config.json', json.dumps(config))
            self.assertFalse(backup.import_config(str(archive), True)[0])
            self.assertEqual((self.match_dir / 'base.yml').read_bytes(), original)

    def test_overwrite_keeps_recoverable_snapshot(self):
        original = self.write_match_file('base.yml', [{'trigger': ':before', 'replace': 'before'}]).read_bytes()
        archive = self.root_dir / 'restore.zip'
        with zipfile.ZipFile(archive, 'w') as zf:
            zf.writestr('match/base.yml', 'matches: []')
        self.assertTrue(backup.import_config(str(archive), True)[0])
        snapshots = list(backup.get_backup_dir().glob('amber_before_restore_*.zip'))
        self.assertEqual(len(snapshots), 1)
        with zipfile.ZipFile(snapshots[0]) as zf:
            self.assertEqual(zf.read('match/base.yml'), original)

    def test_root_yaml_is_exported_and_non_overwrite_preview_matches_apply(self):
        cfg = self.config_dir / 'default.yaml'
        cfg.write_text('show_icon: false\n')
        self.write_match_file('extra.yml', [])
        ok, archive = backup.export_config()
        self.assertTrue(ok, archive)
        with zipfile.ZipFile(archive) as zf:
            self.assertEqual(zf.read(cfg.name), cfg.read_bytes())
        cfg.write_text('show_icon: true\n')
        (self.match_dir / 'extra.yml').unlink()
        plan = Api().preview_restore('backup', archive, False)
        self.assertTrue(plan['success'], plan)
        rows = {row['name']: row for row in plan['files']}
        self.assertEqual(rows['default.yaml']['action'], '保留')
        self.assertEqual(rows['default.yaml']['diff'], '')
        self.assertEqual(rows['match/extra.yml']['action'], '新增')
        self.assertFalse(backup.import_config(archive, True, revision=plan['revision'])[0])
        self.assertTrue(backup.import_config(archive, False, revision=plan['revision'])[0])
        self.assertEqual(cfg.read_text(), 'show_icon: true\n')
        self.assertTrue((self.match_dir / 'extra.yml').is_file())
