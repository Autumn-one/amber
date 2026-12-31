from __future__ import annotations

from unittest.mock import patch

from _test_support import IsolatedEspansoTestCase
from helper import config_token, git_sync, webdav_sync, store


class ConfigTokenTests(IsolatedEspansoTestCase):
    def test_token_without_password_never_reuses_another_servers_secret(self):
        git_sync.save_git_settings({'remote_url': 'https://old.example/repo.git', 'password': 'test-old-secret'})
        success, _ = config_token.apply_sync_config({'git': {'remote_url': 'https://new.example/repo.git'}})
        self.assertTrue(success)
        self.assertEqual(git_sync.get_git_settings()['password'], '')
        self.assertFalse(git_sync.get_git_settings()['enabled'])

    def test_second_provider_failure_rolls_back_settings_and_secrets(self):
        store.save_config(store.load_config())
        original = store.get_config_file().read_bytes()
        with patch.object(webdav_sync, 'save_webdav_settings', return_value=False):
            success, _ = config_token.apply_sync_config({
                'git': {'remote_url': 'https://example.test/repo.git', 'password': 'test-only'},
                'webdav': {'server_url': 'https://dav.example.test', 'username': 'user'},
            })
        self.assertFalse(success)
        self.assertEqual(store.get_config_file().read_bytes(), original)
        self.assertFalse(store.get_secrets_file().exists())

    def test_empty_or_incomplete_sections_cannot_enable_sync(self):
        for config in [{'git': {}}, {'webdav': {}}, {'git': {'username': 'name'}},
                       {'webdav': {'server_url': 'https://example.test'}}]:
            with patch.object(git_sync, 'save_git_settings') as git, \
                 patch.object(webdav_sync, 'save_webdav_settings') as dav:
                self.assertFalse(config_token.apply_sync_config(config)[0])
            git.assert_not_called()
            dav.assert_not_called()

    def test_v4_round_trip_preserves_delimiters_newlines_and_unicode(self) -> None:
        git = {
            "remote_url": "https://example.test/repo|branch.git",
            "username": "用户\nname",
            "password": "p|ass\n密钥",
        }
        webdav = {
            "server_url": "https://dav.example.test/path|part",
            "username": "用户\nname",
            "password": "dav|pass\n密钥",
            "remote_path": "/Amber/换行\n目录/",
        }
        with (
            patch.object(git_sync, "get_git_settings", return_value=git),
            patch.object(webdav_sync, "get_webdav_settings", return_value=webdav),
        ):
            success, token = config_token.encode_sync_config()

        self.assertTrue(success)
        self.assertTrue(token.startswith("AMB4:"))
        token.encode("ascii")
        decoded, result = config_token.decode_sync_config(token)
        self.assertTrue(decoded, result)
        self.assertEqual(result["git"], {**git, 'password': ''})
        self.assertEqual(result["webdav"], {**webdav, 'password': ''})

    def test_new_tokens_strip_url_credentials_and_do_not_enable_sync(self):
        with patch.object(git_sync, 'get_git_settings', return_value={
            'remote_url': 'https://user:secret@example.test/repo.git', 'password': 'secret'}), \
             patch.object(webdav_sync, 'get_webdav_settings', return_value={}):
            ok, token = config_token.encode_sync_config()
        self.assertTrue(ok)
        ok, decoded = config_token.decode_sync_config(token)
        self.assertTrue(ok)
        self.assertNotIn('secret', str(decoded))
        self.assertTrue(config_token.apply_sync_config(decoded)[0])
        self.assertFalse(git_sync.get_git_settings()['enabled'])

    def test_legacy_v3_tokens_remain_decodable(self) -> None:
        raw = "G|https://example.test/repo.git|user|password"
        token = config_token._encode_unicode(config_token._dict_compress(raw).encode("utf-8"))
        success, result = config_token.decode_sync_config(token)
        self.assertTrue(success, result)
        self.assertEqual(result["git"]["password"], "password")

    def test_invalid_or_oversized_tokens_are_rejected(self) -> None:
        success, result = config_token.decode_sync_config("AMB4:not-base85")
        self.assertFalse(success)
        self.assertIn("error", result)

        success, result = config_token.decode_sync_config("A" * (config_token._MAX_TOKEN_LENGTH + 1))
        self.assertFalse(success)
        self.assertEqual(result["error"], "令牌过长")

    def test_apply_reports_persistence_failure(self) -> None:
        config = {"git": {"remote_url": "https://example.test/repo.git"}}
        with (
            patch.object(git_sync, "get_git_settings", return_value={}),
            patch.object(git_sync, "save_git_settings", return_value=False),
            patch.object(webdav_sync, "save_webdav_settings") as save_webdav,
        ):
            success, message = config_token.apply_sync_config(config)
        self.assertFalse(success)
        self.assertEqual(message, "保存 Git 设置失败")
        save_webdav.assert_not_called()


if __name__ == "__main__":
    import unittest

    unittest.main()
