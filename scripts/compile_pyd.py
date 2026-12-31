#!/usr/bin/env python3
"""将核心业务模块编译为 PYD，并生成 Nuitka 打包用的 staging 目录。"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_config import CYTHON_MODULES, KEEP_AS_PY, ROOT, STAGING, module_to_source_path, module_to_staging_path


def _ensure_build_deps() -> None:
    try:
        import Cython  # noqa: F401
        import setuptools  # noqa: F401
    except ImportError as exc:
        raise SystemExit(
            "缺少构建依赖，请先执行: uv sync --group build"
        ) from exc


def _find_staging_pyd(py_path: Path) -> Path | None:
    parent = py_path.parent
    stem = py_path.stem
    matches = sorted(parent.glob(f"{stem}*.pyd"), key=lambda p: p.stat().st_mtime, reverse=True)
    return matches[0] if matches else None


def _module_needs_rebuild(module: str) -> bool:
    src = module_to_source_path(module)
    staging_py = module_to_staging_path(module)
    staging_pyd = _find_staging_pyd(staging_py)
    if staging_pyd is None:
        return True
    return src.stat().st_mtime > staging_pyd.stat().st_mtime


def _prepare_staging(force: bool) -> list[str]:
    if force and STAGING.exists():
        shutil.rmtree(STAGING)
    STAGING.mkdir(parents=True, exist_ok=True)

    for rel_path in KEEP_AS_PY:
        src = ROOT / rel_path
        dst = STAGING / rel_path
        dst.parent.mkdir(parents=True, exist_ok=True)
        if force or not dst.exists() or src.stat().st_mtime > dst.stat().st_mtime:
            shutil.copy2(src, dst)

    modules_to_build: list[str] = []
    for module in CYTHON_MODULES:
        src = module_to_source_path(module)
        if not src.exists():
            raise FileNotFoundError(f"模块源文件不存在: {src}")

        if force or _module_needs_rebuild(module):
            dst = module_to_staging_path(module)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            modules_to_build.append(module)

    return modules_to_build


def _write_setup_py(modules: list[str]) -> Path:
    setup_path = STAGING / "_setup_pyd.py"
    ext_lines = []
    for module in modules:
        rel_src = module.replace(".", "/") + ".py"
        ext_lines.append(f'    Extension("{module}", ["{rel_src}"]),')

    # Windows 上 cythonize(nthreads>1) 会 spawn 子进程并重复执行 setup，
    # 导致「Compiling ... because it changed」刷屏甚至卡死；保持单线程最稳。
    setup_path.write_text(
        "\n".join(
            [
                "from setuptools import Extension, setup",
                "from Cython.Build import cythonize",
                "",
                "extensions = [",
                *ext_lines,
                "]",
                "",
                "if __name__ == '__main__':",
                "    setup(",
                '        name="amber-core",',
                "        ext_modules=cythonize(",
                "            extensions,",
                '            compiler_directives={"language_level": "3"},',
                "        ),",
                "    )",
                "",
            ]
        ),
        encoding="utf-8",
    )
    return setup_path


def _compile_extensions(setup_path: Path) -> None:
    print("[PYD] 正在编译核心模块...")
    result = subprocess.run(
        [sys.executable, str(setup_path), "build_ext", "--inplace"],
        cwd=STAGING,
        check=False,
    )
    if result.returncode != 0:
        raise SystemExit(
            "[PYD] 编译失败。Windows 需要安装 Visual Studio Build Tools "
            "(使用 C++ 桌面开发工作负载)。"
        )


def _cleanup_staging(modules: list[str]) -> None:
    removed_py = 0
    removed_c = 0
    for module in modules:
        py_path = module_to_staging_path(module)
        if py_path.exists():
            py_path.unlink()
            removed_py += 1

        c_path = py_path.with_suffix(".c")
        if c_path.exists():
            c_path.unlink()
            removed_c += 1

    setup_path = STAGING / "_setup_pyd.py"
    if setup_path.exists():
        setup_path.unlink()

    build_dir = STAGING / "build"
    if build_dir.exists():
        shutil.rmtree(build_dir)

    pyd_files = list(STAGING.rglob("*.pyd"))
    if modules:
        print(f"[PYD] 本次编译 {len(modules)} 个模块, 移除 {removed_py} 个源 .py, {removed_c} 个 .c 文件")
    print(f"[PYD] staging 共 {len(pyd_files)} 个 PYD")


def main() -> None:
    parser = argparse.ArgumentParser(description="编译核心业务模块为 PYD")
    parser.add_argument(
        "--force",
        action="store_true",
        help="全量重建 staging 并重新编译所有模块",
    )
    args = parser.parse_args()

    _ensure_build_deps()
    print(f"[PYD] 项目根目录: {ROOT}")

    modules_to_build = _prepare_staging(force=args.force)
    if not modules_to_build:
        pyd_count = len(list(STAGING.rglob("*.pyd")))
        print(f"[PYD] 跳过编译（{pyd_count} 个 PYD 已是最新）")
        print(f"[PYD] Staging 目录: {STAGING}")
        return

    print(f"[PYD] 待编译模块 ({len(modules_to_build)}): {', '.join(modules_to_build)}")
    setup_path = _write_setup_py(modules_to_build)
    _compile_extensions(setup_path)
    _cleanup_staging(modules_to_build)
    print(f"[PYD] Staging 目录: {STAGING}")


if __name__ == "__main__":
    main()