"""从 PYD 源文件中收集打包器需要显式声明的依赖（Nuitka --include-*）。"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

from build_config import CYTHON_MODULES, KEEP_AS_PY, ROOT, module_to_source_path

# 标准库中需要显式打入包的 C 扩展模块
STDLIB_EXPLICIT = {
    "sqlite3",
    "_sqlite3",
    "difflib",
}

# 收集到左列模块时，额外补充的二进制/子模块
STDLIB_EXPLICIT_EXTRAS = {
    "sqlite3": ["_sqlite3"],
}

# 第三方依赖的传递依赖（源文件里未直接 import）
IGNORE_TOP_LEVEL = {
    "helper",
}

TRANSITIVE_IMPORTS = {
    "requests": ["urllib3", "certifi", "charset_normalizer", "idna"],
    "defusedxml": ["defusedxml.ElementTree", "defusedxml.common"],
    "webdav3": ["webdav3.client", "webdav3.exceptions", "lxml", "lxml.etree", "dateutil"],
    "git": ["gitdb", "smmap"],
    "PIL": ["PIL.Image"],
    "pystray": [],
    "yaml": [],
    "keyboard": [],
    "bottle": ["proxy_tools"],
}


def _extract_top_level_imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            top = node.module.split(".")[0]
            if top not in IGNORE_TOP_LEVEL:
                names.add(top)
    return names


def collect_source_imports() -> set[str]:
    stdlib = sys.stdlib_module_names
    found: set[str] = set()

    scan_files = [module_to_source_path(module) for module in CYTHON_MODULES]
    scan_files.extend(
        ROOT / rel for rel in KEEP_AS_PY if rel.endswith(".py") and rel != "main.py"
    )

    for path in scan_files:
        if not path.exists():
            continue
        for name in _extract_top_level_imports(path):
            if name not in stdlib or name in STDLIB_EXPLICIT:
                found.add(name)

    for dep in list(found):
        found.update(TRANSITIVE_IMPORTS.get(dep, ()))
        found.update(STDLIB_EXPLICIT_EXTRAS.get(dep, ()))

    return found


def get_pyd_hidden_imports() -> list[str]:
    return sorted(collect_source_imports())
