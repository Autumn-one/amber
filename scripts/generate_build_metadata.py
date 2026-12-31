"""Generate Windows version resources and machine-readable build identity."""
from __future__ import annotations

import argparse
import json
import os
import platform
import re
import subprocess
import sys
import tomllib
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from helper.telemetry_registry import registry_metadata

DEFAULT_OUTPUT = ROOT / "build" / "generated"
UPDATE_REPOSITORY = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
UPDATE_CHANNEL = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")
UPDATE_NPM_PACKAGE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,213}$")
DEFAULT_NPM_PACKAGE = "autumn-amber-updates"
DEFAULT_POLL_SECONDS = 600


def _git(*args: str) -> str:
    try:
        result = subprocess.run(
            ["git", *args], cwd=ROOT, check=True,
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        return result.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def numeric_version(version: str) -> tuple[int, int, int, int]:
    parts = [int(value) for value in re.findall(r"\d+", version)[:4]]
    return tuple((parts + [0, 0, 0, 0])[:4])


def project_metadata() -> dict[str, str]:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    urls = project.get("urls") if isinstance(project.get("urls"), dict) else {}
    license_value = project.get("license", "")
    if isinstance(license_value, dict):
        license_value = license_value.get("text", "")
    return {
        "version": str(project["version"]),
        "description": str(project.get("description", "")),
        "repository_url": str(urls.get("Repository", "")),
        "license": str(license_value),
    }


def project_version() -> str:
    return project_metadata()["version"]


def update_metadata() -> dict[str, object]:
    repository = os.environ.get("AMBER_GITHUB_REPOSITORY", "").strip().strip("/")
    if repository and (not UPDATE_REPOSITORY.fullmatch(repository) or ".." in repository):
        raise ValueError("AMBER_GITHUB_REPOSITORY 必须使用 owner/repo 格式")
    channel = os.environ.get("AMBER_UPDATE_CHANNEL", "beta").strip().lower()
    if not UPDATE_CHANNEL.fullmatch(channel):
        raise ValueError("AMBER_UPDATE_CHANNEL 格式无效")
    npm_package = os.environ.get(
        "AMBER_UPDATE_NPM_PACKAGE", DEFAULT_NPM_PACKAGE,
    ).strip().lower()
    if npm_package and not UPDATE_NPM_PACKAGE.fullmatch(npm_package):
        raise ValueError("AMBER_UPDATE_NPM_PACKAGE 必须是有效的非作用域 npm 包名")
    try:
        poll_seconds = int(os.environ.get(
            "AMBER_UPDATE_POLL_SECONDS", str(DEFAULT_POLL_SECONDS),
        ))
    except ValueError as error:
        raise ValueError("AMBER_UPDATE_POLL_SECONDS 必须是整数") from error
    if not 10 <= poll_seconds <= 3600:
        raise ValueError("AMBER_UPDATE_POLL_SECONDS 必须在 10 到 3600 之间")

    mirrors = []
    for value in re.split(r"[;,\r\n]+", os.environ.get("AMBER_UPDATE_MIRRORS", "")):
        value = value.strip()
        if not value:
            continue
        parsed = urlsplit(value)
        if (
            parsed.scheme != "https" or not parsed.hostname
            or parsed.username or parsed.password or parsed.query or parsed.fragment
            or parsed.port not in (None, 443)
        ):
            raise ValueError(f"更新镜像地址无效: {value}")
        normalised = value.rstrip("/") + "/"
        if normalised not in mirrors:
            mirrors.append(normalised)
    return {
        "update_repository": repository,
        "update_channel": channel,
        "update_npm_package": npm_package,
        "update_poll_seconds": poll_seconds,
        "update_mirrors": mirrors,
    }


def build_identity() -> dict[str, object]:
    metadata = project_metadata()
    version = metadata["version"]
    commit = _git("rev-parse", "--short=12", "HEAD") or "unknown"
    branch = _git("branch", "--show-current") or "detached"
    dirty = bool(_git("status", "--porcelain", "--untracked-files=no"))
    return {
        "app": "Amber",
        "version": version,
        "commit": commit,
        "branch": branch,
        "dirty": dirty,
        "build_id": f"{version}+g{commit}{'.dirty' if dirty else ''}",
        "built_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "python": platform.python_version(),
        "platform": platform.platform(),
        **metadata,
        **update_metadata(),
        **registry_metadata(ROOT),
    }


def version_resource(identity: dict[str, object]) -> str:
    version = str(identity["version"])
    build_id = str(identity["build_id"])
    file_version = numeric_version(version)
    return f"""# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers={file_version!r},
    prodvers={file_version!r},
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable('040904B0', [
        StringStruct('CompanyName', 'Amber'),
        StringStruct('FileDescription', 'Amber text expansion manager'),
        StringStruct('FileVersion', '{build_id}'),
        StringStruct('InternalName', 'Amber'),
        StringStruct('OriginalFilename', 'Amber.exe'),
        StringStruct('ProductName', 'Amber'),
        StringStruct('ProductVersion', '{version}')
      ])
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""


def generate(output: Path) -> dict[str, object]:
    output.mkdir(parents=True, exist_ok=True)
    identity = build_identity()
    (output / "amber_version_info.txt").write_text(
        version_resource(identity), encoding="utf-8", newline="\n",
    )
    (output / "build-info.json").write_text(
        json.dumps(identity, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8", newline="\n",
    )
    return identity


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    identity = generate(args.output.resolve())
    print(f"[metadata] {identity['build_id']} -> {args.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
