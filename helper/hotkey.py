"""
全局热键管理模块
Windows 全局优先使用 RegisterHotKey，普通模式使用 keyboard 库监听
"""
import ctypes
import keyboard
import re
import sys
import threading
from ctypes import wintypes
from typing import Callable, Dict, Optional
from . import app_logging, store, webview2


logger = app_logging.get_logger("hotkey")


_MOD_ALT = 0x0001
_MOD_CONTROL = 0x0002
_MOD_SHIFT = 0x0004
_MOD_WIN = 0x0008
_WM_HOTKEY = 0x0312
_WM_QUIT = 0x0012
_PM_NOREMOVE = 0x0000

_MODIFIER_NAMES = {
    "alt": _MOD_ALT,
    "control": _MOD_CONTROL,
    "ctrl": _MOD_CONTROL,
    "meta": _MOD_WIN,
    "shift": _MOD_SHIFT,
    "win": _MOD_WIN,
    "windows": _MOD_WIN,
}

_NAMED_VIRTUAL_KEYS = {
    "backspace": 0x08,
    "tab": 0x09,
    "enter": 0x0D,
    "return": 0x0D,
    "pause": 0x13,
    "capslock": 0x14,
    "esc": 0x1B,
    "escape": 0x1B,
    "space": 0x20,
    "pageup": 0x21,
    "pagedown": 0x22,
    "end": 0x23,
    "home": 0x24,
    "left": 0x25,
    "up": 0x26,
    "right": 0x27,
    "down": 0x28,
    "printscreen": 0x2C,
    "insert": 0x2D,
    "delete": 0x2E,
    "numlock": 0x90,
    "scrolllock": 0x91,
}


if sys.platform == "win32":
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class _Point(ctypes.Structure):
        _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]

    class _Message(ctypes.Structure):
        _fields_ = [
            ("hwnd", wintypes.HWND),
            ("message", wintypes.UINT),
            ("wParam", wintypes.WPARAM),
            ("lParam", wintypes.LPARAM),
            ("time", wintypes.DWORD),
            ("pt", _Point),
            ("lPrivate", wintypes.DWORD),
        ]

    _user32.RegisterHotKey.argtypes = (
        wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT,
    )
    _user32.RegisterHotKey.restype = wintypes.BOOL
    _user32.UnregisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int)
    _user32.UnregisterHotKey.restype = wintypes.BOOL
    _user32.PostThreadMessageW.argtypes = (
        wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
    )
    _user32.PostThreadMessageW.restype = wintypes.BOOL
    _user32.PeekMessageW.argtypes = (
        ctypes.POINTER(_Message), wintypes.HWND,
        wintypes.UINT, wintypes.UINT, wintypes.UINT,
    )
    _user32.PeekMessageW.restype = wintypes.BOOL
    _user32.GetMessageW.argtypes = (
        ctypes.POINTER(_Message), wintypes.HWND, wintypes.UINT, wintypes.UINT,
    )
    _user32.GetMessageW.restype = wintypes.BOOL
    _user32.VkKeyScanW.argtypes = (wintypes.WCHAR,)
    _user32.VkKeyScanW.restype = ctypes.c_short
    _user32.FindWindowW.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR)
    _user32.FindWindowW.restype = wintypes.HWND
    _user32.GetForegroundWindow.argtypes = ()
    _user32.GetForegroundWindow.restype = wintypes.HWND
    _kernel32.GetCurrentThreadId.restype = wintypes.DWORD
else:
    _user32 = None
    _kernel32 = None


def _split_hotkey(hotkey: str) -> Optional[tuple[list[str], str]]:
    value = hotkey.strip()
    if not value:
        return None

    if value.endswith("++"):
        prefix = value[:-2]
        parts = prefix.split("+") if prefix else []
        return parts, "+"

    parts = value.split("+")
    if not parts or not parts[-1].strip():
        return None
    return parts[:-1], parts[-1]


