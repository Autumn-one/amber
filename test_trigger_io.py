from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import yaml

from _test_support import IsolatedEspansoTestCase
from Api import Api
from helper import espanso, trigger_io, store


class TriggerIoTests(IsolatedEspansoTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.raw_match = {
            "trigger": ":full",
            "form": "Hello [[name]]",
            "form_fields": {"name": {"type": "text"}},
            "left_word": True,
            "search_terms": ["full", "complete"],
            "comment": "keep me",
            "filter_exec": "app.exe",
            "future_option": {"enabled": True},
        }
        self.write_match_file("base.yml", [self.raw_match])

    def test_yaml_export_preserves_complete_raw_match(self) -> None:
        trigger_id = espanso.get_all_triggers()[0]["id"]
        success, result = trigger_io.export_triggers([trigger_id], "yml")
        self.assertTrue(success, result)
        exported = yaml.safe_load(result["content"])
        self.assertEqual(exported["matches"][0], self.raw_match)

    def test_amber_json_round_trip_preserves_raw_match(self) -> None:
        trigger_id = espanso.get_all_triggers()[0]["id"]
        success, exported = trigger_io.export_triggers([trigger_id], "json")
        self.assertTrue(success, exported)
        payload = json.loads(exported["content"])
        self.assertEqual(payload["triggers"][0]["_raw_match"], self.raw_match)

        success, parsed = trigger_io.parse_import_content(exported["content"], "export.json")
        self.assertTrue(success, parsed)
        self.assertEqual(parsed["triggers"][0]["_raw_match"], self.raw_match)

    def test_url_import_rejects_non_http_protocol_without_opening_it(self) -> None:
        with patch.object(trigger_io.urllib.request, "urlopen") as urlopen:
            success, result = trigger_io.parse_import_url("file:///C:/secret.yml")
        self.assertFalse(success)
        self.assertIn("http", result["error"])
        urlopen.assert_not_called()

    def test_https_import_uses_shared_tls_context(self) -> None:
        url = "https://example.com/triggers.yml"
        response = MagicMock()
        response.geturl.return_value = url
        response.headers = {}
        response.read.return_value = b"matches:\n  - trigger: ':tls'\n    replace: secure\n"
        response.__enter__.return_value = response
        tls_context = object()

        with (
            patch.object(trigger_io.http_client, "get_ssl_context", return_value=tls_context),
            patch.object(trigger_io.urllib.request, "urlopen", return_value=response) as urlopen,
        ):
            success, result = trigger_io.parse_import_url(url)

        self.assertTrue(success, result)
        self.assertEqual(urlopen.call_args.kwargs["context"], tls_context)

    def test_local_import_rejects_oversized_file(self) -> None:
        path = self.root_dir / "large.yml"
        with open(path, "wb") as file:
            file.truncate(trigger_io.MAX_IMPORT_SIZE + 1)
        success, result = trigger_io.parse_import_file(str(path))
        self.assertFalse(success)
        self.assertIn("5 MB", result["error"])

    def test_import_rejects_non_array_multi_trigger_definitions(self) -> None:
        content = "matches:\n  - triggers: ':bad'\n    replace: value\n"
        success, result = trigger_io.parse_import_content(content, "invalid.yml")
        self.assertFalse(success)
        self.assertIn("未找到任何触发词", result["error"])

        incoming = [{
            "trigger": ":bad",
            "_raw_match": {"triggers": ":bad", "replace": "value"},
        }]
        success, result = trigger_io.import_triggers(incoming, "invalid-target.yml", "skip")
        self.assertFalse(success)
        self.assertEqual(result["failed"], 1)
        self.assertFalse((self.match_dir / "invalid-target.yml").exists())

        valid_content = "matches:\n  - triggers: [':one', ':two']\n    replace: value\n"
        success, result = trigger_io.parse_import_content(valid_content, "valid.yml")
        self.assertTrue(success, result)
        self.assertEqual(result["triggers"][0]["triggers"], [":one", ":two"])

    def test_overwrite_creation_failure_keeps_existing_trigger(self) -> None:
        incoming = [{"trigger": ":full", "replace": "new"}]
        with patch.object(espanso, "create_trigger", return_value=False):
            success, result = trigger_io.import_triggers(incoming, "base.yml", "overwrite")
        self.assertFalse(success)
        self.assertEqual(result["failed"], 1)
        current_id = espanso.get_all_triggers()[0]["id"]
        self.assertEqual(espanso.get_match_object(current_id), self.raw_match)

    def test_overwrite_replaces_only_after_new_trigger_is_saved(self) -> None:
        incoming = [{"trigger": ":full", "replace": "new"}]
        success, result = trigger_io.import_triggers(incoming, "base.yml", "overwrite")
        self.assertTrue(success, result)
        self.assertEqual(result["overwritten"], 1)
        remaining = espanso.get_all_triggers()
        self.assertEqual(len(remaining), 1)
        self.assertEqual(remaining[0]["replace"], "new")

    def test_overwrite_multiple_duplicates_does_not_delete_new_item(self) -> None:
        self.write_match_file("base.yml", [self.raw_match, {**self.raw_match, "comment": "second"}])
        incoming = [{"trigger": ":full", "replace": "new"}]
        success, result = trigger_io.import_triggers(incoming, "base.yml", "overwrite")
        self.assertTrue(success, result)
        self.assertEqual(result["overwritten"], 2)
        remaining = espanso.get_all_triggers()
        self.assertEqual(len(remaining), 1)
        self.assertEqual(remaining[0]["replace"], "new")

    def test_split_alias_overwrite_only_removes_original_once(self):
        other = {'triggers': [':c', ':d'], 'replace': 'same'}
        self.write_match_file('base.yml', [{'triggers': [':a', ':b'], 'replace': 'same'}, other])
        ok, plan = trigger_io.parse_import_content("matches: [{trigger: ':a', replace: A}, {trigger: ':b', replace: B}]")
        self.assertTrue(ok, plan)
        self.assertEqual([r['aliases'] for r in plan['affected']], [[':a', ':b']])
        ok, result = trigger_io.import_triggers(plan['triggers'], 'base.yml', 'overwrite', plan['revision'])
        self.assertTrue(ok, result)
        self.assertEqual(result['overwritten'], 1)
        self.assertIn(other, espanso.load_yaml_file(self.match_dir / 'base.yml')['matches'])
        self.assertFalse(trigger_io.import_triggers(plan['triggers'], 'base.yml', 'overwrite', plan['revision'])[0])

    def test_import_recreates_missing_tag_by_name(self) -> None:
        incoming = [{
            "trigger": ":tagged",
            "replace": "value",
            "tag_ids": ["missing-id"],
            "tags": ["Imported Tag"],
        }]
        success, result = trigger_io.import_triggers(incoming, "tags.yml", "skip")
        self.assertTrue(success, result)
        imported = next(item for item in espanso.get_all_triggers() if item["trigger"] == ":tagged")
        self.assertEqual(imported["tags"], ["Imported Tag"])

    def test_external_star_change_invalidates_preview_without_workspace_refresh(self):
        api = Api()
        path = self.match_dir / 'base.yml'
        before = path.read_bytes()
        ok, plan = trigger_io.parse_import_content("matches: [{trigger: ':full', replace: new}]")
        self.assertTrue(ok, plan)
        cfg = store.get_config_file()
        data = json.loads(cfg.read_text(encoding='utf-8'))
        key = next(iter(data['extensions']['triggers']))
        data['extensions']['triggers'][key]['starred'] = True
        cfg.write_text(json.dumps(data), encoding='utf-8')
        result = api.import_triggers({**plan, 'conflict_mode': 'overwrite'})
        self.assertFalse(result['success'])
        self.assertIn('重新解析', result['error'])
        self.assertEqual(path.read_bytes(), before)
        self.assertTrue(store.get_trigger_star(key))
        self.assertEqual(api.list_edits(), [])

    def test_overwrite_checks_complete_rule_and_local_metadata(self):
        text = "matches: [{trigger: ':full', replace: new}]"
        ok, plan = trigger_io.parse_import_content(text)
        self.assertTrue(ok, plan)
        path = self.write_match_file('base.yml', [{**self.raw_match, 'future_option': {'enabled': False}}])
        before = path.read_bytes()
        self.assertFalse(trigger_io.import_triggers(plan['triggers'], 'base.yml', 'overwrite', plan['revision'])[0])
        ok, plan = trigger_io.parse_import_content(text)
        store.set_trigger_star(espanso.get_all_triggers()[0]['id'], True)
        self.assertFalse(trigger_io.import_triggers(plan['triggers'], 'base.yml', 'overwrite', plan['revision'])[0])
        self.assertEqual(path.read_bytes(), before)
        ok, plan = trigger_io.parse_import_content(text)
        self.write_match_file('other.yml', [{'trigger': ':other', 'replace': 'new'}])
        self.assertTrue(trigger_io.import_triggers(plan['triggers'], 'base.yml', 'overwrite', plan['revision'])[0])

    def test_preview_excludes_overlapping_alias_rows_skipped_during_overwrite(self):
        ok, plan = trigger_io.parse_import_content(
            "matches: [{trigger: ':a', replace: A}, {triggers: [':a', ':full'], replace: B}]")
        self.assertTrue(ok, plan)
        self.assertEqual(plan['affected'], [])
        ok, result = trigger_io.import_triggers(plan['triggers'], 'base.yml', 'overwrite', plan['revision'])
        self.assertTrue(ok, result)
        self.assertEqual((result['overwritten'], result['skipped']), (0, 1))
        self.assertEqual(espanso.load_yaml_file(self.match_dir / 'base.yml')['matches'][0], self.raw_match)


if __name__ == "__main__":
    import unittest

    unittest.main()
