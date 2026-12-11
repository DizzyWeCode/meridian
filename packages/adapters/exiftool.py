"""Tier-A CLI adapter: exiftool metadata extraction.

`exiftool` is invoked as a subprocess over files that are already inside the
authorized workspace (CAS extracts or acquired A/B evidence). It never touches
the network and never returns file bytes: only a fixed, allowlisted set of
metadata fields is normalised.

Run it:

    cd packages/adapters
    python exiftool.py path/to/sample.pdf --limit 1
    python exiftool.py path/to/sample.pdf --json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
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

MANIFEST = Manifest(
    name="exiftool",
    version="1.0.0",
    kind="cli",
    taint_max="A",
    description="Metadata extraction from local files with exiftool",
    source="https://exiftool.org",
    license="Perl Artistic / GPL (tool used as subprocess)",
    requires=("exiftool",),
    rate_limit_rps=4.0,
    timeout_s=60.0,
    max_bytes=2 * 1024 * 1024,
    params={
        "tier": "A",
        "payload_policy": "metadata only; never return file contents",
        "local_only": True,
    },
)

# Exif fields are free-form. We copy this fixed set so an unexpected tag can
# never smuggle a large or sensitive blob into an observation.
_FIELDS = {
    "FileName": "file_name",
    "FileType": "file_type",
    "MIMEType": "mime_type",
    "FileSize": "size_bytes",
    "ImageWidth": "width",
    "ImageHeight": "height",
    "CreateDate": "created_at",
    "ModifyDate": "modified_at",
    "Make": "camera_make",
    "Model": "camera_model",
    "Software": "software",
    "GPSLatitude": "gps_lat",
    "GPSLongitude": "gps_lon",
}


def normalize_metadata(meta: dict[str, Any], *, path: str) -> dict[str, Any]:
    payload: dict[str, Any] = {"kind": "file_metadata", "path": path}
    for source, target in _FIELDS.items():
        value = meta.get(source)
        if isinstance(value, (str, int, float)) and str(value).strip() != "":
            payload[target] = value
    payload["file_name"] = payload.get("file_name") or Path(path).name
    payload["taint"] = "A"
    payload["collected_at"] = now_iso()
    return payload


def parse_exiftool(stdout: str) -> list[dict[str, Any]]:
    """Parse `exiftool -json` output; tolerate trailing noise."""
    start = stdout.find("[")
    if start < 0:
        return []
    try:
        data = json.loads(stdout[start:])
    except json.JSONDecodeError:
        # Truncate at the last closing bracket and try once more.
        end = stdout.rfind("]")
        if end <= start:
            return []
        data = json.loads(stdout[start : end + 1])
    return [item for item in data if isinstance(item, dict)]


class Exiftool(Adapter):
    manifest = MANIFEST

    def __init__(
        self,
        paths: Iterable[str],
        *,
        limit: int | None = None,
        runner: Callable[..., CliResult] | None = None,
        resolver: Callable[[str], str | None] | None = None,
    ):
        self.paths = [str(p) for p in paths]
        self.limit = limit
        self._runner = runner or run_cli
        self._resolver = resolver

    def run(self, ctx: Context) -> Iterable[Observation]:
        require_binaries(
            self.manifest.requires,
            adapter=self.manifest.name,
            resolver=self._resolver,
        )
        paths = self.paths[: self.limit] if self.limit else self.paths
        for raw in paths:
            path = Path(raw)
            result = self._runner(
                [
                    "exiftool",
                    "-json",
                    "-n",
                    "-q",
                    "-q",
                    str(path),
                ],
                timeout=self.manifest.timeout_s,
            )
            if not result.ok:
                raise AdapterError(
                    f"exiftool failed for {path}: {result.stderr.strip()[:300]}"
                )
            for meta in parse_exiftool(result.stdout):
                payload = normalize_metadata(meta, path=str(path))
                yield Observation(
                    adapter=self.manifest.name,
                    adapter_version=self.manifest.version,
                    source_uri=f"file://{path.resolve() if path.exists() else path}",
                    source_hash=stable_hash(payload),
                    taint="A",
                    payload=payload,
                    observed_at=payload.get("created_at"),
                )


def main(argv: list[str] | None = None) -> int:
    def configure(parser):
        parser.add_argument("paths", nargs="+", help="local files to inspect")

    return run_adapter(
        lambda args: Exiftool(args.paths, limit=args.limit),
        argv if argv is not None else sys.argv[1:],
        description="Extract metadata from local files with exiftool",
        configure=configure,
    )


if __name__ == "__main__":
    sys.exit(main())
