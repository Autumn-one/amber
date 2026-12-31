from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from unittest.mock import patch

from _test_support import IsolatedEspansoTestCase
from helper import webview2


class SecondaryScreenTestModeTests(IsolatedEspansoTestCase):
    def test_normal_startup_keeps_default_positioning(self):
        with patch.dict(webview2.os.environ, {'AMBER_UI_TEST_SECONDARY_SCREEN': ''}):
            self.assertEqual(webview2.initial_test_window_options(1100, 750), {})

    def test_test_positions_are_calculated_before_window_creation(self):
        with patch.object(webview2, '_secondary_test_work_area', return_value=(-3840, 0, 0, 2160)), \
             patch.object(webview2.ctypes.windll.shcore, 'GetScaleFactorForDevice', return_value=150):
            options = webview2.initial_test_window_options(1100, 750)
        self.assertLess(options['x'] * 1.5 + 1100 * 1.5, 0)
        self.assertGreaterEqual(options['x'] * 1.5, -3840)



class EventHook:
    def __init__(self):
        self.handlers = []

    def __iadd__(self, handler):
        self.handlers.append(handler)
        return self


class FakeBrowser:
    def __init__(self, native, window, cache_dir):
        self.url = window.real_url
        self.user_data_folder = cache_dir
        self.webview = SimpleNamespace(
            CoreWebView2=SimpleNamespace(
                ProcessFailed=EventHook(), BrowserProcessId=101, Reload=Mock(),
            ),
            CoreWebView2InitializationCompleted=EventHook(), Dispose=Mock(),
        )


