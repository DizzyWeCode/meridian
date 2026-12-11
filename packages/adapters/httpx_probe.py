"""Tier-A CLI adapter: HTTP fingerprinting with ProjectDiscovery httpx.

httpx probes hosts the operator explicitly lists. The adapter refuses anything
that is not `http(s)://`, rejects payload-extension paths before the tool runs,
and forces Tor (`-proxy` plus proxy env) so a fingerprint request never leaks the
operator's address.

Only fingerprint metadata is emitted: status, title, server, tech tags. Response
bodies are never read back into an observation.

Run it:

    cd packages/adapters
    python httpx_probe.py https://example.org --limit 10
    python httpx_probe.py https://example.org https://example.net --json
"""

from __future__ import annotations

import json
import sys
import urllib.parse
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
    name="httpx",
    version="1.0.0",
    kind="cli",
    taint_max="A",
    description="HTTP fingerprinting of authorised in-scope hosts",
    source="https://github.com/projectdiscovery/httpx",
    license="MIT",
    requires=("httpx",),
    rate_limit_rps=1.0,
    timeout_s=60.0,
    max_bytes=4 * 1024 * 1024,
    params={
        "tier": "A",
        "payload_policy": "fingerprint metadata only; never response bodies",
        "egress": "tor-only",
    },
)


def _clean_url(value: str) -> str:
    value = value.strip()
    if not value:
        return value
    if "://" not in value:
        value = "https://" + value
    parts = urllib.parse.urlsplit(value)
    host = (parts.hostname or "").lower()
    netloc = host if not parts.port else f"{host}:{parts.port}"
    return urllib.parse.urlunsplit((parts.scheme, netloc, parts.path or "/", "", ""))


def parse_jsonl(stdout: str) -> list[dict[str, Any]]:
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


def _tech(value: Any) -> list[str]:
    if isinstance(value, str):
        parts = [p.strip() for p in value.split(",")]
    elif isinstance(value, list):
        parts = [str(p).strip() for p in value]
    else:
        parts = []
    out: list[str] = []
    for part in parts:
        if part and part not in out:
            out.append(part)
    return out[:20]


def normalize(item: dict[str, Any]) -> dict[str, Any]:
    url = _clean_url(str(item.get("url") or item.get("input") or ""))
    parts = urllib.parse.urlsplit(url)
    return {
        "kind": "http_fingerprint",
        "url": url,
        "host": (parts.hostname or str(item.get("host") or "")).lower(),
        "scheme": parts.scheme or None,
        "port": parts.port,
        "status_code": item.get("status_code"),
        "title": str(item.get("title") or "")[:200],
        "webserver": str(item.get("webserver") or "")[:120] or None,
        "content_type": str(item.get("content_type") or "")[:120] or None,
        "content_length": item.get("content_length"),
        "tech": _tech(item.get("tech")),
        "cdn_name": item.get("cdn_name") or None,
        "taint": "A",
        "collected_at": now_iso(),
    }


class HttpxProbe(Adapter):
    manifest = MANIFEST

    def __init__(
        self,
        targets: Iterable[str],
        *,
        limit: int | None = None,
        runner: Callable[..., CliResult] | None = None,
        resolver: Callable[[str], str | None] | None = None,
    ):
        self.targets = [_clean_url(str(t)) for t in targets]
        self.limit = limit
        self._runner = runner or run_cli
        self._resolver = resolver

    def run(self, ctx: Context) -> Iterable[Observation]:
        require_binaries(
            self.manifest.requires,
            adapter=self.manifest.name,
            resolver=self._resolver,
        )
        targets = [t for t in self.targets if t]
        if not targets:
            raise AdapterError("httpx: no targets supplied")

        # Defence in depth: the same guard that protects Context.request rejects
        # payload extensions, cleartext HTTP, and non-http schemes here too.
        for target in targets:
            ctx._guard(target)

        proxy = ctx.require_tor()
        argv = [
            "httpx",
            "-json",
            "-silent",
            "-no-color",
            "-timeout",
            str(int(self.manifest.timeout_s)),
            "-proxy",
            proxy.replace("socks5h://", "socks5://"),
        ]
        for target in targets:
            argv.extend(["-u", target])

        result = self._runner(
            argv,
            timeout=self.manifest.timeout_s + 15,
            env=ctx.proxy_env(),
        )
        if not result.ok:
            raise AdapterError(
                f"httpx failed ({result.returncode}): {result.stderr.strip()[:300]}"
            )

        records = parse_jsonl(result.stdout)
        if self.limit:
            records = records[: self.limit]
        seen: set[str] = set()
        for record in records:
            payload = normalize(record)
            url = payload["url"]
            if not url or url in seen:
                continue
            seen.add(url)
            yield Observation(
                adapter=self.manifest.name,
                adapter_version=self.manifest.version,
                source_uri=url,
                source_hash=stable_hash(payload),
                taint="A",
                payload=payload,
            )


def main(argv: list[str] | None = None) -> int:
    def configure(parser):
        parser.add_argument("targets", nargs="+", help="http(s) URLs to fingerprint")

    return run_adapter(
        lambda args: HttpxProbe(args.targets, limit=args.limit),
        argv if argv is not None else sys.argv[1:],
        description="HTTP fingerprinting with httpx",
        configure=configure,
    )


if __name__ == "__main__":
    sys.exit(main())
