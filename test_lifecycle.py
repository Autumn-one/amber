from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import Mock, patch

import main
from _test_support import IsolatedEspansoTestCase
from helper.hotkey import HotkeyManager
from helper.tray import TrayManager
from helper import app_logging, telemetry, tray as tray_module, webview2


class EventHook:
    def __init__(self):
        self.handlers = []

    def __iadd__(self, handler):
        self.handlers.append(handler)
        return self


class FakeWindow(SimpleNamespace):
    def __setattr__(self, name, value):
        if name == "on_top" and "on_top_assignments" in self.__dict__:
            self.on_top_assignments.append(value)
        super().__setattr__(name, value)


def fake_window():
    window = FakeWindow(
        events=SimpleNamespace(
            loaded=EventHook(), closing=EventHook(), closed=EventHook(), shown=EventHook(),
            moved=EventHook(), resized=EventHook(), restored=EventHook(),
        ),
        hide=Mock(), show=Mock(), restore=Mock(), evaluate_js=Mock(),
        title="Amber", on_top=False,
    )
    window.on_top_assignments = []
    return window


class ImmediateThread:
    def __init__(self, target, **_kwargs):
        self.target = target

    def start(self):
        self.target()


class FakeTrayIcon:
    instances = []

    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.visible = False
        self.stopped = False
        self.run_detached_calls = 0
        self.instances.append(self)

    def run_detached(self, setup=None):
        self.run_detached_calls += 1
        if setup:
            setup(self)

    def stop(self):
        self.stopped = True


