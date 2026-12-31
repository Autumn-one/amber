import json

from _test_support import IsolatedEspansoTestCase
from Api import Api
from helper import espanso, espanso_yaml, store


class YamlScalarTests(IsolatedEspansoTestCase):
    def test_structured_edit_preserves_comments_and_multiline_style(self):
        path = self.match_dir / 'base.yml'
        path.write_text('# file comment\nmatches:\n  # greeting\n  - trigger: ":hello" # trigger comment\n    replace: |\n      Hello\n      world\n\n  - trigger: ":other"\n    replace: no # another comment\n', encoding='utf-8')
        row = espanso.get_all_triggers()[0]
        self.assertTrue(espanso.update_trigger(row['id'], {**row, 'replace': 'New\ntext\n'}))
        content = path.read_text(encoding='utf-8')
        for comment in ['# file comment', '# greeting', '# trigger comment', '# another comment']:
            self.assertIn(comment, content)
        self.assertIn('replace: |', content)
        self.assertEqual(espanso.get_all_triggers()[1]['replace'], 'no')

    def test_partial_editor_settings_preserve_theme_and_other_options(self):
        store.save_editor_settings({'theme': 'dracula', 'fontSize': 18})
        store.save_editor_settings({'tabSize': 2})
        self.assertEqual(store.get_editor_settings()['fontSize'], 18)
        self.assertEqual(store.get_editor_theme(), 'dracula')
        store.save_editor_theme('monokai')
        self.assertEqual(store.get_editor_settings()['theme'], 'monokai')

    def test_null_matches_and_variable_params_do_not_break_crud(self):
        (self.match_dir / 'base.yml').write_text('matches:\n', encoding='utf-8')
        self.assertTrue(espanso.create_trigger({'trigger': ':new', 'replace': 'new'}))
        self.write_match_file('vars.yml', [{'vars': [{'name': 'x', 'type': 'shell', 'params': None}]}])
        json.dumps(espanso.get_all_triggers())
        self.assertEqual(len(espanso.get_all_triggers()), 2)

    def test_explicitly_cleared_tags_stay_empty(self):
        self.write_match_file('base.yml', [{'trigger': ':one', 'replace': 'one'}])
        row = espanso.get_all_triggers()[0]
        self.assertTrue(row['tag_ids'])
        store.set_trigger_tags(row['id'], [])
        self.assertEqual(espanso.get_all_triggers()[0]['tag_ids'], [])

    def test_match_filter_cannot_be_created_as_an_effective_restriction(self):
        with self.assertRaisesRegex(ValueError, '应用配置'):
            espanso._build_match_obj({'trigger': ':secret', 'replace': 'value', 'filter_exec': 'code.exe'})

    def test_default_yaml_is_updated_without_shadowing_it(self):
        path = self.app_config_dir / 'default.yaml'
        path.write_text('backend: clipboard\nshow_notifications: false\n', encoding='utf-8')
        self.assertFalse(espanso.get_espanso_option('show_notifications'))
        self.assertTrue(espanso.set_espanso_option('show_icon', False))
        self.assertFalse((self.app_config_dir / 'default.yml').exists())
        self.assertEqual(espanso.load_yaml_file(path)['backend'], 'clipboard')

    def test_implicit_strings_survive_read_and_structured_write(self):
        path = self.match_dir / 'base.yml'
        values = ['2024-01-01', 'no', '12:30', '0012', 'true', '1.25']
        path.write_text('matches:\n' + ''.join(
            f'  - trigger: ":t{i}"\n    replace: {value}\n'
            for i, value in enumerate(values)), encoding='utf-8')
        self.assertEqual([t['replace'] for t in espanso.get_all_triggers()], values)
        json.dumps(espanso.get_all_triggers())
        self.assertTrue(espanso.create_trigger({'trigger': ':new', 'replace': 'new'}))
        self.assertEqual([m['replace'] for m in espanso.load_yaml_file(path)['matches']][:-1], values)

    def test_core_types_and_null_search(self):
        self.assertEqual(espanso_yaml.load('show_icon: false\nkey_delay: 012\nbackend: OFF'),
                         {'show_icon': False, 'key_delay': 12, 'backend': 'OFF'})
        self.write_match_file('base.yml', [{'trigger': ':empty', 'replace': None}])
        self.assertEqual(len(Api().search_triggers('empty')), 1)

    def test_flow_matches_round_trip_colon_strings(self):
        api = Api()
        path = self.match_dir / 'base.yml'
        path.write_text("matches: [{trigger: ':a', replace: A}] # keep\n", encoding='utf-8')
        self.assertTrue(api.create_trigger({'trigger': ':x', 'replace': ':B'})['success'])
        row = api.get_triggers()[1]
        self.assertTrue(api.update_trigger(row['id'], {**row, 'trigger': ':y'})['success'])
        row = api.get_triggers()[1]
        self.assertTrue(api.replace_outputs([row['id']], 'B', 'C', {'base.yml': row['revision']})['success'])
        self.assertIn('# keep', path.read_text(encoding='utf-8'))
        self.assertEqual(espanso.load_yaml_file(path)['matches'], [
            {'trigger': ':a', 'replace': 'A'}, {'trigger': ':y', 'replace': ':C'}])

    def test_alias_cannot_silently_change_an_unselected_match(self):
        api = Api()
        path = self.match_dir / 'base.yml'
        path.write_text("matches:\n- &same {trigger: ':x', replace: A}\n- *same\n", encoding='utf-8')
        before = path.read_bytes()
        row = api.get_triggers()[0]
        result = api.replace_outputs([row['id']], 'A', 'B', {path.name: row['revision']})
        if result['success']:
            self.assertEqual([t['replace'] for t in api.get_triggers()], ['B', 'A'])
        else:
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(api.list_edits(), [])
