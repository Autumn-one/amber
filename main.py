import sys
import os
from http.client import HTTPConnection

# Nuitka standalone 兼容：对齐 PyInstaller 语义。
# Nuitka 不设置 sys.frozen，且 sys.executable 指向 dist 内不存在的 python.exe；
# helper/ 与 webview 内的 frozen/_MEIPASS 分支都依赖这里先行修正。
if "__compiled__" in dir():
    sys.frozen = True
    sys.executable = os.path.abspath(sys.argv[0])
if getattr(sys, "frozen", False) and not hasattr(sys, "_MEIPASS"):
    sys._MEIPASS = os.path.dirname(sys.executable)

# Windows 中文控制台乱码修复（针对中文 Windows 用户，cmd/PowerShell 默认 GBK/cp936）
# 确保 print() 中的中文（如 "[主程序] ..."）正常显示
# 注意：当直接运行 python main.py（不经 .bat）或打包 exe 启动时特别重要
def _configure_windows_console():
    if sys.platform != "win32":
        return
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass  # 旧版 Python 或受限环境回退
    try:
        ctypes.windll.kernel32.SetConsoleOutputCP(65001)
        ctypes.windll.kernel32.SetConsoleCP(65001)
    except (AttributeError, OSError):
        pass

import webview
import atexit
import threading
import ctypes
import time
from datetime import datetime
from pathlib import Path
from Api import Api
from helper import app_logging, announcement, build_info, telemetry, updater, webview2
from helper import hotkey
from helper import tray
from helper import store
from helper import system
from helper import auto_sync
from helper import auto_backup
from helper import sync_events, single_instance

logger = app_logging.get_logger("main")


# 全局窗口引用
main_window = None
quick_add_window = None
update_window = None

# 窗口状态保存延时器
_save_state_timer = None

# 原生窗口关闭与显式退出共享 _quitting；后者另设所有权防止并发清理。
_quitting = False
_quit_started = False
_quit_lock = threading.Lock()
_cleanup_done = False
_cleanup_lock = threading.Lock()
_exit_reason = "normal"
_native_form_closing_handler = None
_update_window_requested = False
_main_services_started = False
_main_services_lock = threading.Lock()

_EXIT_REASON_PRIORITY = {
    "normal": 0,
    "user_exit": 10,
    "window_close": 10,
    "app_update": 20,
    "runtime_error": 30,
    "task_manager": 40,
    "system_shutdown": 50,
}


def _app_base_dir() -> Path:
    """开发模式用源码目录，打包后用 _MEIPASS（见文件顶部 Nuitka 兼容层）。"""
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent


def _resolve_frontend_url():
    """dev server 在跑就用它，否则用 dist 静态文件。"""
    base_dir = _app_base_dir()
    dist_dir = base_dir / "frontend" / "dist"
    index_html = dist_dir / "index.html"
    prefer_dev = os.environ.get("AMBER_DEV", "").strip().lower() in ("1", "true", "yes")

    if not prefer_dev and index_html.exists():
        print(f"[主程序] 使用本地构建文件: {dist_dir}")
        return index_html.as_uri()

    dev_url = "http://127.0.0.1:5173"
    if _vite_dev_server_available():
        print("[主程序] 检测到前端 dev server，使用开发模式")
        return dev_url

    if index_html.exists():
        print(f"[主程序] 使用本地构建文件: {dist_dir}")
        return index_html.as_uri()

    print("[主程序] 警告: 未找到前端资源，尝试构建...")
    frontend_dir = base_dir / "frontend"
    if (frontend_dir / "package.json").exists():
        import subprocess
        for cmd in ["pnpm", "npm"]:
            try:
                subprocess.run(
                    [cmd, "run", "build"],
                    cwd=str(frontend_dir),
                    check=True,
                    timeout=120,
                )
                if index_html.exists():
                    print("[主程序] 构建成功")
                    return index_html.as_uri()
            except (subprocess.CalledProcessError, FileNotFoundError, subprocess.TimeoutExpired):
                continue

    raise RuntimeError("无法加载前端。请先 'cd frontend && pnpm build' 或 'pnpm dev'。")


def _vite_dev_server_available() -> bool:
    connection = HTTPConnection("127.0.0.1", 5173, timeout=0.2)
    try:
        connection.request("GET", "/")
        response = connection.getresponse()
        body = response.read(8192)
        return response.status == 200 and b"/@vite/client" in body
    except (OSError, TimeoutError):
        return False
    finally:
        connection.close()


