import io
import zipfile
from concurrent.futures import Future
from threading import Thread
from unittest.mock import Mock, patch

from _test_support import IsolatedEspansoTestCase
from helper import installer


class InstallerReviewTests(IsolatedEspansoTestCase):
    def test_portable_retention_keeps_latest_rollback_and_user_data(self):
        install = self.root_dir / 'Espanso'
        copies = [self.root_dir / f'Espanso.amber-old-{i}' for i in [1, 2, 3]]
        for path in copies:
            path.mkdir()
            (path / 'espansod.exe').write_bytes(b'test')
        (copies[0] / '.espanso').mkdir()
        installer._prune_portable_backups(install, copies[2])
        self.assertTrue(copies[0].exists())
        self.assertFalse(copies[1].exists())
        self.assertTrue(copies[2].exists())

    def test_stale_registry_location_is_not_an_installation(self):
        with patch.object(installer, '_get_registry_install_info', return_value={
            'install_location': str(self.root_dir / 'missing'), 'version': '2.4.0'}):
            self.assertFalse(installer._check_registry())

    def test_concurrent_install_requests_start_one_worker(self):
        outcomes = []
        callers = [Thread(target=lambda: outcomes.append(installer.start_install())) for _ in range(20)]
        with patch.object(installer, '_install_state', {'stage': 'idle'}), \
             patch.object(installer.threading, 'Thread') as worker:
            for caller in callers:
                caller.start()
            for caller in callers:
                caller.join(timeout=2)
        self.assertEqual(outcomes.count(True), 1)
        worker.return_value.start.assert_called_once()

    def test_startup_follower_respects_own_timeout_and_progress(self):
        pending = Future()
        progress = Mock()
        with patch.object(installer, '_ensure_running_future', pending), \
             patch.object(installer, '_check_process_running', return_value=True):
            self.assertFalse(installer.ensure_running(timeout_seconds=0, wait_callback=progress)[0])
        progress.assert_called_once()
        self.assertFalse(pending.done())

    def test_portable_archive_rejects_unc_and_absolute_paths(self):
        for name in ['//host/share/payload', '\\\\host\\share\\payload', '/root/payload', 'C:/payload']:
            data = io.BytesIO()
            with zipfile.ZipFile(data, 'w') as zf:
                zf.writestr('espanso-portable/espansod.exe', b'test')
                zf.writestr(name, b'bad')
            data.seek(0)
            with zipfile.ZipFile(data) as zf, self.assertRaises(ValueError):
                installer._portable_archive_members(zf)
