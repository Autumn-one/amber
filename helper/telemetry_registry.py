"""Shared validation for Amber's finite telemetry registry chain."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Mapping, Optional


REGISTRY_FILENAME = "telemetry-registry.json"
REGISTRY_SCHEMA = 1
MAX_REGISTRY_REPOSITORIES = 4
REGISTRY_ASSET_NAME = "endpoint.json"

_APP_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
_CHANNEL_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")
_REPOSITORY_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


def normalise_app_id(value: Any) -> str:
    app_id = str(value or "").strip().lower()
    if not _APP_ID_RE.fullmatch(app_id):
        raise ValueError("telemetry registry app_id is invalid")
    return app_id


def normalise_channel(value: Any) -> str:
    channel = str(value or "beta").strip().lower()
    if not _CHANNEL_RE.fullmatch(channel):
        raise ValueError("telemetry registry channel is invalid")
    return channel


def normalise_repositories(values: Any) -> tuple[str, ...]:
    if isinstance(values, str):
        values = re.split(r"[;,\r\n]+", values)
    if not isinstance(values, (list, tuple)):
        raise ValueError("telemetry registry repositories must be a list")

    repositories: list[str] = []
    for value in values:
        repository = str(value or "").strip().strip("/")
        if not _REPOSITORY_RE.fullmatch(repository) or ".." in repository:
            raise ValueError(f"telemetry registry repository is invalid: {repository}")
        if repository not in repositories:
            repositories.append(repository)
    if not 1 <= len(repositories) <= MAX_REGISTRY_REPOSITORIES:
        raise ValueError(
            "telemetry registry requires between 1 and "
            f"{MAX_REGISTRY_REPOSITORIES} repositories"
        )
    return tuple(repositories)


def release_tag(app_id: str, channel: str) -> str:
    return f"telemetry-config-{normalise_app_id(app_id)}-{normalise_channel(channel)}"


def registry_metadata(
    project_root: Path,
    environment: Optional[Mapping[str, str]] = None,
) -> dict[str, object]:
    environment = os.environ if environment is None else environment
    path = Path(project_root) / REGISTRY_FILENAME
    configured_app_id = str(environment.get("AMBER_TELEMETRY_APP_ID", "")).strip()
    configured_repositories = str(
        environment.get("AMBER_TELEMETRY_REGISTRY_REPOSITORIES", "")
    ).strip()

    payload: dict[str, Any] = {}
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ValueError(f"invalid {REGISTRY_FILENAME}: {error}") from error
        if not isinstance(loaded, dict) or loaded.get("schema") != REGISTRY_SCHEMA:
            raise ValueError(f"unsupported {REGISTRY_FILENAME} schema")
        payload = loaded

    app_id_value = configured_app_id or payload.get("app_id")
    repositories_value: Any = configured_repositories or payload.get("repositories")
    if not app_id_value and not repositories_value:
        return {
            "telemetry_app_id": "",
            "telemetry_registry_repositories": [],
            "telemetry_config_asset": REGISTRY_ASSET_NAME,
        }
    if not app_id_value or not repositories_value:
        raise ValueError("telemetry registry app_id and repositories must be configured together")
    return {
        "telemetry_app_id": normalise_app_id(app_id_value),
        "telemetry_registry_repositories": list(
            normalise_repositories(repositories_value)
        ),
        "telemetry_config_asset": REGISTRY_ASSET_NAME,
    }