class ExtendedApi(Api):
    def close_quick_add_window(self):
        if quick_add_window:
            quick_add_window.hide()
        hotkey.get_hotkey_manager().set_quick_add_visible(False)
        return {"success": True}

    def minimize_to_tray(self):
        if main_window:
            main_window.hide()
        hotkey.get_hotkey_manager().set_main_visible(False)
        return {"success": True}

    def show_main_window_for_notification(self):
        """Show the main window before displaying an update or release message."""
        try:
            if not main_window:
                return {"success": False, "error": "主窗口未就绪"}
            main_window.restore()
            webview2.center_window_on_primary_screen(
                main_window, "main", "release-notification"
            )
            main_window.show()
            hotkey.get_hotkey_manager().set_main_visible(True)
            webview2.schedule_render_surface_repair(
                main_window, "main", "release-notification"
            )
            return {"success": True}
        except Exception as error:
            logger.exception("Failed to show main window for release notification")
            return {"success": False, "error": str(error)}

    def show_app_update_window(self):
        """Bring the dedicated update status window to the foreground."""
        global _update_window_requested
        started = time.monotonic()
        try:
            if not update_window:
                return {"success": False, "error": "更新窗口未就绪"}
            _update_window_requested = True
            logger.info("Update status window show started")
            update_window.restore()
            webview2.center_window_on_primary_screen(
                update_window, "update", "app-update"
            )
            update_window.show()
            webview2.schedule_render_surface_repair(
                update_window, "update", "app-update"
            )
            logger.info(
                "Update status window show completed elapsed=%.2fs",
                time.monotonic() - started,
            )
            return {"success": True}
        except Exception as error:
            logger.exception("Failed to show app update window")
            return {"success": False, "error": str(error)}

    def install_app_update(self):
        """Launch the verified installer, then leave its installed Amber process."""
        global _quitting, _exit_reason
        with _quit_lock:
            if _quit_started or _quitting:
                return {"success": False, "error": "Amber 正在退出"}
            previous_exit_reason = _exit_reason
            _quitting = True
            _set_exit_reason("app_update")
        ok, message = updater.launch_installer()
        if not ok:
            with _quit_lock:
                if not _quit_started:
                    _quitting = False
                    if _exit_reason == "app_update":
                        _exit_reason = previous_exit_reason
            return {"success": False, "error": message}
        timer = threading.Timer(
            0.8,
            quit_app,
            args=("app_update",),
            kwargs={"force_process_exit": True},
        )
        timer.daemon = True
        timer.start()
        return {"success": True, "message": message}

    def select_file_dialog(self, file_kind: str = 'triggers'):
        """打开文件选择对话框（导入用）"""
        try:
            if main_window:
                result = main_window.create_file_dialog(
                    webview.OPEN_DIALOG,
                    file_types=(('备份文件 (*.zip)',) if file_kind == 'backup' else
                                ('YAML Files (*.yml;*.yaml)', 'JSON Files (*.json)', 'All Files (*.*)')),
                )
                if result and len(result) > 0:
                    return str(result[0])
            return None
        except Exception as e:
            print(f"[文件对话框] 失败: {e}")
            return None

    def save_file_dialog(self, filename: str = ''):
        """打开保存文件对话框（导出用）"""
        try:
            if main_window:
                result = main_window.create_file_dialog(
                    webview.SAVE_DIALOG,
                    save_filename=filename,
                    file_types=('YAML Files (*.yml)', 'JSON Files (*.json)', 'All Files (*.*)'),
                )
                if result:
                    return str(result) if isinstance(result, str) else str(result[0]) if result else None
            return None
        except Exception as e:
            print(f"[保存对话框] 失败: {e}")
            return None

    def open_devtools(self):
        """按需打开开发者工具（必须在 WinForms UI 线程调用）"""
        if getattr(sys, 'frozen', False):
            return {'success': False, 'error': '发布版不提供开发者工具'}
        try:
            if not main_window or not main_window.native:
                return {'success': False, 'error': '窗口未就绪'}
            browser = getattr(main_window.native, 'browser', None)
            if not browser:
                return {'success': False, 'error': '浏览器未初始化'}
            webview_ctrl = getattr(browser, 'webview', None)
            if not webview_ctrl:
                return {'success': False, 'error': 'WebView2 未就绪'}

            state = {'ok': False, 'error': None}

            def _open():
                try:
                    core = webview_ctrl.CoreWebView2
                    if core is None:
                        state['error'] = 'WebView2 未就绪'
                        return
                    core.OpenDevToolsWindow()
                    state['ok'] = True
                except Exception as e:
                    state['error'] = str(e)

            from System import Func, Type
            if webview_ctrl.InvokeRequired:
                webview_ctrl.Invoke(Func[Type](_open))
            else:
                _open()

            if state['ok']:
                return {'success': True}
            return {'success': False, 'error': state['error'] or '打开失败'}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def save_export_file(self, data: dict) -> dict:
        """导出触发词并保存到用户选择的路径"""
        try:
            content = data.get('content', '')
            filename = data.get('filename', 'export.json')
            # 弹出保存对话框
            save_path = self.save_file_dialog(filename)
            if not save_path:
                return {'success': False, 'error': '已取消'}
            with open(save_path, 'w', encoding='utf-8') as f:
                f.write(content)
            return {'success': True, 'message': f'已保存到 {save_path}'}
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def export_app_diagnostics(self) -> dict:
        """Export build identity and redacted application logs."""
        try:
            filename = f"Amber-diagnostics-{datetime.now():%Y%m%d-%H%M%S}.txt"
            save_path = self.save_file_dialog(filename)
            if not save_path:
                return {"success": False, "error": "已取消"}
            Path(save_path).write_text(app_logging.diagnostics_text(), encoding="utf-8")
            logger.info("Diagnostics exported to %s", save_path)
            return {"success": True, "message": f"诊断信息已保存到 {save_path}"}
        except Exception as error:
            logger.exception("Diagnostics export failed")
            return {"success": False, "error": str(error)}


