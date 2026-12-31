import hashlib
import json
from pathlib import Path
from unittest.mock import Mock, patch

from _test_support import IsolatedEspansoTestCase
from helper import webdav_sync, backup


class WebdavRestoreTests(IsolatedEspansoTestCase):
    def test_retention_is_opt_in_and_only_removes_completed_versions(self):
        names = [f'amber_config_2026010{i}_000000' for i in range(1, 5)]
        with patch.object(webdav_sync, '_list_remote_dir', return_value=names), \
             patch.object(webdav_sync, '_completed_version', side_effect=lambda _s, path: names[0] not in path), \
             patch.object(webdav_sync, '_delete') as delete:
            webdav_sync._prune_remote_versions(self.settings, '/Amber/', names[-1])
            delete.assert_not_called()
            webdav_sync._prune_remote_versions({**self.settings, 'max_backups': 2}, '/Amber/', names[-1])
            delete.assert_called_once_with({**self.settings, 'max_backups': 2}, '/Amber/' + names[1] + '/')

    def setUp(self):
        super().setUp()
        self.settings = {'server_url': 'https://example.invalid', 'username': 'test', 'remote_path': '/Amber/'}
        self.remote = {'match/base.yml': b'matches: []\n'}
        self.version = 'amber_config_20260101_000000'
        for patcher in [patch.object(webdav_sync, 'WEBDAV_AVAILABLE', True),
                        patch.object(webdav_sync, 'get_webdav_settings', return_value=self.settings),
                        patch.object(webdav_sync, '_get_client', return_value=Mock()),
                        patch.object(webdav_sync, '_download_dir_recursive', side_effect=self.download)]:
            patcher.start()
            self.addCleanup(patcher.stop)

    def download(self, settings, client, remote, local, errors):
        for name, content in self.remote.items():
            path = local / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        return len(self.remote)

    def complete(self):
        hashes = {name: hashlib.sha256(content).hexdigest() for name, content in self.remote.items()}
        self.remote[webdav_sync.COMPLETE_MARKER] = json.dumps({'schema': 1, 'files': hashes}).encode()

    def test_incomplete_or_tampered_version_never_touches_local(self):
        path = self.write_match_file('base.yml', [{'trigger': ':old'}])
        original = path.read_bytes()
        self.assertFalse(webdav_sync.download_config(True, self.version)[0])
        self.complete()
        self.remote['match/base.yml'] = b'matches: [{trigger: changed}]'
        self.assertFalse(webdav_sync.download_config(True, self.version)[0])
        self.assertEqual(path.read_bytes(), original)

    def test_complete_restore_keeps_snapshot_and_removes_obsolete_files(self):
        path = self.write_match_file('old.yml', [{'trigger': ':old'}])
        self.complete()
        success, message = webdav_sync.download_config(True, self.version)
        self.assertTrue(success, message)
        self.assertFalse(path.exists())
        self.assertEqual((self.match_dir / 'base.yml').read_bytes(), self.remote['match/base.yml'])
        self.assertEqual(len(list(backup.get_backup_dir().glob('amber_before_webdav_*.zip'))), 1)

    def test_write_failure_rolls_back_live_files(self):
        path = self.write_match_file('base.yml', [{'trigger': ':old'}])
        original = path.read_bytes()
        self.remote['match/second.yml'] = b'matches: []'
        self.complete()
        real_write = backup._atomic_write_bytes
        def fail_second(target, content):
            if target.name == 'second.yml':
                raise OSError('simulated disk failure')
            real_write(target, content)
        with patch.object(backup, '_atomic_write_bytes', side_effect=fail_second):
            self.assertFalse(webdav_sync.download_config(True, self.version)[0])
        self.assertEqual(path.read_bytes(), original)
        self.assertFalse((self.match_dir / 'second.yml').exists())

    def test_preview_reports_deletions_and_refuses_a_changed_snapshot(self):
        path = self.write_match_file('old.yml', [{'trigger': ':old'}])
        self.complete()
        ok, plan = webdav_sync.download_config(True, self.version, preview=True)
        self.assertTrue(ok, plan)
        self.assertEqual({row['action'] for row in plan['files']}, {'新增', '删除'})
        self.assertTrue(path.exists())
        path.write_text('matches: []')
        self.assertFalse(webdav_sync.download_config(True, self.version, revision=plan['revision'])[0])
        self.assertTrue(path.exists())

    def test_case_only_difference_never_deletes_the_restored_file(self):
        path = self.write_match_file('BASE.YML', [{'trigger': ':local'}])
        if not (self.match_dir / 'base.yml').exists():
            self.skipTest('requires a case-insensitive file system')
        self.complete()
        ok, plan = webdav_sync.download_config(True, self.version, preview=True)
        self.assertTrue(ok, plan)
        self.assertEqual([f['action'] for f in plan['files']], ['覆盖'])
        ok, result = webdav_sync.download_config(True, self.version, revision=plan['revision'])
        self.assertTrue(ok, result)
        self.assertEqual(path.read_bytes(), self.remote['match/base.yml'])

    def test_legacy_sync_baseline_is_verified_but_never_applied_or_uploaded(self):
        meta = self.config_dir / '.amber-sync-meta.json'
        meta.write_bytes(b'local')
        self.remote[meta.name] = b'remote'
        self.complete()
        self.remote[meta.name] = b'changed'
        self.assertFalse(webdav_sync.download_config(True, self.version)[0])
        self.remote[meta.name] = b'remote'
        self.assertTrue(webdav_sync.download_config(True, self.version)[0])
        self.assertEqual(meta.read_bytes(), b'local')
        self.assertNotIn(meta.name, [row['name'] for row in webdav_sync.preview_upload()['files']])
        self.remote = {'match/base.yml': b'matches: []\n'}
        self.complete()
        self.assertTrue(webdav_sync.download_config(True, self.version)[0])
        self.assertEqual(meta.read_bytes(), b'local')

    def test_baseline_only_manifest_cannot_erase_local_data(self):
        path = self.write_match_file('keep.yml', [])
        self.remote = {'.amber-sync-meta.json': b'{}'}
        self.complete()
        self.assertFalse(webdav_sync.download_config(True, self.version)[0])
        self.assertTrue(path.exists())
