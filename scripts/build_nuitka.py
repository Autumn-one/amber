#!/usr/bin/env python3
"""Nuitka standalone 目录版打包（替代原 PyInstaller amber.spec）。

输出到 build/_nuitka_dist/main.dist/，flatten_dist.py 展平到 dist/。
staging 中的 Cython 产物（.pyd）内部 import 对 Nuitka 静态分析不可见，
用 --include-module/--include-package 显式声明（等价旧 hiddenimports）。
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_config import CYTHON_MODULES, KEEP_AS_PY, ROOT, STAGING
from collect_pyd_imports import collect_source_imports
from generate_build_metadata import numeric_version

APP_NAME = "Amber"
GENERATED = ROOT / "build" / "generated"
FRONTEND_DIST = ROOT / "frontend" / "dist"
BUILD_INFO = GENERATED / "build-info.json"
APP_ICON = ROOT / "assets" / "amber.ico"
APP_MARK = ROOT / "assets" / "amber-mark.png"
OUTPUT_DIR = ROOT / "build" / "_nuitka_dist"
ENTRY = STAGING / "main.py"
DIST_DIR = OUTPUT_DIR / "main.dist"

# webview 平台层由 guilib 运行时动态选择，静态分析不可见，显式编译 winforms/edgechromium
BASE_INCLUDE_MODULES = [
    "clr",
    "webview.platforms.winforms",
    "webview.platforms.edgechromium",
]

# 需要整包带入的第三方包（包内存在动态/惰性 import，仅 include 单个模块不够）
BASE_INCLUDE_PACKAGES = [
    "pythonnet",
    "clr_loader",
]

NOFOLLOW_IMPORTS = [
    "PyQt5",
    "PyQt6",
    "PySide2",
    "PySide6",
    "qtpy",
    "gtk",
    "gi",
    "cefpython3",
    "tkinter",
    "matplotlib",
    "numpy",
    "scipy",
    "pandas",
    "pytest",
    "IPython",
    # lxml/smmap 的可选导入会把构建工具链误打进产物
    "cython",
    "Cython",
    "setuptools",
]


def _package_dir(name: str) -> Path:
    spec = _find_spec(name)
    if spec is None:
        raise SystemExit(f"未找到依赖包: {name}")
    locations = spec.submodule_search_locations
    if locations:
        return Path(locations[0])
    return Path(spec.origin).parent


def _find_spec(name: str):
    try:
        return importlib.util.find_spec(name)
    except (ImportError, AttributeError, ValueError):
        return None


def _is_package(name: str) -> bool:
    spec = _find_spec(name)
    return bool(spec and spec.submodule_search_locations)


def _keep_as_py_modules() -> list[str]:
    modules = []
    for rel in KEEP_AS_PY:
        if rel == "main.py" or not rel.endswith(".py"):
            continue
        name = rel[:-3].replace("/", ".")
        if name.endswith(".__init__"):
            name = name[: -len(".__init__")]
        modules.append(name)
    return modules


def _split_hidden_imports() -> tuple[list[str], list[str]]:
    """PYD 内的第三方 import 对 Nuitka 不可见：包用 --include-package，模块用 --include-module。"""
    modules: set[str] = set()
    packages: set[str] = set()
    for name in collect_source_imports():
        top = name.split(".", 1)[0]
        if _find_spec(name) is None:
            continue  # pythonnet 的 System.* 等虚拟命名空间，运行时由 clr 的 meta-path hook 解析
        if _is_package(top):
            packages.add(top)
        else:
            modules.add(name)
    return sorted(modules), sorted(packages)


def build_command() -> list[str]:
    if not ENTRY.exists():
        raise SystemExit("未找到 build/staging，请先运行 scripts/compile_pyd.py")
    if not FRONTEND_DIST.exists():
        raise SystemExit("未找到 frontend/dist，请先构建前端")
    for required in (BUILD_INFO, APP_ICON, APP_MARK):
        if not required.is_file():
            raise SystemExit(f"未找到构建资源: {required}")

    identity = json.loads(BUILD_INFO.read_text(encoding="utf-8"))
    numeric = ".".join(str(part) for part in numeric_version(str(identity["version"])))

    hidden_modules, hidden_packages = _split_hidden_imports()
    include_modules = sorted(set(BASE_INCLUDE_MODULES + CYTHON_MODULES + _keep_as_py_modules() + hidden_modules))
    include_packages = sorted(set(BASE_INCLUDE_PACKAGES + hidden_packages))

    webview_dir = _package_dir("webview")
    pythonnet_dir = _package_dir("pythonnet")
    clr_loader_dir = _package_dir("clr_loader")
    certifi_pem = _package_dir("certifi") / "cacert.pem"

    args = [
        "-m", "nuitka",
        "--standalone",
        f"--output-dir={OUTPUT_DIR}",
        f"--output-filename={APP_NAME}.exe",
        "--remove-output",
        "--assume-yes-for-downloads",
        "--windows-console-mode=disable",
        f"--windows-icon-from-ico={APP_ICON}",
        f"--company-name={APP_NAME}",
        f"--product-name={APP_NAME}",
        "--file-description=Amber text expansion manager",
        f"--file-version={numeric}",
        f"--product-version={numeric}",
        f"--jobs={os.cpu_count() or 4}",
        f"--include-data-dir={FRONTEND_DIST}=frontend/dist",
        f"--include-data-files={BUILD_INFO}=build-info.json",
        f"--include-data-files={APP_MARK}=assets/amber-mark.png",
        # pywebview/pythonnet 的非代码资源（WebView2 interop、.NET loader、JS 注入脚本）
        f"--include-data-dir={webview_dir / 'lib'}=webview/lib",
        f"--include-data-dir={webview_dir / 'js'}=webview/js",
        f"--include-data-dir={pythonnet_dir / 'runtime'}=pythonnet/runtime",
        f"--include-data-dir={clr_loader_dir / 'ffi'}=clr_loader/ffi",
    ]
    if certifi_pem.is_file():
        args.append(f"--include-data-files={certifi_pem}=certifi/cacert.pem")
    args += [f"--include-module={name}" for name in include_modules]
    args += [f"--include-package={name}" for name in include_packages]
    args += [f"--nofollow-import-to={name}" for name in NOFOLLOW_IMPORTS]
    args.append(str(ENTRY))
    return args


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--print-args", action="store_true", help="仅打印 Nuitka 参数，不执行")
    args = parser.parse_args()

    command = [sys.executable, *build_command()]
    if args.print_args:
        print("\n".join(command[1:]))
        return 0

    print("[nuitka] 输出目录:", DIST_DIR)
    result = subprocess.run(command, cwd=ROOT)
    if result.returncode != 0:
        return result.returncode
    if not (DIST_DIR / f"{APP_NAME}.exe").is_file():
        print(f"[nuitka] 错误: 未生成 {DIST_DIR / (APP_NAME + '.exe')}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
