#!/usr/bin/env python3
"""将 Nuitka 目录版产物展平到 dist/ 根目录（Amber.exe 直接在 dist 下）。"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SOURCE = ROOT / "build" / "_nuitka_dist" / "main.dist"
LEGACY_SOURCE = ROOT / "dist" / "Amber"
DEFAULT_DEST = ROOT / "dist"


def _remove_path(path: Path) -> None:
    if not path.exists():
        return
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink()


def flatten(source: Path, dest: Path) -> None:
    exe = source / "Amber.exe"
    if not exe.exists():
        raise FileNotFoundError(f"未找到可执行文件: {exe}")

    staging = dest.parent / f".{dest.name}.new"
    backup = dest.parent / f".{dest.name}.old"
    _remove_path(staging)
    _remove_path(backup)

    shutil.move(str(source), str(staging))
    try:
        if dest.exists():
            dest.rename(backup)
        staging.rename(dest)
    except Exception:
        if not dest.exists() and backup.exists():
            backup.rename(dest)
        if staging.exists() and not source.exists():
            source.parent.mkdir(parents=True, exist_ok=True)
            staging.rename(source)
        raise
    else:
        _remove_path(backup)

    if not (dest / "Amber.exe").exists():
        raise RuntimeError(f"展平失败，未生成: {dest / 'Amber.exe'}")

    print(f"[flatten] 输出目录: {dest}")
    print(f"[flatten] 启动程序: {dest / 'Amber.exe'}")


def main() -> int:
    parser = argparse.ArgumentParser(description="展平打包输出到 dist/ 根目录")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--dest", type=Path, default=DEFAULT_DEST)
    args = parser.parse_args()

    source = args.source.resolve()
    dest = args.dest.resolve()

    if not (source / "Amber.exe").exists() and (LEGACY_SOURCE / "Amber.exe").exists():
        source = LEGACY_SOURCE

    try:
        flatten(source, dest)
    except FileNotFoundError as exc:
        print(f"[flatten] 错误: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"[flatten] 错误: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
