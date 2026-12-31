from _test_support import IsolatedEspansoTestCase
from helper import trigger_conflict


class ConflictTests(IsolatedEspansoTestCase):
    def test_aliases_are_not_duplicates_and_regex_is_not_literal(self):
        self.write_match_file('base.yml', [
            {'triggers': [':one', ':two', ':one'], 'replace': None},
            {'regex': ':one', 'replace': 'regex'},
        ])
        self.assertEqual(trigger_conflict.detect_conflicts(), [])

    def test_nested_package_matches_are_scanned_with_distinct_paths(self):
        self.write_match_file('base.yml', [{'trigger': ':one', 'replace': 'one'}])
        self.write_match_file('packages/demo/base.yml', [{'trigger': ':one', 'replace': 'package'}])
        conflicts = trigger_conflict.detect_conflicts()
        self.assertEqual(len(conflicts), 1)
        self.assertEqual({item['file_name'] for item in conflicts[0]['items']},
                         {'base.yml', 'packages/demo/base.yml'})

    def test_right_boundary_filters_each_short_rule_and_honors_custom_separators(self):
        self.write_match_file('base.yml', [
            {'trigger': 'go', 'word': True, 'replace': 'strict'},
            {'trigger': 'go', 'right_word': True, 'replace': 'right'},
            {'trigger': 'go', 'left_word': True, 'replace': 'left'},
            {'trigger': 'good'}, {'trigger': 'go!'},
        ])
        def prefixes():
            return [[i['replace'] for i in c['items'][:-1]] for c in trigger_conflict.detect_conflicts()
                    if c['type'] == 'prefix']
        self.assertEqual(prefixes(), [['strict', 'right', 'left'], ['left']])
        (self.app_config_dir / 'default.yaml').write_text('word_separators: [o]')
        self.assertEqual(prefixes(), [['left'], ['strict', 'right', 'left']])

    def test_identical_regexes_only_conflict_with_each_other(self):
        self.write_match_file('base.yml', [
            {'regex': 'go'}, {'regex': 'go'}, {'regex': 'good'},
            {'triggers': ['', 'go', 'go'], 'replace': 'literal'},
        ])
        conflicts = trigger_conflict.detect_conflicts()
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0]['type'], 'duplicate')
        self.assertEqual(len(conflicts[0]['items']), 2)
        self.assertIn('正则', conflicts[0]['message'])
