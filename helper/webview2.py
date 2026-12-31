"""WebView2 runtime detection and Windows render-surface recovery."""
from __future__ import annotations

import ctypes
import os
import re
import sys
import threading
import time
from pathlib import Path
from typing import Any, Iterable, NamedTuple, Optional

from . import app_logging

CLIENT_GUID = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
_D3D_WINDOW_CLASS = "Intermediate D3D Window"
_D3D_PARENT_CLASS = "Chrome_WidgetWin_1"
_SURFACE_REPAIR_DELAY_SECONDS = 0.12
_SPI_GETWORKAREA = 0x0030
_CENTER_WINDOW_FLAGS = 0x0001 | 0x0004 | 0x0010 | 0x0200
_QUICK_ADD_SHOWN_SCRIPT = (
    "window.dispatchEvent(new CustomEvent('amber:quick-add-shown'))"
)
_MAIN_WINDOW_SHOWN_SCRIPT = (
    "window.dispatchEvent(new CustomEvent('amber:main-window-shown'))"
)

logger = app_logging.get_logger("webview2")

_timer_lock = threading.RLock()
_repair_lock = threading.Lock()
_repair_timers: dict[int, threading.Timer] = {}
_user32 = None
_enum_child_proc_type = None


class _SurfaceOffset(NamedTuple):
    handle: int
    x: int
    y: int


def _post_to_ui(native: Any, callback) -> None:
    from System import Action

    # Leave the WebView2 event before disposing or navigating its control.
    native.BeginInvoke(Action(callback))


class _ProcessRecoveryGuard:
    def __init__(self, window: Any, label: str):
        self.window = window
        self.label = label
        self.core = None
        self.pending = None
        self.stopped = False
        self.recovering = False
        self.attempts: list[float] = []
        self.unresponsive_count = 0

    def stop(self, *_args) -> None:
        self.stopped = True

    def on_loaded(self, *_args) -> None:
        if self.stopped:
            return
        try:
            _post_to_ui(self.window.native, self.attach)
        except Exception:
            logger.exception("WebView2 process guard dispatch failed window=%s", self.label)

    def attach(self, *_args) -> None:
        if self.stopped:
            return
        try:
            control = self.window.native.browser.webview
            core = control.CoreWebView2
            if core is None:
                return
            if core != self.core:
                core.ProcessFailed += self.on_failed
                self.core = core
                logger.info(
                    "WebView2 process guard attached window=%s browser_pid=%s",
                    self.label, core.BrowserProcessId,
                )
        except Exception:
            logger.exception("WebView2 process guard attach failed window=%s", self.label)
            return
        if self.recovering and self.window.events.loaded.is_set():
            self.recovering = False
            self.unresponsive_count = 0
            logger.info("WebView2 page recovered window=%s", self.label)

    def on_failed(self, sender, args) -> None:
        if self.stopped or sender != self.core:
            return
        kind = str(args.ProcessFailedKind)
        logger.error(
            "WebView2 process failed window=%s kind=%s reason=%s exit_code=%s",
            self.label, kind, getattr(args, "Reason", "unknown"),
            getattr(args, "ExitCode", "unknown"),
        )
        if kind == "BrowserProcessExited":
            mode = "recreate"
        elif kind == "RenderProcessExited":
            mode = "reload"
        elif kind == "RenderProcessUnresponsive":
            self.unresponsive_count += 1
            if self.unresponsive_count < 2:
                return
            mode = "reload"
        else:
            # GPU and utility processes already recover inside WebView2.
            return
        if self.pending:
            if mode == "recreate":
                self.pending = mode
            return
        now = time.monotonic()
        self.attempts = [stamp for stamp in self.attempts if now - stamp < 60]
        if len(self.attempts) >= 3:
            logger.error("WebView2 recovery limit reached window=%s", self.label)
            return
        self.attempts.append(now)
        self.pending = mode
        try:
            _post_to_ui(self.window.native, self.recover)
        except Exception:
            self.pending = None
            logger.exception("WebView2 recovery dispatch failed window=%s", self.label)

    def recover(self) -> None:
        mode, self.pending = self.pending, None
        if self.stopped or mode is None:
            return
        try:
            self.recovering = True
            for event in ("loaded", "before_load", "_pywebviewready"):
                getattr(self.window.events, event).clear()
            if mode == "reload":
                self.core.Reload()
            else:
                native = self.window.native
                browser = native.browser
                # Keep the route and pywebview's API/JS injection on the new control.
                self.window.real_url = browser.url or self.window.real_url
                self.core = None
                native.Controls.Remove(browser.webview)
                browser.webview.Dispose()
                native.browser = type(browser)(native, self.window, browser.user_data_folder)
                native.webview = native.browser.webview
                native.webview.CoreWebView2InitializationCompleted += self.attach
            logger.warning("WebView2 recovery started window=%s mode=%s", self.label, mode)
        except Exception:
            self.recovering = False
            logger.exception("WebView2 recovery failed window=%s mode=%s", self.label, mode)


