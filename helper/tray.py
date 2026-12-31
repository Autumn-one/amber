"""
系统托盘模块
使用 pystray 实现系统托盘功能
"""
import ctypes
import os
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path
from typing import Optional, Callable
from PIL import Image
from . import app_logging, webview2
import pystray
from pystray import MenuItem as item

if sys.platform == "win32":
    from pystray._util import win32 as _win32
else:
    _win32 = None

logger = app_logging.get_logger("tray")

_WM_LBUTTONUP = 0x0202
_WM_RBUTTONUP = 0x0205


class _DiagnosticTrayIcon(pystray.Icon):
    """Add correlation logs around pystray's native Windows dispatcher."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._amber_interaction_sequence = 0
        self._amber_interaction_id: Optional[int] = None

    def _track_windows_context_menu(self):
        """Track the menu with pystray's dedicated menu window as owner."""
        # The notification window must be foreground, while pystray's separate
        # menu window owns the popup and supplies its native menu state.
        foreground_set = _win32.SetForegroundWindow(self._hwnd)
        point = wintypes.POINT()
        if not _win32.GetCursorPos(ctypes.byref(point)):
            raise ctypes.WinError()

        hmenu, descriptors = self._menu_handle
        owner_hwnd = self._menu_hwnd
        try:
            command_id = _win32.TrackPopupMenuEx(
                hmenu,
                _win32.TPM_RIGHTALIGN
                | _win32.TPM_BOTTOMALIGN
                | _win32.TPM_RETURNCMD,
                point.x,
                point.y,
                owner_hwnd,
                None,
            )
        finally:
            _win32.PostMessage(self._hwnd, 0x0000, 0, 0)

        logger.info(
            "Tray context menu returned interaction_id=%s command_id=%s "
            "foreground_set=%s owner_hwnd=%s notify_hwnd=%s "
            "menu_hwnd=%s cursor_x=%s cursor_y=%s",
            self._amber_interaction_id,
            command_id,
            bool(foreground_set),
            owner_hwnd,
            self._hwnd,
            self._menu_hwnd,
            point.x,
            point.y,
        )
        return command_id, descriptors

    def _on_notify(self, wparam, lparam):
        event = {
            _WM_LBUTTONUP: "primary-activate",
            _WM_RBUTTONUP: "context-menu-request",
        }.get(lparam)
        if event is None:
            return super()._on_notify(wparam, lparam)

        self._amber_interaction_sequence += 1
        interaction_id = self._amber_interaction_sequence
        self._amber_interaction_id = interaction_id
        started = time.monotonic()
        logger.info(
            "Tray native event received event=%s interaction_id=%s",
            event,
            interaction_id,
        )
        try:
            if lparam == _WM_RBUTTONUP and self._menu_handle and _win32:
                try:
                    command_id, descriptors = self._track_windows_context_menu()
                except Exception:
                    logger.exception(
                        "Aligned tray context menu failed interaction_id=%s "
                        "fallback=pystray",
                        interaction_id,
                    )
                    return super()._on_notify(wparam, lparam)
                if command_id > 0:
                    descriptors[command_id - 1](self)
                return None
            return super()._on_notify(wparam, lparam)
        except Exception:
            logger.exception(
                "Tray native event dispatch failed event=%s interaction_id=%s",
                event,
                interaction_id,
            )
            raise
        finally:
            elapsed_ms = (time.monotonic() - started) * 1000
            logger.info(
                "Tray native event completed event=%s interaction_id=%s elapsed_ms=%.1f",
                event,
                interaction_id,
                elapsed_ms,
            )
            self._amber_interaction_id = None

    def _on_taskbarcreated(self, wparam, lparam):
        logger.info(
            "Windows taskbar recreated; re-registering tray icon visible=%s",
            self.visible,
        )
        try:
            return super()._on_taskbarcreated(wparam, lparam)
        except Exception:
            logger.exception("Tray icon re-registration failed after taskbar recreation")
            raise


TRAY_ICON_CLASS = _DiagnosticTrayIcon if sys.platform == "win32" else pystray.Icon


def _brand_mark_path() -> Path:
    if getattr(sys, "frozen", False):
        root = Path(sys._MEIPASS)
    else:
        root = Path(__file__).resolve().parent.parent
    return root / "assets" / "amber-mark.png"