class LifecycleTests(IsolatedEspansoTestCase):
    def setUp(self) -> None:
        super().setUp()
        main.main_window = None
        main.quick_add_window = None
        main.update_window = None
        main._cleanup_done = False
        main._quitting = False
        main._quit_started = False
        main._exit_reason = "normal"
        main._native_form_closing_handler = None
        main._update_window_requested = False
        main._main_services_started = False

    def test_devtools_bridge_is_disabled_in_release_builds(self):
        api = main.ExtendedApi()
        main.main_window = Mock()
        browser = main.main_window.native.browser.webview
        browser.InvokeRequired = False
        with patch.object(main.sys, 'frozen', True, create=True):
            self.assertFalse(api.open_devtools()['success'])
            self.assertFalse(api.is_dev_mode()['dev'])
            browser.CoreWebView2.OpenDevToolsWindow.assert_not_called()
        with (patch.object(main.sys, 'frozen', False, create=True),
              patch.dict(main.sys.modules, {'System': Mock()})):
            self.assertTrue(api.is_dev_mode()['dev'])
            self.assertTrue(api.open_devtools()['success'])
            browser.CoreWebView2.OpenDevToolsWindow.assert_called_once()

    def test_all_windows_share_one_api_instance(self) -> None:
        windows = [fake_window(), fake_window(), fake_window()]
        with (
            patch.object(main.webview, "create_window", side_effect=windows) as create,
            patch.object(webview2, "bind_render_surface_guard") as bind_guard,
            patch.object(webview2, "bind_process_recovery_guard") as bind_process_guard,
        ):
            _, _, shared_api = main._create_windows("file:///app/index.html")

        self.assertIs(create.call_args_list[0].kwargs["js_api"], shared_api)
        self.assertIs(create.call_args_list[1].kwargs["js_api"], shared_api)
        self.assertIs(create.call_args_list[2].kwargs["js_api"], shared_api)
        self.assertEqual(create.call_args_list[1].args[1], "file:///app/index.html#/quick-add")
        self.assertEqual(create.call_args_list[2].args[1], "file:///app/index.html#/update")
        self.assertEqual(
            bind_guard.call_args_list,
            [
                ((windows[0], "main"),),
                ((windows[1], "quick-add"),),
                ((windows[2], "update"),),
            ],
        )
        self.assertEqual(bind_process_guard.call_args_list, bind_guard.call_args_list)

    def test_page_recovery_does_not_restart_services_or_recenter_window(self) -> None:
        main.main_window = fake_window()
        main._main_services_started = True
        with (
            patch.object(webview2, "center_window_on_primary_screen") as center,
            patch.object(main.hotkey, "init_hotkeys") as init_hotkeys,
            patch.object(main.tray, "init_tray") as init_tray,
        ):
            main.on_main_loaded()
        center.assert_not_called()
        init_hotkeys.assert_not_called()
        init_tray.assert_not_called()

    def test_dev_server_probe_requires_vite_marker(self) -> None:
        response = Mock(status=200)
        response.read.return_value = b'<script type="module" src="/@vite/client"></script>'
        connection = Mock()
        connection.getresponse.return_value = response
        with patch.object(main, "HTTPConnection", return_value=connection):
            self.assertTrue(main._vite_dev_server_available())
        connection.close.assert_called_once_with()

        response.read.return_value = b'<html>unrelated service</html>'
        with patch.object(main, "HTTPConnection", return_value=connection):
            self.assertFalse(main._vite_dev_server_available())

    def test_startup_visibility_setting_hides_main_and_quick_add(self) -> None:
        main.main_window = fake_window()
        main.quick_add_window = fake_window()
        main.update_window = fake_window()
        with patch.object(main.store, "get_show_on_startup", return_value=False):
            main.on_started()
        main.main_window.hide.assert_called_once_with()
        main.quick_add_window.hide.assert_called_once_with()
        main.update_window.hide.assert_called_once_with()

    def test_api_shows_dedicated_update_window(self) -> None:
        main.update_window = fake_window()
        show_order = []
        main.update_window.restore.side_effect = lambda: show_order.append("restore")
        main.update_window.show.side_effect = lambda: show_order.append("show")
        with (
            patch.object(
                webview2,
                "center_window_on_primary_screen",
                side_effect=lambda *_args: show_order.append("center"),
            ) as center_window,
            patch.object(webview2, "schedule_render_surface_repair") as repair,
        ):
            result = main.ExtendedApi().show_app_update_window()

        self.assertTrue(result["success"])
        self.assertEqual(show_order, ["restore", "center", "show"])
        main.update_window.restore.assert_called_once_with()
        center_window.assert_called_once_with(
            main.update_window, "update", "app-update"
        )
        main.update_window.show.assert_called_once_with()
        main.update_window.evaluate_js.assert_not_called()
        self.assertEqual(main.update_window.on_top_assignments, [])
        self.assertFalse(main.update_window.on_top)
        repair.assert_called_once_with(main.update_window, "update", "app-update")
        self.assertTrue(main._update_window_requested)

    def test_notification_centers_main_window_before_showing_it(self) -> None:
        main.main_window = fake_window()
        show_order = []
        main.main_window.restore.side_effect = lambda: show_order.append("restore")
        main.main_window.show.side_effect = lambda: show_order.append("show")
        manager = Mock()
        with (
            patch.object(main.hotkey, "get_hotkey_manager", return_value=manager),
            patch.object(
                webview2,
                "center_window_on_primary_screen",
                side_effect=lambda *_args: show_order.append("center"),
            ) as center_window,
            patch.object(webview2, "schedule_render_surface_repair") as repair,
        ):
            result = main.ExtendedApi().show_main_window_for_notification()

        self.assertTrue(result["success"])
        self.assertEqual(show_order, ["restore", "center", "show"])
        center_window.assert_called_once_with(
            main.main_window, "main", "release-notification"
        )
        manager.set_main_visible.assert_called_once_with(True)
        repair.assert_called_once_with(
            main.main_window, "main", "release-notification"
        )

    def test_successful_update_install_schedules_forced_process_exit(self) -> None:
        timer = Mock()

        def launch_installer():
            self.assertTrue(main._quitting)
            self.assertEqual(main._exit_reason, "app_update")
            return True, "更新安装程序已启动"

        with (
            patch.object(
                main.updater,
                "launch_installer",
                side_effect=launch_installer,
            ),
            patch.object(main.threading, "Timer", return_value=timer) as timer_type,
        ):
            result = main.ExtendedApi().install_app_update()

        self.assertTrue(result["success"])
        timer_type.assert_called_once_with(
            0.8,
            main.quit_app,
            args=("app_update",),
            kwargs={"force_process_exit": True},
        )
        self.assertTrue(timer.daemon)
        timer.start.assert_called_once_with()
        self.assertTrue(main._quitting)
        self.assertEqual(main._exit_reason, "app_update")

    def test_failed_update_install_restores_running_state(self) -> None:
        with (
            patch.object(
                main.updater,
                "launch_installer",
                return_value=(False, "安装器启动失败"),
            ),
            patch.object(main.threading, "Timer") as timer_type,
        ):
            result = main.ExtendedApi().install_app_update()

        self.assertFalse(result["success"])
        self.assertEqual(result["error"], "安装器启动失败")
        self.assertFalse(main._quitting)
        self.assertEqual(main._exit_reason, "normal")
        timer_type.assert_not_called()

    def test_verified_update_wakes_the_main_frontend(self) -> None:
        main.main_window = fake_window()

        main._notify_update_ready()

        main.main_window.evaluate_js.assert_called_once_with(
            "window.dispatchEvent(new CustomEvent('amber:update-ready'))"
        )

    def test_available_update_wakes_the_main_frontend(self) -> None:
        main.main_window = fake_window()

        main._notify_update_available()

        main.main_window.evaluate_js.assert_called_once_with(
            "window.dispatchEvent(new CustomEvent('amber:update-available'))"
        )

    def test_startup_does_not_hide_an_already_requested_update_window(self) -> None:
        main.update_window = fake_window()
        main._update_window_requested = True

        with patch.object(main.store, "get_show_on_startup", return_value=True):
            main.on_started()

        main.update_window.hide.assert_not_called()

    def test_update_window_close_hides_reusable_window(self) -> None:
        main.update_window = fake_window()
        main._update_window_requested = True
        main._quitting = False

        self.assertFalse(main.on_update_closing())

        main.update_window.hide.assert_called_once_with()
        self.assertFalse(main._update_window_requested)

    def test_update_window_closes_during_application_quit(self) -> None:
        main.update_window = fake_window()
        main._quitting = True

        self.assertTrue(main.on_update_closing())

        main.update_window.hide.assert_not_called()

    def test_api_hide_updates_hotkey_visibility(self) -> None:
        main.main_window = fake_window()
        main.quick_add_window = fake_window()
        manager = Mock()
        with patch.object(main.hotkey, "get_hotkey_manager", return_value=manager):
            api = main.ExtendedApi()
            api.minimize_to_tray()
            api.close_quick_add_window()
        manager.set_main_visible.assert_called_once_with(False)
        manager.set_quick_add_visible.assert_called_once_with(False)

    def test_diagnostics_export_uses_save_dialog(self) -> None:
        destination = self.root_dir / "diagnostics.txt"
        api = main.ExtendedApi()
        with (
            patch.object(api, "save_file_dialog", return_value=str(destination)),
            patch.object(app_logging, "diagnostics_text", return_value="diagnostic payload"),
        ):
            result = api.export_app_diagnostics()

        self.assertTrue(result["success"])
        self.assertEqual(destination.read_text(encoding="utf-8"), "diagnostic payload")

    def test_cleanup_releases_only_the_registered_process_lock_even_after_failure(self):
        instance = main.single_instance
        path = self.root_dir / 'amber-gui.pid'
        with (patch.object(instance, '_lock_path', return_value=path),
              patch.object(instance, '_registered_pid', None),
              patch.object(main, '_cleanup_services', side_effect=OSError('shutdown'))):
            instance._write_lock_pid(main.os.getpid())
            with self.assertRaises(OSError):
                main.cleanup()
            self.assertFalse(path.exists())
            instance._write_lock_pid(main.os.getpid())
            path.write_text('12345678')
            instance.release_single_instance()
            self.assertEqual(path.read_text(), '12345678')

    def test_cleanup_is_idempotent(self) -> None:
        targets = [
            patch.object(main, "_stop_engine_on_exit"),
            patch.object(main.hotkey, "cleanup_hotkeys"),
            patch.object(main.tray, "cleanup_tray"),
            patch.object(main.webview2, "cancel_render_surface_repairs"),
            patch.object(main.updater, "stop"),
            patch.object(main.auto_sync, "stop"),
            patch.object(main.auto_backup, "stop"),
            patch.object(main.sync_events, "cleanup"),
            patch.object(main.single_instance, "release_single_instance"),
            patch.object(telemetry, "stop"),
        ]
        mocks = [target.start() for target in targets]
        try:
            main.cleanup()
            main.cleanup()
        finally:
            for target in reversed(targets):
                target.stop()
        for mock in mocks:
            if mock is mocks[-1]:
                mock.assert_called_once_with("normal")
            else:
                mock.assert_called_once_with()

    def test_engine_stop_setting_is_honored_by_shared_cleanup_step(self) -> None:
        with (
            patch.object(
                main.store,
                "load_config",
                return_value={"app_settings": {"stop_engine_on_exit": True}},
            ),
            patch.object(main.system, "stop_espanso", return_value=(True, "")) as stop,
        ):
            main._stop_engine_on_exit()
        stop.assert_called_once_with()

        with (
            patch.object(
                main.store,
                "load_config",
                return_value={"app_settings": {"stop_engine_on_exit": False}},
            ),
            patch.object(main.system, "stop_espanso") as stop,
        ):
            main._stop_engine_on_exit()
        stop.assert_not_called()

    def test_native_process_close_paths_stop_engine_during_cleanup(self) -> None:
        for close_reason in ("WindowsShutDown", "TaskManagerClosing"):
            with self.subTest(close_reason=close_reason):
                main._cleanup_done = False
                main._quitting = False
                main._exit_reason = "normal"
                args = SimpleNamespace(CloseReason=close_reason, Cancel=True)
                with (
                    patch.object(
                        main.store,
                        "load_config",
                        return_value={"app_settings": {"stop_engine_on_exit": True}},
                    ),
                    patch.object(main.system, "stop_espanso", return_value=(True, "")) as stop,
                    patch.object(main.telemetry, "stop"),
                    patch.object(main.hotkey, "cleanup_hotkeys"),
                    patch.object(main.tray, "cleanup_tray"),
                    patch.object(main.webview2, "cancel_render_surface_repairs"),
                    patch.object(main.updater, "stop"),
                    patch.object(main.auto_sync, "stop"),
                    patch.object(main.auto_backup, "stop"),
                    patch.object(main.sync_events, "cleanup"),
                    patch.object(main.app_logging, "shutdown"),
                ):
                    main._on_native_form_closing(None, args)
                    main.cleanup()

                self.assertFalse(args.Cancel)
                stop.assert_called_once_with()

    def test_windows_shutdown_records_exact_exit_and_allows_close(self) -> None:
        args = SimpleNamespace(CloseReason="WindowsShutDown", Cancel=True)
        with patch.object(telemetry, "stop") as stop:
            main._on_native_form_closing(None, args)

        self.assertFalse(args.Cancel)
        self.assertTrue(main._quitting)
        self.assertEqual(main._exit_reason, "system_shutdown")
        stop.assert_called_once_with("system_shutdown")

    def test_update_exit_survives_native_close_race(self) -> None:
        args = SimpleNamespace(CloseReason="WindowsShutDown", Cancel=True)
        with (
            patch.object(telemetry, "stop"),
            patch.object(main, "cleanup") as cleanup,
            patch.object(main.os, "_exit") as process_exit,
        ):
            main._on_native_form_closing(None, args)
            main.quit_app("app_update", force_process_exit=True)

        self.assertTrue(main._quitting)
        cleanup.assert_called_once_with()
        process_exit.assert_called_once_with(0)

    def test_quit_hides_all_windows_before_cleanup_and_process_exit(self) -> None:
        main.main_window = fake_window()
        main.quick_add_window = fake_window()
        main.update_window = fake_window()
        events = []
        main.main_window.hide.side_effect = lambda: events.append("hide-main")
        main.quick_add_window.hide.side_effect = lambda: events.append("hide-quick-add")
        main.update_window.hide.side_effect = lambda: events.append("hide-update")

        with (
            patch.object(main, "cleanup", side_effect=lambda: events.append("cleanup")),
            patch.object(
                main.os,
                "_exit",
                side_effect=lambda code: events.append(f"exit-{code}"),
            ),
        ):
            main.quit_app("user_exit")

        self.assertEqual(
            events,
            ["hide-main", "hide-quick-add", "hide-update", "cleanup", "exit-0"],
        )

    def test_cleanup_exception_does_not_prevent_process_exit(self):
        with patch.object(main, 'cleanup', side_effect=RuntimeError('cleanup failure')), \
             patch.object(main.os, '_exit') as process_exit:
            main.quit_app('app_update', force_process_exit=True)
        process_exit.assert_called_once_with(0)

    def test_window_hide_failure_does_not_block_exit_cleanup(self) -> None:
        main.main_window = fake_window()
        main.main_window.hide.side_effect = RuntimeError("window unavailable")

        with (
            patch.object(main, "cleanup") as cleanup,
            patch.object(main.os, "_exit") as process_exit,
        ):
            main.quit_app("user_exit")

        cleanup.assert_called_once_with()
        process_exit.assert_called_once_with(0)

    def test_regular_quit_still_ignores_duplicate_close_request(self) -> None:
        main._quitting = True
        with (
            patch.object(main, "cleanup") as cleanup,
            patch.object(main.os, "_exit") as process_exit,
        ):
            main.quit_app("user_exit")

        cleanup.assert_not_called()
        process_exit.assert_not_called()

    def test_forced_update_exit_does_not_preempt_owned_cleanup(self) -> None:
        main._quitting = True
        main._quit_started = True
        with (
            patch.object(main, "cleanup") as cleanup,
            patch.object(main.os, "_exit") as process_exit,
        ):
            main.quit_app("app_update", force_process_exit=True)

        cleanup.assert_not_called()
        process_exit.assert_not_called()

    def test_task_manager_close_has_distinct_exit_reason(self) -> None:
        args = SimpleNamespace(CloseReason="TaskManagerClosing", Cancel=True)
        with patch.object(telemetry, "stop") as stop:
            main._on_native_form_closing(None, args)

        self.assertFalse(args.Cancel)
        self.assertEqual(main._exit_reason, "task_manager")
        stop.assert_called_once_with("task_manager")

    def test_regular_window_close_is_left_to_existing_handler(self) -> None:
        args = SimpleNamespace(CloseReason="UserClosing", Cancel=True)
        with patch.object(telemetry, "stop") as stop:
            main._on_native_form_closing(None, args)

        self.assertTrue(args.Cancel)
        self.assertFalse(main._quitting)
        stop.assert_not_called()

    def test_window_exit_waits_for_a_possible_native_close_reason(self) -> None:
        timer = Mock()
        with (
            patch.object(main, "_get_close_action", return_value="exit"),
            patch.object(main.threading, "Timer", return_value=timer) as timer_type,
        ):
            should_close = main.on_main_closing()

        self.assertFalse(should_close)
        timer_type.assert_called_once_with(0.05, main.quit_app, args=("window_close",))
        self.assertTrue(timer.daemon)
        timer.start.assert_called_once_with()