def bind_process_recovery_guard(window: Any, label: str) -> None:
    if sys.platform != "win32":
        return
    guard = _ProcessRecoveryGuard(window, label)
    window._amber_process_recovery_guard = guard
    window.events.loaded += guard.on_loaded
    window.events.closed += guard.stop


def stop_process_recovery(window: Any) -> None:
    guard = getattr(window, "_amber_process_recovery_guard", None)
    if guard is not None:
        guard.stop()


def _version_key(value: str) -> tuple[int, ...]:
    parts = [int(part) for part in re.findall(r"\d+", value)]
    return tuple(parts) if parts else (0,)


def _registry_versions() -> list[str]:
    if sys.platform != "win32":
        return []
    try:
        import winreg
    except ImportError:
        return []

    versions = []
    key_path = rf"SOFTWARE\Microsoft\EdgeUpdate\Clients\{CLIENT_GUID}"
    views = {0, getattr(winreg, "KEY_WOW64_32KEY", 0), getattr(winreg, "KEY_WOW64_64KEY", 0)}
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in views:
            try:
                with winreg.OpenKey(root, key_path, 0, winreg.KEY_READ | view) as key:
                    value = str(winreg.QueryValueEx(key, "pv")[0]).strip()
                    if value and value != "0.0.0.0":
                        versions.append(value)
            except OSError:
                continue
    return versions


def _filesystem_versions() -> list[str]:
    if sys.platform != "win32":
        return []
    roots = []
    if os.environ.get("PROGRAMFILES(X86)"):
        roots.append(Path(os.environ["PROGRAMFILES(X86)"]) / "Microsoft" / "EdgeWebView" / "Application")
    if os.environ.get("LOCALAPPDATA"):
        roots.append(Path(os.environ["LOCALAPPDATA"]) / "Microsoft" / "EdgeWebView" / "Application")
    versions = []
    for root in roots:
        try:
            versions.extend(
                child.name for child in root.iterdir()
                if child.is_dir() and re.fullmatch(r"\d+(?:\.\d+)+", child.name)
            )
        except OSError:
            continue
    return versions


def _highest_version(values: Iterable[str]) -> Optional[str]:
    candidates = [value for value in values if value]
    return max(candidates, key=_version_key) if candidates else None


def get_version() -> Optional[str]:
    return _highest_version([*_registry_versions(), *_filesystem_versions()])


def is_available() -> bool:
    return get_version() is not None


def _get_user32():
    global _user32, _enum_child_proc_type
    if sys.platform != "win32":
        return None
    if _user32 is not None:
        return _user32

    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    enum_child_proc_type = ctypes.WINFUNCTYPE(
        wintypes.BOOL, wintypes.HWND, wintypes.LPARAM
    )
    user32.EnumChildWindows.argtypes = [
        wintypes.HWND, enum_child_proc_type, wintypes.LPARAM
    ]
    user32.EnumChildWindows.restype = wintypes.BOOL
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.restype = ctypes.c_int
    user32.GetParent.argtypes = [wintypes.HWND]
    user32.GetParent.restype = wintypes.HWND
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowRect.restype = wintypes.BOOL
    user32.SystemParametersInfoW.argtypes = [
        wintypes.UINT, wintypes.UINT, ctypes.c_void_p, wintypes.UINT
    ]
    user32.SystemParametersInfoW.restype = wintypes.BOOL
    user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    user32.ClientToScreen.restype = wintypes.BOOL
    user32.SetWindowPos.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.UINT,
    ]
    user32.SetWindowPos.restype = wintypes.BOOL
    _enum_child_proc_type = enum_child_proc_type
    _user32 = user32
    return user32


def _window_handle(window: Any) -> int:
    native = getattr(window, "native", None)
    handle = getattr(native, "Handle", None)
    if handle is None:
        return 0
    try:
        return int(handle.ToInt64())
    except AttributeError:
        return int(handle)


