from _test_support import IsolatedEspansoTestCase
from Api import Api
from helper import espanso


class AppConfigReviewTests(IsolatedEspansoTestCase):
    def test_editing_one_filter_keeps_parallel_filter_conditions(self):
        path = self.app_config_dir / 'browser.yml'
        espanso.save_yaml_file(path, {'filter_title': 'Title', 'filter_exec': 'browser', 'filter_class': 'Class'})
        config = espanso.get_app_config('browser.yml')
        config['filter_value'] = 'New title'
        self.assertTrue(espanso.save_app_config('browser.yml', config))
        saved = espanso.load_yaml_file(path)
        self.assertEqual(saved['filter_title'], 'New title')
        self.assertEqual(saved['filter_exec'], 'browser')
        self.assertEqual(saved['filter_class'], 'Class')

    def test_negative_delays_never_replace_the_existing_file(self):
        path = self.app_config_dir / 'browser.yml'
        path.write_text('filter_exec: browser\nkey_delay: 10\n', encoding='utf-8')
        original = path.read_bytes()
        for value in [-1, 1.5, True, 999999999999]:
            self.assertFalse(Api().save_app_config('browser.yml', {'key_delay': value})['success'])
            self.assertEqual(path.read_bytes(), original)

    def test_null_includes_are_empty_lists_and_broken_yaml_reports_failure(self):
        path = self.app_config_dir / 'browser.yml'
        path.write_text('extra_includes:\nincludes:\n', encoding='utf-8')
        self.assertEqual(espanso.get_app_configs()[0]['extra_includes_count'], 0)
        self.assertEqual(espanso.get_app_config('browser.yml')['includes'], [])
        path.write_text('extra_includes: [', encoding='utf-8')
        self.assertFalse(Api().get_app_config('browser.yml')['success'])

    def test_stale_editor_and_binding_do_not_rewrite_or_recreate_config(self):
        api = Api()
        cfg = self.app_config_dir / 'work.yaml'
        cfg.write_text('filter_exec: browser\nkey_delay: 5\n', encoding='utf-8')
        old = api.get_app_config(cfg.name)['config']
        cfg.write_text('filter_exec: browser\nkey_delay: 50\n', encoding='utf-8')
        before = cfg.read_bytes()
        self.assertFalse(api.save_app_config(cfg.name, old)['success'])
        binding = {'revision': old['revision'], 'extra_includes': ['../match/work.yml']}
        self.assertFalse(api.save_app_config(cfg.name, binding)['success'])
        self.assertEqual(cfg.read_bytes(), before)
        binding['revision'] = api.get_app_config(cfg.name)['config']['revision']
        self.assertTrue(api.save_app_config(cfg.name, binding)['success'])
        self.assertEqual(espanso.get_app_config(cfg.name)['key_delay'], 50)
        cfg.unlink()
        self.assertFalse(api.save_app_config(cfg.name, binding)['success'])
        self.assertFalse(cfg.exists())

    def test_application_bindings_cannot_create_or_overwrite_defaults(self):
        api = Api()
        for name in ('default', 'DEFAULT.YAML', 'Default.yml'):
            self.assertFalse(api.create_app_config(name)['success'])
        for name in ('default.yml', 'DEFAULT.YAML'):
            self.assertFalse(api.save_app_config(name, {'enable': False})['success'])
        self.assertFalse(list(self.app_config_dir.iterdir()))
        self.assertTrue(espanso.set_espanso_option('show_icon', True))
