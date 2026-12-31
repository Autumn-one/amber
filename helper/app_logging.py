"""Purposeful Amber lifecycle logging on a dedicated writer thread."""
from __future__ import annotations

import atexit
import json
import logging
import logging.handlers
import os
import queue
import re
import sys
import threading
from datetime import datetime
from pathlib import Path
from typing import Optional

_LOGGER_ROOT = "amber"
_state_lock = threading.RLock()
_log_queue: Optional[queue.Queue] = None
_queue_handler: Optional[logging.Handler] = None
_file_handler: Optional[logging.Handler] = None
_listener: Optional[logging.handlers.QueueListener] = None
_log_path: Optional[Path] = None
_original_hooks: Optional[tuple] = None
_atexit_registered = False

_initial_logger = logging.getLogger(_LOGGER_ROOT)
_initial_logger.addHandler(logging.NullHandler())
_initial_logger.setLevel(logging.INFO)
_initial_logger.propagate = False


class _RedactingFilter(logging.Filter):
    _secret = re.compile(
        r"(?i)\b(password|passwd|token|secret|authorization|cookie)\b(\s*[:=]\s*)([^\s,;]+)"
    )
    _url_credentials = re.compile(r"(?i)(https?://)([^/@\s:]+):([^/@\s]+)@")

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        message = self._secret.sub(r"\1\2<redacted>", message)
        message = self._url_credentials.sub(r"\1<redacted>@", message)
        record.msg = message
        record.args = ()
        return True


def get_log_directory() -> Path:
    return Path(os.environ.get("APPDATA", Path.home())) / "Amber" / "logs"


def get_log_path() -> Path:
    return _log_path or (get_log_directory() / "amber.log")


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(f"{_LOGGER_ROOT}.{name}")


def _install_exception_hooks() -> None:
    global _original_hooks
    if _original_hooks is not None:
        return
    _original_hooks = (sys.excepthook, threading.excepthook, sys.unraisablehook)
    previous_sys, previous_thread, previous_unraisable = _original_hooks

    def sys_hook(exc_type, exc_value, exc_traceback):
        get_logger("crash").critical("Unhandled exception", exc_info=(exc_type, exc_value, exc_traceback))
        flush()
        previous_sys(exc_type, exc_value, exc_traceback)

    def thread_hook(args):
        get_logger("crash").critical(
            "Unhandled thread exception in %s", args.thread.name if args.thread else "unknown",
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
        )
        flush()
        previous_thread(args)

    def unraisable_hook(args):
        get_logger("crash").error(
            "Unraisable exception in %r: %s", args.object, args.err_msg or "",
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
        )
        flush()
        previous_unraisable(args)

    sys.excepthook = sys_hook
    threading.excepthook = thread_hook
    sys.unraisablehook = unraisable_hook


def _restore_exception_hooks() -> None:
    global _original_hooks
    if _original_hooks is None:
        return
    sys.excepthook, threading.excepthook, sys.unraisablehook = _original_hooks
    _original_hooks = None


def configure(log_directory: Optional[Path] = None) -> Path:
    global _log_queue, _queue_handler, _file_handler, _listener, _log_path, _atexit_registered
    with _state_lock:
        if _listener is not None:
            return get_log_path()

        directory = Path(log_directory) if log_directory else get_log_directory()
        directory.mkdir(parents=True, exist_ok=True)
        _log_path = directory / "amber.log"
        _log_queue = queue.Queue()
        _queue_handler = logging.handlers.QueueHandler(_log_queue)
        _file_handler = logging.handlers.RotatingFileHandler(
            _log_path, maxBytes=2 * 1024 * 1024, backupCount=4,
            encoding="utf-8", delay=True,
        )
        _file_handler.setFormatter(logging.Formatter(
            "%(asctime)s.%(msecs)03d %(levelname)s [%(threadName)s] %(name)s: %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        ))
        _file_handler.addFilter(_RedactingFilter())

        root_logger = logging.getLogger(_LOGGER_ROOT)
        root_logger.handlers.clear()
        root_logger.addHandler(_queue_handler)
        root_logger.setLevel(logging.INFO)
        root_logger.propagate = False

        _listener = logging.handlers.QueueListener(_log_queue, _file_handler)
        _listener.start()
        if getattr(_listener, "_thread", None):
            _listener._thread.name = "amber-log-writer"
        _install_exception_hooks()
        if not _atexit_registered:
            atexit.register(shutdown)
            _atexit_registered = True
        return _log_path


def flush() -> None:
    with _state_lock:
        if _log_queue is not None:
            _log_queue.join()
        if _file_handler is not None:
            _file_handler.flush()


def shutdown() -> None:
    global _log_queue, _queue_handler, _file_handler, _listener, _log_path
    with _state_lock:
        listener = _listener
        if listener is None:
            return
        get_logger("lifecycle").info("Logging shutdown")
        flush()
        listener.stop()
        if _file_handler is not None:
            _file_handler.flush()
            _file_handler.close()
        root_logger = logging.getLogger(_LOGGER_ROOT)
        if _queue_handler is not None:
            root_logger.removeHandler(_queue_handler)
        root_logger.addHandler(logging.NullHandler())
        root_logger.setLevel(logging.INFO)
        root_logger.propagate = False
        _restore_exception_hooks()
        _listener = None
        _file_handler = None
        _queue_handler = None
        _log_queue = None
        _log_path = None


def read_tail(max_lines: int = 500) -> str:
    max_lines = min(max(int(max_lines), 1), 2000)
    flush()
    path = get_log_path()
    if not path.is_file():
        return ""
    return "\n".join(path.read_text(encoding="utf-8", errors="replace").splitlines()[-max_lines:])


def diagnostics_text() -> str:
    from . import build_info

    info = build_info.get_app_info()
    return "\n".join([
        "Amber diagnostics",
        f"Generated: {datetime.now().isoformat(timespec='seconds')}",
        "",
        "Build:",
        json.dumps(info, ensure_ascii=False, indent=2),
        "",
        "Application log:",
        read_tail(1000) or "(empty)",
        "",
    ])