def _secondary_test_work_area():
    if os.environ.get('AMBER_UI_TEST_SECONDARY_SCREEN') != '1':
        return None
    if sys.platform != 'win32':
        raise RuntimeError('扩展屏实机测试仅支持 Windows')
    ctypes.windll.user32.SetProcessDPIAware()
    import clr
    clr.AddReference('System.Windows.Forms')
    from System.Windows.Forms import Screen
    for screen in Screen.AllScreens:
        if not screen.Primary:
            area = screen.WorkingArea
            return int(area.Left), int(area.Top), int(area.Right), int(area.Bottom)
    raise RuntimeError('没有可用扩展屏，已停止实机测试启动')


def initial_test_window_options(width: int, height: int) -> dict:
    area = _secondary_test_work_area()
    if area is None:
        return {}
    scale = ctypes.windll.shcore.GetScaleFactorForDevice(0) / 100 or 1
    left, top, right, bottom = area
    if width * scale > right - left or height * scale > bottom - top:
        raise RuntimeError('扩展屏工作区不足以容纳测试窗口')
    return {'x': int((left + (right - left - width * scale) / 2) / scale),
            'y': int((top + (bottom - top - height * scale) / 2) / scale)}


def center_window_on_primary_screen(window: Any, label: str, reason: str) -> bool:
    """Center an existing native window in the Windows primary work area."""
    if sys.platform != "win32":
        return False

    handle = _window_handle(window)
    if not handle:
        logger.warning(
            "Window center skipped window=%s reason=%s cause=handle-unavailable",
            label, reason,
        )
        return False

    try:
        from ctypes import wintypes

        user32 = _get_user32()
        if user32 is None:
            return False

        work_area = wintypes.RECT()
        window_rect = wintypes.RECT()
        if not user32.SystemParametersInfoW(
            _SPI_GETWORKAREA, 0, ctypes.byref(work_area), 0
        ):
            logger.error(
                "Window center failed window=%s reason=%s cause=work-area-query "
                "error=%s",
                label, reason, ctypes.get_last_error(),
            )
            return False
        test_area = _secondary_test_work_area()
        if test_area is not None:
            work_area.left, work_area.top, work_area.right, work_area.bottom = test_area
        if not user32.GetWindowRect(handle, ctypes.byref(window_rect)):
            logger.error(
                "Window center failed window=%s reason=%s cause=window-rect-query "
                "error=%s",
                label, reason, ctypes.get_last_error(),
            )
            return False

        width = window_rect.right - window_rect.left
        height = window_rect.bottom - window_rect.top
        work_width = work_area.right - work_area.left
        work_height = work_area.bottom - work_area.top
        if min(width, height, work_width, work_height) <= 0:
            logger.error(
                "Window center failed window=%s reason=%s cause=invalid-bounds "
                "window_size=%sx%s work_area=(%s,%s,%s,%s)",
                label, reason, width, height,
                work_area.left, work_area.top, work_area.right, work_area.bottom,
            )
            return False

        x = work_area.left + (work_width - width) // 2
        y = work_area.top + (work_height - height) // 2
        if not user32.SetWindowPos(
            handle, None, x, y, 0, 0, _CENTER_WINDOW_FLAGS
        ):
            logger.error(
                "Window center failed window=%s reason=%s cause=set-position "
                "error=%s",
                label, reason, ctypes.get_last_error(),
            )
            return False

        logger.info(
            "Window centered on primary screen window=%s reason=%s hwnd=%s "
            "position=(%s,%s) size=%sx%s work_area=(%s,%s,%s,%s)",
            label, reason, handle, x, y, width, height,
            work_area.left, work_area.top, work_area.right, work_area.bottom,
        )
        return True
    except Exception:
        logger.exception(
            "Window center failed window=%s reason=%s cause=unexpected",
            label, reason,
        )
        return False


def _class_name(user32, handle: int) -> str:
    buffer = ctypes.create_unicode_buffer(128)
    return buffer.value if user32.GetClassNameW(handle, buffer, len(buffer)) else ""


def _surface_offset(user32, handle: int) -> Optional[_SurfaceOffset]:
    from ctypes import wintypes

    parent = user32.GetParent(handle)
    if not parent or _class_name(user32, parent) != _D3D_PARENT_CLASS:
        return None

    parent_origin = wintypes.POINT()
    surface_rect = wintypes.RECT()
    if not user32.ClientToScreen(parent, ctypes.byref(parent_origin)):
        return None
    if not user32.GetWindowRect(handle, ctypes.byref(surface_rect)):
        return None
    return _SurfaceOffset(
        int(handle),
        int(surface_rect.left - parent_origin.x),
        int(surface_rect.top - parent_origin.y),
    )