def _parse_windows_hotkey(hotkey: str) -> Optional[tuple[int, int]]:
    """Convert the UI hotkey format to RegisterHotKey modifiers and a virtual key."""
    split = _split_hotkey(hotkey)
    if split is None:
        return None

    modifier_parts, key_part = split
    modifiers = 0
    for part in modifier_parts:
        modifier = _MODIFIER_NAMES.get(part.strip().lower())
        if modifier is None:
            return None
        modifiers |= modifier

    key_name = key_part.strip().lower()
    virtual_key = _NAMED_VIRTUAL_KEYS.get(key_name)
    function_key = re.fullmatch(r"f(\d{1,2})", key_name)
    if virtual_key is None and function_key:
        number = int(function_key.group(1))
        if 1 <= number <= 24:
            virtual_key = 0x70 + number - 1

    if virtual_key is None and len(key_part) == 1 and _user32 is not None:
        lookup_character = (
            key_part.lower()
            if key_part.isascii() and key_part.isalpha()
            else key_part
        )
        scan = _user32.VkKeyScanW(lookup_character)
        if scan == -1:
            return None
        virtual_key = scan & 0xFF
        implied_modifiers = (scan >> 8) & 0xFF
        if implied_modifiers & 0x01:
            modifiers |= _MOD_SHIFT
        if implied_modifiers & 0x02:
            modifiers |= _MOD_CONTROL
        if implied_modifiers & 0x04:
            modifiers |= _MOD_ALT

    if virtual_key is None:
        return None
    return modifiers, virtual_key


class _WindowsHotkeyRegistration:
    """Own one thread-scoped RegisterHotKey registration and its message loop."""

    def __init__(
        self,
        modifiers: int,
        virtual_key: int,
        callback: Callable,
        description: str,
    ):
        self._modifiers = modifiers
        self._virtual_key = virtual_key
        self._callback = callback
        self._description = description
        self._ready = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._thread_id = 0
        self._registered = False
        self.error = ""

    def start(self, timeout_seconds: float = 3.0) -> bool:
        if _user32 is None or _kernel32 is None:
            self.error = "RegisterHotKey is only available on Windows"
            return False

        self._thread = threading.Thread(
            target=self._run,
            name=f"Amber Hotkey {self._description}",
            daemon=True,
        )
        self._thread.start()
        if not self._ready.wait(timeout_seconds):
            self.error = "RegisterHotKey thread initialization timed out"
            self.stop()
            return False
        return self._registered

    def stop(self, timeout_seconds: float = 3.0) -> None:
        thread = self._thread
        if thread is None:
            return

        if thread.is_alive() and self._thread_id:
            if not _user32.PostThreadMessageW(self._thread_id, _WM_QUIT, 0, 0):
                self.error = (
                    f"PostThreadMessageW failed: {ctypes.get_last_error()}"
                )
        if thread is not threading.current_thread():
            thread.join(timeout_seconds)
            if thread.is_alive():
                self.error = "RegisterHotKey thread did not stop in time"
        self._thread = None

    def _run(self) -> None:
        message = _Message()
        registered = False
        try:
            self._thread_id = _kernel32.GetCurrentThreadId()
            _user32.PeekMessageW(
                ctypes.byref(message), None, 0, 0, _PM_NOREMOVE,
            )
            registered = bool(
                _user32.RegisterHotKey(
                    None, 1, self._modifiers | 0x4000, self._virtual_key,  # MOD_NOREPEAT
                )
            )
            self._registered = registered
            if not registered:
                self.error = f"RegisterHotKey failed: {ctypes.get_last_error()}"
            self._ready.set()
            if not registered:
                return

            while True:
                result = _user32.GetMessageW(
                    ctypes.byref(message), None, 0, 0,
                )
                if result == 0:
                    break
                if result == -1:
                    self.error = f"GetMessageW failed: {ctypes.get_last_error()}"
                    break
                if message.message == _WM_HOTKEY:
                    try:
                        self._callback()
                    except Exception as exc:
                        print(f"热键回调失败 {self._description}: {exc}")
        finally:
            if registered:
                _user32.UnregisterHotKey(None, 1)
            self._registered = False
            self._ready.set()


