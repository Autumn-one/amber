from __future__ import annotations

import json
import time
import unittest
from unittest.mock import MagicMock, patch
from urllib.parse import urlsplit

from _test_support import IsolatedEspansoTestCase
from helper import announcement

CONTENT_A = "# 公告 A\n\n第一条公告。\n"
CONTENT_B = "# 公告 B\n\n第二条公告。\n"


class _FakeResponse:
    def __init__(self, body: bytes, url: str):
        self._body = body
        self._url = url
        self.headers = {"Content-Length": str(len(body))}

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def geturl(self) -> str:
        return self._url

    def read(self, _size: int = -1) -> bytes:
        return self._body


def _fake_urlopen(
    content: bytes = CONTENT_A.encode("utf-8"),
    fail_hosts: set[str] | None = None,
):
    """按主机名决定成败的 urlopen 替身；fail_hosts 含 "*" 时全部失败。"""

    def handler(request, timeout=0, context=None):
        url = request.full_url
        host = urlsplit(url).hostname or ""
        if fail_hosts and ("*" in fail_hosts or host in fail_hosts):
            raise OSError(f"{host} unreachable")
        return _FakeResponse(content, url)

    return handler


class AnnouncementTest(IsolatedEspansoTestCase):
    def setUp(self) -> None:
        super().setUp()
        announcement._reset_for_tests()
        self._ssl_patch = patch.object(
            announcement.http_client, "get_ssl_context", return_value=None,
        )
        self._ssl_patch.start()

    def tearDown(self) -> None:
        self._ssl_patch.stop()
        announcement._reset_for_tests()
        super().tearDown()

    def test_candidates_try_mirrors_before_direct_github(self) -> None:
        candidates = announcement._candidates()
        self.assertEqual(len(candidates), len(announcement.MIRRORS) + 1)
        for url, _source in candidates[:-1]:
            self.assertTrue(url.endswith(announcement.SOURCE_URL))
            self.assertNotEqual(urlsplit(url).hostname, "raw.githubusercontent.com")
        self.assertEqual(candidates[-1][0], announcement.SOURCE_URL)

    def test_refresh_fetches_content_and_flags_unseen(self) -> None:
        with patch.object(announcement.urllib.request, "urlopen", _fake_urlopen()):
            status = announcement.refresh()
        self.assertEqual(status["content"], CONTENT_A)
        self.assertTrue(status["has_new"])
        self.assertEqual(status["source"], urlsplit(announcement.MIRRORS[0]).hostname)
        self.assertEqual(status["error"], "")
        cache = json.loads(
            (self.root_dir / "Amber" / announcement.CACHE_FILE_NAME).read_text(
                encoding="utf-8",
            ),
        )
        self.assertEqual(cache["content"], CONTENT_A)

    def test_refresh_falls_back_to_next_mirror(self) -> None:
        first_host = urlsplit(announcement.MIRRORS[0]).hostname
        with patch.object(
            announcement.urllib.request,
            "urlopen",
            _fake_urlopen(fail_hosts={first_host}),
        ):
            status = announcement.refresh()
        self.assertEqual(status["content"], CONTENT_A)
        self.assertEqual(status["source"], urlsplit(announcement.MIRRORS[1]).hostname)

    def test_refresh_failure_keeps_cached_content_and_reports_error(self) -> None:
        with patch.object(announcement.urllib.request, "urlopen", _fake_urlopen()):
            announcement.refresh()
        with patch.object(
            announcement.urllib.request,
            "urlopen",
            _fake_urlopen(fail_hosts={"*"}),
        ):
            status = announcement.refresh()
        self.assertEqual(status["content"], CONTENT_A)
        self.assertTrue(status["error"])

    def test_mark_seen_clears_flag_and_new_content_reflags(self) -> None:
        with patch.object(announcement.urllib.request, "urlopen", _fake_urlopen()):
            announcement.refresh()
        status = announcement.mark_seen()
        self.assertFalse(status["has_new"])
        saved = announcement.store.get_app_setting(announcement.SEEN_HASH_SETTING, "")
        self.assertEqual(saved, announcement._hash_content(CONTENT_A))

        with patch.object(announcement.urllib.request, "urlopen", _fake_urlopen()):
            self.assertFalse(announcement.refresh()["has_new"])

        with patch.object(
            announcement.urllib.request,
            "urlopen",
            _fake_urlopen(CONTENT_B.encode("utf-8")),
        ):
            status = announcement.refresh()
        self.assertTrue(status["has_new"])
        self.assertEqual(status["content"], CONTENT_B)

    def test_stale_view_cannot_mark_replacement_announcement_seen(self):
        with patch.object(announcement.urllib.request, 'urlopen', _fake_urlopen()):
            old = announcement.refresh()['content_hash']
        with patch.object(announcement.urllib.request, 'urlopen', _fake_urlopen(CONTENT_B.encode('utf-8'))):
            announcement.refresh()
        self.assertTrue(announcement.mark_seen(old)['has_new'])

    def test_seen_state_and_cache_survive_module_reset(self) -> None:
        with patch.object(announcement.urllib.request, "urlopen", _fake_urlopen()):
            announcement.refresh()
        announcement.mark_seen()
        announcement._reset_for_tests()
        announcement._load_cache()
        status = announcement.get_status()
        self.assertEqual(status["content"], CONTENT_A)
        self.assertFalse(status["has_new"])

    def test_change_callback_fires_only_for_new_content(self) -> None:
        callback = MagicMock()
        announcement.set_change_callback(callback)
        with patch.object(announcement.urllib.request, "urlopen", _fake_urlopen()):
            announcement.refresh()
            self.assertEqual(callback.call_count, 1)
            announcement.refresh()
            self.assertEqual(callback.call_count, 1)
        announcement.mark_seen()
        with patch.object(
            announcement.urllib.request,
            "urlopen",
            _fake_urlopen(CONTENT_B.encode("utf-8")),
        ):
            announcement.refresh()
            self.assertEqual(callback.call_count, 2)

    def test_start_fetches_once_then_stops_cleanly(self) -> None:
        with patch.object(announcement.urllib.request, "urlopen", _fake_urlopen()):
            announcement.start()
            deadline = time.time() + 5
            while time.time() < deadline:
                if announcement.get_status()["content"]:
                    break
                time.sleep(0.05)
            announcement.stop()
        self.assertEqual(announcement.get_status()["content"], CONTENT_A)


if __name__ == "__main__":
    unittest.main()
