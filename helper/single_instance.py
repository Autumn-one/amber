"""单实例控制：新实例启动时终结已运行的 Amber 进程。"""
from __future__ import annotations

import atexit
import ctypes
import json
import os
import shutil
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

_LOCK_FILE = "amber-gui.pid"
_registered_pid = None


def _app_data_dir() -> Path:
    base = Path(os.environ.get("APPDATA", Path.home())) / "Amber"
    base.mkdir(parents=True, exist_ok=True)
    return base


def _lock_path() -> Path:
    return _app_data_dir() / _LOCK_FILE


def _project_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _snapshot_parents_and_exe() -> dict[int, tuple[int, str]]:
    """返回 pid -> (parent_pid, exe_name)"""
    if sys.platform != "win32":
        return {}

    TH32CS_SNAPPROCESS = 0x00000002
    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", wintypes.WCHAR * 260),
        ]

    kernel32 = ctypes.windll.kernel32
    kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
    kernel32.Process32FirstW.restype = wintypes.BOOL
    kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
    kernel32.Process32NextW.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snapshot == INVALID_HANDLE_VALUE:
        return {}

    processes: dict[int, tuple[int, str]] = {}
    entry = PROCESSENTRY32W()
    entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)

    try:
        if not kernel32.Process32FirstW(snapshot, ctypes.byref(entry)):
            return processes
        while True:
            pid = int(entry.th32ProcessID)
            parent = int(entry.th32ParentProcessID)
            exe = entry.szExeFile
            processes[pid] = (parent, exe)
            if not kernel32.Process32NextW(snapshot, ctypes.byref(entry)):
                break
    finally:
        kernel32.CloseHandle(snapshot)

    return processes


def _protected_pids(processes: dict[int, tuple[int, str]]) -> set[int]:
    protected: set[int] = {os.getpid()}
    pid = os.getpid()
    while pid:
        parent = processes.get(pid, (0, ""))[0]
        if not parent or parent in protected:
            break
        protected.add(parent)
        pid = parent
    return protected


def _query_process_image_path(pid: int) -> str:
    if sys.platform != "win32" or pid <= 0:
        return ""
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    kernel32 = ctypes.windll.kernel32
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)
    ]
    kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(32768)
        buffer = ctypes.create_unicode_buffer(size.value)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return buffer.value
        return ""
    finally:
        kernel32.CloseHandle(handle)


