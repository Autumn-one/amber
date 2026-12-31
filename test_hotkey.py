from __future__ import annotations

import sys
import threading
import unittest
from unittest.mock import Mock, patch

from Api import Api
from helper import hotkey
from helper.hotkey import HotkeyManager


class ImmediateThread:
    def __init__(self, target, **_kwargs):
        self.target = target

    def start(self):
        self.target()


@unittest.skipUnless(sys.platform == "win32", "Windows hotkeys only")
class WindowsHotkeyParsingTests(unittest.TestCase):
    def test_parses_configured_alt_hotkeys(self) -> None:
        self.assertEqual(
            hotkey._parse_windows_hotkey("Alt+G"),
            (hotkey._MOD_ALT, ord("G")),
        )
        self.assertEqual(
            hotkey._parse_windows_hotkey("Alt+P"),
            (hotkey._MOD_ALT, ord("P")),
        )

    def test_parses_function_navigation_and_plus_keys(self) -> None:
        self.assertEqual(
            hotkey._parse_windows_hotkey("Ctrl+Shift+F12"),
            (hotkey._MOD_CONTROL | hotkey._MOD_SHIFT, 0x7B),
        )
        self.assertEqual(
            hotkey._parse_windows_hotkey("Meta+Left"),
            (hotkey._MOD_WIN, 0x25),
        )
        modifiers, virtual_key = hotkey._parse_windows_hotkey("Ctrl+Shift++")
        self.assertEqual(
            modifiers,
            hotkey._MOD_CONTROL | hotkey._MOD_SHIFT,
        )
        self.assertNotEqual(virtual_key, 0)

    def test_rejects_unknown_or_incomplete_hotkeys(self) -> None:
        self.assertIsNone(hotkey._parse_windows_hotkey("Alt+Process"))
        self.assertIsNone(hotkey._parse_windows_hotkey("Alt+"))
        self.assertIsNone(hotkey._parse_windows_hotkey("Unknown+G"))

    def test_native_registration_message_loop_starts_dispatches_and_stops(self) -> None:
        invoked = threading.Event()
        registration = hotkey._WindowsHotkeyRegistration(
            hotkey._MOD_CONTROL | hotkey._MOD_ALT,
            0x87,
            invoked.set,
            "test-ctrl-alt-f24",
        )
        try:
            self.assertTrue(registration.start(), registration.error)
            thread = registration._thread
            self.assertIsNotNone(thread)
            self.assertTrue(thread.is_alive())
            self.assertTrue(
                hotkey._user32.PostThreadMessageW(
                    registration._thread_id,
                    hotkey._WM_HOTKEY,
                    1,
                    0,
                ),
            )
            self.assertTrue(invoked.wait(1))
        finally:
            registration.stop()

        self.assertFalse(thread.is_alive())