def _misaligned_d3d_surfaces(top_handle: int) -> list[_SurfaceOffset]:
    user32 = _get_user32()
    if user32 is None or _enum_child_proc_type is None:
        return []

    surfaces: list[_SurfaceOffset] = []

    @_enum_child_proc_type
    def visit(handle, _lparam):
        if _class_name(user32, handle) == _D3D_WINDOW_CLASS:
            offset = _surface_offset(user32, handle)
            if offset and (offset.x != 0 or offset.y != 0):
                surfaces.append(offset)
        return True

    user32.EnumChildWindows(top_handle, visit, 0)
    return surfaces


def _realign_d3d_surface(handle: int) -> bool:
    user32 = _get_user32()
    if user32 is None:
        return False
    # Preserve WebView2's backing-buffer size and z-order; only repair its child origin.
    flags = 0x0001 | 0x0004 | 0x0010 | 0x0200  # NOSIZE | NOZORDER | NOACTIVATE | NOOWNERZORDER
    return bool(user32.SetWindowPos(handle, None, 0, 0, 0, 0, flags))


def repair_render_surface(window: Any, label: str, reason: str) -> int:
    """Repair WebView2's known negative D3D child offset when it is observed."""
    if sys.platform != "win32":
        return 0
    top_handle = _window_handle(window)
    if not top_handle:
        return 0

    repaired = 0
    with _repair_lock:
        try:
            surfaces = _misaligned_d3d_surfaces(top_handle)
            user32 = _get_user32()
            for surface in surfaces:
                if not _realign_d3d_surface(surface.handle):
                    logger.error(
                        "WebView2 render surface repair failed window=%s reason=%s "
                        "offset=(%s,%s) error=%s",
                        label, reason, surface.x, surface.y, ctypes.get_last_error(),
                    )
                    continue
                current = _surface_offset(user32, surface.handle) if user32 else None
                if current and current.x == 0 and current.y == 0:
                    repaired += 1
                    logger.warning(
                        "Corrected WebView2 render surface window=%s reason=%s "
                        "offset=(%s,%s)",
                        label, reason, surface.x, surface.y,
                    )
                else:
                    logger.error(
                        "WebView2 render surface remained misaligned window=%s reason=%s",
                        label, reason,
                    )
        except Exception:
            logger.exception(
                "WebView2 render surface inspection failed window=%s reason=%s",
                label, reason,
            )
    return repaired


def schedule_render_surface_repair(
    window: Any,
    label: str,
    reason: str,
    delay: float = _SURFACE_REPAIR_DELAY_SECONDS,
) -> None:
    """Debounce repair checks while a native window is moving or resizing."""
    if sys.platform != "win32":
        return
    key = id(window)

    def run() -> None:
        try:
            repair_render_surface(window, label, reason)
        finally:
            with _timer_lock:
                if _repair_timers.get(key) is timer:
                    _repair_timers.pop(key, None)

    timer = threading.Timer(max(0.0, delay), run)
    timer.daemon = True
    with _timer_lock:
        previous = _repair_timers.get(key)
        if previous:
            previous.cancel()
        _repair_timers[key] = timer
    timer.start()


def bind_render_surface_guard(window: Any, label: str) -> None:
    """Attach recovery checks to the pywebview events that can move its surface."""
    if sys.platform != "win32":
        return

    def handler(reason: str):
        def schedule(*_args) -> None:
            schedule_render_surface_repair(window, label, reason)
        return schedule

    window.events.shown += handler("shown")
    window.events.loaded += handler("loaded")
    window.events.moved += handler("moved")
    window.events.resized += handler("resized")
    window.events.restored += handler("restored")


def notify_quick_add_shown(window: Any, reason: str) -> None:
    """Tell the mounted quick-add page that its reused native window is visible."""
    try:
        window.evaluate_js(_QUICK_ADD_SHOWN_SCRIPT)
    except Exception:
        logger.exception("Quick-add focus notification failed reason=%s", reason)


def notify_main_window_shown(window: Any, reason: str) -> None:
    """Tell the mounted main page that its reused native window is visible."""
    try:
        window.evaluate_js(_MAIN_WINDOW_SHOWN_SCRIPT)
    except Exception:
        logger.exception("Main window notification failed reason=%s", reason)


def cancel_render_surface_repairs() -> None:
    with _timer_lock:
        timers = list(_repair_timers.values())
        _repair_timers.clear()
    for timer in timers:
        timer.cancel()
