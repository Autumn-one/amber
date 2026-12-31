from __future__ import annotations

from _test_support import IsolatedEspansoTestCase
from helper import espanso, store


class TriggerMetadataTests(IsolatedEspansoTestCase):
    def test_create_duplicate_attaches_metadata_to_new_occurrence(self) -> None:
        self.write_match_file("base.yml", [
            {"trigger": ":same", "replace": "one"},
            {"trigger": ":same", "replace": "two"},
        ])
        custom_tag = store.create_tag("Custom")

        self.assertTrue(espanso.create_trigger({
            "trigger": ":same",
            "replace": "three",
            "tag_ids": [custom_tag["id"]],
            "editor_mode": "python",
        }))

        triggers = espanso.get_all_triggers()
        self.assertEqual([item["id"] for item in triggers], [
            "base.yml:_same", "base.yml:_same_2", "base.yml:_same_3",
        ])
        self.assertEqual(triggers[2]["tag_ids"], [custom_tag["id"]])
        self.assertEqual(triggers[2]["editor_mode"], "python")

    def test_update_preserves_unknown_espanso_fields_and_duplicate_metadata(self) -> None:
        self.write_match_file("base.yml", [
            {"trigger": ":same", "replace": "one", "priority": 99, "future_option": {"x": 1}},
            {"trigger": ":same", "replace": "two"},
        ])
        first, second = espanso.get_all_triggers()
        store.set_trigger_editor_mode(first["id"], "javascript")
        store.set_trigger_editor_mode(second["id"], "python")

        update = {
            **first,
            "trigger": ":changed",
            "replace": "updated",
        }
        update.pop("editor_mode")
        self.assertTrue(espanso.update_trigger(first["id"], update))

        raw = espanso.load_yaml_file(self.match_dir / "base.yml")["matches"][0]
        self.assertEqual(raw["priority"], 99)
        self.assertEqual(raw["future_option"], {"x": 1})
        changed, remaining = espanso.get_all_triggers()
        self.assertEqual(changed["editor_mode"], "javascript")
        self.assertEqual(remaining["id"], "base.yml:_same")
        self.assertEqual(remaining["editor_mode"], "python")

    def test_delete_first_duplicate_keeps_second_metadata(self) -> None:
        self.write_match_file("base.yml", [
            {"trigger": ":dup", "replace": "one"},
            {"trigger": ":dup", "replace": "two"},
        ])
        first, second = espanso.get_all_triggers()
        store.set_trigger_editor_mode(first["id"], "javascript")
        store.set_trigger_editor_mode(second["id"], "python")

        self.assertTrue(espanso.delete_trigger(first["id"]))
        remaining = espanso.get_all_triggers()[0]
        self.assertEqual(remaining["id"], "base.yml:_dup")
        self.assertEqual(remaining["replace"], "two")
        self.assertEqual(remaining["editor_mode"], "python")

    def test_move_to_duplicate_target_uses_next_target_id(self) -> None:
        self.write_match_file("source.yml", [{"trigger": ":dup", "replace": "source"}])
        self.write_match_file("target.yml", [{"trigger": ":dup", "replace": "target"}])
        source = next(item for item in espanso.get_all_triggers() if item["file_name"] == "source.yml")
        store.set_trigger_editor_mode(source["id"], "python")

        self.assertTrue(espanso.move_trigger(source["id"], "target.yml"))
        target_items = [item for item in espanso.get_all_triggers() if item["file_name"] == "target.yml"]
        self.assertEqual([item["id"] for item in target_items], ["target.yml:_dup", "target.yml:_dup_2"])
        self.assertEqual(target_items[1]["editor_mode"], "python")

    def test_app_config_edit_preserves_unknown_options(self) -> None:
        self.assertTrue(espanso.save_yaml_file(self.app_config_dir / "browser.yaml", {
            "filter_exec": "browser.exe",
            "future_option": {"enabled": True},
        }))
        config = espanso.get_app_config("browser.yaml")
        config["enable"] = False
        self.assertTrue(espanso.save_app_config("browser.yaml", config))
        raw = espanso.load_yaml_file(self.app_config_dir / "browser.yaml")
        self.assertEqual(raw["future_option"], {"enabled": True})
        self.assertFalse(raw["enable"])

        self.assertTrue(espanso.save_app_config("browser.yaml", {"enable": True}))
        partial = espanso.load_yaml_file(self.app_config_dir / "browser.yaml")
        self.assertEqual(partial["filter_exec"], "browser.exe")
        self.assertEqual(partial["future_option"], {"enabled": True})
        self.assertNotIn("enable", partial)

    def test_variable_gui_fields_are_removed_and_unknown_fields_preserved(self) -> None:
        self.assertTrue(espanso.create_trigger({
            "trigger": ":variable",
            "replace": "{{choice}}",
            "vars": [{
                "name": "choice",
                "type": "choice",
                "future_option": True,
                "params": {
                    "values": ["one", "two"],
                    "_valuesText": "one\ntwo",
                },
            }],
        }, "vars.yml"))
        raw = espanso.load_yaml_file(self.match_dir / "vars.yml")["matches"][0]["vars"][0]
        self.assertTrue(raw["future_option"])
        self.assertEqual(raw["params"], {"values": ["one", "two"]})


if __name__ == "__main__":
    import unittest

    unittest.main()