def _get_screen_size():
    try:
        user32 = ctypes.windll.user32
        return user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    except Exception:
        return 1920, 1080


def save_window_state_debounced():
    global _save_state_timer
    if _save_state_timer:
        _save_state_timer.cancel()

    def do_save():
        if main_window:
            try:
                s = {
                    "x": main_window.x, "y": main_window.y,
                    "width": main_window.width, "height": main_window.height,
                    "maximized": False,
                }
                store.save_window_state(s)
            except Exception as e:
                print(f"[窗口] 保存状态失败: {e}")

    _save_state_timer = threading.Timer(1.0, do_save)
    _save_state_timer.daemon = True
    _save_state_timer.start()


def on_window_resized(width, height):
    save_window_state_debounced()


def on_window_moved(x, y):
    save_window_state_debounced()


def _set_exit_reason(reason: str) -> None:
    global _exit_reason
    if _EXIT_REASON_PRIORITY.get(reason, 0) >= _EXIT_REASON_PRIORITY.get(_exit_reason, 0):
        _exit_reason = reason


def _hide_windows_for_exit() -> None:
    for window_name, window in (
        ("main", main_window),
        ("quick-add", quick_add_window),
        ("update", update_window),
    ):
        if window is None:
            continue
        try:
            window.hide()
        except Exception:
            logger.exception("Failed to hide window during exit window=%s", window_name)


def quit_app(exit_reason: str = "user_exit", *, force_process_exit: bool = False):
    global _quitting, _quit_started
    _set_exit_reason(exit_reason)
    with _quit_lock:
        if _quit_started or (_quitting and not force_process_exit):
            return
        _quit_started = True
        _quitting = True
    print("[主程序] 正在退出...")
    logger.info("Quit requested")

    try:
        _hide_windows_for_exit()
        cleanup()
    except Exception:
        logger.exception('Exit cleanup failed')
    finally:
        os._exit(0)


def on_started():
    """webview.start() 后的回调 — 所有窗口已创建完毕"""
    # 立即隐藏 quick_add 窗口（解决 hidden=True 不生效的问题）
    if quick_add_window:
        try:
            quick_add_window.hide()
            print("[主程序] quick_add 窗口已隐藏")
            logger.info("Quick-add window hidden after startup")
        except Exception as e:
            print(f"[主程序] 隐藏 quick_add 失败: {e}")
            logger.exception("Failed to hide quick-add window")

    if update_window and not _update_window_requested:
        try:
            update_window.hide()
            print("[主程序] 更新状态窗口已隐藏")
            logger.info("Update status window hidden after startup")
        except Exception as e:
            print(f"[主程序] 隐藏更新状态窗口失败: {e}")
            logger.exception("Failed to hide update status window")

    if main_window and not store.get_show_on_startup():
        try:
            main_window.hide()
            print("[主程序] 已按设置隐藏主窗口")
            logger.info("Main window hidden by startup setting")
        except Exception as e:
            print(f"[主程序] 隐藏主窗口失败: {e}")
            logger.exception("Failed to apply startup visibility")


