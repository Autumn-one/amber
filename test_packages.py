from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

from _test_support import IsolatedEspansoTestCase
from Api import Api
from helper import packages, system


class PackageListTests(IsolatedEspansoTestCase):
    def test_package_directory_uses_engine_path_then_embedded_legacy_layout(self):
        legacy = self.config_dir / 'packages'
        legacy.mkdir()
        (legacy / 'legacy-package').mkdir()
        self.assertEqual(packages.list_packages()[0]['name'], 'legacy-package')
        discovered = self.root_dir / 'runtime-packages'
        discovered.mkdir()
        with patch.object(system, 'get_espanso_packages_dir', return_value=str(discovered)):
            self.assertEqual(packages._get_packages_dir(), discovered)

    def test_manifest_with_utf8_bom(self):
        folder = self.match_dir / 'packages' / 'bom'
        folder.mkdir(parents=True)
        (folder / '_manifest.yml').write_text('title: 中文扩展\n', encoding='utf-8-sig')
        self.assertEqual(packages.list_packages()[0]['title'], '中文扩展')

    def test_non_mapping_manifest_does_not_hide_other_packages(self):
        self._write_manifest('good', {'name': '..', 'version': '1.0.0'})
        bad = self.match_dir / 'packages' / 'bad'
        bad.mkdir()
        (bad / '_manifest.yml').write_text('- not-a-mapping', encoding='utf-8')
        rows = packages.list_packages()
        self.assertEqual({row['name'] for row in rows}, {'good', 'bad'})
        self.assertIn('parse_error', next(row for row in rows if row['name'] == 'bad'))

    def _write_manifest(self, name: str, manifest: dict) -> None:
        pkg_dir = self.match_dir / "packages" / name
        pkg_dir.mkdir(parents=True)
        (pkg_dir / "_manifest.yml").write_text(
            "\n".join(f"{k}: {v}" if not isinstance(v, list) else f"{k}: [{', '.join(v)}]"
                      for k, v in manifest.items()),
            encoding="utf-8",
        )

    def test_list_packages_empty_when_directory_missing(self) -> None:
        self.assertEqual(packages.list_packages(), [])

    def test_list_packages_reads_manifests_and_marks_legacy(self) -> None:
        self._write_manifest("basic-package", {
            "name": "basic-package",
            "title": "Basic Package",
            "description": "A test package",
            "version": "1.2.3",
            "author": "tester",
            "homepage": "https://example.com",
        })
        legacy_dir = self.match_dir / "packages" / "old-style"
        legacy_dir.mkdir(parents=True)

        result = packages.list_packages()
        self.assertEqual(len(result), 2)

        modern = next(p for p in result if p["name"] == "basic-package")
        self.assertFalse(modern["legacy"])
        self.assertEqual(modern["version"], "1.2.3")
        self.assertEqual(modern["author"], "tester")
        self.assertEqual(modern["homepage"], "https://example.com")

        legacy = next(p for p in result if p["name"] == "old-style")
        self.assertTrue(legacy["legacy"])

    def test_list_packages_reports_manifest_parse_error(self) -> None:
        pkg_dir = self.match_dir / "packages" / "broken"
        pkg_dir.mkdir(parents=True)
        (pkg_dir / "_manifest.yml").write_text("name: [unclosed", encoding="utf-8")
        result = packages.list_packages()
        self.assertEqual(len(result), 1)
        self.assertIn("parse_error", result[0])

    def test_api_lists_packages(self) -> None:
        self._write_manifest("api-pkg", {
            "name": "api-pkg", "title": "API", "description": "d",
            "version": "0.1.0", "author": "a",
        })
        result = Api().get_installed_packages()
        self.assertTrue(result["success"])
        self.assertEqual(result["packages"][0]["name"], "api-pkg")


