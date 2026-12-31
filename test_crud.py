from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from Api import Api
from _test_support import IsolatedEspansoTestCase
from helper import espanso, store


class CrudTests(IsolatedEspansoTestCase):
    def test_concurrent_trigger_creates_are_serialized(self) -> None:
        api = Api()
        real_build = espanso._build_match_obj
        first_inside = threading.Event()
        second_started = threading.Event()
        release_build = threading.Event()
        concurrent_inside = threading.Event()
        counter_lock = threading.Lock()
        active = 0
        max_active = 0

        def blocked_build(data):
            nonlocal active, max_active
            with counter_lock:
                active += 1
                max_active = max(max_active, active)
                if active == 2:
                    concurrent_inside.set()
            first_inside.set()
            release_build.wait(timeout=2)
            try:
                return real_build(data)
            finally:
                with counter_lock:
                    active -= 1

        def create_second():
            second_started.set()
            return api.create_trigger({"trigger": ":two", "replace": "two"}, "base.yml")

        with patch.object(espanso, "_build_match_obj", side_effect=blocked_build):
            with ThreadPoolExecutor(max_workers=2) as executor:
                first = executor.submit(
                    api.create_trigger,
                    {"trigger": ":one", "replace": "one"},
                    "base.yml",
                )
                self.assertTrue(first_inside.wait(timeout=1))
                second = executor.submit(create_second)
                self.assertTrue(second_started.wait(timeout=1))
                concurrent_inside.wait(timeout=0.2)
                release_build.set()
                results = [first.result(timeout=2), second.result(timeout=2)]

        self.assertTrue(all(result["success"] for result in results))
        self.assertEqual(max_active, 1)
        self.assertEqual(
            {trigger["trigger"] for trigger in api.get_triggers("base.yml")},
            {":one", ":two"},
        )

    def test_nested_yaml_sequences_do_not_shift_trigger_source_lines(self) -> None:
        file_path = self.match_dir / "base.yml"
        file_path.write_text(
            "matches:\n"
            "  - trigger: :first\n"
            "    vars:\n"
            "      - name: choice\n"
            "        type: choice\n"
            "  - trigger: :second\n"
            "    replace: value\n",
            encoding="utf-8",
        )

        self.assertEqual(espanso.get_trigger_line_numbers(str(file_path)), {0: 2, 1: 6})
        self.assertEqual(
            [trigger["line_number"] for trigger in espanso.get_all_triggers()],
            [2, 6],
        )

    def test_create_update_and_delete_trigger(self) -> None:
        api = Api()
        created = api.create_trigger({
            "triggerMode": "single",
            "trigger": ":test",
            "outputType": "replace",
            "replace": "first",
            "label": "Test",
        })
        self.assertTrue(created["success"])

        trigger = api.get_triggers()[0]
        updated = api.update_trigger(trigger["id"], {
            **trigger,
            "replace": "updated",
            "editor_mode": "python",
        })
        self.assertTrue(updated["success"])
        self.assertEqual(api.get_triggers()[0]["replace"], "updated")

        deleted = api.delete_trigger(api.get_triggers()[0]["id"])
        self.assertTrue(deleted["success"])
        self.assertEqual(api.get_triggers(), [])

    def test_trigger_force_mode_round_trips_and_auto_removes_override(self) -> None:
        api = Api()
        created = api.create_trigger({
            "triggerMode": "single",
            "trigger": ":mode",
            "outputType": "replace",
            "replace": "content",
            "force_mode": "clipboard",
        })
        self.assertTrue(created["success"])

        trigger = api.get_triggers()[0]
        self.assertEqual(trigger["force_mode"], "clipboard")
        stored = espanso.load_yaml_file(self.match_dir / "base.yml")["matches"][0]
        self.assertEqual(stored["force_mode"], "clipboard")

        updated = api.update_trigger(trigger["id"], {**trigger, "force_mode": "keys"})
        self.assertTrue(updated["success"])
        trigger = api.get_triggers()[0]
        self.assertEqual(trigger["force_mode"], "keys")

        updated = api.update_trigger(trigger["id"], {**trigger, "force_mode": ""})
        self.assertTrue(updated["success"])
        stored = espanso.load_yaml_file(self.match_dir / "base.yml")["matches"][0]
        self.assertNotIn("force_mode", stored)

    def test_yaml_extension_is_listed_and_loaded(self) -> None:
        api = Api()
        result = api.create_config_file("alternate.yaml")
        self.assertTrue(result["success"])
        self.assertFalse(api.create_config_file("alternate.yaml")["success"])
        self.assertEqual(api.get_files(), ["alternate.yaml"])

        self.assertTrue(espanso.create_trigger({
            "trigger": ":yaml",
            "replace": "works",
        }, "alternate.yaml"))
        self.assertEqual(api.get_triggers("alternate.yaml")[0]["trigger"], ":yaml")

    def test_file_apis_preserve_supported_extension_spelling(self) -> None:
        api = Api()

        created = api.create_config_file("UPPER.YML")
        self.assertTrue(created["success"])
        self.assertEqual(created["file_name"], "UPPER.YML")
        self.assertTrue((self.match_dir / "UPPER.YML").exists())
        self.assertFalse((self.match_dir / "UPPER.YML.yml").exists())

        renamed = api.rename_config_file("UPPER.YML", "renamed.YAML")
        self.assertTrue(renamed["success"])
        self.assertTrue((self.match_dir / "renamed.YAML").exists())

        app_created = api.create_app_config("browser.yaml")
        self.assertTrue(app_created["success"])
        self.assertEqual(app_created["file_name"], "browser.yaml")
        self.assertTrue((self.app_config_dir / "browser.yaml").exists())
        self.assertFalse((self.app_config_dir / "browser.yaml.yml").exists())

    def test_reserved_base_and_default_files_are_case_insensitively_protected(self) -> None:
        api = Api()
        self.write_match_file("base.yml", [])
        self.assertFalse(api.delete_config_file(" BASE.YML ")["success"])
        self.assertFalse(api.rename_config_file(" BASE.YML ", "renamed.yml")["success"])
        self.assertTrue((self.match_dir / "base.yml").exists())

        self.assertTrue(espanso.save_yaml_file(self.app_config_dir / "default.yml", {}))
        self.assertTrue(espanso.save_yaml_file(self.app_config_dir / "default.yaml", {}))
        self.assertFalse(api.delete_app_config("DEFAULT.YML")["success"])
        self.assertFalse(api.delete_app_config("default.yaml")["success"])
        self.assertTrue((self.app_config_dir / "default.yml").exists())
        self.assertTrue((self.app_config_dir / "default.yaml").exists())

    def test_file_apis_reject_paths_outside_match_directory(self) -> None:
        api = Api()
        outside = self.config_dir.parent / "outside.yml"

        self.assertFalse(api.create_config_file("../outside.yml")["success"])
        self.assertFalse(api.get_file_content("../outside.yml")["success"])
        self.assertFalse(api.save_file_content("../outside.yml", "matches: []\n")["success"])
        self.assertFalse(api.delete_config_file("../outside.yml")["success"])
        self.assertFalse(api.create_config_file("NUL.yml")["success"])
        self.assertFalse(outside.exists())

    def test_trigger_writes_preserve_unreadable_yaml_files(self) -> None:
        api = Api()
        invalid_content = "matches:\n  - trigger: [\n"
        base_file = self.match_dir / "base.yml"
        base_file.write_text(invalid_content, encoding="utf-8")

        created = api.create_trigger({"trigger": ":new", "replace": "value"}, "base.yml")
        self.assertFalse(created["success"])
        self.assertEqual(base_file.read_text(encoding="utf-8"), invalid_content)

        source_file = self.write_match_file(
            "source.yml",
            [{"trigger": ":move", "replace": "value"}],
        )
        source_content = source_file.read_text(encoding="utf-8")
        target_file = self.match_dir / "target.yml"
        target_file.write_text(invalid_content, encoding="utf-8")
        trigger_id = api.get_triggers("source.yml")[0]["id"]

        moved = api.move_trigger(trigger_id, "target.yml")
        self.assertFalse(moved["success"])
        self.assertEqual(source_file.read_text(encoding="utf-8"), source_content)
        self.assertEqual(target_file.read_text(encoding="utf-8"), invalid_content)

    def test_settings_writes_preserve_unreadable_yaml_files(self) -> None:
        api = Api()
        invalid_content = "filter_exec: [\n"
        app_file = self.app_config_dir / "browser.yml"
        app_file.write_text(invalid_content, encoding="utf-8")

        saved = api.save_app_config("browser.yml", {
            "filter_type": "exec",
            "filter_value": "browser.exe",
        })
        self.assertFalse(saved["success"])
        self.assertEqual(app_file.read_text(encoding="utf-8"), invalid_content)

        default_file = self.app_config_dir / "default.yml"
        default_file.write_text(invalid_content, encoding="utf-8")
        option = api.set_espanso_option({"key": "show_notifications", "value": False})
        self.assertFalse(option["success"])
        self.assertEqual(default_file.read_text(encoding="utf-8"), invalid_content)

    def test_rename_and_delete_keep_metadata_consistent(self) -> None:
        api = Api()
        self.assertTrue(api.create_trigger({"trigger": ":meta", "replace": "value"}, "old.yml")["success"])
        original = api.get_triggers("old.yml")[0]
        original_tags = list(original["tag_ids"])
        original_created = original["created_at"]

        renamed = api.rename_config_file("old.yml", "new.yaml")
        self.assertTrue(renamed["success"])
        current = api.get_triggers("new.yaml")[0]
        self.assertEqual(current["tag_ids"], original_tags)
        self.assertEqual(current["created_at"], original_created)
        self.assertNotIn(original["id"], store.load_config()["extensions"]["triggers"])

        self.assertTrue(api.delete_config_file("new.yaml")["success"])
        self.assertNotIn(current["id"], store.load_config()["extensions"]["triggers"])

    def test_rename_and_delete_update_imports_and_app_bindings(self) -> None:
        api = Api()
        self.write_match_file("old.yml", [{"trigger": ":old", "replace": "old"}])
        self.write_match_file("consumer.yml", [], imports=["./old.yml", "https://example.test/old.yml"])
        self.assertTrue(espanso.save_yaml_file(self.app_config_dir / "browser.yml", {
            "filter_exec": "browser.exe",
            "extra_includes": ["../match/old.yml"],
            "extra_excludes": ["../match/keep.yml"],
        }))

        self.assertTrue(api.rename_config_file("old.yml", "new.yml")["success"])
        consumer = espanso.load_yaml_file(self.match_dir / "consumer.yml")
        app_config = espanso.load_yaml_file(self.app_config_dir / "browser.yml")
        self.assertEqual(consumer["imports"], ["./new.yml", "https://example.test/old.yml"])
        self.assertEqual(app_config["extra_includes"], ["../match/new.yml"])

        self.assertTrue(api.delete_config_file("new.yml")["success"])
        consumer = espanso.load_yaml_file(self.match_dir / "consumer.yml")
        app_config = espanso.load_yaml_file(self.app_config_dir / "browser.yml")
        self.assertEqual(consumer["imports"], ["https://example.test/old.yml"])
        self.assertNotIn("extra_includes", app_config)
        self.assertEqual(app_config["extra_excludes"], ["../match/keep.yml"])

    def test_reference_updates_preserve_same_named_nested_targets(self) -> None:
        api = Api()
        self.write_match_file("old.yml", [{"trigger": ":old", "replace": "old"}])

        package_dir = self.match_dir / "packages" / "demo"
        package_dir.mkdir(parents=True)
        self.assertTrue(espanso.save_yaml_file(
            package_dir / "old.yml",
            {"matches": [{"trigger": ":package", "replace": "package"}]},
        ))
        self.assertTrue(espanso.save_yaml_file(
            package_dir / "consumer.yml",
            {
                "imports": ["old.yml", "../../old.yml"],
                "matches": [],
            },
        ))
        self.assertTrue(espanso.save_yaml_file(
            self.match_dir / "consumer.yml",
            {
                "imports": [
                    "old.yml",
                    "./old.yml",
                    "packages/demo/old.yml",
                    "missing/old.yml",
                    "https://example.test/old.yml",
                ],
                "matches": [],
            },
        ))
        self.assertTrue(espanso.save_yaml_file(
            self.app_config_dir / "browser.yml",
            {
                "filter_exec": "browser.exe",
                "extra_includes": [
                    "../match/old.yml",
                    "../match/packages/demo/old.yml",
                ],
                "extra_excludes": [
                    "../match/old.yml",
                    "../match/missing/old.yml",
                ],
            },
        ))

        self.assertTrue(api.rename_config_file("old.yml", "new.yml")["success"])

        top_consumer = espanso.load_yaml_file(self.match_dir / "consumer.yml")
        package_consumer = espanso.load_yaml_file(package_dir / "consumer.yml")
        app_config = espanso.load_yaml_file(self.app_config_dir / "browser.yml")
        self.assertEqual(top_consumer["imports"], [
            "new.yml",
            "./new.yml",
            "packages/demo/old.yml",
            "missing/old.yml",
            "https://example.test/old.yml",
        ])
        self.assertEqual(package_consumer["imports"], ["old.yml", "../../new.yml"])
        self.assertEqual(app_config["extra_includes"], [
            "../match/new.yml",
            "../match/packages/demo/old.yml",
        ])
        self.assertEqual(app_config["extra_excludes"], [
            "../match/new.yml",
            "../match/missing/old.yml",
        ])

        self.assertTrue(api.delete_config_file("new.yml")["success"])

        top_consumer = espanso.load_yaml_file(self.match_dir / "consumer.yml")
        package_consumer = espanso.load_yaml_file(package_dir / "consumer.yml")
        app_config = espanso.load_yaml_file(self.app_config_dir / "browser.yml")
        self.assertEqual(top_consumer["imports"], [
            "packages/demo/old.yml",
            "missing/old.yml",
            "https://example.test/old.yml",
        ])
        self.assertEqual(package_consumer["imports"], ["old.yml"])
        self.assertEqual(
            app_config["extra_includes"],
            ["../match/packages/demo/old.yml"],
        )
        self.assertEqual(
            app_config["extra_excludes"],
            ["../match/missing/old.yml"],
        )
        self.assertTrue((package_dir / "old.yml").exists())

    def test_rename_restores_file_when_reference_update_fails(self) -> None:
        api = Api()
        self.write_match_file("old.yml", [{"trigger": ":old", "replace": "old"}])
        from unittest.mock import patch

        with patch.object(espanso, "update_match_file_references", return_value=False):
            result = api.rename_config_file("old.yml", "new.yml")
        self.assertFalse(result["success"])
        self.assertTrue((self.match_dir / "old.yml").exists())
        self.assertFalse((self.match_dir / "new.yml").exists())

    def test_global_vars_remove_gui_fields_and_preserve_unknown_fields(self) -> None:
        api = Api()
        self.write_match_file("base.yml", [], global_vars=[])
        result = api.save_global_vars("base.yml", [{
            "name": "value",
            "type": "echo",
            "future_option": "keep",
            "params": {"echo": "text", "_temporary": "remove"},
        }])
        self.assertTrue(result["success"])
        variable = espanso.load_yaml_file(self.match_dir / "base.yml")["global_vars"][0]
        self.assertEqual(variable["future_option"], "keep")
        self.assertEqual(variable["params"], {"echo": "text"})

    def test_app_config_changes_emit_data_change_notification(self) -> None:
        api = Api()
        from unittest.mock import patch

        with patch.object(api, "_on_data_changed") as changed:
            self.assertTrue(api.create_app_config("browser.yml")["success"])
            self.assertTrue(api.save_app_config("browser.yml", {"filter_type": "exec", "filter_value": "app.exe"})["success"])
            self.assertTrue(api.delete_app_config("browser.yml")["success"])
        self.assertEqual(changed.call_count, 3)

    def test_created_app_config_has_no_filter_keys(self) -> None:
        # 空字符串 filter（如 filter_title: ''）会被 espanso 编译成空正则，
        # 匹配所有窗口导致配置全局生效；新建的应用配置必须不含任何 filter 键
        api = Api()
        self.assertTrue(api.create_app_config("fresh.yml")["success"])
        data = espanso.load_yaml_file(self.app_config_dir / "fresh.yml")
        self.assertIsNotNone(data)
        for key in ("filter_title", "filter_exec", "filter_class"):
            self.assertNotIn(key, data)

    def test_app_config_filter_os_round_trip(self) -> None:
        api = Api()
        api.create_app_config("crossplatform.yml")
        saved = api.save_app_config("crossplatform.yml", {
            "filter_type": "exec", "filter_value": "code", "filter_os": "windows",
        })
        self.assertTrue(saved["success"])
        detail = espanso.load_yaml_file(self.app_config_dir / "crossplatform.yml")
        self.assertEqual(detail["filter_os"], "windows")

        config = api.get_app_config("crossplatform.yml")["config"]
        self.assertEqual(config["filter_os"], "windows")

        # 清空 filter_os 时移除键；非法值同样被拒绝并移除
        self.assertTrue(api.save_app_config("crossplatform.yml", {"filter_os": ""})["success"])
        self.assertNotIn("filter_os", espanso.load_yaml_file(self.app_config_dir / "crossplatform.yml"))
        self.assertTrue(api.save_app_config("crossplatform.yml", {"filter_os": "android"})["success"])
        self.assertNotIn("filter_os", espanso.load_yaml_file(self.app_config_dir / "crossplatform.yml"))

    def test_app_config_include_overrides_round_trip(self) -> None:
        api = Api()
        api.create_app_config("advanced.yml")
        saved = api.save_app_config("advanced.yml", {
            "use_standard_includes": False,
            "includes": ["../match/_private.yml"],
            "excludes": ["../match/packages/some-pkg/*"],
        })
        self.assertTrue(saved["success"])
        detail = espanso.load_yaml_file(self.app_config_dir / "advanced.yml")
        self.assertIs(detail["use_standard_includes"], False)
        self.assertEqual(detail["includes"], ["../match/_private.yml"])
        self.assertEqual(detail["excludes"], ["../match/packages/some-pkg/*"])

        config = api.get_app_config("advanced.yml")["config"]
        self.assertIs(config["use_standard_includes"], False)
        self.assertEqual(config["includes"], ["../match/_private.yml"])

        # 清空列表时移除键；use_standard_includes 恢复默认（移除）
        self.assertTrue(api.save_app_config("advanced.yml", {
            "includes": [], "excludes": [], "use_standard_includes": None,
        })["success"])
        detail = espanso.load_yaml_file(self.app_config_dir / "advanced.yml")
        self.assertNotIn("includes", detail)
        self.assertNotIn("excludes", detail)
        self.assertNotIn("use_standard_includes", detail)

    def test_stats_toggle_accepts_string_and_bool(self) -> None:
        # pywebview 会把 JS 布尔序列化为 None，前端以 'yes'/'no' 字符串传参
        api = Api()
        self.assertTrue(api.set_stats_enabled("yes")["success"])
        self.assertEqual(
            espanso.load_yaml_file(self.app_config_dir / "default.yml")["stats"],
            {"enabled": True},
        )
        self.assertTrue(api.set_stats_enabled("no")["success"])
        self.assertEqual(
            espanso.load_yaml_file(self.app_config_dir / "default.yml")["stats"],
            {"enabled": False},
        )
        self.assertTrue(api.set_stats_enabled(True)["success"])
        self.assertEqual(api.get_espanso_option("stats_enabled")["value"], True)

    def test_trigger_round_trips_documented_match_fields(self) -> None:
        # espanso 文档定义的 match 字段应完整落盘并在更新时保留
        api = Api()
        created = api.create_trigger({
            "triggerMode": "single",
            "trigger": ":full",
            "outputType": "replace",
            "replace": "content",
            "search_terms": ["关键词", "keyword"],
            "left_word": True,
            "word": True,
            "vars": [
                {"name": "g1", "type": "global"},
                {"name": "sh", "type": "shell", "params": {"cmd": "echo hi", "trim": True, "debug": True}},
                {"name": "d1", "type": "date", "params": {"format": "%Y", "locale": "zh-CN", "tz": "Asia/Shanghai"}},
                {"name": "s1", "type": "script", "params": {"args": ["python", "-c", "print(1)"], "trim": True}},
                {"name": "c1", "type": "echo", "params": {"echo": "x"}, "inject_vars": False, "depends_on": ["d1"]},
            ],
        })
        self.assertTrue(created["success"])

        def stored() -> dict:
            matches = espanso.load_yaml_file(self.match_dir / "base.yml")["matches"]
            self.assertEqual(len(matches), 1)
            return matches[0]

        match_obj = stored()
        self.assertEqual(match_obj["search_terms"], ["关键词", "keyword"])
        self.assertTrue(match_obj["left_word"])
        self.assertTrue(match_obj["word"])
        self.assertEqual(match_obj["vars"][0], {"name": "g1", "type": "global"})
        self.assertEqual(match_obj["vars"][1]["params"], {"cmd": "echo hi", "trim": True, "debug": True})
        self.assertEqual(match_obj["vars"][2]["params"], {"format": "%Y", "locale": "zh-CN", "tz": "Asia/Shanghai"})
        self.assertEqual(match_obj["vars"][3]["params"], {"args": ["python", "-c", "print(1)"], "trim": True})
        self.assertEqual(match_obj["vars"][4]["inject_vars"], False)
        self.assertEqual(match_obj["vars"][4]["depends_on"], ["d1"])

        # 更新（GUI 表单字段重建）后未托管的 espanso 字段仍保留
        trigger = api.get_triggers()[0]
        self.assertTrue(trigger["left_word"])
        self.assertEqual(trigger["search_terms"], ["关键词", "keyword"])
        updated = api.update_trigger(trigger["id"], {**trigger, "replace": "v2"})
        self.assertTrue(updated["success"])
        match_obj = stored()
        self.assertEqual(match_obj["replace"], "v2")
        self.assertEqual(match_obj["vars"][4]["depends_on"], ["d1"])

    def test_empty_espanso_option_key_is_rejected(self) -> None:
        result = Api().set_espanso_option({"key": "  ", "value": True})
        self.assertFalse(result["success"])
        self.assertFalse((self.app_config_dir / "default.yml").exists())

    def test_install_all_dependencies_reports_partial_failure(self) -> None:
        from unittest.mock import patch

        with patch("Api.dependencies.install_all_missing", return_value={
            "gitpython": (True, "ok"),
            "webdavclient3": (False, "failed"),
        }):
            result = Api().install_all_dependencies()
        self.assertFalse(result["success"])
        self.assertEqual(result["summary"], "成功安装 1/2 个依赖")


if __name__ == "__main__":
    import unittest

    unittest.main()