def _notify_update_ready():
    """Wake the main frontend after a background package passes verification."""
    if not main_window:
        return
    try:
        main_window.evaluate_js(
            "window.dispatchEvent(new CustomEvent('amber:update-ready'))"
        )
        logger.info("Update ready event dispatched to main window")
    except Exception:
        logger.exception("Failed to dispatch update ready event")


def _notify_update_available():
    """Wake the main frontend as soon as a newer version is identified."""
    if not main_window:
        return
    try:
        main_window.evaluate_js(
            "window.dispatchEvent(new CustomEvent('amber:update-available'))"
        )
        logger.info("Update available event dispatched to main window")
    except Exception:
        logger.exception("Failed to dispatch update available event")


def _notify_announcement_changed():
    """Wake the main frontend when a newer announcement arrives."""
    if not main_window:
        return
    try:
        main_window.evaluate_js(
            "window.dispatchEvent(new CustomEvent('amber:announcement-changed'))"
        )
        logger.info("Announcement changed event dispatched to main window")
    except Exception:
        logger.exception("Failed to dispatch announcement changed event")


def on_main_loaded():
    global _main_services_started
    print("[主程序] 主窗口加载完成")
    logger.info("Main window loaded")
    with _main_services_lock:
        if _main_services_started:
            return
        _main_services_started = True
    if main_window:
        webview2.center_window_on_primary_screen(
            main_window, "main", "startup"
        )
    _bind_native_form_closing_handler()
    try:
        manager = hotkey.init_hotkeys(main_window, quick_add_window)
        manager.set_main_visible(store.get_show_on_startup())
        manager.set_quick_add_visible(False)
        registration_errors = manager.get_registration_errors()
        if registration_errors:
            failed_details = "; ".join(
                f"{action}: {error}"
                for action, error in registration_errors.items()
            )
            print(f"[主程序] 热键系统部分初始化完成，注册失败: {failed_details}")
            logger.warning(
                "Hotkey system initialized with registration failures: %s",
                failed_details,
            )
        else:
            print("[主程序] 热键系统初始化完成")
            logger.info("Hotkey system initialized")
    except Exception as e:
        print(f"[主程序] 热键初始化失败: {e}")
        logger.exception("Hotkey initialization failed")

    try:
        tray.init_tray(main_window, quick_add_window, on_quit=quit_app)
        print("[主程序] 托盘系统初始化完成")
        logger.info("Tray system initialized")
    except Exception as e:
        print(f"[主程序] 托盘初始化失败: {e}")
        logger.exception("Tray initialization failed")

    try:
        from helper import dependencies
        sync_dependencies = dependencies.check_all_dependencies()
        logger.info(
            "Cloud sync dependencies git=%s webdav=%s",
            sync_dependencies.get("gitpython", False),
            sync_dependencies.get("webdavclient3", False),
        )
    except Exception:
        logger.exception("Cloud sync dependency check failed")

    try:
        auto_sync.start()
    except Exception as e:
        print(f"[主程序] 自动同步启动失败: {e}")
        logger.exception("Auto-sync startup failed")

    try:
        auto_backup.start()
    except Exception as e:
        print(f"[主程序] 自动备份启动失败: {e}")
        logger.exception("Auto-backup startup failed")

    try:
        updater.set_available_callback(_notify_update_available)
        updater.set_ready_callback(_notify_update_ready)
        updater.start()
    except Exception:
        logger.exception("Updater startup failed")

    try:
        announcement.set_change_callback(_notify_announcement_changed)
        announcement.start()
    except Exception:
        logger.exception("Announcement poller startup failed")

    # Amber 启动时自动启动 espanso（仅一次）
    try:
        from helper import installer
        if installer.is_espanso_installed() and not installer.is_espanso_running():
            print("[主程序] 检测到核心服务未运行，正在启动...")
            logger.info("Espanso is installed but not running; starting it")
            import threading
            threading.Thread(target=installer.ensure_running, daemon=True).start()
    except Exception as e:
        print(f"[主程序] 核心服务启动失败: {e}")
        logger.exception("Espanso startup check failed")