class PackageCliTests(IsolatedEspansoTestCase):
    def test_path_and_option_package_names_never_reach_cli(self):
        with patch.object(system, 'run_espanso_args') as runner:
            for name in ['..', '.', 'a/../../x', 'a\\..\\..', 'C:\\x', '--help', '//host/share', 'pkg.']:
                for operation in [packages.install_package, packages.uninstall_package, packages.update_package]:
                    self.assertFalse(operation(name)[0], name)
        runner.assert_not_called()

    def test_invalid_install_options_never_reach_cli(self):
        with patch.object(system, 'run_espanso_args') as run:
            for field in ('version', 'git_url', 'git_branch'):
                for value in (' --force', '-x', 'bad\nvalue'):
                    self.assertFalse(packages.install_package('sample', **{field: value})[0])
            run.assert_not_called()

    def test_package_changes_notify_only_on_success(self):
        api = Api()
        with (patch.object(system, 'run_espanso_args') as run,
              patch.object(api, '_on_data_changed') as changed):
            for success in (False, True):
                run.return_value = success, 'result'
                self.assertEqual(api.install_package({'name': 'sample'})['success'], success)
                self.assertEqual(api.update_package('sample')['success'], success)
                self.assertEqual(api.uninstall_package('sample')['success'], success)
                self.assertEqual(changed.call_count, 3 if success else 0)

    def test_install_builds_expected_cli_args(self) -> None:
        calls = []
        with patch.object(system, "run_espanso_args", side_effect=lambda args, timeout=300: (calls.append(args), (True, "ok"))[1]):
            ok, msg = packages.install_package("libre-translator", version="1.0.0", force=True)
        self.assertTrue(ok)
        self.assertEqual(calls, [["install", "libre-translator", "--version", "1.0.0", "--force"]])

    def test_install_external_git_args(self) -> None:
        calls = []
        with patch.object(system, "run_espanso_args", side_effect=lambda args, timeout=300: (calls.append(args), (True, "ok"))[1]):
            ok, _ = packages.install_package(
                "my-pkg", external=True,
                git_url="https://github.com/user/repo", git_branch="main",
                use_native_git=True,
            )
        self.assertTrue(ok)
        self.assertEqual(calls[0][:2], ["install", "my-pkg"])
        self.assertIn("--external", calls[0])
        self.assertIn("--use-native-git", calls[0])
        # --git 和 --git-branch 以 参数/值 形式成对出现
        git_idx = calls[0].index("--git")
        self.assertEqual(calls[0][git_idx + 1], "https://github.com/user/repo")
        branch_idx = calls[0].index("--git-branch")
        self.assertEqual(calls[0][branch_idx + 1], "main")

    def test_uninstall_and_update_use_documented_subcommands(self) -> None:
        calls = []
        with patch.object(system, "run_espanso_args", side_effect=lambda args, timeout=300: (calls.append(args), (True, "ok"))[1]):
            self.assertTrue(packages.uninstall_package("some-pkg")[0])
            self.assertTrue(packages.update_package("all")[0])
        self.assertEqual(calls, [["uninstall", "some-pkg"], ["package", "update", "all"]])

    def test_empty_package_name_is_rejected_without_cli_call(self) -> None:
        with patch.object(system, "run_espanso_args") as runner:
            self.assertFalse(packages.install_package("  ")[0])
            self.assertFalse(packages.uninstall_package("")[0])
            for operation in (packages.install_package, packages.uninstall_package, packages.update_package):
                self.assertEqual(operation(None), (False, "包名不合法"))
            api = Api()
            for operation in (api.uninstall_package, api.update_package):
                self.assertFalse(operation(None)["success"])
        runner.assert_not_called()