class ProcessRecoveryTests(IsolatedEspansoTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.window = SimpleNamespace(
            real_url="file:///app/index.html#/settings",
            events=SimpleNamespace(
                loaded=Mock(), before_load=Mock(), _pywebviewready=Mock(),
            ),
            native=SimpleNamespace(Controls=Mock()),
        )
        self.browser = FakeBrowser(self.window.native, self.window, "cache")
        self.window.native.browser = self.browser
        self.window.native.webview = self.browser.webview
        self.guard = webview2._ProcessRecoveryGuard(self.window, "main")
        self.guard.attach()
        self.core = self.guard.core
        self.queue = []
        self.post = patch.object(
            webview2, "_post_to_ui", side_effect=lambda _native, callback: self.queue.append(callback),
        )
        self.post.start()
        self.addCleanup(self.post.stop)

    def fail(self, kind, sender=None):
        self.guard.on_failed(
            sender or self.core,
            SimpleNamespace(ProcessFailedKind=kind, Reason="Crashed", ExitCode=1),
        )

    def test_renderer_exit_defers_reload_and_resets_bridge_readiness(self):
        self.fail("RenderProcessExited")
        self.core.Reload.assert_not_called()
        self.assertEqual(len(self.queue), 1)
        self.queue.pop()()
        self.core.Reload.assert_called_once_with()
        self.browser.webview.Dispose.assert_not_called()
        for event in ("loaded", "before_load", "_pywebviewready"):
            getattr(self.window.events, event).clear.assert_called_once_with()

    def test_browser_exit_recreates_control_and_preserves_route_and_cache(self):
        self.window.real_url = "file:///app/index.html"
        self.fail("BrowserProcessExited")
        self.queue.pop()()
        new_browser = self.window.native.browser
        self.assertIsNot(new_browser, self.browser)
        self.window.native.Controls.Remove.assert_called_once_with(self.browser.webview)
        self.browser.webview.Dispose.assert_called_once_with()
        self.assertEqual(new_browser.url, "file:///app/index.html#/settings")
        self.assertEqual(new_browser.user_data_folder, "cache")
        self.assertIs(self.window.native.webview, new_browser.webview)
        new_browser.webview.CoreWebView2InitializationCompleted.handlers[0]()
        self.assertIs(self.guard.core, new_browser.webview.CoreWebView2)
        self.guard.attach()
        self.assertEqual(len(self.guard.core.ProcessFailed.handlers), 1)

    def test_browser_failure_takes_priority_over_queued_renderer_reload(self):
        self.fail("RenderProcessExited")
        self.fail("BrowserProcessExited")
        self.assertEqual(len(self.queue), 1)
        self.queue.pop()()
        self.core.Reload.assert_not_called()
        self.assertIsNot(self.window.native.browser, self.browser)

    def test_gpu_and_utility_failures_do_not_reset_the_page(self):
        for kind in ("GpuProcessExited", "UtilityProcessExited", "FrameRenderProcessExited"):
            self.fail(kind)
        self.assertEqual(self.queue, [])
        self.core.Reload.assert_not_called()

    def test_unresponsive_renderer_needs_repeated_failure_before_reload(self):
        self.fail("RenderProcessUnresponsive")
        self.assertEqual(self.queue, [])
        self.fail("RenderProcessUnresponsive")
        self.queue.pop()()
        self.core.Reload.assert_called_once_with()

    def test_shutdown_cancels_queued_recovery_and_ignores_new_failures(self):
        self.fail("BrowserProcessExited")
        self.guard.stop()
        self.queue.pop()()
        self.fail("RenderProcessExited")
        self.assertEqual(self.queue, [])
        self.browser.webview.Dispose.assert_not_called()

    def test_failures_from_replaced_control_are_ignored(self):
        self.fail("BrowserProcessExited", sender=SimpleNamespace())
        self.assertEqual(self.queue, [])

    def test_repeated_crashes_are_rate_limited(self):
        with patch.object(webview2.time, "monotonic", return_value=20):
            for _ in range(4):
                self.fail("RenderProcessExited")
                if self.queue:
                    self.queue.pop()()
        self.assertEqual(self.core.Reload.call_count, 3)

    def test_recovery_errors_are_logged_without_escaping_native_callback(self):
        self.core.Reload.side_effect = RuntimeError("control unavailable")
        self.fail("RenderProcessExited")
        with patch.object(webview2.logger, "exception") as log:
            self.queue.pop()()
        log.assert_called_once_with("WebView2 recovery failed window=%s mode=%s", "main", "reload")
        self.assertFalse(self.guard.recovering)


class WebView2Tests(IsolatedEspansoTestCase):
    def test_highest_detected_runtime_version_is_returned(self) -> None:
        with (
            patch.object(webview2, "_registry_versions", return_value=["120.0.1.5", "151.0.2.1"]),
            patch.object(webview2, "_filesystem_versions", return_value=["150.9.8.7"]),
        ):
            self.assertEqual(webview2.get_version(), "151.0.2.1")
            self.assertTrue(webview2.is_available())

    def test_non_windows_platform_has_no_runtime(self) -> None:
        with patch.object(sys, "platform", "linux"):
            self.assertEqual(webview2._registry_versions(), [])
            self.assertEqual(webview2._filesystem_versions(), [])
            self.assertFalse(
                webview2.center_window_on_primary_screen(
                    SimpleNamespace(), "quick-add", "test"
                )
            )

    def test_window_is_centered_in_primary_work_area_at_native_scale(self) -> None:
        user32 = Mock()

        def set_work_area(_action, _param, rect_pointer, _flags):
            rect = rect_pointer._obj
            rect.left, rect.top, rect.right, rect.bottom = 0, 0, 2560, 1380
            return True

        def set_window_rect(_handle, rect_pointer):
            rect = rect_pointer._obj
            rect.left, rect.top, rect.right, rect.bottom = 903, 314, 1523, 1052
            return True

        user32.SystemParametersInfoW.side_effect = set_work_area
        user32.GetWindowRect.side_effect = set_window_rect
        user32.SetWindowPos.return_value = True

        with (
            patch.object(webview2.sys, "platform", "win32"),
            patch.object(webview2, "_window_handle", return_value=42),
            patch.object(webview2, "_get_user32", return_value=user32),
        ):
            centered = webview2.center_window_on_primary_screen(
                SimpleNamespace(), "quick-add", "test-show"
            )

        self.assertTrue(centered)
        user32.SetWindowPos.assert_called_once_with(
            42, None, 970, 321, 0, 0, webview2._CENTER_WINDOW_FLAGS
        )

    def test_window_center_failure_preserves_the_existing_show_fallback(self) -> None:
        user32 = Mock()
        user32.SystemParametersInfoW.return_value = False

        with (
            patch.object(webview2.sys, "platform", "win32"),
            patch.object(webview2, "_window_handle", return_value=42),
            patch.object(webview2, "_get_user32", return_value=user32),
        ):
            centered = webview2.center_window_on_primary_screen(
                SimpleNamespace(), "quick-add", "test-show"
            )

        self.assertFalse(centered)
        user32.GetWindowRect.assert_not_called()
        user32.SetWindowPos.assert_not_called()

    def test_aligned_render_surface_is_not_modified(self) -> None:
        window = SimpleNamespace(native=SimpleNamespace(Handle=42))
        with (
            patch.object(webview2.sys, "platform", "win32"),
            patch.object(webview2, "_window_handle", return_value=42),
            patch.object(webview2, "_misaligned_d3d_surfaces", return_value=[]),
            patch.object(webview2, "_realign_d3d_surface") as realign,
        ):
            self.assertEqual(webview2.repair_render_surface(window, "main", "test"), 0)
        realign.assert_not_called()

    def test_misaligned_render_surface_is_repaired_and_verified(self) -> None:
        window = SimpleNamespace(native=SimpleNamespace(Handle=42))
        offset = webview2._SurfaceOffset(99, -198, -198)
        aligned = webview2._SurfaceOffset(99, 0, 0)
        with (
            patch.object(webview2.sys, "platform", "win32"),
            patch.object(webview2, "_window_handle", return_value=42),
            patch.object(webview2, "_misaligned_d3d_surfaces", return_value=[offset]),
            patch.object(webview2, "_realign_d3d_surface", return_value=True) as realign,
            patch.object(webview2, "_get_user32", return_value=Mock()),
            patch.object(webview2, "_surface_offset", return_value=aligned),
        ):
            self.assertEqual(webview2.repair_render_surface(window, "main", "moved"), 1)
        realign.assert_called_once_with(99)

    def test_quick_add_show_dispatches_frontend_focus_event(self) -> None:
        window = Mock()
        webview2.notify_quick_add_shown(window, "test-show")
        window.evaluate_js.assert_called_once_with(webview2._QUICK_ADD_SHOWN_SCRIPT)

    def test_main_window_show_dispatches_frontend_refresh_event(self) -> None:
        window = Mock()
        webview2.notify_main_window_shown(window, "test-show")
        window.evaluate_js.assert_called_once_with(webview2._MAIN_WINDOW_SHOWN_SCRIPT)

    def test_installer_contains_verified_bootstrapper_gate(self) -> None:
        root = Path(__file__).resolve().parent
        script = (root / "installer/amber.iss").read_text(encoding="utf-8")
        build = (root / "build.ps1").read_text(encoding="utf-8")
        self.assertIn(webview2.CLIENT_GUID, script)
        self.assertIn("PrepareToInstall", script)
        self.assertIn("Test-MicrosoftSignedFile", build)
        self.assertIn("CN=Microsoft Corporation", build)


if __name__ == "__main__":
    import unittest

    unittest.main()
