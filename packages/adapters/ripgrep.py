"""Tier-A CLI adapter: ripgrep search over local, already-authorized data.

`rg` runs only over paths the caller passes in (CAS extracts, acquired A/B
evidence, extracted text). It never touches the network. Only line metadata and a
bounded snippet are emitted: a search hit is a pointer, never a file copy.

Run it:

    cd packages/adapters
    python ripgrep.py "password" path/to/text --limit 10
    python ripgrep.py "acme" path/to/text --json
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

# A hit is evidence of *where* something is, not of *what* the file contains.
MAX_SNIPPET_CHARS = 240

MANIFEST = Manifest(
    name="ripgrep",
    version="1.0.0",
    kind="cli",
    taint_max="A",
    description="Search authorised local text with ripgrep",
    source="https://github.com/BurntSushi/ripgrep",
    license="MIT (tool used as subprocess)",
    requires=("rg",),
    rate_limit_rps=4.0,
    timeout_s=120.0,
    max_bytes=2 * 1024 * 1024,
    params={
        "tier": "A",
        "payload_policy": "line metadata + bounded snippet only; never file contents",
        "local_only": True,
    },
)


def _text(node: Any) -> str:
    if isinstance(node, dict):
        return str(node.get("text") or "")
    return ""


def _snippet(value: str) -> str:
    value = value.replace("\r", " ").replace("\n", " ").strip()
    return value[:MAX_SNIPPET_CHARS]


def parse_rg_jsonl(stdout: str) -> list[dict[str, Any]]:
    """Parse `rg --json` line events; ignore begin/end/summary and noise."""
    matches: list[dict[str, Any]] = []
    for line in stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("type") != "match":
            continue
        data = event.get("data") or {}
        path = _text(data.get("path"))
        if not path:
            continue
        matches.append(
            {
                "path": path,
                "line_number": data.get("line_number"),
                "snippet": _snippet(_text(data.get("lines"))),
                "match": _snippet(
                    _text((data.get("submatches") or [{}])[0].get("match"))
                ),
            }
        )
    return matches


def normalize_match(
    record: dict[str, Any], *, pattern: str, root: str | None = None
) -> dict[str, Any]:
    path = str(record.get("path") or "")
    if root and path.startswith(root.rstrip("/") + "/"):
        path = path[len(root.rstrip("/")) + 1 :]
    return {
        "kind": "search_match",
        "pattern": pattern,
        "path": path,
        "line_number": record.get("line_number"),
        "snippet": (record.get("snippet") or "")[:MAX_SNIPPET_CHARS],
        "match": (record.get("match") or "")[:MAX_SNIPPET_CHARS],
        "root": root,
        "taint": "A",
        "collected_at": now_iso(),
    }


class Ripgrep(Adapter):
    manifest = MANIFEST

    def __init__(
        self,
        pattern: str,
        paths: Iterable[str],
        *,
        limit: int | None = None,
        runner: Callable[..., CliResult] | None = None,
        resolver: Callable[[str], str | None] | None = None,
    ):
        self.pattern = pattern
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
        if not self.pattern:
            raise AdapterError("ripgrep: empty pattern")
        argv = [
            "rg",
            "--json",
            "--no-heading",
            "--color",
            "never",
            "-n",
            self.pattern,
            *self.paths,
        ]
        result = self._runner(argv, timeout=self.manifest.timeout_s)
        # rg exits 1 when nothing matches; that is a normal empty result, not an
        # error. Anything above 1 is a real failure (bad pattern, IO error).
        if result.returncode not in (0, 1) or result.timed_out:
            raise AdapterError(
                f"ripgrep failed ({result.returncode}): {result.stderr.strip()[:300]}"
            )

        records = parse_rg_jsonl(result.stdout)
        if self.limit:
            records = records[: self.limit]
        for record in records:
            payload = normalize_match(record, pattern=self.pattern)
            yield Observation(
                adapter=self.manifest.name,
                adapter_version=self.manifest.version,
                source_uri=record.get("path") or "local",
                source_hash=stable_hash(payload),
                taint="A",
                payload=payload,
            )


def main(argv: list[str] | None = None) -> int:
    def configure(parser):
        parser.add_argument("pattern", help="ripgrep pattern")
        parser.add_argument("paths", nargs="+", help="local files or directories")

    return run_adapter(
        lambda args: Ripgrep(args.pattern, args.paths, limit=args.limit),
        argv if argv is not None else sys.argv[1:],
        description="Search local text with ripgrep",
        configure=configure,
    )


if __name__ == "__main__":
    sys.exit(main())
