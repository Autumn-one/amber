from unittest.mock import patch
from _test_support import IsolatedEspansoTestCase
from Api import Api
from helper import espanso, store


class EditSafety(IsolatedEspansoTestCase):
    def test_raw_save_detects_intervening_quick_add(self):
        api = Api()
        f = self.write_match_file('base.yml', [{'trigger': ':one', 'replace': 'old'}])
        original = api.get_file_content('base.yml')
        api.create_trigger({'trigger': ':two', 'replace': 'new'})
        draft = original['content'].replace('old', 'edit')
        result = api.save_file_content('base.yml', draft, original['revision'])
        self.assertFalse(result['success'])
        self.assertIn(':two', result['diff'])
        self.assertTrue(api.save_file_content('draft', draft, None, True)['success'])
        self.assertFalse(api.save_file_content('draft', draft, None, True)['success'])
        self.assertEqual(len(espanso.load_yaml_file(f)['matches']), 2)

    def test_broken_shape_cannot_overwrite_good_content(self):
        api = Api()
        f = self.write_match_file('base.yml', [])
        original = f.read_bytes()
        for value in ('{}', 'false', '[oops]', '[{trigger: ":a", replace: []}]'):
            result = api.save_file_content('base.yml', 'matches: ' + value)
            self.assertFalse(result['success'])
            self.assertIn('第 1 行', result['error'])
            self.assertEqual(f.read_bytes(), original)
        self.assertTrue(api.save_file_content('base.yml', 'matches: null')['success'])

    def test_workspace_refresh_and_invalid_file_isolation(self):
        api = Api()
        self.write_match_file('base.yml', [{'trigger': ':ok', 'replace': 'old'}])
        api.get_triggers()
        self.write_match_file('base.yml', [{'trigger': ':ok', 'replace': 'new'}])
        (self.match_dir / 'bad.yml').write_text('matches: false')
        self.assertEqual(api.get_triggers('base.yml')[0]['replace'], 'new')
        snapshot = api.get_workspace()
        self.assertEqual(snapshot['triggers'][0]['replace'], 'new')
        self.assertEqual(snapshot['errors'][0]['file'], 'bad.yml')
        self.assertEqual(len(snapshot['files']), 2)

    def test_metadata_failure_rolls_back_yaml(self):
        api = Api()
        f = self.write_match_file('base.yml', [{'trigger': ':a', 'replace': 'old'}])
        row = api.get_triggers()[0]
        original = f.read_bytes()
        with patch.object(store, 'save_config', return_value=False):
            result = api.update_trigger(row['id'], {'trigger': ':b', 'replace': 'new'})
        self.assertFalse(result['success'])
        self.assertEqual(f.read_bytes(), original)
        self.assertEqual(api.list_edits(), [])

    def test_undo_deletion_restores_metadata_and_protects_later_edits(self):
        api = Api()
        f = self.write_match_file('base.yml', [{'trigger': ':a', 'replace': 'old'}])
        row = api.get_triggers()[0]
        api.toggle_trigger_star(row['id'])
        self.assertTrue(api.delete_trigger(row['id'])['success'])
        entry = Api().list_edits()[0]
        deleted = f.read_bytes()
        f.write_text('matches: []\n# later')
        self.assertFalse(api.undo_edit(entry['id'])['success'])
        f.write_bytes(deleted)
        self.assertTrue(api.undo_edit(entry['id'])['success'])
        self.assertTrue(api.get_triggers()[0]['starred'])

    def test_scope_and_rename_follow_explicit_paths(self):
        api = Api()
        self.write_match_file('_private.yml', [])
        self.write_match_file('plain.yml', [])
        app = self.app_config_dir / 'editor.yml'
        app.write_text('includes: [../match/_private.yml]\nexcludes: [../match/plain.yml]\n')
        self.assertEqual(espanso.preview_scope()['_private.yml'], '未加载')
        self.assertTrue(api.rename_config_file('_private.yml', '_work.yml')['success'])
        self.assertEqual(espanso.preview_scope('editor.yml'), {'_work.yml': '显式包含', 'plain.yml': '显式排除'})
        self.assertTrue(api.rename_config_file('plain.yml', 'other.yml')['success'])
        self.assertEqual(espanso.preview_scope('editor.yml')['other.yml'], '显式排除')

    def test_local_draft_and_stale_form(self):
        api = Api()
        self.write_match_file('base.yml', [{'trigger': ':a', 'replace': 'old'}])
        row = api.get_triggers()[0]
        self.assertTrue(api.editor_draft('raw:base.yml', 'write', '草稿')['success'])
        self.assertEqual(Api().editor_draft('raw:base.yml')['text'], '草稿')
        self.assertFalse((self.config_dir / 'drafts').exists())
        api.editor_draft('raw:base.yml', 'remove')
        self.assertEqual(api.editor_draft('raw:base.yml')['text'], '')
        api.create_trigger({'trigger': ':b', 'replace': 'new'})
        self.assertFalse(api.update_trigger(row['id'], row)['success'])

    def test_yaml_preview_matches_serialized_node(self):
        api = Api()
        data = {'trigger': ':demo', 'replace': '客户说 "收到"\\temp', 'left_word': True,
                'search_terms': ['别名'], 'comment': '备注'}
        preview = api.preview_trigger_yaml(data)
        self.assertTrue(preview['success'], preview)
        self.assertTrue(api.create_trigger(data)['success'])
        self.assertEqual(espanso.espanso_yaml.load(preview['yaml']),
                         espanso.load_yaml_file(self.match_dir / 'base.yml')['matches'])

    def test_replace_preserves_alias_metadata_and_undo(self):
        api = Api()
        self.write_match_file('base.yml', [{'triggers': [':a', ':b'], 'replace': 'old old'}])
        self.write_match_file('work.yml', [{'trigger': ':c', 'markdown': '**old**'}])
        rows = api.get_triggers()
        ids = [r['id'] for r in rows]
        versions = {r['file_name']: r['revision'] for r in rows}
        api.toggle_trigger_star(ids[0])
        self.assertTrue(api.replace_outputs(ids, 'old', 'new', versions)['success'])
        latest = api.get_triggers()
        self.assertTrue(latest[0]['starred'])
        self.assertEqual(latest[0]['replace'], 'new new')
        self.assertEqual(latest[1]['markdown'], '**new**')
        self.assertFalse(api.replace_outputs(ids, 'old', 'new', versions)['success'])
        self.assertTrue(api.undo_edit(api.list_edits()[0]['id'])['success'])
        self.assertEqual(api.get_triggers()[0]['replace'], 'old old')

    def test_zip_preview_does_not_change_local_config(self):
        from helper import backup
        f = self.write_match_file('base.yml', [{'trigger': ':one', 'replace': 'old'}])
        ok, path = backup.export_config()
        self.assertTrue(ok, path)
        f.write_text('matches: []')
        plan = Api().preview_restore('backup', path)
        self.assertTrue(plan['success'], plan)
        self.assertIn(':one', plan['files'][0]['diff'])
        self.assertEqual(f.read_text(), 'matches: []')
        f.write_text('matches: [] #changed')
        self.assertFalse(backup.import_config(path, True, revision=plan['revision'])[0])

    def test_import_and_batch_use_one_write_per_file(self):
        api = Api()
        self.write_match_file('base.yml', [{'trigger': ':a', 'replace': 'old'}])
        incoming = [{'trigger': ':' + name, 'replace': 'new'} for name in 'abc']
        with patch.object(espanso, 'save_yaml_file', wraps=espanso.save_yaml_file) as save:
            result = api.import_triggers({'triggers': incoming, 'conflict_mode': 'overwrite'})
            self.assertTrue(result['success'], result)
            self.assertEqual(save.call_count, 1)
            ids = [t['id'] for t in api.get_triggers()]
            save.reset_mock()
            self.assertEqual(api.batch_mutate_triggers(ids, 'work.yml')['count'], 3)
            self.assertEqual(save.call_count, 2)
        self.assertTrue(api.undo_edit(api.list_edits()[0]['id'])['success'])
        self.assertEqual([r['id'] for r in api.get_triggers()], ids)

    def test_delete_and_move_do_not_use_stale_ids(self):
        api = Api()
        self.write_match_file('base.yml', [{'trigger': ':one', 'replace': 'old'}])
        row = api.get_triggers()[0]
        self.write_match_file('base.yml', [{'trigger': ':one', 'replace': 'new'}])
        self.assertFalse(api.move_trigger(row['id'], 'other.yml', row['revision'])['success'])
        self.assertFalse(api.delete_trigger(row['id'], row['revision'])['success'])
        self.assertEqual(api.get_triggers()[0]['replace'], 'new')

    def test_file_level_editors_detect_stale_versions(self):
        api = Api()
        self.write_match_file('base.yml', [])
        original = api.get_file_imports('base.yml')
        self.assertTrue(api.save_file_imports('base.yml', ['_shared.yml'], original['revision'])['success'])
        self.assertFalse(api.save_file_imports('base.yml', [], original['revision'])['success'])
        self.assertFalse(api.save_global_vars('base.yml', [], original['revision'])['success'])
        self.assertEqual(api.get_file_imports('base.yml')['imports'], ['_shared.yml'])

    def test_stale_selection_cannot_tag_star_or_export_a_duplicate(self):
        api = Api()
        rows = [{'trigger': ':x', 'replace': value} for value in ('A', 'B')]
        self.write_match_file('base.yml', rows)
        row = api.get_triggers()[0]
        key, revision = row['id'], row['revision']
        tag = store.create_tag('work')['id']
        self.write_match_file('base.yml', rows[1:])
        with patch('Api.sync_events.notify_change') as notify:
            self.assertFalse(api.add_trigger_tag(key, tag, revision)['success'])
            self.assertFalse(api.remove_trigger_tag(key, row['tag_ids'][0], revision)['success'])
            self.assertFalse(api.add_trigger_tag(key, 'unknown')['success'])
            self.assertFalse(api.add_trigger_tag('base.yml:missing', tag)['success'])
            self.assertFalse(api.toggle_trigger_star(key, revision)['success'])
            self.assertFalse(api.export_triggers({'trigger_ids': [key], 'revisions': {'base.yml': revision}})['success'])
            self.assertFalse(api.export_triggers({'trigger_ids': [key, 'base.yml:missing']})['success'])
            notify.assert_not_called()
            latest = api.get_triggers()[0]
            self.assertEqual(latest['tag_ids'], row['tag_ids'])
            self.assertTrue(api.toggle_trigger_star(key, latest['revision'])['starred'])
            notify.assert_called_once()
            self.assertTrue(api.add_trigger_tag(key, tag, latest['revision'])['success'])
            self.assertIn(tag, api.get_triggers()[0]['tag_ids'])
            self.assertTrue(api.remove_trigger_tag(key, tag, latest['revision'])['success'])
            self.assertNotIn(tag, api.get_triggers()[0]['tag_ids'])

    def test_undo_raw_addition_covers_metadata_and_protects_subsequent_star(self):
        api = Api()
        self.write_match_file('base.yml', [])
        source = "matches:\n- trigger: ':extra'\n  replace: test\n"
        self.assertTrue(api.save_file_content('base.yml', source)['success'])
        key = api.get_triggers()[0]['id']
        entry = api.list_edits()[0]['id']
        self.assertTrue(api.toggle_trigger_star(key)['success'])
        self.assertFalse(api.undo_edit(entry)['success'])
        self.assertTrue(api.get_triggers()[0]['starred'])
        self.assertTrue(api.toggle_trigger_star(key)['success'])
        self.assertTrue(api.undo_edit(entry)['success'])
        self.assertEqual(api.get_triggers(), [])
        self.assertNotIn(key, store.load_config()['extensions']['triggers'])