def _save_window_state_now():
    """窗口状态保存（已禁用，每次启动居中）"""
    pass


def _get_close_action() -> str:
    action = store.get_app_setting("close_action", "minimize_to_tray")
    return action if action in ("minimize_to_tray", "exit") else "minimize_to_tray"


def _on_native_form_closing(_sender, args) -> None:
    """Capture WinForms close reasons that pywebview does not expose."""
    global _quitting
    close_reason = str(getattr(args, "CloseReason", "")).rsplit(".", 1)[-1]
    exit_reason = {
        "WindowsShutDown": "system_shutdown",
        "TaskManagerClosing": "task_manager",
    }.get(close_reason)
    if not exit_reason:
        return

    _set_exit_reason(exit_reason)
    _quitting = True
    try:
        args.Cancel = False
    except Exception:
        pass
    logger.info("Native process close requested reason=%s", close_reason)
    try:
        telemetry.stop(exit_reason)
    except Exception:
        logger.exception("Telemetry shutdown recording failed")


def _bind_native_form_closing_handler() -> None:
    global _native_form_closing_handler
    if sys.platform != "win32" or _native_form_closing_handler is not None:
        return
    native = getattr(main_window, "native", None) if main_window else None
    if native is None or not hasattr(native, "FormClosing"):
        logger.warning("Native shutdown handler unavailable")
        return
    try:
        _native_form_closing_handler = _on_native_form_closing
        native.FormClosing += _native_form_closing_handler
        logger.info("Native shutdown handler registered")
    except Exception:
        _native_form_closing_handler = None
        logger.exception("Native shutdown handler registration failed")


def on_main_closing():
    # 真正退出时允许窗口关闭
    if _quitting:
        return True

    if _get_close_action() == "exit":
        # Let the native FormClosing handler publish Windows shutdown/task-manager
        # reasons before the ordinary window-close path exits the process.
        timer = threading.Timer(0.05, quit_app, args=("window_close",))
        timer.daemon = True
        timer.start()
        return False

    if main_window:
        main_window.hide()
    # 同步热键管理器的可见状态
    try:
        hotkey.get_hotkey_manager().set_main_visible(False)
    except Exception:
        pass
    return False


def on_quick_add_closing():
    # 真正退出时允许窗口关闭
    if _quitting:
        return True
    if quick_add_window:
        quick_add_window.hide()
    try:
        hotkey.get_hotkey_manager().set_quick_add_visible(False)
    except Exception:
        pass
    return False


def on_update_closing():
    global _update_window_requested
    if _quitting:
        return True
    if update_window:
        update_window.hide()
    _update_window_requested = False
    logger.info("Update status window hidden by user close")
    return False


def _stop_engine_on_exit() -> None:
    try:
        stop_on_exit = store.load_config().get("app_settings", {}).get(
            "stop_engine_on_exit", True,
        )
        if not stop_on_exit:
            return
        stopped, message = system.stop_espanso()
        if not stopped:
            print(f"[主程序] 停止 Espanso 失败: {message}")
            logger.warning("Espanso stop failed: %s", message)
    except Exception as error:
        print(f"[主程序] 停止 Espanso 异常: {error}")
        logger.exception("Espanso stop raised an exception")


def cleanup():
    global _cleanup_done
    with _cleanup_lock:
        if _cleanup_done:
            return
        _cleanup_done = True
    try:
        _cleanup_services()
    finally:
        single_instance.release_single_instance()


def _cleanup_services():
    global _save_state_timer
    logger.info("Application cleanup started")
    for window in (main_window, quick_add_window, update_window):
        if window is not None:
            webview2.stop_process_recovery(window)
    _stop_engine_on_exit()
    if _save_state_timer:
        _save_state_timer.cancel()
        _save_state_timer = None
    try:
        telemetry.stop(_exit_reason)
    except Exception:
        logger.exception("Telemetry cleanup failed")
    hotkey.cleanup_hotkeys()
    tray.cleanup_tray()
    webview2.cancel_render_surface_repairs()
    updater.set_available_callback(None)
    updater.set_ready_callback(None)
    updater.stop()
    announcement.set_change_callback(None)
    announcement.stop()
    auto_sync.stop()
    auto_backup.stop()
    sync_events.cleanup()
    logger.info("Application cleanup completed")
    app_logging.shutdown()