class WindowVisibilityTests(IsolatedEspansoTestCase):
    def setUp(self) -> None:
        super().setUp()
        FakeTrayIcon.instances.clear()

    def test_hotkey_visibility_can_be_synchronized_by_other_entry_points(self) -> None:
        manager = HotkeyManager()
        main_window = fake_window()
        quick_window = fake_window()
        manager.set_windows(main_window, quick_window)
        manager._force_foreground = Mock()
        manager._is_window_foreground = Mock(return_value=True)

        manager.set_main_visible(False)
        with (
            patch.object(
                webview2, "center_window_on_primary_screen"
            ) as center_window,
            patch.object(webview2, "schedule_render_surface_repair") as schedule_repair,
            patch.object(webview2, "notify_main_window_shown") as notify_shown,
        ):
            manager.show_main_window()
        main_window.show.assert_called_once_with()
        center_window.assert_called_once_with(main_window, "main", "hotkey-show")
        schedule_repair.assert_called_once_with(main_window, "main", "hotkey-show")
        notify_shown.assert_called_once_with(main_window, "hotkey-show")
        manager.show_main_window()
        main_window.hide.assert_called_once_with()

        manager.set_quick_add_visible(True)
        manager.show_quick_add_trigger()
        quick_window.hide.assert_called_once_with()
        show_order = []
        quick_window.show.side_effect = lambda: show_order.append("show")
        with (
            patch.object(
                webview2,
                "center_window_on_primary_screen",
                side_effect=lambda *_args: show_order.append("center"),
            ) as center_window,
            patch.object(webview2, "schedule_render_surface_repair") as schedule_repair,
            patch.object(webview2, "notify_quick_add_shown") as notify_shown,
        ):
            manager.show_quick_add_trigger()
        self.assertEqual(show_order, ["center", "show"])
        center_window.assert_called_once_with(
            quick_window, "quick-add", "hotkey-show"
        )
        quick_window.show.assert_called_once_with()
        schedule_repair.assert_called_once_with(quick_window, "quick-add", "hotkey-show")
        notify_shown.assert_called_once_with(quick_window, "hotkey-show")

    def test_quick_add_hotkey_restores_a_background_window_then_hides_it(self):
        manager = HotkeyManager()
        quick = fake_window()
        manager.set_windows(fake_window(), quick)
        manager.set_quick_add_visible(True)
        manager._is_window_foreground = Mock(side_effect=[False, True])
        manager._force_foreground = Mock()
        with (patch.object(webview2, 'center_window_on_primary_screen'),
              patch.object(webview2, 'schedule_render_surface_repair'),
              patch.object(webview2, 'notify_quick_add_shown') as notify):
            manager.show_quick_add_trigger()
            quick.restore.assert_called_once()
            quick.show.assert_called_once()
            quick.hide.assert_not_called()
            manager._force_foreground.assert_called_once_with(quick)
            notify.assert_called_once_with(quick, 'hotkey-show')
            manager.show_quick_add_trigger()
            quick.hide.assert_called_once()

    def test_hotkey_activates_a_visible_background_main_window(self) -> None:
        manager = HotkeyManager()
        main_window = fake_window()
        manager.set_windows(main_window, fake_window())
        manager.set_main_visible(True)
        manager._is_window_foreground = Mock(return_value=False)
        manager._force_foreground = Mock(return_value=True)

        with (
            patch.object(
                webview2, "center_window_on_primary_screen"
            ) as center_window,
            patch.object(webview2, "schedule_render_surface_repair") as repair,
            patch.object(webview2, "notify_main_window_shown") as notify_shown,
        ):
            manager.show_main_window()

        main_window.hide.assert_not_called()
        main_window.restore.assert_called_once_with()
        center_window.assert_called_once_with(main_window, "main", "hotkey-show")
        main_window.show.assert_called_once_with()
        manager._force_foreground.assert_called_once_with(main_window)
        repair.assert_called_once_with(main_window, "main", "hotkey-show")
        notify_shown.assert_called_once_with(main_window, "hotkey-show")
        self.assertTrue(manager._main_visible)

    def test_tray_show_main_notifies_frontend_and_updates_hotkey_state(self) -> None:
        tray = TrayManager()
        main_window = fake_window()
        tray.set_windows(main_window, fake_window())
        manager = Mock()
        with (
            patch("helper.hotkey.get_hotkey_manager", return_value=manager),
            patch("helper.tray.threading.Thread", ImmediateThread),
            patch.object(
                webview2, "center_window_on_primary_screen"
            ) as center_window,
            patch.object(webview2, "schedule_render_surface_repair") as schedule_repair,
            patch.object(webview2, "notify_main_window_shown") as notify_shown,
        ):
            tray._show_main_window()

        main_window.restore.assert_called_once_with()
        center_window.assert_called_once_with(main_window, "main", "tray-show")
        main_window.show.assert_called_once_with()
        schedule_repair.assert_called_once_with(main_window, "main", "tray-show")
        notify_shown.assert_called_once_with(main_window, "tray-show")
        manager.set_main_visible.assert_called_once_with(True)

    def test_tray_show_quick_add_updates_hotkey_state(self) -> None:
        tray = TrayManager()
        quick_window = fake_window()
        tray.set_windows(fake_window(), quick_window)
        manager = Mock()
        show_order = []
        quick_window.show.side_effect = lambda: show_order.append("show")
        with (
            patch("helper.hotkey.get_hotkey_manager", return_value=manager),
            patch.object(main.threading, "Thread", ImmediateThread),
            patch("helper.tray.threading.Thread", ImmediateThread),
            patch.object(
                webview2,
                "center_window_on_primary_screen",
                side_effect=lambda *_args: show_order.append("center"),
            ) as center_window,
            patch.object(webview2, "schedule_render_surface_repair") as schedule_repair,
            patch.object(webview2, "notify_quick_add_shown") as notify_shown,
        ):
            tray._show_quick_add()
        self.assertEqual(show_order, ["center", "show"])
        center_window.assert_called_once_with(
            quick_window, "quick-add", "tray-show"
        )
        manager.set_quick_add_visible.assert_called_once_with(True)
        schedule_repair.assert_called_once_with(quick_window, "quick-add", "tray-show")
        notify_shown.assert_called_once_with(quick_window, "tray-show")

    def test_tray_uses_detached_loop_and_waits_for_menu_readiness(self) -> None:
        tray = TrayManager()
        tray.set_windows(fake_window(), fake_window())

        with patch("helper.tray.TRAY_ICON_CLASS", FakeTrayIcon):
            tray.start()

        self.assertTrue(tray.wait_until_ready(0))
        self.assertEqual(len(FakeTrayIcon.instances), 1)
        icon = FakeTrayIcon.instances[0]
        self.assertEqual(icon.run_detached_calls, 1)
        self.assertTrue(icon.visible)
        self.assertEqual(
            [str(menu_item) for menu_item in icon.kwargs["menu"]],
            ['显示主窗口', '快速添加', '打开配置目录', '打开程序目录', '- - - -', '退出'],
        )

        tray.stop()
        self.assertTrue(icon.stopped)

    def test_tray_icon_uses_transparent_brand_asset(self) -> None:
        image = TrayManager()._create_icon_image(32, 32)

        self.assertEqual(image.size, (32, 32))
        self.assertEqual(image.mode, "RGBA")
        alpha_min, alpha_max = image.getchannel("A").getextrema()
        self.assertEqual(alpha_min, 0)
        self.assertEqual(alpha_max, 255)

    def test_native_right_click_uses_pystray_menu_owner(self) -> None:
        tray = TrayManager()
        main_window = fake_window()
        tray.set_windows(main_window, fake_window())
        icon = object.__new__(tray_module._DiagnosticTrayIcon)
        icon._running = False
        icon._icon_handle = None
        icon._hwnd = 101
        icon._menu_hwnd = 202
        icon._amber_interaction_sequence = 0
        icon._amber_interaction_id = None

        def set_cursor_position(point_pointer):
            point_pointer._obj.x = 1800
            point_pointer._obj.y = 900
            return True

        def dispatch_menu(_icon):
            tray._show_main_window(icon)

        icon._menu_handle = (303, [dispatch_menu])

        with (
            patch.object(tray_module.pystray.Icon, "_on_notify") as base_notify,
            patch.object(tray_module._win32, "SetForegroundWindow", return_value=True) as foreground,
            patch.object(tray_module._win32, "GetCursorPos", side_effect=set_cursor_position),
            patch.object(tray_module._win32, "TrackPopupMenuEx", return_value=1) as track_menu,
            patch.object(tray_module._win32, "PostMessage") as post_message,
            patch("helper.tray.threading.Thread", ImmediateThread),
            patch("helper.hotkey.get_hotkey_manager"),
            patch.object(webview2, "schedule_render_surface_repair"),
            self.assertLogs("amber.tray", level="INFO") as captured,
        ):
            icon._on_notify(0, tray_module._WM_RBUTTONUP)

        foreground.assert_called_once_with(icon._hwnd)
        self.assertEqual(track_menu.call_args.args[4], icon._menu_hwnd)
        self.assertNotEqual(track_menu.call_args.args[4], icon._hwnd)
        post_message.assert_called_once_with(icon._hwnd, 0x0000, 0, 0)
        base_notify.assert_not_called()
        output = "\n".join(captured.output)
        self.assertIn(
            "Tray native event received event=context-menu-request interaction_id=1",
            output,
        )
        self.assertIn(
            "Tray context menu returned interaction_id=1 command_id=1",
            output,
        )
        self.assertIn(
            "Tray menu action selected action=show-main interaction_id=1",
            output,
        )
        self.assertIn(
            "Tray menu action completed action=show-main interaction_id=1",
            output,
        )
        self.assertIn(
            "Tray native event completed event=context-menu-request interaction_id=1",
            output,
        )
        main_window.restore.assert_called_once_with()
        main_window.show.assert_called_once_with()

    def test_native_context_menu_failure_falls_back_to_pystray(self) -> None:
        icon = object.__new__(tray_module._DiagnosticTrayIcon)
        icon._running = False
        icon._icon_handle = None
        icon._hwnd = 101
        icon._menu_hwnd = 202
        icon._menu_handle = (303, [Mock()])
        icon._amber_interaction_sequence = 0
        icon._amber_interaction_id = None

        with (
            patch.object(
                icon,
                "_track_windows_context_menu",
                side_effect=OSError("native menu failed"),
            ),
            patch.object(tray_module.pystray.Icon, "_on_notify") as base_notify,
            self.assertLogs("amber.tray", level="ERROR") as captured,
        ):
            icon._on_notify(9, tray_module._WM_RBUTTONUP)

        base_notify.assert_called_once_with(9, tray_module._WM_RBUTTONUP)
        output = "\n".join(captured.output)
        self.assertIn("fallback=pystray", output)
        self.assertIn("OSError: native menu failed", output)

    def test_tray_action_exception_is_logged(self) -> None:
        tray = TrayManager()
        main_window = fake_window()
        main_window.restore.side_effect = RuntimeError("restore failed")
        tray.set_windows(main_window, fake_window())

        with (
            patch("helper.tray.threading.Thread", ImmediateThread),
            self.assertLogs("amber.tray", level="ERROR") as captured,
        ):
            tray._show_main_window()

        output = "\n".join(captured.output)
        self.assertIn(
            "Tray menu action failed action=show-main interaction_id=direct",
            output,
        )
        self.assertIn("RuntimeError: restore failed", output)


if __name__ == "__main__":
    import unittest

    unittest.main()
