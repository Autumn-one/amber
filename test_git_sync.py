from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import Mock, patch

from git import Repo

from _test_support import IsolatedEspansoTestCase
from helper import git_sync, store, sync_common, webdav_sync


class GitCredentialTests(IsolatedEspansoTestCase):
    def test_preview_compares_local_content_without_committing(self):
        repo = Repo.init(self.config_dir)
        file = self.write_match_file('base.yml', [{'trigger': ':old'}])
        repo.index.add(['match/base.yml'])
        commit = repo.index.commit('original')
        file.write_text('matches: []')
        ok, plan = git_sync.preview_changes('commit')
        self.assertTrue(ok, plan)
        self.assertIn(':old', plan['files'][0]['diff'])
        self.assertEqual(repo.head.commit.hexsha, commit.hexsha)
        ok, restore = git_sync.restore_to_commit(commit.hexsha, preview=True)
        self.assertTrue(ok, restore)
        self.assertIn(':old', restore['files'][0]['diff'])
        repo.close()
        self.assertEqual(file.read_text(), 'matches: []')

    def test_remote_url_credentials_are_split_and_redacted(self) -> None:
        clean, username, password = git_sync._split_remote_credentials(
            "https://user%40mail:p%40ss@example.com:8443/repo.git"
        )
        self.assertEqual(clean, "https://example.com:8443/repo.git")
        self.assertEqual(username, "user@mail")
        self.assertEqual(password, "p@ss")
        self.assertNotIn("secret", git_sync._safe_error(
            RuntimeError("failed https://user:secret@example.com/repo.git")
        ))

    def test_set_remote_persists_clean_url_and_local_secret(self) -> None:
        repo = Repo.init(self.config_dir)
        success, message = git_sync.set_remote("https://alice:s3cret@example.com/repo.git")
        self.assertTrue(success, message)

        self.assertEqual(repo.remotes.origin.url, "https://example.com/repo.git")
        settings = git_sync.get_git_settings()
        self.assertEqual(settings["username"], "alice")
        self.assertEqual(settings["password"], "s3cret")
        persisted = json.loads(store.get_config_file().read_text(encoding="utf-8"))
        self.assertNotIn("password", persisted["app_settings"]["git_sync"])
        self.assertNotIn("s3cret", store.get_config_file().read_text(encoding="utf-8"))

    def test_repo_status_never_returns_embedded_credentials(self) -> None:
        repo = Repo.init(self.config_dir)
        repo.create_remote("origin", "https://alice:s3cret@example.com/repo.git")
        status = git_sync.get_repo_status()
        self.assertTrue(status["success"])
        self.assertEqual(status["remote_url"], "https://example.com/repo.git")

    def test_clone_resets_origin_to_clean_url(self) -> None:
        fake_origin = Mock()
        fake_repo = SimpleNamespace(remotes=SimpleNamespace(origin=fake_origin), close=Mock())

        def fake_clone(_url, destination, **_kwargs):
            from pathlib import Path

            destination_path = Path(destination)
            destination_path.mkdir(parents=True)
            remote_config = store.get_default_config()
            remote_config["app_settings"]["remote_marker"] = "keep"
            (destination_path / ".amber-config.json").write_text(
                json.dumps(remote_config, ensure_ascii=False), encoding="utf-8"
            )
            return fake_repo

        with patch.object(git_sync.Repo, "clone_from", side_effect=fake_clone) as clone:
            success, message = git_sync.init_repo("https://alice:s3cret@example.com/repo.git")

        self.assertTrue(success, message)
        self.assertIn("alice:s3cret@", clone.call_args.args[0])
        fake_repo.close.assert_called_once()
        fake_origin.set_url.assert_called_once_with("https://example.com/repo.git")
        self.assertEqual(git_sync.get_git_settings()["password"], "s3cret")
        self.assertEqual(store.load_config()["app_settings"]["remote_marker"], "keep")

    def test_git_environment_scopes_safe_directory_without_global_config_write(self) -> None:
        env = git_sync._get_git_env()
        index = int(env["GIT_CONFIG_COUNT"]) - 1
        self.assertEqual(env[f"GIT_CONFIG_KEY_{index}"], "safe.directory")
        self.assertEqual(env[f"GIT_CONFIG_VALUE_{index}"], str(self.config_dir.resolve()).replace('\\', '/'))

    def test_secrets_do_not_change_synchronized_config_hash(self) -> None:
        self.assertTrue(store.save_config(store.get_default_config()))
        before = sync_common.compute_config_hash(self.config_dir)
        self.assertTrue(store.set_secret("git", "password", "one"))
        self.assertTrue(store.set_secret("git", "password", "two"))
        after = sync_common.compute_config_hash(self.config_dir)
        self.assertEqual(before, after)

    def test_webdav_password_uses_local_secret_store(self) -> None:
        settings = {
            "enabled": True,
            "server_url": "https://dav.example.test",
            "username": "dav-user",
            "password": "dav-secret",
            "remote_path": "/Amber/",
        }
        self.assertTrue(webdav_sync.save_webdav_settings(settings))
        self.assertEqual(webdav_sync.get_webdav_settings()["password"], "dav-secret")
        persisted = store.get_config_file().read_text(encoding="utf-8")
        self.assertNotIn("dav-secret", persisted)
        self.assertNotIn("password", json.loads(persisted)["app_settings"]["webdav_sync"])


