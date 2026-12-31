from __future__ import annotations

import io
import ast
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

SCRIPTS_DIR = Path(__file__).resolve().parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from collect_pyd_imports import get_pyd_hidden_imports
from build_config import CYTHON_MODULES, KEEP_AS_PY
from flatten_dist import flatten
from generate_build_metadata import numeric_version, update_metadata, version_resource
from helper.telemetry_registry import registry_metadata
from render_brand_assets import OUTPUTS, ROOT, SOURCE, generated_asset_bytes


class BuildImportTests(unittest.TestCase):
    def test_startup_helper_imports_are_included_in_staging(self) -> None:
        bundled = set(CYTHON_MODULES)
        bundled.update(path.removesuffix('.py').replace('/', '.') for path in KEEP_AS_PY)
        for source_name in ('main.py', 'Api.py'):
            source = ast.parse((ROOT / source_name).read_text(encoding='utf-8'))
            for node in ast.walk(source):
                if isinstance(node, ast.ImportFrom) and node.module == 'helper':
                    for imported in node.names:
                        if (ROOT / 'helper' / f'{imported.name}.py').is_file():
                            with self.subTest(source=source_name, module=imported.name):
                                self.assertIn(f'helper.{imported.name}', bundled)

    def test_compiled_module_dependencies_are_explicitly_bundled(self) -> None:
        hidden = set(get_pyd_hidden_imports())
        self.assertIn("defusedxml.ElementTree", hidden)
        self.assertIn("defusedxml.common", hidden)
        self.assertIn("_sqlite3", hidden)
        self.assertIn("helper/app_logging.py", KEEP_AS_PY)
        self.assertIn("helper/http_client.py", KEEP_AS_PY)
        self.assertIn("helper/tray.py", KEEP_AS_PY)
        self.assertIn("helper/telemetry_registry.py", KEEP_AS_PY)
        self.assertNotIn("helper.tray", CYTHON_MODULES)
        pack = (ROOT / "scripts" / "build_nuitka.py").read_text(encoding="utf-8")
        self.assertIn("CYTHON_MODULES", pack)
        self.assertIn("_keep_as_py_modules", pack)
        self.assertIn("collect_source_imports", pack)
        self.assertIn("webview.platforms.winforms", pack)
        self.assertIn("webview.platforms.edgechromium", pack)

    def test_windows_version_metadata_uses_four_numeric_components(self) -> None:
        self.assertEqual(numeric_version("1.2.3"), (1, 2, 3, 0))
        resource = version_resource({"version": "1.2.3", "build_id": "1.2.3+gabc"})
        self.assertIn("filevers=(1, 2, 3, 0)", resource)
        self.assertIn("StringStruct('FileVersion', '1.2.3+gabc')", resource)

    def test_update_metadata_validates_repository_channel_and_mirrors(self) -> None:
        with patch.dict(os.environ, {
            "AMBER_GITHUB_REPOSITORY": "example/amber",
            "AMBER_UPDATE_CHANNEL": "beta",
            "AMBER_UPDATE_NPM_PACKAGE": "example-amber-updates",
            "AMBER_UPDATE_POLL_SECONDS": "15",
            "AMBER_UPDATE_MIRRORS": "https://one.example/;https://two.example/base",
        }, clear=False):
            metadata = update_metadata()

        self.assertEqual(metadata["update_repository"], "example/amber")
        self.assertEqual(metadata["update_npm_package"], "example-amber-updates")
        self.assertEqual(metadata["update_mirrors"], [
            "https://one.example/", "https://two.example/base/",
        ])

        with patch.dict(
            os.environ, {"AMBER_GITHUB_REPOSITORY": "not-a-repository"}, clear=False,
        ):
            with self.assertRaises(ValueError):
                update_metadata()

        with patch.dict(
            os.environ, {"AMBER_UPDATE_NPM_PACKAGE": "@invalid/scoped"}, clear=False,
        ):
            with self.assertRaises(ValueError):
                update_metadata()

    def test_telemetry_registry_metadata_is_finite_and_overrideable(self) -> None:
        metadata = registry_metadata(ROOT, environment={})
        self.assertEqual(metadata["telemetry_app_id"], "amber")
        self.assertEqual(metadata["telemetry_registry_repositories"], [
            "Autumn-one/amber",
        ])

        with patch.dict(os.environ, {
            "AMBER_TELEMETRY_APP_ID": "other-app",
            "AMBER_TELEMETRY_REGISTRY_REPOSITORIES": "example/config;example/config1",
        }, clear=False):
            overridden = registry_metadata(ROOT)
        self.assertEqual(overridden["telemetry_app_id"], "other-app")
        self.assertEqual(
            overridden["telemetry_registry_repositories"],
            ["example/config", "example/config1"],
        )

        with self.assertRaises(ValueError):
            registry_metadata(
                ROOT,
                environment={
                    "AMBER_TELEMETRY_APP_ID": "other-app",
                    "AMBER_TELEMETRY_REGISTRY_REPOSITORIES": (
                        "example/a;example/b;example/c;example/d;example/e"
                    ),
                },
            )

    def test_installer_relaunches_only_explicit_silent_updates(self) -> None:
        installer = (ROOT / "installer/amber.iss").read_text(encoding="utf-8")
        self.assertIn("Check: IsUpdateMode", installer)
        self.assertIn("skipifnotsilent", installer)
        self.assertIn("{param:UPDATE|0}", installer)

    def test_prerelease_uses_separate_numeric_installer_version(self) -> None:
        installer = (ROOT / "installer/amber.iss").read_text(encoding="utf-8")
        build = (ROOT / "build.ps1").read_text(encoding="utf-8")
        self.assertIn("VersionInfoVersion={#AppNumericVersion}", installer)
        self.assertIn("/DAppNumericVersion=$numericVersion", build)

    def test_frontend_cache_tracks_dependency_lockfiles(self) -> None:
        build = (ROOT / "build.ps1").read_text(encoding="utf-8")
        watch_function = build.split("function Test-FrontendUpToDate", 1)[1].split(
            "function Invoke-FrontendBuild", 1
        )[0]

        self.assertIn('frontend\\pnpm-lock.yaml', watch_function)
        self.assertIn('frontend\\package-lock.json', watch_function)

    def test_installer_shows_localized_community_information(self) -> None:
        installer = (ROOT / "installer/amber.iss").read_text(encoding="utf-8")
        self.assertIn('InfoAfterFile: "community.zh-CN.txt"', installer)
        self.assertIn('InfoAfterFile: "community.en.txt"', installer)

        for name in ("community.zh-CN.txt", "community.en.txt"):
            content = (ROOT / "installer" / name).read_text(encoding="utf-8")
            self.assertIn("111862811", content)
            self.assertIn("https://t.me/+bnRpqZXuMmE2M2Y9", content)
            self.assertIn("YouTube" if name.endswith("en.txt") else "油管同名频道", content)

    def test_application_release_script_is_guarded_and_verifies_public_installer(self) -> None:
        script = (ROOT / "scripts/publish_release.ps1").read_text(encoding="utf-8")
        launcher_path = ROOT / "publish-release.bat"
        launcher = launcher_path.read_text(encoding="utf-8")
        launcher_bytes = launcher_path.read_bytes()

        self.assertIn("[switch]$Publish", script)
        self.assertIn("if (-not $Publish)", script)
        self.assertIn('"--untracked-files=no"', script)
        self.assertIn('"--release-preflight"', script)
        self.assertIn('"--publish-current"', script)
        self.assertIn('("run", "test")', script)
        self.assertIn("Verify-PublicRelease", script)
        self.assertIn("Get-FileHash", script)
        self.assertIn("$reuseDownload = $cachedHash -eq $expectedHash", script)
        self.assertIn('"/VERYSILENT"', script)
        self.assertIn("Wait-AmberHealthy", script)
        self.assertIn("$process.WaitForExit()", script)
        self.assertNotIn("-Wait -PassThru", script)
        self.assertIn("{0D785DE8-6541-4BC7-A0FC-34B69D8B50A8}_is1", script)
        self.assertIn("Get-ItemProperty -LiteralPath $script:UninstallRegistryPath", script)
        self.assertIn("[IO.FileShare]::ReadWrite", script)
        self.assertIn("$value.build_id", script)
        self.assertIn("$npmManifest.build_id", script)
        self.assertNotIn("$value.buildId", script)
        self.assertIn("Get-BuildCommitFromBuildId", script)
        self.assertIn("BuildCommit = [string]$identity.commit", script)
        self.assertNotIn(
            'Get-NativeText "git" @("rev-parse", "HEAD") "最终 commit 读取"',
            script,
        )
        stop_function = script.split("function Stop-KnownAmberProcesses", 1)[1].split(
            "function Get-LogLength", 1
        )[0]
        self.assertIn("$normalPaths =", stop_function)
        decision = script.split("if ($Version)", 1)[1].split("$targetTag =", 1)[0]
        self.assertLess(
            decision.index("$null -ne $currentRelease"),
            decision.index("$subjects.Count -gt 0"),
        )
        self.assertIn("-Publish %*", launcher)
        self.assertNotIn(b"\n", launcher_bytes.replace(b"\r\n", b""))
        self.assertNotIn("telemetry_registry.py", script)
        self.assertNotIn("oneinstall.json", script)

    def test_brand_assets_match_canonical_svg(self) -> None:
        self.assertTrue(SOURCE.is_file())
        self.assertFalse((ROOT / "frontend/src/assets/images/logo-universal.png").exists())
        for path, content in generated_asset_bytes().items():
            self.assertIn(path, OUTPUTS)
            self.assertTrue(path.is_file(), path)
            self.assertEqual(path.read_bytes(), content, path)

        with Image.open(io.BytesIO((ROOT / "assets/amber-mark.png").read_bytes())) as image:
            self.assertEqual(image.size, (1024, 1024))
            self.assertEqual(image.mode, "RGBA")
            self.assertEqual(image.getchannel("A").getextrema(), (0, 255))

        with Image.open(ROOT / "assets/amber.ico") as icon:
            self.assertTrue({(16, 16), (32, 32), (64, 64), (256, 256)}.issubset(icon.info["sizes"]))

        pack = (ROOT / "scripts" / "build_nuitka.py").read_text(encoding="utf-8")
        self.assertIn("assets/amber-mark.png", pack)

    def test_flatten_requires_fresh_packaged_output(self) -> None:
        with tempfile.TemporaryDirectory(prefix="amber_build_test_") as directory:
            root = Path(directory)
            source = root / "missing"
            dest = root / "dist"
            dest.mkdir()
            (dest / "Amber.exe").write_bytes(b"stale")

            with self.assertRaises(FileNotFoundError):
                flatten(source, dest)

            self.assertEqual((dest / "Amber.exe").read_bytes(), b"stale")

    def test_flatten_replaces_destination_without_stale_files(self) -> None:
        with tempfile.TemporaryDirectory(prefix="amber_build_test_") as directory:
            root = Path(directory)
            source = root / "bundle"
            dest = root / "dist"
            source.mkdir()
            dest.mkdir()
            (source / "Amber.exe").write_bytes(b"fresh")
            (source / "_internal").mkdir()
            (source / "_internal" / "runtime.dll").write_bytes(b"runtime")
            (dest / "Amber.exe").write_bytes(b"stale")
            (dest / "obsolete.dll").write_bytes(b"obsolete")

            flatten(source, dest)

            self.assertEqual((dest / "Amber.exe").read_bytes(), b"fresh")
            self.assertTrue((dest / "_internal" / "runtime.dll").is_file())
            self.assertFalse((dest / "obsolete.dll").exists())


if __name__ == "__main__":
    unittest.main()
