"""Tier-A adapter: ransomlook.io recent claims.

Source: https://www.ransomlook.io/api/recent
License: data belongs to ransomlook.io; adapter code is internal.

The public endpoint has changed field names over time (and mirrors other
aggregators), so normalisation accepts a small set of aliases per concept. A
record missing every alias is still emitted with `unknown` placeholders rather
than dropping the batch.

Metadata only: no victim page, screenshot, or archive is fetched.

Run it:

    cd packages/adapters
    python ransomlook.py --limit 5
    python ransomlook.py --limit 3 --json
"""

from __future__ import annotations

import sys
import urllib.parse
from typing import Any, Iterable

from base import Adapter, Context, Manifest, Observation, now_iso, run_adapter, stable_hash

API_URL = "https://www.ransomlook.io/api/recent"

MANIFEST = Manifest(
    name="ransomlook",
    version="1.0.0",
    kind="http_api",
    taint_max="A",
    description="Recent ransomware claims aggregated by ransomlook.io",
    source="https://www.ransomlook.io",
    license="Data: ransomlook.io · Code: internal",
    hosts=["www.ransomlook.io", "ransomlook.io", ".ransomlook.io"],
    rate_limit_rps=0.5,
    timeout_s=45.0,
    max_bytes=8 * 1024 * 1024,
    params={
        "endpoint": "/api/recent",
        "tier": "A",
        "payload_policy": "metadata-only; never fetch victim files",
    },
)

_GROUP_KEYS = ("group", "group_name", "groupname", "name", "gang")
_LINK_KEYS = ("post_url", "link", "url", "post", "claim_url")
_SCREEN_KEYS = ("screenshot", "screen", "screen_url", "image")
_DATE_KEYS = ("discovered", "published", "date", "posted", "created_at")
_TITLE_KEYS = ("post_title", "victim", "title", "company", "name")
_SECTOR_KEYS = ("sector", "activity", "industry")
_COUNTRY_KEYS = ("country", "country_code", "location")
_DOMAIN_KEYS = ("website", "domain", "victim_domain", "url")
_DESCRIPTION_KEYS = ("description", "summary", "text")


def _first(item: dict[str, Any], keys: Iterable[str]) -> str | None:
    for key in keys:
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _slug(value: str | None) -> str:
    if not value:
        return "unknown"
    return "-".join(value.strip().lower().split()) or "unknown"


def _domain(value: str | None) -> str | None:
    if not value:
        return None
    value = value.strip()
    if not value or "@" in value:
        return None
    if "://" not in value:
        value = "http://" + value
    host = urllib.parse.urlsplit(value).hostname or ""
    host = host.lower().strip(".")
    if host.startswith("www."):
        host = host[4:]
    return host or None


def _country(value: str | None) -> str | None:
    if value and len(value.strip()) == 2 and value.strip().isalpha():
        return value.strip().upper()
    return None


def dedupe_key(item: dict[str, Any]) -> str:
    group = _slug(_first(item, _GROUP_KEYS))
    link = _first(item, _LINK_KEYS)
    if link:
        basis = f"ransomlook|{group}|{link}"
    else:
        basis = "ransomlook|".join(
            [
                group,
                (_first(item, _TITLE_KEYS) or "").lower(),
                (_first(item, _DATE_KEYS) or "")[:10],
            ]
        )
    return stable_hash({"dedupe_key": basis})


def normalize(item: dict[str, Any], *, api_url: str = API_URL) -> dict[str, Any]:
    """Map one ransomlook record to the canonical DLS claim payload."""
    group_name = _first(item, _GROUP_KEYS) or "unknown"
    victim = _first(item, _TITLE_KEYS) or "unknown"
    sector = _first(item, _SECTOR_KEYS)
    if sector:
        sector = sector.lower()
        if sector in {"", "not found"}:
            sector = None

    payload: dict[str, Any] = {
        "kind": "dls_claim",
        "group_slug": _slug(group_name),
        "group_name": group_name,
        "victim_name": victim,
        "victim_domain": _domain(_first(item, _DOMAIN_KEYS)),
        "victim_sector": sector,
        "victim_country": _country(_first(item, _COUNTRY_KEYS)),
        "status": "published",
        "published_at": _first(item, _DATE_KEYS),
        "post_url": _first(item, _LINK_KEYS),
        "description": (_first(item, _DESCRIPTION_KEYS) or "")[:2000],
        "screenshot_uri": _first(item, _SCREEN_KEYS),
        "dedupe_key": dedupe_key(item),
        "source": "ransomlook",
        "source_api": api_url,
        "files": [],
        "taint": "A",
        "collected_at": now_iso(),
    }
    return payload


class Ransomlook(Adapter):
    manifest = MANIFEST

    def __init__(self, limit: int | None = None):
        self.limit = limit

    def run(self, ctx: Context) -> Iterable[Observation]:
        data = ctx.get_json(API_URL)
        if isinstance(data, dict):
            # Some releases wrap the list: {"data": [...]} / {"recent": [...]}.
            for key in ("data", "recent", "posts", "results"):
                if isinstance(data.get(key), list):
                    data = data[key]
                    break
        if not isinstance(data, list):
            raise ValueError(
                f"unexpected payload type from {API_URL}: {type(data).__name__}"
            )

        items = data[: self.limit] if self.limit else data
        for item in items:
            if not isinstance(item, dict):
                continue
            payload = normalize(item)
            yield Observation(
                adapter=self.manifest.name,
                adapter_version=self.manifest.version,
                source_uri=API_URL,
                source_hash=stable_hash(payload),
                taint="A",
                payload=payload,
                observed_at=payload.get("published_at"),
            )


def main(argv: list[str] | None = None) -> int:
    return run_adapter(
        lambda args: Ransomlook(limit=args.limit),
        argv if argv is not None else sys.argv[1:],
        description="Fetch recent ransomlook.io claims",
    )


if __name__ == "__main__":
    sys.exit(main())
