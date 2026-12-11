"""Tier-A CLI adapter: email registration checks with holehe.

holehe queries third-party account-recovery endpoints to learn whether an email
is registered on a service. It is a separate process (the GPL boundary noted in
the registry), forced through Tor via `Context.proxy_env()`.

Only the registration fact is emitted: the service domain. No response bodies,
no recovery-flow details, no credentials.

Run it:

    cd packages/adapters
    python holehe.py analyst@example.org --limit 20
    python holehe.py analyst@example.org --json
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
    name="holehe",
    version="1.0.0",
    kind="cli",
    taint_max="A",
    description="Email registration checks against public services",
    source="https://github.com/megadose/holehe",
    license="GPL-3.0 (tool used as subprocess)",
    requires=("holehe",),
    rate_limit_rps=0.5,
    timeout_s=180.0,
    max_bytes=4 * 1024 * 1024,
    params={
        "tier": "A",
        "payload_policy": "service domain only; no account or recovery detail",
        "egress": "tor-only",
        "license_boundary": "separate process",
    },
)

_ANSI = re.compile(r"\x1b\[[0-9;]*m")
_USED = re.compile(r"^\[\+\]\s*(?P<domain>[a-z0-9][a-z0-9.-]*\.[a-z]{2,})\s*$", re.I)


def _clean(line: str) -> str:
    return _ANSI.sub("", line).strip()


def _slug(value: str) -> str:
    slug = "-".join(value.strip().lower().split())
    return slug or "unknown"


def parse_used(stdout: str) -> list[str]:
    """Parse holehe `--only-used --no-color` output into service domains."""
    domains: list[str] = []
    for raw in stdout.splitlines():
        match = _USED.match(_clean(raw))
        if not match:
            continue
        domain = match.group("domain").lower().rstrip(".")
        if domain and domain not in domains:
            domains.append(domain)
    return domains


def normalize(
    domain: str, *, email: str, source_api: str = "holehe"
) -> dict[str, Any]:
    domain = domain.strip().lower().rstrip(".")
    return {
        "kind": "email_registration",
        "email": email.strip(),
        "service_domain": domain,
        "service_slug": _slug(domain),
        "source": source_api,
        "taint": "A",
        "collected_at": now_iso(),
    }


class Holehe(Adapter):
    manifest = MANIFEST

    def __init__(
        self,
        email: str,
        *,
        limit: int | None = None,
        runner: Callable[..., CliResult] | None = None,
        resolver: Callable[[str], str | None] | None = None,
    ):
        self.email = email.strip()
        self.limit = limit
        self._runner = runner or run_cli
        self._resolver = resolver

    def run(self, ctx: Context) -> Iterable[Observation]:
        require_binaries(
            self.manifest.requires,
            adapter=self.manifest.name,
            resolver=self._resolver,
        )
        if not self.email:
            raise AdapterError("holehe: empty email")

        ctx.require_tor()
        argv = [
            "holehe",
            self.email,
            "--only-used",
            "--no-color",
        ]
        result = self._runner(
            argv,
            timeout=self.manifest.timeout_s,
            env=ctx.proxy_env(),
        )
        if not result.ok:
            raise AdapterError(
                f"holehe failed ({result.returncode}): {result.stderr.strip()[:300]}"
            )

        domains = parse_used(result.stdout)
        if self.limit:
            domains = domains[: self.limit]
        for domain in domains:
            payload = normalize(domain, email=self.email)
            yield Observation(
                adapter=self.manifest.name,
                adapter_version=self.manifest.version,
                source_uri=f"holehe://{domain}",
                source_hash=stable_hash(payload),
                taint="A",
                payload=payload,
            )


def main(argv: list[str] | None = None) -> int:
    def configure(parser):
        parser.add_argument("email", help="email address to check")

    return run_adapter(
        lambda args: Holehe(args.email, limit=args.limit),
        argv if argv is not None else sys.argv[1:],
        description="Email registration checks with holehe",
        configure=configure,
    )


if __name__ == "__main__":
    sys.exit(main())
