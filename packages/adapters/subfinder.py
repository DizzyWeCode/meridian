"""Tier-A CLI adapter: passive subdomain enumeration with subfinder.

subfinder queries passive sources; it never touches the target's own hosts. The
adapter still routes every run through Tor (via `-proxy` and proxy env) because
the *sources* are third-party services and the query itself is sensitive.

Only the discovered hostnames and their source are emitted. No DNS answers, no
HTTP bodies, no certificate contents.

Run it:

    cd packages/adapters
    python subfinder.py example.org --limit 20
    python subfinder.py example.org --json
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

MANIFEST = Manifest(
    name="subfinder",
    version="1.0.0",
    kind="cli",
    taint_max="A",
    description="Passive subdomain enumeration for authorised domains",
    source="https://github.com/projectdiscovery/subfinder",
    license="MIT",
    requires=("subfinder",),
    rate_limit_rps=0.5,
    timeout_s=120.0,
    max_bytes=4 * 1024 * 1024,
    params={
        "tier": "A",
        "payload_policy": "hostnames only; no page content",
        "egress": "tor-only",
    },
)


def parse_jsonl(stdout: str) -> list[dict[str, Any]]:
    """Parse subfinder `-json` lines, tolerating banners and partial output."""
    items: list[dict[str, Any]] = []
    for line in stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            items.append(obj)
    return items


def normalize(
    item: dict[str, Any], *, domain: str, source_api: str = "subfinder"
) -> dict[str, Any]:
    host = str(item.get("host") or item.get("input") or "").strip().lower().rstrip(".")
    return {
        "kind": "subdomain",
        "domain": domain.strip().lower(),
        "host": host,
        "source": (item.get("source") or "").strip() or None,
        "source_api": source_api,
        "taint": "A",
        "collected_at": now_iso(),
    }


def _socks5_arg(ctx: Context) -> str:
    # ProjectDiscovery tools accept socks5:// but not the socks5h:// spelling.
    return ctx.socks_url.replace("socks5h://", "socks5://")


class Subfinder(Adapter):
    manifest = MANIFEST

    def __init__(
        self,
        domain: str,
        *,
        limit: int | None = None,
        runner: Callable[..., CliResult] | None = None,
        resolver: Callable[[str], str | None] | None = None,
    ):
        self.domain = domain.strip()
        self.limit = limit
        self._runner = runner or run_cli
        self._resolver = resolver

    def run(self, ctx: Context) -> Iterable[Observation]:
        require_binaries(
            self.manifest.requires,
            adapter=self.manifest.name,
            resolver=self._resolver,
        )
        if not self.domain:
            raise AdapterError("subfinder: empty domain")

        proxy = ctx.require_tor()
        argv = [
            "subfinder",
            "-d",
            self.domain,
            "-silent",
            "-json",
            "-timeout",
            str(int(self.manifest.timeout_s)),
            "-proxy",
            _socks5_arg(ctx),
        ]
        result = self._runner(
            argv,
            timeout=self.manifest.timeout_s + 15,
            env=ctx.proxy_env(),
        )
        if not result.ok:
            raise AdapterError(
                f"subfinder failed ({result.returncode}): {result.stderr.strip()[:300]}"
            )

        records = parse_jsonl(result.stdout)
        if self.limit:
            records = records[: self.limit]
        seen: set[str] = set()
        for record in records:
            payload = normalize(record, domain=self.domain)
            host = payload["host"]
            if not host or host in seen:
                continue
            seen.add(host)
            yield Observation(
                adapter=self.manifest.name,
                adapter_version=self.manifest.version,
                source_uri=f"https://{host}/" if host else proxy,
                source_hash=stable_hash(payload),
                taint="A",
                payload=payload,
            )


def main(argv: list[str] | None = None) -> int:
    def configure(parser):
        parser.add_argument("domain", help="root domain to enumerate")

    return run_adapter(
        lambda args: Subfinder(args.domain, limit=args.limit),
        argv if argv is not None else sys.argv[1:],
        description="Passive subdomain enumeration with subfinder",
        configure=configure,
    )


if __name__ == "__main__":
    sys.exit(main())
