"""Single source of truth for Amber version and build identity."""
from __future__ import annotations

import json
import os
import platform
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any

from .telemetry_registry import registry_metadata


_UPDATE_REPOSITORY = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_UPDATE_CHANNEL = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")
_UPDATE_NPM_PACKAGE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,213}$")
_DEFAULT_NPM_PACKAGE = "autumn-amber-updates"
_DEFAULT_POLL_SECONDS = 600


def _update_settings() -> dict[str, Any]:
    repository = os.environ.get("AMBER_GITHUB_REPOSITORY", "").strip().strip("/")
    if not _UPDATE_REPOSITORY.fullmatch(repository) or ".." in repository:
        repository = ""
    channel = os.environ.get("AMBER_UPDATE_CHANNEL", "beta").strip().lower()
    if not _UPDATE_CHANNEL.fullmatch(channel):
        channel = "beta"
    npm_package = os.environ.get(
        "AMBER_UPDATE_NPM_PACKAGE", _DEFAULT_NPM_PACKAGE,
    ).strip().lower()
    if npm_package and not _UPDATE_NPM_PACKAGE.fullmatch(npm_package):
        npm_package = ""
    try:
        poll_seconds = int(os.environ.get(
            "AMBER_UPDATE_POLL_SECONDS", str(_DEFAULT_POLL_SECONDS),
        ))
    except ValueError:
        poll_seconds = _DEFAULT_POLL_SECONDS
    poll_seconds = min(max(poll_seconds, 10), 3600)
    mirrors = [
        item.strip().rstrip("/") + "/"
        for item in re.split(r"[;,\r\n]+", os.environ.get("AMBER_UPDATE_MIRRORS", ""))
        if item.strip()
    ]
    return {
        "update_repository": repository,
        "update_channel": channel,
        "update_npm_package": npm_package,
        "update_poll_seconds": poll_seconds,
        "update_mirrors": mirrors,
    }


def _project_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _git(*arguments: str) -> str:
    try:
        result = subprocess.run(
            ["git", *arguments], cwd=_project_root(), check=True,
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=5,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        return result.stdout.strip()
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return ""


def _source_info() -> dict[str, Any]:
    project = tomllib.loads((_project_root() / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    version = str(project["version"])
    commit = _git("rev-parse", "--short=12", "HEAD") or "unknown"
    dirty = bool(_git("status", "--porcelain", "--untracked-files=no"))
    urls = project.get("urls") if isinstance(project.get("urls"), dict) else {}
    license_value = project.get("license", "")
    if isinstance(license_value, dict):
        license_value = license_value.get("text", "")
    return {
        "app": "Amber",
        "version": version,
        "commit": commit,
        "branch": _git("branch", "--show-current") or "detached",
        "dirty": dirty,
        "build_id": f"{version}+g{commit}{'.dirty' if dirty else ''}",
        "built_at_utc": "",
        "description": str(project.get("description", "")),
        "repository_url": str(urls.get("Repository", "")),
        "license": str(license_value),
        **_update_settings(),
        **registry_metadata(_project_root()),
    }


def _frozen_info() -> dict[str, Any]:
    path = Path(sys._MEIPASS) / "build-info.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("build-info.json must contain an object")
    return data


def get_app_info() -> dict[str, Any]:
    try:
        info = _frozen_info() if getattr(sys, "frozen", False) else _source_info()
    except (OSError, ValueError, KeyError, json.JSONDecodeError, tomllib.TOMLDecodeError):
        info = {
            "app": "Amber", "version": "unknown", "commit": "unknown",
            "branch": "unknown", "dirty": False, "build_id": "unknown",
            "built_at_utc": "", "description": "", "repository_url": "", "license": "",
            "update_repository": "", "update_channel": "beta",
            "update_npm_package": _DEFAULT_NPM_PACKAGE,
            "update_poll_seconds": _DEFAULT_POLL_SECONDS, "update_mirrors": [],
            "telemetry_app_id": "", "telemetry_registry_repositories": [],
            "telemetry_config_asset": "endpoint.json",
        }
    return {
        **info,
        "frozen": bool(getattr(sys, "frozen", False)),
        "os": platform.system(),
        "os_version": platform.version(),
        "architecture": platform.machine(),
        "python": platform.python_version(),
    }