def _create_windows(frontend_url: str):
    global main_window, quick_add_window, update_window
    quick_add_url = (
        f"{frontend_url}/#/quick-add" if frontend_url.startswith("http")
        else f"{frontend_url}#/quick-add"
    )
    update_url = (
        f"{frontend_url}/#/update" if frontend_url.startswith("http")
        else f"{frontend_url}#/update"
    )
    shared_api = ExtendedApi()
    test_positions = [webview2.initial_test_window_options(width, height)
                      for width, height in ((1100, 750), (500, 600), (520, 380))]

    main_window = webview.create_window(
        title="Amber",
        url=frontend_url,
        js_api=shared_api,
        min_size=(800, 600),
        width=1100,
        height=750,
        **test_positions[0],
    )
    quick_add_window = webview.create_window(
        "快速添加触发词",
        quick_add_url,
        js_api=shared_api,
        width=500,
        height=600,
        **test_positions[1],
        resizable=False,
        on_top=False,
        frameless=False,
    )
    update_window = webview.create_window(
        "Amber 更新",
        update_url,
        js_api=shared_api,
        width=520,
        height=380,
        **test_positions[2],
        min_size=(520, 380),
        resizable=False,
        on_top=False,
        frameless=False,
    )

    webview2.bind_render_surface_guard(main_window, "main")
    webview2.bind_render_surface_guard(quick_add_window, "quick-add")
    webview2.bind_render_surface_guard(update_window, "update")
    webview2.bind_process_recovery_guard(main_window, "main")
    webview2.bind_process_recovery_guard(quick_add_window, "quick-add")
    webview2.bind_process_recovery_guard(update_window, "update")
    main_window.events.loaded += on_main_loaded
    main_window.events.closing += on_main_closing
    quick_add_window.events.closing += on_quick_add_closing
    update_window.events.closing += on_update_closing
    return main_window, quick_add_window, shared_api


def run():
    global _cleanup_done, _quitting, _quit_started, _exit_reason
    global _native_form_closing_handler
    global _update_window_requested
    global _main_services_started
    _cleanup_done = False
    _quitting = False
    _quit_started = False
    _exit_reason = "normal"
    _native_form_closing_handler = None
    _update_window_requested = False
    _main_services_started = False
    _configure_windows_console()
    log_path = app_logging.configure()
    info = build_info.get_app_info()
    logger.info(
        "Starting Amber build=%s frozen=%s platform=%s architecture=%s log=%s",
        info.get("build_id"), info.get("frozen"), info.get("os"), info.get("architecture"), log_path,
    )
    if sys.platform == "win32":
        webview2_version = webview2.get_version()
        if not webview2_version:
            message = (
                "Amber 需要 Microsoft Edge WebView2 Runtime。\n\n"
                "请重新运行 Amber 安装程序，或从 Microsoft 官网安装 WebView2 Runtime。"
            )
            logger.error("WebView2 Runtime is not installed")
            ctypes.windll.user32.MessageBoxW(None, message, "Amber 无法启动", 0x10)
            app_logging.shutdown()
            raise SystemExit(1)
        logger.info("WebView2 Runtime detected: %s", webview2_version)
    if sys.platform == "win32":
        replaced_previous = single_instance.ensure_single_instance()
    else:
        replaced_previous = False

    try:
        telemetry.start(
            str(info.get("version", "unknown")),
            replaced_previous=replaced_previous,
            release_info=info,
        )
    except Exception:
        logger.exception("Telemetry startup failed")
    atexit.register(cleanup)

    frontend_url = _resolve_frontend_url()
    logger.info("Frontend selected: %s", frontend_url)
    print("[主程序] 启动窗口: 1100x750 居中")
    _create_windows(frontend_url)
    is_dev = not getattr(sys, "frozen", False)
    webview.settings['OPEN_DEVTOOLS_IN_DEBUG'] = False
    try:
        webview.start(func=on_started, debug=is_dev)
    except BaseException:
        _set_exit_reason("runtime_error")
        logger.exception("Webview main loop failed")
        app_logging.flush()
        raise
    finally:
        cleanup()


if __name__ == "__main__":
    run()