def _query_process_details(pid: int) -> dict[str, str]:
    """结构化读取进程路径和命令行；读取失败时返回空字段。"""
    details = {"executable_path": _query_process_image_path(pid), "command_line": ""}
    shell = shutil.which("pwsh") or shutil.which("powershell")
    if not shell:
        return details
    command = (
        "[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new(); "
        f"Get-CimInstance Win32_Process -Filter \"ProcessId = {int(pid)}\" | "
        "Select-Object ExecutablePath,CommandLine | ConvertTo-Json -Compress"
    )
    try:
        result = subprocess.run(
            [shell, "-NoLogo", "-NoProfile", "-Command", command],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if result.returncode == 0 and result.stdout.strip():
            data = json.loads(result.stdout)
            if isinstance(data, dict):
                details["executable_path"] = data.get("ExecutablePath") or details["executable_path"]
                details["command_line"] = data.get("CommandLine") or ""
    except (subprocess.TimeoutExpired, OSError, json.JSONDecodeError, ValueError):
        pass
    return details


def _same_path(left: str | Path, right: str | Path) -> bool:
    try:
        return os.path.normcase(str(Path(left).resolve())) == os.path.normcase(str(Path(right).resolve()))
    except (OSError, ValueError):
        return False


def _current_process_image_path() -> str:
    return _query_process_image_path(os.getpid()) or sys.executable


def _is_expected_amber_process(
    pid: int,
    processes: dict[int, tuple[int, str]],
    details: dict[str, str] | None = None,
) -> bool:
    if pid <= 0 or pid not in processes:
        return False
    details = details or _query_process_details(pid)
    executable_path = details.get("executable_path", "")
    if not executable_path:
        return False

    if getattr(sys, "frozen", False):
        return _same_path(executable_path, _current_process_image_path())

    exe_name = processes[pid][1].lower()
    if exe_name not in ("python.exe", "pythonw.exe"):
        return False
    command_line = details.get("command_line", "")
    if "main.py" not in command_line.lower():
        return False

    project_root = _project_root().resolve()
    executable = Path(executable_path).resolve()
    command_normalized = os.path.normcase(command_line.replace('/', '\\'))
    root_normalized = os.path.normcase(str(project_root))
    return (
        _same_path(executable, _current_process_image_path())
        and (executable.is_relative_to(project_root) or root_normalized in command_normalized)
    )


def _terminate_pid(
    pid: int, protected: set[int], processes: dict[int, tuple[int, str]]
) -> bool:
    if pid <= 0 or pid in protected:
        return False
    # 紧邻 taskkill 再确认一次，缩小 PID 退出并被复用的竞态窗口。
    if not _is_expected_amber_process(pid, processes):
        return False
    try:
        result = subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(pid)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return result.returncode == 0
    except (subprocess.TimeoutExpired, OSError):
        return False


def _find_dev_pids(
    processes: dict[int, tuple[int, str]], protected: set[int]
) -> list[int]:
    return sorted(
        pid for pid, (_, exe) in processes.items()
        if pid not in protected
        and exe.lower() in ("python.exe", "pythonw.exe")
        and _is_expected_amber_process(pid, processes)
    )


def _find_frozen_pids(processes: dict[int, tuple[int, str]], protected: set[int]) -> list[int]:
    return sorted(
        pid for pid, (_, exe) in processes.items()
        if pid not in protected and exe.lower() == "amber.exe"
        and _is_expected_amber_process(pid, processes)
    )


def _find_running_pids(processes: dict[int, tuple[int, str]], protected: set[int]) -> list[int]:
    if getattr(sys, "frozen", False):
        return _find_frozen_pids(processes, protected)
    return _find_dev_pids(processes, protected)


def _read_lock_pid() -> int | None:
    path = _lock_path()
    if not path.exists():
        return None
    try:
        value = path.read_text(encoding="utf-8").strip()
        return int(value) if value.isdigit() else None
    except OSError:
        return None


def _write_lock_pid(pid: int) -> None:
    global _registered_pid
    temp_path = _lock_path().with_suffix(".tmp")
    try:
        temp_path.write_text(str(pid), encoding="utf-8")
        os.replace(temp_path, _lock_path())
        _registered_pid = pid
    except OSError:
        try:
            temp_path.unlink(missing_ok=True)
        except OSError:
            pass


def _clear_lock_pid(pid: int) -> None:
    try:
        path = _lock_path()
        if path.exists() and path.read_text(encoding="utf-8").strip() == str(pid):
            path.unlink()
    except (OSError, UnicodeError):
        pass


def release_single_instance() -> None:
    """os._exit bypasses atexit, so cleanup also releases our own PID."""
    global _registered_pid
    if _registered_pid == os.getpid():
        _clear_lock_pid(_registered_pid)
        _registered_pid = None


def ensure_single_instance() -> bool:
    """终结其他 Amber 实例，并登记当前进程 PID。失败时不阻断启动。"""
    if sys.platform != "win32":
        return False

    try:
        processes = _snapshot_parents_and_exe()
        protected = _protected_pids(processes)
        current_pid = os.getpid()

        targets: list[int] = []
        lock_pid = _read_lock_pid()
        if lock_pid is not None and lock_pid != current_pid and lock_pid not in protected:
            if _is_expected_amber_process(lock_pid, processes):
                # 常见路径：重复 run.bat，锁文件指向仍在运行的上一实例
                targets.append(lock_pid)
            else:
                targets.extend(_find_running_pids(processes, protected))
        elif lock_pid is None:
            targets.extend(_find_running_pids(processes, protected))

        terminated: list[int] = []
        for pid in sorted(set(targets)):
            if pid == current_pid or pid in protected:
                continue
            if _terminate_pid(pid, protected, processes):
                terminated.append(pid)

        if terminated:
            print(f"[主程序] 已关闭上一实例: PID {', '.join(map(str, terminated))}")
            time.sleep(0.15)

        _write_lock_pid(current_pid)
        atexit.register(_clear_lock_pid, current_pid)
        return bool(terminated)
    except Exception as exc:
        print(f"[主程序] 单实例检查失败（将继续启动）: {exc}")
        return False
