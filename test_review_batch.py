from _test_support import IsolatedEspansoTestCase
from helper import espanso, store
from Api import Api


class BatchMutationTests(IsolatedEspansoTestCase):
    def test_raw_editor_reorder_and_rename_preserve_metadata(self):
        self.write_match_file('base.yml', [{'trigger': ':same', 'replace': value} for value in ['one', 'two']])
        rows = espanso.get_all_triggers()
        store.set_trigger_editor_mode(rows[0]['id'], 'python')
        store.set_trigger_star(rows[0]['id'], True)
        self.assertTrue(espanso.save_config_file_content('base.yml',
            'matches:\n- trigger: :same\n  replace: two\n- trigger: :renamed\n  replace: one\n'))
        changed = espanso.get_all_triggers()
        self.assertEqual(changed[1]['editor_mode'], 'python')
        self.assertTrue(changed[1]['starred'])
        self.assertFalse(changed[0]['starred'])

    def test_stars_follow_entry_rename_without_affecting_duplicates(self):
        self.write_match_file('base.yml', [{'trigger': ':same', 'replace': value} for value in ['one', 'two']])
        first, second = espanso.get_all_triggers()
        self.assertTrue(Api().toggle_trigger_star(first['id'])['starred'])
        self.assertFalse(store.get_trigger_star(second['id']))
        self.assertTrue(espanso.update_trigger(first['id'], {**first, 'trigger': ':renamed'}))
        rows = espanso.get_all_triggers()
        self.assertTrue(rows[0]['starred'])
        self.assertFalse(rows[1]['starred'])

    def test_duplicate_selection_does_not_delete_unselected_node(self):
        self.write_match_file('base.yml', [{'trigger': ':a', 'replace': value}
                                          for value in ['one', 'two', 'three']])
        ids = [t['id'] for t in espanso.get_all_triggers()]
        self.assertTrue(espanso.batch_mutate_triggers(ids[:2])['success'])
        self.assertEqual([t['replace'] for t in espanso.get_all_triggers()], ['three'])

    def test_duplicate_selection_does_not_move_unselected_node(self):
        self.write_match_file('base.yml', [{'trigger': ':a', 'replace': value}
                                          for value in ['one', 'two', 'three']])
        ids = [t['id'] for t in espanso.get_all_triggers()]
        self.assertTrue(espanso.batch_mutate_triggers(ids[:2], 'target.yml')['success'])
        self.assertEqual(espanso.load_yaml_file(self.match_dir / 'base.yml')['matches'],
                         [{'trigger': ':a', 'replace': 'three'}])
        self.assertEqual([m['replace'] for m in espanso.load_yaml_file(self.match_dir / 'target.yml')['matches']], ['one', 'two'])

    def test_literal_suffixes_and_sanitized_names_do_not_collide(self):
        self.write_match_file('base.yml', [{'trigger': text, 'replace': text}
            for text in [':a', ':a', ':a_2', '/a', ':a_2_2']])
        rows = espanso.get_all_triggers()
        self.assertEqual(len({t['id'] for t in rows}), 5)
        for row in rows:
            self.assertEqual(espanso.get_match_object(row['id'])['replace'], row['replace'])

    def test_windows_case_alias_moves_and_import_keep_one_destination(self):
        api = Api()
        dest = self.write_match_file('work.yml', [{'trigger': ':x', 'replace': 'first'}])
        if not (dest.parent / 'WORK.YML').exists():
            self.skipTest('requires a case-insensitive file system')
        self.write_match_file('other.yml', [{'trigger': ':y', 'replace': 'second'}])
        first = api.get_triggers('work.yml')[0]
        second = api.get_triggers('other.yml')[0]
        api.toggle_trigger_star(second['id'])
        before = dest.read_bytes()
        self.assertTrue(api.move_trigger(first['id'], 'WORK.YML')['success'])
        self.assertEqual(dest.read_bytes(), before)
        self.assertIn('大小写', api.rename_config_file('work.yml', 'Work.yml')['error'])
        result = api.batch_mutate_triggers([first['id'], second['id']], 'WORK.YML')
        self.assertEqual(result['count'], 1)
        rows = api.get_triggers()
        self.assertEqual([r['trigger'] for r in rows], [':x', ':y'])
        self.assertTrue(rows[1]['starred'])
        result = api.import_triggers({'triggers': [{'trigger': ':x', 'replace': 'new'}],
                                      'target_file': 'WORK.YML', 'conflict_mode': 'overwrite'})
        self.assertTrue(result['success'], result)
        self.assertEqual([r['replace'] for r in api.get_triggers()], ['second', 'new'])
        self.assertFalse(any(k.startswith('WORK.YML:') for k in store.load_config()['extensions']['triggers']))