class GitRestoreTests(IsolatedEspansoTestCase):
    def test_unmerged_paths_block_sync_before_staging_for_all_conflict_types(self):
        repo = Mock()
        with (patch.object(git_sync, 'is_repo_initialized', return_value=True),
              patch.object(git_sync, '_get_repo', return_value=repo)):
            for code in ('DD', 'AU', 'UD', 'UA', 'DU', 'AA', 'UU'):
                repo.git.execute.return_value = f" M other.yml\n{code} match/base.yml"
                self.assertTrue(git_sync.has_merge_conflict(), code)
                ok, message = git_sync.sync_with_remote()
                self.assertFalse(ok)
                self.assertTrue(message.startswith('CONFLICT:'), code)
            repo.git.execute.side_effect = OSError('cannot inspect index')
            self.assertFalse(git_sync.commit_changes()[0])
            repo.git.add.assert_not_called()
            repo.index.commit.assert_not_called()

    def test_pull_uses_index_not_word_merge_to_classify_errors(self):
        repo = Mock()
        repo.git.execute.return_value = ''
        repo.git.pull.side_effect = git_sync.GitCommandError('pull', 1, stderr='refusing to merge unrelated histories')
        with (patch.object(git_sync, 'is_repo_initialized', return_value=True),
              patch.object(git_sync, '_get_repo', return_value=repo),
              patch.object(git_sync, '_get_auth_remote_url', return_value='local')):
            ok, message = git_sync.pull_changes()
            self.assertFalse(ok)
            self.assertNotIn('CONFLICT:', message)
            repo.git.execute.side_effect = ['', 'DU match/base.yml']
            self.assertTrue(git_sync.pull_changes()[1].startswith('CONFLICT:'))


    def test_pull_stops_when_local_autosave_fails(self) -> None:
        fake_repo = Mock()
        fake_repo.remotes = [Mock()]
        fake_repo.git.execute.return_value = " M match/base.yml"
        with (
            patch.object(git_sync, "is_repo_initialized", return_value=True),
            patch.object(git_sync, "_get_repo", return_value=fake_repo),
            patch.object(git_sync, "commit_changes", return_value=(False, "identity missing")),
        ):
            success, message = git_sync.pull_changes()
        self.assertFalse(success)
        self.assertIn("保存本地更改失败", message)
        fake_repo.close.assert_called_once()

    def test_restore_rejects_invalid_sha_before_touching_repo(self) -> None:
        with patch.object(git_sync, "is_repo_initialized") as initialized:
            success, message = git_sync.restore_to_commit("--force")
        self.assertFalse(success)
        self.assertEqual(message, "提交 SHA 不合法")
        initialized.assert_not_called()

    def test_restore_stops_when_current_changes_cannot_be_saved(self) -> None:
        fake_repo = Mock()
        fake_repo.commit.return_value = SimpleNamespace(hexsha="a" * 40)
        fake_repo.git.execute.return_value = " M match/base.yml"
        with (
            patch.object(git_sync, "is_repo_initialized", return_value=True),
            patch.object(git_sync, "_get_repo", return_value=fake_repo),
            patch.object(git_sync, "commit_changes", return_value=(False, "identity missing")),
        ):
            success, message = git_sync.restore_to_commit("a" * 40)
        self.assertFalse(success)
        self.assertIn("恢复前保存当前更改失败", message)
        fake_repo.git.checkout.assert_not_called()
        fake_repo.close.assert_called_once()


if __name__ == "__main__":
    import unittest

    unittest.main()
