"""Tier-A CLI adapter: username presence with sherlock.

sherlock checks whether a username exists on a fixed list of public platforms.
It performs outbound HTTP itself, so the adapter forces Tor (`require_tor()` plus
`Context.proxy_env()`) and never falls back to cleartext egress.

Only the presence fact is emitted: platform, username, and profile URL. The tool
never returns page content, and neither does this adapter.

Run it:

    cd packages/adapters
    python sherlock.py alice --limit 20
    python sherlock.py alice --json
"""

from __future__ import annotations

import re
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

MANIFEST = Manifest(
    name="sherlock",
    version="1.0.0",
    kind="cli",
    taint_max="A",
    description="Username presence checks across public platforms",
    source="https://github.com/sherlock-project/sherlock",
    license="MIT (tool used as subprocess)",
    requires=("sherlock",),
    rate_limit_rps=0.5,
    timeout_s=180.0,
    max_bytes=4 * 1024 * 1024,
    params={
        "tier": "A",
        "payload_policy": "presence + profile URL only; no page content",
        "egress": "tor-only",
    },
)

_ANSI = re.compile(r"\x1b\[[0-9;]*m")
_FOUND = re.compile(r"^\[\+\]\s*(?P<platform>.+?):\s+(?P<url>https?://\S+)\s*$")


def _clean(line: str) -> str:
    return _ANSI.sub("", line).strip()


def _slug(value: str) -> str:
    slug = "-".join(value.strip().lower().split())
    return slug or "unknown"


def parse_found(stdout: str) -> list[dict[str, Any]]:
    """Parse sherlock `--print-found --no-color` output.

    Lines are `[+] Platform: https://platform.example/username`. Banners, progress
    noise, and anything not matching that shape are ignored.
    """
    found: list[dict[str, Any]] = []
    for raw in stdout.splitlines():
        match = _FOUND.match(_clean(raw))
        if not match:
            continue
        found.append(
            {
                "platform": match.group("platform").strip(),
                "url": match.group("url").strip(),
            }
        )
    return found


def normalize(
    record: dict[str, Any], *, username: str, source_api: str = "sherlock"
) -> dict[str, Any]:
    platform = str(record.get("platform") or "").strip() or "unknown"
    return {
        "kind": "account_presence",
        "username": username.strip(),
        "platform": platform,
        "platform_slug": _slug(platform),
        "profile_url": str(record.get("url") or "").strip() or None,
        "source": source_api,
        "taint": "A",
        "collected_at": now_iso(),
    }


class Sherlock(Adapter):
    manifest = MANIFEST

    def __init__(
        self,
        username: str,
        *,
        limit: int | None = None,
        runner: Callable[..., CliResult] | None = None,
        resolver: Callable[[str], str | None] | None = None,
    ):
        self.username = username.strip()
        self.limit = limit
        self._runner = runner or run_cli
        self._resolver = resolver

    def run(self, ctx: Context) -> Iterable[Observation]:
        require_binaries(
            self.manifest.requires,
            adapter=self.manifest.name,
            resolver=self._resolver,
        )
        if not self.username:
            raise AdapterError("sherlock: empty username")

        ctx.require_tor()
        argv = [
            "sherlock",
            self.username,
            "--print-found",
            "--no-color",
        ]
        result = self._runner(
            argv,
            timeout=self.manifest.timeout_s,
            env=ctx.proxy_env(),
        )
        if not result.ok:
            raise AdapterError(
                f"sherlock failed ({result.returncode}): {result.stderr.strip()[:300]}"
            )

        records = parse_found(result.stdout)
        if self.limit:
            records = records[: self.limit]
        seen: set[str] = set()
        for record in records:
            payload = normalize(record, username=self.username)
            key = payload["platform_slug"]
            if key in seen:
                continue
            seen.add(key)
            yield Observation(
                adapter=self.manifest.name,
                adapter_version=self.manifest.version,
                source_uri=payload["profile_url"] or f"sherlock://{self.username}",
                source_hash=stable_hash(payload),
                taint="A",
                payload=payload,
            )


def main(argv: list[str] | None = None) -> int:
    def configure(parser):
        parser.add_argument("username", help="username to check")

    return run_adapter(
        lambda args: Sherlock(args.username, limit=args.limit),
        argv if argv is not None else sys.argv[1:],
        description="Username presence checks with sherlock",
        configure=configure,
    )


if __name__ == "__main__":
    sys.exit(main())