class TrayManager:
    """系统托盘管理器"""

    def __init__(self):
        self._icon: Optional[pystray.Icon] = None
        self._main_window = None
        self._quick_add_window = None
        self._on_quit_callback: Optional[Callable] = None
        self._running = False
        self._ready = threading.Event()
        self._state_lock = threading.RLock()

    def set_windows(self, main_window, quick_add_window):
        """设置窗口引用"""
        print(f"[托盘] 设置窗口引用: main={main_window}")
        self._main_window = main_window
        self._quick_add_window = quick_add_window

    def set_quit_callback(self, callback: Callable):
        """设置退出回调"""
        self._on_quit_callback = callback

    def _create_icon_image(self, width: int = 64, height: int = 64) -> Image.Image:
        """从统一品牌资产生成托盘图标。"""
        with Image.open(_brand_mark_path()) as source:
            image = source.convert("RGBA")
        return image.resize((width, height), Image.Resampling.LANCZOS)

    @staticmethod
    def _interaction_id(icon) -> int | str:
        interaction_id = getattr(icon, "_amber_interaction_id", None)
        return interaction_id if interaction_id is not None else "direct"

    @staticmethod
    def _log_action_skipped(action: str, interaction_id: int | str, reason: str):
        logger.warning(
            "Tray menu action skipped action=%s interaction_id=%s reason=%s",
            action,
            interaction_id,
            reason,
        )

    def _start_logged_action(
        self,
        action: str,
        icon,
        callback: Callable[[int | str], bool],
        failure_message: str,
    ):
        interaction_id = self._interaction_id(icon)
        logger.info(
            "Tray menu action selected action=%s interaction_id=%s",
            action,
            interaction_id,
        )

        def _run():
            logger.info(
                "Tray menu action started action=%s interaction_id=%s",
                action,
                interaction_id,
            )
            try:
                completed = callback(interaction_id)
            except Exception as error:
                print(f"[托盘] {failure_message}: {error}")
                logger.exception(
                    "Tray menu action failed action=%s interaction_id=%s",
                    action,
                    interaction_id,
                )
                return
            if completed:
                logger.info(
                    "Tray menu action completed action=%s interaction_id=%s",
                    action,
                    interaction_id,
                )

        threading.Thread(
            target=_run,
            name=f"amber-tray-{action}",
            daemon=True,
        ).start()

    def _show_main_window(self, icon=None, item=None):
        """显示主窗口 - 在独立线程中执行以避免阻塞 pystray"""
        def _show(interaction_id):
            if not self._main_window:
                print("[托盘] 警告: 主窗口引用不存在")
                self._log_action_skipped(
                    "show-main", interaction_id, "main-window-unavailable"
                )
                return False

            self._main_window.restore()  # 从最小化恢复
            webview2.center_window_on_primary_screen(
                self._main_window, "main", "tray-show"
            )
            self._main_window.show()     # 从隐藏恢复
            self._main_window.on_top = True
            self._main_window.on_top = False
            webview2.schedule_render_surface_repair(
                self._main_window, "main", "tray-show"
            )
            webview2.notify_main_window_shown(
                self._main_window, "tray-show"
            )
            from helper.hotkey import get_hotkey_manager
            try:
                get_hotkey_manager().set_main_visible(True)
            except Exception:
                logger.exception(
                    "Tray visibility state sync failed action=show-main "
                    "interaction_id=%s",
                    interaction_id,
                )
            print("[托盘] 主窗口已显示")
            return True

        self._start_logged_action(
            "show-main", icon, _show, "显示主窗口失败"
        )

    def _show_quick_add(self, icon=None, item=None):
        """显示快速添加窗口"""
        def _show(interaction_id):
            if not self._quick_add_window:
                print("[托盘] 警告: 快速添加窗口不可用")
                self._log_action_skipped(
                    "show-quick-add",
                    interaction_id,
                    "quick-add-window-unavailable",
                )
                return False

            webview2.center_window_on_primary_screen(
                self._quick_add_window, "quick-add", "tray-show"
            )
            self._quick_add_window.show()
            self._quick_add_window.on_top = True
            self._quick_add_window.on_top = False
            webview2.schedule_render_surface_repair(
                self._quick_add_window, "quick-add", "tray-show"
            )
            webview2.notify_quick_add_shown(
                self._quick_add_window, "tray-show"
            )
            from helper.hotkey import get_hotkey_manager
            get_hotkey_manager().set_quick_add_visible(True)
            print("[托盘] 快速添加窗口已显示")
            return True

        self._start_logged_action(
            "show-quick-add", icon, _show, "显示快速添加窗口失败"
        )

    def _open_program_dir(self, icon=None, item=None):
        """在文件管理器中打开程序所在目录"""
        def _open(interaction_id):
            program_dir = os.path.dirname(os.path.abspath(sys.argv[0]))
            if not os.path.isdir(program_dir):
                print(f"[托盘] 程序目录不存在: {program_dir}")
                self._log_action_skipped(
                    "open-program-dir",
                    interaction_id,
                    "program-directory-missing",
                )
                return False

            os.startfile(program_dir)
            print(f"[托盘] 已打开程序目录: {program_dir}")
            return True

        self._start_logged_action(
            "open-program-dir", icon, _open, "打开程序目录失败"
        )

    def _open_config_dir(self, icon=None, item=None):
        """在文件管理器中打开 espanso 配置目录"""
        def _open(interaction_id):
            from helper.espanso import get_espanso_conf_dir
            config_dir = get_espanso_conf_dir()
            if not os.path.isdir(config_dir):
                print(f"[托盘] 配置目录不存在: {config_dir}")
                self._log_action_skipped(
                    "open-config-dir",
                    interaction_id,
                    "config-directory-missing",
                )
                return False

            os.startfile(config_dir)
            print(f"[托盘] 已打开配置目录: {config_dir}")
            return True

        self._start_logged_action(
            "open-config-dir", icon, _open, "打开配置目录失败"
        )

    def _quit_app(self, icon=None, item=None):
        """退出应用"""
        interaction_id = self._interaction_id(icon)
        logger.info(
            "Tray menu action selected action=quit interaction_id=%s",
            interaction_id,
        )
        print("[托盘] 正在退出应用...")
        self.stop()
        if self._on_quit_callback:
            # 在独立线程中执行退出回调，避免死锁
            def _do_quit():
                logger.info(
                    "Tray menu action started action=quit interaction_id=%s",
                    interaction_id,
                )
                try:
                    self._on_quit_callback()
                except Exception:
                    logger.exception(
                        "Tray menu action failed action=quit interaction_id=%s",
                        interaction_id,
                    )
                    raise

            threading.Thread(
                target=_do_quit,
                name="amber-tray-quit",
                daemon=True,
            ).start()
        else:
            logger.warning(
                "Tray menu action skipped action=quit interaction_id=%s "
                "reason=quit-callback-unavailable",
                interaction_id,
            )

    def _create_menu(self) -> pystray.Menu:
        """创建托盘菜单"""
        return pystray.Menu(
            item('显示主窗口', self._show_main_window, default=True),
            item('快速添加', self._show_quick_add),
            item('打开配置目录', self._open_config_dir),
            item('打开程序目录', self._open_program_dir),
            pystray.Menu.SEPARATOR,
            item('退出', self._quit_app)
        )

    def start(self):
        """启动托盘图标"""
        with self._state_lock:
            if self._running:
                print("[托盘] 托盘已在运行中")
                return

            self._ready.clear()
            try:
                self._icon = TRAY_ICON_CLASS(
                    name='Amber',
                    icon=self._create_icon_image(),
                    title='Amber - Espanso 配置管理',
                    menu=self._create_menu(),
                )
                self._running = True
                # pywebview 占用主 GUI 循环时必须使用 pystray 的 detached
                # 集成入口；直接在线程里调用 run() 会违反 pystray 的线程约定。
                self._icon.run_detached(setup=self._on_icon_ready)
                print("[托盘] 托盘后台事件循环已启动")
                logger.info(
                    "Tray event loop started mode=detached backend=%s",
                    pystray.Icon.__module__,
                )
            except Exception as e:
                self._running = False
                self._icon = None
                self._ready.set()
                print(f"[托盘] 启动失败: {e}")
                logger.exception("Tray startup failed")

    def _on_icon_ready(self, icon: pystray.Icon):
        """pystray 创建消息窗口和菜单后显示图标。"""
        try:
            with self._state_lock:
                if not self._running:
                    icon.stop()
                    return
                icon.visible = True
            print("[托盘] 系统托盘及右键菜单已就绪")
            logger.info(
                "Tray icon and context menu ready hwnd=%s menu_hwnd=%s",
                getattr(icon, "_hwnd", None),
                getattr(icon, "_menu_hwnd", None),
            )
        except Exception as e:
            with self._state_lock:
                self._running = False
            print(f"[托盘] 显示图标失败: {e}")
            logger.exception("Tray icon display failed")
        finally:
            self._ready.set()

    def wait_until_ready(self, timeout: float = 3.0) -> bool:
        """等待托盘消息窗口与菜单完成初始化。"""
        if not self._ready.wait(timeout):
            return False
        with self._state_lock:
            return bool(self._running and self._icon and self._icon.visible)
    def stop(self):
        """停止托盘图标"""
        with self._state_lock:
            icon = self._icon
            was_running = self._running
            self._running = False
            self._icon = None
        if icon and was_running:
            try:
                icon.stop()
            except Exception as e:
                print(f"[托盘] 停止失败: {e}")
                logger.exception("Tray stop failed")
            self._ready.set()
            print("[托盘] 系统托盘已停止")
            logger.info("Tray stopped")


# 全局单例
_tray_manager: Optional[TrayManager] = None


def get_tray_manager() -> TrayManager:
    """获取托盘管理器单例"""
    global _tray_manager
    if _tray_manager is None:
        _tray_manager = TrayManager()
    return _tray_manager


def init_tray(main_window, quick_add_window, on_quit: Callable = None) -> TrayManager:
    """初始化系统托盘"""
    print("[托盘] 初始化托盘系统...")
    manager = get_tray_manager()
    manager.set_windows(main_window, quick_add_window)
    if on_quit:
        manager.set_quit_callback(on_quit)
    manager.start()
    if not manager.wait_until_ready():
        print("[托盘] 警告: 托盘菜单未在预期时间内就绪")
        logger.warning("Tray menu readiness timed out timeout_seconds=3.0")
    print("[托盘] 托盘系统初始化完成")
    return manager


def cleanup_tray():
    """清理托盘系统"""
    global _tray_manager
    if _tray_manager:
        _tray_manager.stop()
        _tray_manager = None