class HubIndexTests(IsolatedEspansoTestCase):
    def _runtime_dir(self) -> Path:
        runtime = self.root_dir / "runtime"
        runtime.mkdir(exist_ok=True)
        return runtime

    def test_hub_packages_download_and_cache(self) -> None:
        runtime = self._runtime_dir()
        index = {"last_update": 1, "packages": [
            {"name": "pkg-a", "title": "A", "author": "x", "description": "d", "version": "1.0.0"},
        ]}
        with patch.object(system, "get_espanso_runtime_dir", return_value=str(runtime)), \
             patch.object(packages, "_download_index", return_value=index) as download:
            ok, result = packages.get_hub_packages()
            self.assertTrue(ok)
            self.assertEqual(result, index["packages"])
            self.assertEqual(download.call_count, 1)

            # 第二次读取走缓存，不再下载
            ok2, result2 = packages.get_hub_packages()
            self.assertTrue(ok2)
            self.assertEqual(result2, index["packages"])
            self.assertEqual(download.call_count, 1)

        cache_file = runtime / packages.PACKAGE_INDEX_CACHE_FILE
        self.assertTrue(cache_file.is_file())
        cached = json.loads(cache_file.read_text(encoding="utf-8"))
        self.assertEqual(cached["index"]["packages"][0]["name"], "pkg-a")

    def test_hub_download_uses_shared_tls_context(self) -> None:
        index = {"packages": []}
        response = MagicMock()
        response.status = 200
        response.read.return_value = json.dumps(index).encode("utf-8")
        response.__enter__.return_value = response
        tls_context = object()

        with (
            patch.object(packages.http_client, "get_ssl_context", return_value=tls_context),
            patch.object(packages.urllib.request, "urlopen", return_value=response) as urlopen,
        ):
            self.assertEqual(packages._download_index(), index)

        self.assertEqual(urlopen.call_args.kwargs["context"], tls_context)

    def test_hub_packages_force_refresh_ignores_cache(self) -> None:
        runtime = self._runtime_dir()
        index = {"last_update": 1, "packages": []}
        with patch.object(system, "get_espanso_runtime_dir", return_value=str(runtime)), \
             patch.object(packages, "_download_index", return_value=index) as download:
            packages.get_hub_packages()
            packages.get_hub_packages(force_refresh=True)
        self.assertEqual(download.call_count, 2)

    def test_hub_packages_error_when_download_fails(self) -> None:
        runtime = self._runtime_dir()
        with patch.object(system, "get_espanso_runtime_dir", return_value=str(runtime)), \
             patch.object(packages, "_download_index", return_value=None):
            ok, message = packages.get_hub_packages()
        self.assertFalse(ok)
        self.assertIn("Hub", message)


class EspansoLogTests(IsolatedEspansoTestCase):
    def _runtime_dir(self) -> Path:
        runtime = self.root_dir / "runtime"
        runtime.mkdir(exist_ok=True)
        return runtime

    def test_get_log_reads_tail_of_runtime_log(self) -> None:
        runtime = self._runtime_dir()
        (runtime / "espanso.log").write_text(
            "\n".join(f"line-{i}" for i in range(1, 11)), encoding="utf-8"
        )
        with patch.object(system, "get_espanso_runtime_dir", return_value=str(runtime)):
            ok, content, path = system.get_espanso_log(max_lines=3)
        self.assertTrue(ok)
        self.assertEqual(content.splitlines(), ["line-8", "line-9", "line-10"])
        self.assertTrue(path.endswith("espanso.log"))

    def test_get_log_reports_missing_file(self) -> None:
        runtime = self._runtime_dir()
        with patch.object(system, "get_espanso_runtime_dir", return_value=str(runtime)):
            ok, message, path = system.get_espanso_log()
        self.assertFalse(ok)
        self.assertIn("不存在", message)

    def test_runtime_dir_resolves_from_espanso_path_output(self) -> None:
        fake_runtime = self._runtime_dir()
        with patch.object(system, "run_espanso_args", return_value=(True, f"Config: x\nRuntime: {fake_runtime}\n")):
            self.assertEqual(system.get_espanso_runtime_dir(), str(fake_runtime))

    def test_runtime_dir_resolves_bare_path_output(self) -> None:
        # `espanso path runtime` 输出裸路径（无前缀）
        fake_runtime = self._runtime_dir()
        with patch.object(system, "run_espanso_args", return_value=(True, f"{fake_runtime}\n")):
            self.assertEqual(system.get_espanso_runtime_dir(), str(fake_runtime))
