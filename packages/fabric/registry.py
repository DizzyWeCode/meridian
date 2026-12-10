"""Adapter registry reconciliation.

`packages/adapters/registry.yaml` is the declarative list of adapters in scope.
This module validates its shape and mirrors it into the `tool` table so the UI
can show what is ready, planned or blocked without importing adapter code.

It deliberately does not import or execute adapters: the registry is a statement
of intent, not a plugin loader.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from psycopg.types.json import Jsonb

_DEFAULT = Path(__file__).resolve().parents[1] / "adapters" / "registry.yaml"

_VALID_STATUS = {"ready", "planned", "blocked"}
_VALID_KIND = {"http_api", "cli", "browser", "local", "service"}


class RegistryError(ValueError):
    pass


def load_registry(path: str | Path | None = None) -> list[dict[str, Any]]:
    target = Path(path) if path else _DEFAULT
    if not target.exists():
        raise RegistryError(f"registry not found: {target}")
    data = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
    adapters = data.get("adapters")
    if not isinstance(adapters, list):
        raise RegistryError("registry must contain an `adapters` list")

    out: list[dict[str, Any]] = []
    for index, entry in enumerate(adapters):
        if not isinstance(entry, dict):
            raise RegistryError(f"adapter #{index} is not a mapping")
        name = entry.get("name")
        if not isinstance(name, str) or not name:
            raise RegistryError(f"adapter #{index} has no name")
        status = entry.get("status", "planned")
        if status not in _VALID_STATUS:
            raise RegistryError(f"{name}: unknown status {status!r}")
        kind = entry.get("kind", "http_api")
        if kind not in _VALID_KIND:
            raise RegistryError(f"{name}: unknown kind {kind!r}")
        out.append(dict(entry))
    return out


def sync_tools(conn, workspace_id: str, path: str | Path | None = None) -> dict[str, int]:
    """Upsert every manifest into `tool`. Returns counts by status."""
    counts = {"ready": 0, "planned": 0, "blocked": 0}
    for entry in load_registry(path):
        status = entry.get("status", "planned")
        counts[status] += 1
        conn.execute(
            """
            INSERT INTO tool (workspace_id, name, kind, version, manifest, taint_max, enabled)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (workspace_id, name) DO UPDATE
               SET kind = EXCLUDED.kind,
                   version = EXCLUDED.version,
                   manifest = EXCLUDED.manifest,
                   taint_max = EXCLUDED.taint_max,
                   enabled = EXCLUDED.enabled
            """,
            (
                workspace_id,
                entry["name"],
                entry.get("kind", "http_api"),
                str(entry.get("phase", "")),
                Jsonb(entry),
                entry.get("taint_max", "A"),
                status == "ready",
            ),
        )
    return counts
