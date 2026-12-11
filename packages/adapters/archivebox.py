"""Tier-A service adapter: archivebox snapshot index.

archivebox is a local capture service. This adapter can hand it URLs to snapshot
and then reads back the archive index as metadata. Captures run through Tor via
`Context.proxy_env()`; the adapter never copies archived page bodies into an
observation.

A hard 512 MB per-capture ceiling is recorded on every row (`oversized`) so a
runaway capture is visible to the fabric instead of silently accepted.

Run it:

    cd packages/adapters
    python archivebox.py --limit 20                 # list existing snapshots
    python archivebox.py https://example.org --limit 5   # add, then list
"""

from __future__ import annotations

import json
import sys
from typing import Any, Callable, Iterable

from base import (
    Adapter,
    AdapterError,
    CliResult,
    Context,
    Manifest,
    Observation,
    now_iso,
    require_binaries,
    run_adapter,
    run_cli,
    stable_hash,
)

# Matches the registry note: on-demand captures are capped at 512 MB.
MAX_CAPTURE_BYTES = 512 * 1024 * 1024

MANIFEST = Manifest(
    name="archivebox",
    version="1.0.0",
    kind="service",
    taint_max="A",
    description="On-demand web captures indexed by archivebox",
    source="https://github.com/ArchiveBox/ArchiveBox",
    license="MIT (service used as subprocess)",
    requires=("archivebox",),
    rate_limit_rps=0.5,
    timeout_s=300.0,
    max_bytes=MAX_CAPTURE_BYTES,
    params={
        "tier": "A",
        "payload_policy": "snapshot metadata only; never archived page content",
        "capture_cap_bytes": MAX_CAPTURE_BYTES,
        "egress": "tor-only",
    },
)

_LIST_KEYS = ("archives", "results", "data", "items")


def _int(value: Any) -> int | None:
    try:
        if value is None or value == "":
            return None
        return int(value)
    except (TypeError, ValueError):
        return None


def _tags(value: Any) -> list[str]:
    if isinstance(value, str):
        parts = value.replace(",", " ").split()
    elif isinstance(value, (list, tuple)):
        parts = [str(item) for item in value]
    else:
        parts = []
    out: list[str] = []
    for part in parts:
        part = part.strip()
        if part and part not in out:
            out.append(part)
    return out[:50]


def parse_index(stdout: str) -> list[dict[str, Any]]:
    """Parse `archivebox list --json`; accept an array, wrapper, or JSONL."""
    text = stdout.strip()
    if not text:
        return []

    data: Any = None
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        # Newer builds stream one JSON object per line.
        rows: list[dict[str, Any]] = []
        for line in text.splitlines():
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict):
                rows.append(obj)
        return rows

    if isinstance(data, dict):
        for key in _LIST_KEYS:
            if isinstance(data.get(key), list):
                data = data[key]
                break
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    if isinstance(data, dict):
        return [data]
    return []


def normalize(
    record: dict[str, Any], *, source_api: str = "archivebox"
) -> dict[str, Any]:
    size_bytes = _int(record.get("size") or record.get("size_bytes"))
    return {
        "kind": "archive_snapshot",
        "url": str(record.get("url") or "").strip() or None,
        "title": str(record.get("title") or "")[:300] or None,
        "timestamp": str(record.get("timestamp") or "")[:40] or None,
        "tags": _tags(record.get("tags")),
        "status": str(record.get("status") or "")[:40] or None,
        "mime_type": str(record.get("mime_type") or "")[:120] or None,
        "size_bytes": size_bytes,
        "oversized": bool(size_bytes and size_bytes > MAX_CAPTURE_BYTES),
        "source": source_api,
        "taint": "A",
        "collected_at": now_iso(),
    }


class Archivebox(Adapter):
    manifest = MANIFEST

    def __init__(
        self,
        urls: Iterable[str] = (),
        *,
        limit: int | None = None,
        runner: Callable[..., CliResult] | None = None,
        resolver: Callable[[str], str | None] | None = None,
    ):
        self.urls = [str(u).strip() for u in urls if str(u).strip()]
        self.limit = limit
        self._runner = runner or run_cli
        self._resolver = resolver

    def _add(self, ctx: Context) -> None:
        env = ctx.proxy_env()
        for url in self.urls:
            result = self._runner(
                ["archivebox", "add", "--depth=0", url],
                timeout=self.manifest.timeout_s,
                env=env,
            )
            if not result.ok:
                raise AdapterError(
                    f"archivebox add failed for {url} ({result.returncode}): "
                    f"{result.stderr.strip()[:300]}"
                )

    def run(self, ctx: Context) -> Iterable[Observation]:
        require_binaries(
            self.manifest.requires,
            adapter=self.manifest.name,
            resolver=self._resolver,
        )
        if self.urls:
            ctx.require_tor()
            self._add(ctx)

        result = self._runner(
            ["archivebox", "list", "--json"],
            timeout=self.manifest.timeout_s,
        )
        if not result.ok:
            raise AdapterError(
                f"archivebox list failed ({result.returncode}): "
                f"{result.stderr.strip()[:300]}"
            )

        records = parse_index(result.stdout)
        if self.limit:
            records = records[: self.limit]
        seen: set[str] = set()
        for record in records:
            payload = normalize(record)
            key = payload["url"] or payload["timestamp"] or ""
            if not key or key in seen:
                continue
            seen.add(key)
            yield Observation(
                adapter=self.manifest.name,
                adapter_version=self.manifest.version,
                source_uri=payload["url"] or "archivebox://snapshot",
                source_hash=stable_hash(payload),
                taint="A",
                payload=payload,
                observed_at=payload.get("timestamp"),
            )


def main(argv: list[str] | None = None) -> int:
    def configure(parser):
        parser.add_argument(
            "urls", nargs="*", help="optional URLs to capture before listing"
        )

    return run_adapter(
        lambda args: Archivebox(args.urls, limit=args.limit),
        argv if argv is not None else sys.argv[1:],
        description="Capture and list archivebox snapshots",
        configure=configure,
    )


if __name__ == "__main__":
    sys.exit(main())
