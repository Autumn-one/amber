from __future__ import annotations

import tempfile
from pathlib import Path
from unittest.mock import patch

from Api import Api
from _test_support import IsolatedEspansoTestCase

import sys

SCRIPTS = Path(__file__).resolve().parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
from generate_third_party_notices import generate_text


class ThirdPartyNoticesTests(IsolatedEspansoTestCase):
    def test_notice_generation_has_no_undeclared_frontend_licenses(self) -> None:
        text = generate_text()
        self.assertIn("pystray 0.19.5 | LGPLv3", text)
        self.assertIn("Font Awesome Free 6.7.2", text)
        self.assertNotIn("emitter-master", text)
        self.assertNotIn("javascript-treasure", text)
        self.assertNotIn("| None", text)
        self.assertNotIn("| Unknown", text)

    def test_api_opens_bundled_notice_file(self) -> None:
        with tempfile.TemporaryDirectory(prefix="amber_notice_test_") as directory:
            root = Path(directory)
            notice = root / "THIRD_PARTY_NOTICES.txt"
            notice.write_text("notices", encoding="utf-8")
            executable = root / "Amber.exe"
            with (
                patch.object(sys, "frozen", True, create=True),
                patch.object(sys, "executable", str(executable)),
                patch.object(__import__("os"), "startfile", create=True) as startfile,
            ):
                result = Api().open_third_party_notices()
            self.assertTrue(result["success"])
            startfile.assert_called_once_with(notice)


if __name__ == "__main__":
    import unittest

    unittest.main()
