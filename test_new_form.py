from __future__ import annotations

from _test_support import IsolatedEspansoTestCase
from helper import espanso


class FormTriggerTests(IsolatedEspansoTestCase):
    def test_form_round_trip_uses_native_espanso_fields(self) -> None:
        data = {
            "triggerMode": "single",
            "trigger": ":form",
            "outputType": "form",
            "form_layout": "Hello [[name]]",
            "form_fields": {"name": {"type": "text", "_temporary": "remove"}},
        }
        self.assertTrue(espanso.create_trigger(data, "forms.yml"))

        raw = espanso.load_yaml_file(self.match_dir / "forms.yml")["matches"][0]
        self.assertEqual(raw["form"], "Hello [[name]]")
        self.assertEqual(raw["form_fields"], {"name": {"type": "text"}})
        parsed = espanso.get_all_triggers()[0]
        self.assertEqual(parsed["outputType"], "form")
        self.assertEqual(parsed["form_layout"], "Hello [[name]]")


if __name__ == "__main__":
    import unittest

    unittest.main()