class HotkeyManagerBackendTests(unittest.TestCase):
    def test_window_callbacks_can_update_visibility_without_deadlock(self):
        manager = HotkeyManager()
        window = Mock(title='Amber')
        manager.set_windows(window, None)
        manager.set_main_visible(False)
        def shown():
            acquired = manager._visibility_lock.acquire(timeout=0.1)
            self.assertTrue(acquired, 'native UI call held the visibility lock')
            if acquired:
                manager._visibility_lock.release()
            manager.set_main_visible(True)
        window.show.side_effect = shown
        with patch.object(manager, '_force_foreground'), \
             patch.object(hotkey.webview2, 'center_window_on_primary_screen'), \
             patch.object(hotkey.webview2, 'schedule_render_surface_repair'), \
             patch.object(hotkey.webview2, 'notify_main_window_shown'):
            manager.show_main_window()
        window.show.assert_called_once()
        self.assertTrue(manager._main_visible)

    def test_foreground_prefers_native_window_handle_to_title(self):
        window = Mock(title='same-title')
        window.native.Handle.ToInt64.return_value = 12345
        native = Mock()
        native.IsIconic.return_value = False
        with patch.object(hotkey, '_user32', native):
            HotkeyManager()._force_foreground(window)
        native.SetForegroundWindow.assert_called_once_with(12345)
        native.FindWindowW.assert_not_called()

    @patch("helper.hotkey.sys.platform", "win32")
    def test_global_priority_uses_register_hotkey_not_suppressing_hook(self) -> None:
        manager = HotkeyManager()
        action_callback = Mock()
        manager.register_callback("showMainWindow", action_callback)
        registration = Mock()
        registration.start.return_value = True

        with (
            patch.object(hotkey.store, "get_hotkey_suppress", return_value=True),
            patch.object(
                hotkey, "_WindowsHotkeyRegistration", return_value=registration,
            ) as registration_type,
            patch.object(hotkey.keyboard, "add_hotkey") as add_hotkey,
            patch.object(threading, "Thread", ImmediateThread),
        ):
            self.assertTrue(
                manager.register_hotkey("showMainWindow", "Alt+G"),
            )
            native_callback = registration_type.call_args.args[2]
            native_callback()

        add_hotkey.assert_not_called()
        registration.start.assert_called_once_with()
        action_callback.assert_called_once_with()

    def test_non_priority_mode_keeps_non_suppressing_keyboard_backend(self) -> None:
        manager = HotkeyManager()
        keyboard_handle = object()
        with (
            patch.object(hotkey.store, "get_hotkey_suppress", return_value=False),
            patch.object(
                hotkey.keyboard, "add_hotkey", return_value=keyboard_handle,
            ) as add_hotkey,
            patch.object(hotkey.keyboard, "remove_hotkey") as remove_hotkey,
        ):
            self.assertTrue(manager.register_hotkey("showMainWindow", "Alt+G"))
            manager.unregister_all()

        self.assertFalse(add_hotkey.call_args.kwargs["suppress"])
        remove_hotkey.assert_called_once_with(keyboard_handle)

    @patch("helper.hotkey.sys.platform", "win32")
    def test_replacing_native_registration_stops_the_old_owner(self) -> None:
        manager = HotkeyManager()
        first = Mock()
        first.start.return_value = True
        second = Mock()
        second.start.return_value = True

        with (
            patch.object(hotkey.store, "get_hotkey_suppress", return_value=True),
            patch.object(
                hotkey,
                "_WindowsHotkeyRegistration",
                side_effect=[first, second],
            ),
        ):
            self.assertTrue(manager.register_hotkey("showMainWindow", "Alt+G"))
            self.assertTrue(manager.register_hotkey("showMainWindow", "Alt+P"))
            manager.unregister_all()

        first.stop.assert_called_once_with()
        second.stop.assert_called_once_with()

    @patch("helper.hotkey.sys.platform", "win32")
    def test_failed_native_registration_is_not_recorded(self) -> None:
        manager = HotkeyManager()
        registration = Mock(error="conflict")
        registration.start.return_value = False
        with (
            patch.object(hotkey.store, "get_hotkey_suppress", return_value=True),
            patch.object(
                hotkey, "_WindowsHotkeyRegistration", return_value=registration,
            ),
        ):
            self.assertFalse(manager.register_hotkey("showMainWindow", "Alt+G"))

        self.assertNotIn("showMainWindow", manager._registered_hotkeys)
        self.assertNotIn("showMainWindow", manager._registration_handles)

    @patch("helper.hotkey.sys.platform", "win32")
    def test_startup_conflict_keeps_other_successful_hotkeys_registered(self) -> None:
        manager = HotkeyManager()
        available = Mock()
        available.start.return_value = True
        conflict = Mock(error="RegisterHotKey failed: 1409")
        conflict.start.return_value = False

        with (
            patch.object(
                hotkey.store,
                "get_hotkey_settings",
                return_value={
                    "showMainWindow": "Alt+G",
                    "quickAddTrigger": "Alt+P",
                },
            ),
            patch.object(hotkey.store, "get_hotkey_suppress", return_value=True),
            patch.object(
                hotkey,
                "_WindowsHotkeyRegistration",
                side_effect=[available, conflict],
            ),
        ):
            results = manager.load_and_register_all()

        self.assertEqual(
            results,
            {"showMainWindow": True, "quickAddTrigger": False},
        )
        self.assertEqual(manager._registered_hotkeys, {"showMainWindow": "alt+g"})
        self.assertNotIn("quickAddTrigger", manager._registration_handles)
        self.assertEqual(
            manager.get_registration_errors(),
            {"quickAddTrigger": "RegisterHotKey failed: 1409"},
        )
        available.stop.assert_not_called()

    @patch("helper.hotkey.sys.platform", "win32")
    def test_failed_replacement_restores_previous_registration(self) -> None:
        manager = HotkeyManager()
        first = Mock()
        first.start.return_value = True
        failed = Mock(error="conflict")
        failed.start.return_value = False
        restored = Mock()
        restored.start.return_value = True

        with (
            patch.object(hotkey.store, "get_hotkey_suppress", return_value=True),
            patch.object(
                hotkey,
                "_WindowsHotkeyRegistration",
                side_effect=[first, failed, restored],
            ),
        ):
            self.assertTrue(manager.register_hotkey("showMainWindow", "Alt+G"))
            self.assertFalse(manager.register_hotkey("showMainWindow", "Alt+P"))

        self.assertEqual(manager._registered_hotkeys["showMainWindow"], "alt+g")
        self.assertIs(manager._registration_handles["showMainWindow"][1], restored)
        first.stop.assert_called_once_with()

    def test_swap_releases_both_keys_before_registering_and_preserves_failure(self):
        manager = HotkeyManager()
        active = set()
        def register(key, callback, suppress):
            if key in active or key == 'alt+x':
                raise OSError('occupied')
            active.add(key)
            return key

        first = {'showMainWindow': 'alt+g', 'quickAddTrigger': 'alt+p'}
        swapped = {'showMainWindow': 'alt+p', 'quickAddTrigger': 'alt+g'}
        with (patch.object(hotkey.store, 'get_hotkey_suppress', return_value=False),
              patch.object(hotkey.keyboard, 'remove_hotkey', side_effect=active.remove),
              patch.object(hotkey.keyboard, 'add_hotkey', side_effect=register)):
            self.assertTrue(manager.update_hotkeys(first))
            self.assertTrue(manager.update_hotkeys(swapped))
            self.assertEqual(manager._registered_hotkeys, swapped)
            self.assertFalse(manager.update_hotkeys({**first, 'quickAddTrigger': 'alt+x'}))
            self.assertEqual(manager._registered_hotkeys, swapped)
            self.assertEqual(active, set(first.values()))
            self.assertIn('occupied', manager.get_registration_errors()['quickAddTrigger'])
            manager.unregister_all()

    def test_batch_failure_rolls_back_actions_already_changed(self) -> None:
        manager = HotkeyManager()
        manager._registered_hotkeys = {
            "showMainWindow": "alt+g",
            "quickAddTrigger": "alt+p",
        }
        manager._registration_handles = {
            "showMainWindow": ("keyboard", object(), False),
            "quickAddTrigger": ("keyboard", object(), False),
        }
        requested = {
            "showMainWindow": "Ctrl+G",
            "quickAddTrigger": "Ctrl+P",
        }

        with (
            patch.object(hotkey.store, "get_hotkey_suppress", return_value=False),
            patch.object(hotkey.keyboard, "remove_hotkey"),
            patch.object(
                manager,
                "register_hotkey",
                side_effect=[True, False, True, True],
            ) as register,
        ):
            self.assertFalse(manager.update_hotkeys(requested, suppress=False))

        self.assertEqual(
            register.call_args_list,
            [
                unittest.mock.call("showMainWindow", "Ctrl+G", suppress=False),
                unittest.mock.call("quickAddTrigger", "Ctrl+P", suppress=False),
                unittest.mock.call("showMainWindow", "alt+g", suppress=False),
                unittest.mock.call("quickAddTrigger", "alt+p", suppress=False),
            ],
        )


