"""Generate third-party package inventory and bundled license texts."""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT = ROOT / "build" / "generated" / "THIRD_PARTY_NOTICES.txt"
BLOCKED_FRONTEND_LICENSES = {"", "none", "unknown", "unlicensed"}
LICENSE_NAMES = ("LICENSE*", "COPYING*", "NOTICE*")


def _homepage(metadata: importlib.metadata.PackageMetadata) -> str:
    for value in metadata.get_all("Project-URL") or []:
        label, separator, url = value.partition(",")
        if separator and label.strip().casefold() in {"homepage", "repository", "source"}:
            return url.strip()
    return str(metadata.get("Home-page", "")).strip()


def _license_name(metadata: importlib.metadata.PackageMetadata, has_text: bool) -> str:
    expression = str(metadata.get("License-Expression", "")).strip()
    if expression:
        return expression
    raw = str(metadata.get("License", "")).strip()
    if raw and "\n" not in raw and len(raw) <= 120:
        return raw
    classifiers = [
        value.removeprefix("License :: ")
        for value in metadata.get_all("Classifier") or []
        if value.startswith("License :: ")
    ]
    return "; ".join(classifiers) or ("See bundled license text" if has_text else "UNDECLARED")


def _read_license_files(root: Path) -> list[str]:
    paths = []
    for pattern in LICENSE_NAMES:
        paths.extend(path for path in root.rglob(pattern) if path.is_file())
    texts = []
    for path in sorted(set(paths), key=lambda item: str(item).casefold()):
        if path.stat().st_size > 512 * 1024:
            continue
        text = path.read_text(encoding="utf-8", errors="replace").strip()
        if text:
            texts.append(text)
    return texts


def python_packages() -> tuple[list[dict[str, str]], list[tuple[str, str]]]:
    inventory = []
    license_texts = []
    for distribution in sorted(
        importlib.metadata.distributions(),
        key=lambda item: str(item.metadata.get("Name", "")).casefold(),
    ):
        name = str(distribution.metadata.get("Name", "")).strip()
        if not name or name.casefold() == "espanso-gui2":
            continue
        texts = _read_license_files(Path(distribution._path))
        inventory.append({
            "name": name,
            "version": distribution.version,
            "license": _license_name(distribution.metadata, bool(texts)),
            "homepage": _homepage(distribution.metadata),
        })
        license_texts.extend((f"Python: {name} {distribution.version}", text) for text in texts)
    return inventory, license_texts


def frontend_packages() -> tuple[list[dict[str, str]], list[tuple[str, str]]]:
    pnpm = shutil.which("pnpm.cmd") or shutil.which("pnpm")
    if not pnpm:
        raise RuntimeError("pnpm is required to generate frontend license notices")
    result = subprocess.run(
        [pnpm, "licenses", "list", "--prod", "--json"],
        cwd=ROOT / "frontend", check=True, capture_output=True,
        text=True, encoding="utf-8", errors="replace",
    )
    grouped: dict[str, list[dict[str, Any]]] = json.loads(result.stdout)
    blocked = sorted(
        item["name"]
        for license_name, items in grouped.items()
        if license_name.strip().casefold() in BLOCKED_FRONTEND_LICENSES
        for item in items
    )
    if blocked:
        raise RuntimeError(f"frontend dependencies have undeclared licenses: {', '.join(blocked)}")

    inventory = []
    license_texts = []
    for license_name in sorted(grouped, key=str.casefold):
        for item in sorted(grouped[license_name], key=lambda value: value["name"].casefold()):
            versions = ", ".join(sorted(item.get("versions") or []))
            inventory.append({
                "name": item["name"], "version": versions,
                "license": license_name, "homepage": item.get("homepage") or "",
            })
            paths = item.get("paths") or []
            texts = _read_license_files(Path(paths[0])) if paths else []
            license_texts.extend((f"Frontend: {item['name']} {versions}", text) for text in texts)
    return inventory, license_texts


def _deduplicated_licenses(entries: list[tuple[str, str]]) -> list[tuple[list[str], str]]:
    grouped: dict[str, tuple[list[str], str]] = {}
    for package, text in entries:
        normalized = text.replace("\r\n", "\n").strip()
        digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
        if digest not in grouped:
            grouped[digest] = ([], normalized)
        grouped[digest][0].append(package)
    return sorted(grouped.values(), key=lambda entry: entry[0][0].casefold())


def generate_text() -> str:
    python_inventory, python_licenses = python_packages()
    frontend_inventory, frontend_licenses = frontend_packages()

    python_license = Path(sys.base_prefix) / "LICENSE.txt"
    if python_license.is_file():
        python_licenses.append((f"Python runtime {sys.version.split()[0]}", python_license.read_text(encoding="utf-8", errors="replace")))
    fontawesome_license = ROOT / "frontend" / "public" / "fontawesome-free-6.7.2-web" / "LICENSE.txt"
    if fontawesome_license.is_file():
        frontend_licenses.append(("Font Awesome Free 6.7.2", fontawesome_license.read_text(encoding="utf-8", errors="replace")))

    lines = [
        "Amber Third-Party Notices",
        "=========================",
        "",
        "This file inventories third-party software included in the Amber distribution.",
        "Amber's own license is not declared here and must be supplied separately by its owner.",
        "",
        "Python packages",
        "---------------",
    ]
    for item in python_inventory:
        suffix = f" | {item['homepage']}" if item["homepage"] else ""
        lines.append(f"- {item['name']} {item['version']} | {item['license']}{suffix}")
    lines.extend(["", "Frontend packages", "-----------------"])
    for item in frontend_inventory:
        suffix = f" | {item['homepage']}" if item["homepage"] else ""
        lines.append(f"- {item['name']} {item['version']} | {item['license']}{suffix}")
    lines.extend([
        "",
        "Additional redistributed components",
        "-----------------------------------",
        "- Font Awesome Free 6.7.2 | Icons: CC BY 4.0; Fonts: SIL OFL 1.1; Code: MIT",
        "- Microsoft Edge WebView2 Evergreen Bootstrapper | Microsoft Software License Terms",
        "",
        "License texts",
        "-------------",
    ])
    for packages, text in _deduplicated_licenses([*python_licenses, *frontend_licenses]):
        lines.extend(["", f"Applies to: {', '.join(sorted(packages, key=str.casefold))}", "~" * 72, text])
    return "\n".join(lines).rstrip() + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(generate_text(), encoding="utf-8", newline="\n")
    print(f"[notices] {output} ({output.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