class HotkeyManager:
    """全局热键管理器"""

    def __init__(self):
        self._registered_hotkeys: Dict[str, str] = {}  # {action: hotkey_string}
        self._registration_handles: Dict[str, tuple[str, object, bool]] = {}
        self._registration_errors: Dict[str, str] = {}
        self._last_registration_error = ""
        self._callbacks: Dict[str, Callable] = {}  # {action: callback}
        self._main_window = None
        self._quick_add_window = None
        self._lock = threading.RLock()
        self._visibility_lock = threading.Lock()
        self._toggle_lock = threading.Lock()

    def set_windows(self, main_window, quick_add_window):
        """设置窗口引用"""
        self._main_window = main_window
        self._quick_add_window = quick_add_window
        # 跟踪窗口可见状态（pywebview 没有 hidden 属性）
        self._main_visible = True
        self._quick_add_visible = False

    def set_main_visible(self, visible: bool):
        with self._visibility_lock:
            self._main_visible = bool(visible)

    def set_quick_add_visible(self, visible: bool):
        with self._visibility_lock:
            self._quick_add_visible = bool(visible)

    def register_callback(self, action: str, callback: Callable):
        """注册热键动作的回调函数"""
        self._callbacks[action] = callback

    def _convert_hotkey_format(self, hotkey: str) -> str:
        """
        将前端格式的热键字符串转换为 keyboard 库格式
        前端格式: "Ctrl+Shift+A"
        keyboard格式: "ctrl+shift+a"
        """
        if not hotkey:
            return ""

        # 转换修饰键名称
        result = hotkey.lower()
        result = result.replace("meta", "win")  # Meta 键在 Windows 上是 Win 键

        return result

    def _on_hotkey(self, action: str):
        """热键触发回调"""
        print(f"[热键] 触发动作: {action}")
        if action in self._callbacks:
            # 在新线程中执行回调，避免阻塞
            threading.Thread(target=self._callbacks[action], daemon=True).start()
        else:
            print(f"[热键] 警告: 未找到动作 '{action}' 的回调函数")

    def register_hotkey(
        self, action: str, hotkey: str, suppress: Optional[bool] = None,
    ) -> bool:
        """
        注册单个热键
        action: 动作名称 (如 'showMainWindow', 'quickAddTrigger')
        hotkey: 热键字符串 (如 'Ctrl+Shift+A')
        """
        desired_suppress = store.get_hotkey_suppress() if suppress is None else bool(suppress)
        converted = self._convert_hotkey_format(hotkey)

        with self._lock:
            previous_hotkey = self._registered_hotkeys.get(action, "")
            previous_registration = self._registration_handles.get(action)
            previous_suppress = (
                previous_registration[2]
                if previous_registration is not None
                else desired_suppress
            )
            if previous_hotkey == converted and previous_suppress == desired_suppress:
                self._registration_errors.pop(action, None)
                return True

            self._unregister_action_locked(action)
            if not converted:
                self._registration_errors.pop(action, None)
                return True
            if self._register_action_locked(action, hotkey, desired_suppress):
                self._registration_errors.pop(action, None)
                return True

            registration_error = self._last_registration_error or "unknown error"
            if previous_hotkey and not self._register_action_locked(
                action, previous_hotkey, previous_suppress,
            ):
                print(f"恢复旧热键失败 {action}: {previous_hotkey}")
                logger.error(
                    "Hotkey restore failed action=%s hotkey=%s error=%s",
                    action,
                    previous_hotkey,
                    self._last_registration_error or "unknown error",
                )
            self._registration_errors[action] = registration_error
            return False

    def _register_action_locked(self, action: str, hotkey: str, suppress: bool) -> bool:
        converted = self._convert_hotkey_format(hotkey)
        self._last_registration_error = ""
        try:
            callback = lambda a=action: self._on_hotkey(a)
            if suppress and sys.platform == "win32":
                parsed = _parse_windows_hotkey(hotkey)
                if parsed is None:
                    raise ValueError(f"不支持的 Windows 快捷键格式: {hotkey}")
                modifiers, virtual_key = parsed
                registration = _WindowsHotkeyRegistration(
                    modifiers, virtual_key, callback, converted,
                )
                if not registration.start():
                    raise OSError(registration.error)
                backend = "RegisterHotKey"
                handle = registration
            else:
                backend = "keyboard"
                handle = keyboard.add_hotkey(
                    converted,
                    callback,
                    suppress=suppress,
                )
            self._registered_hotkeys[action] = converted
            self._registration_handles[action] = (backend, handle, suppress)
            print(f"已注册热键: {action} -> {converted} ({backend})")
            logger.info(
                "Hotkey registered action=%s hotkey=%s backend=%s suppress=%s",
                action,
                converted,
                backend,
                suppress,
            )
            return True
        except Exception as e:
            self._last_registration_error = str(e)
            print(f"注册热键失败 {action}: {e}")
            logger.warning(
                "Hotkey registration failed action=%s hotkey=%s suppress=%s error=%s",
                action,
                converted,
                suppress,
                e,
            )
            return False

    def load_and_register_all(self) -> Dict[str, bool]:
        """从配置逐项注册热键，避免单项冲突回滚其他成功项。"""
        hotkeys = store.get_hotkey_settings()
        results = {
            action: self.register_hotkey(action, value)
            for action, value in hotkeys.items()
        }
        failed_actions = [action for action, success in results.items() if not success]
        if failed_actions:
            logger.warning(
                "Startup hotkey registration completed with failures actions=%s",
                ",".join(failed_actions),
            )
        else:
            logger.info(
                "Startup hotkey registration completed actions=%s",
                ",".join(results),
            )
        return results

    def get_registration_errors(self) -> Dict[str, str]:
        """返回各动作最近一次注册失败原因的副本。"""
        with self._lock:
            return dict(self._registration_errors)

    def update_hotkeys(
        self, hotkeys: Dict[str, str], suppress: Optional[bool] = None,
    ) -> bool:
        """更新所有热键设置"""
        with self._lock:
            fallback_suppress = store.get_hotkey_suppress()
            previous = {
                action: (
                    self._registered_hotkeys.get(action, ""),
                    self._registration_handles.get(action, ("", None, fallback_suppress))[2],
                )
                for action in hotkeys
            }
            desired = fallback_suppress if suppress is None else bool(suppress)
            changed = [action for action, value in hotkeys.items()
                       if previous[action] != (self._convert_hotkey_format(value), desired)]
            # Windows refuses a key that's still owned by the other action.
            for action in changed:
                self._unregister_action_locked(action)
            for action in changed:
                if not self.register_hotkey(action, hotkeys[action], suppress=desired):
                    error = self._registration_errors.get(action)
                    for key in changed:
                        self._unregister_action_locked(key)
                    for key in changed:
                        old_value, old_suppress = previous[key]
                        self.register_hotkey(key, old_value, suppress=old_suppress)
                    if error:
                        self._registration_errors.setdefault(action, error)
                    return False
            return True

    def unregister_all(self):
        """注销所有热键"""
        with self._lock:
            for action in list(self._registered_hotkeys):
                self._unregister_action_locked(action)

    def _unregister_action_locked(self, action: str) -> None:
        registration = self._registration_handles.pop(action, None)
        if registration is None:
            self._registered_hotkeys.pop(action, None)
            return

        backend, handle, _suppress = registration
        if backend == "RegisterHotKey":
            handle.stop()
        else:
            try:
                keyboard.remove_hotkey(handle)
            except Exception:
                pass
        self._registered_hotkeys.pop(action, None)

    def _force_foreground(self, window):
        """强制将窗口置于最前面（Windows）"""
        try:
            import ctypes
            import time
            user32 = _user32 if _user32 is not None else ctypes.windll.user32
            hwnd = self._window_handle(window)
            if hwnd:
                if user32.IsIconic(hwnd):
                    user32.ShowWindow(hwnd, 9)  # SW_RESTORE
                # 先 AllowSetForegroundWindow，再 SetForegroundWindow
                user32.SetForegroundWindow(hwnd)
                print(f"[热键] SetForegroundWindow hwnd={hwnd}")
            else:
                print(f"[热键] 未找到窗口: {window.title}，回退 on_top")
                window.on_top = True
                time.sleep(0.05)
                window.on_top = False
        except Exception as e:
            print(f"[热键] Win32 置前失败，回退 on_top: {e}")
            window.on_top = True
            import time
            time.sleep(0.05)
            window.on_top = False

    @staticmethod
    def _window_handle(window) -> int:
        native = getattr(window, "native", None)
        handle = getattr(native, "Handle", None)
        if handle is not None:
            try:
                return int(handle.ToInt64())
            except AttributeError:
                return int(handle)

        if _user32 is not None:
            title = getattr(window, "title", "")
            if title:
                return int(_user32.FindWindowW(None, title) or 0)
        return 0

    def _is_window_foreground(self, window) -> Optional[bool]:
        """Return None when native foreground state cannot be queried safely."""
        if sys.platform != "win32" or _user32 is None:
            return None

        hwnd = self._window_handle(window)
        if not hwnd:
            logger.warning(
                "Hotkey foreground query skipped window=%s cause=handle-unavailable",
                getattr(window, "title", "unknown"),
            )
            return None

        foreground = int(_user32.GetForegroundWindow() or 0)
        is_foreground = foreground == hwnd
        logger.info(
            "Hotkey foreground query window=%s hwnd=%s foreground_hwnd=%s active=%s",
            getattr(window, "title", "unknown"),
            hwnd,
            foreground,
            is_foreground,
        )
        return is_foreground

    def _toggle_window(self, window, kind: str, visible_attribute: str):
        if window is None or not self._toggle_lock.acquire(blocking=False):
            return
        try:
            with self._visibility_lock:
                visible = getattr(self, visible_attribute)
            foreground = self._is_window_foreground(window) if visible else None
            should_hide = visible and foreground is not False
            # Native calls synchronously dispatch events which take this lock.
            with self._visibility_lock:
                setattr(self, visible_attribute, not should_hide)
            if should_hide:
                window.hide()
            else:
                if kind == 'main' or visible:
                    window.restore()
                webview2.center_window_on_primary_screen(window, kind, 'hotkey-show')
                window.show()
                self._force_foreground(window)
                webview2.schedule_render_surface_repair(window, kind, 'hotkey-show')
                if kind == 'main':
                    webview2.notify_main_window_shown(window, 'hotkey-show')
                else:
                    webview2.notify_quick_add_shown(window, 'hotkey-show')
        except Exception:
            with self._visibility_lock:
                setattr(self, visible_attribute, visible)
            logger.exception('Hotkey window toggle failed window=%s', kind)
        finally:
            self._toggle_lock.release()

    def show_main_window(self):
        self._toggle_window(self._main_window, 'main', '_main_visible')

    def show_quick_add_trigger(self):
        self._toggle_window(self._quick_add_window, 'quick-add', '_quick_add_visible')


# 全局单例
_hotkey_manager: Optional[HotkeyManager] = None


def get_hotkey_manager() -> HotkeyManager:
    """获取热键管理器单例"""
    global _hotkey_manager
    if _hotkey_manager is None:
        _hotkey_manager = HotkeyManager()
    return _hotkey_manager


def init_hotkeys(main_window, quick_add_window):
    """初始化热键系统"""
    manager = get_hotkey_manager()
    manager.set_windows(main_window, quick_add_window)

    # 注册回调
    manager.register_callback('showMainWindow', manager.show_main_window)
    manager.register_callback('quickAddTrigger', manager.show_quick_add_trigger)

    # 加载并注册热键
    manager.load_and_register_all()

    return manager


def cleanup_hotkeys():
    """清理热键系统"""
    global _hotkey_manager
    if _hotkey_manager:
        _hotkey_manager.unregister_all()
        _hotkey_manager = None