class HotkeyApiTests(unittest.TestCase):
    def test_registration_failure_does_not_persist_hotkey_settings(self) -> None:
        manager = Mock()
        manager.update_hotkeys.return_value = False
        previous = {"showMainWindow": "Alt+G", "quickAddTrigger": ""}
        requested = {"showMainWindow": "Alt+P", "quickAddTrigger": ""}

        with (
            patch.object(hotkey, "get_hotkey_manager", return_value=manager),
            patch("Api.store.get_hotkey_settings", return_value=previous),
            patch("Api.store.save_hotkey_settings") as save_settings,
        ):
            result = Api().save_hotkey_settings(requested)

        self.assertFalse(result["success"])
        save_settings.assert_not_called()

    def test_registration_failure_does_not_persist_suppress_mode(self) -> None:
        manager = Mock()
        manager.update_hotkeys.return_value = False
        configured = {"showMainWindow": "Alt+G", "quickAddTrigger": ""}

        with (
            patch.object(hotkey, "get_hotkey_manager", return_value=manager),
            patch("Api.store.get_hotkey_suppress", return_value=False),
            patch("Api.store.get_hotkey_settings", return_value=configured),
            patch("Api.store.save_hotkey_suppress") as save_suppress,
        ):
            result = Api().save_hotkey_suppress(True)

        self.assertFalse(result["success"])
        manager.update_hotkeys.assert_called_once_with(configured, suppress=True)
        save_suppress.assert_not_called()

    def test_persistence_failure_restores_runtime_hotkeys(self) -> None:
        manager = Mock()
        manager.update_hotkeys.side_effect = [True, True]
        previous = {"showMainWindow": "Alt+G", "quickAddTrigger": ""}
        requested = {"showMainWindow": "Alt+P", "quickAddTrigger": ""}

        with (
            patch.object(hotkey, "get_hotkey_manager", return_value=manager),
            patch("Api.store.get_hotkey_settings", return_value=previous),
            patch("Api.store.save_hotkey_settings", return_value=False),
        ):
            result = Api().save_hotkey_settings(requested)

        self.assertFalse(result["success"])
        self.assertEqual(
            manager.update_hotkeys.call_args_list,
            [unittest.mock.call(requested), unittest.mock.call(previous)],
        )


if __name__ == "__main__":
    unittest.main()
