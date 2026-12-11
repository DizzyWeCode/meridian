"""Tier-A adapter: ransomwatch community scrape.

Source: https://raw.githubusercontent.com/joshhighet/ransomwatch/main/posts.json
License: MIT (adapter code); the data is a community scrape of public leak sites.

`posts.json` is a flat list of claims. The shape has drifted over releases
(`link`/`post_url`, `screen`/`screenshot`, `discovered`/`published`), so the
normalizer is deliberately tolerant: one missing key never drops a whole batch.

Metadata only. This adapter never fetches a leak-site page, a screenshot, or a
victim archive; it normalises the index the upstream project already published.

Run it:

    cd packages/adapters
    python ransomwatch.py --limit 5
    python ransomwatch.py --limit 3 --json
"""

from __future__ import annotations

import sys
import urllib.parse
from typing import Any, Iterable

from base import Adapter, Context, Manifest, Observation, now_iso, run_adapter, stable_hash

API_URL = "https://raw.githubusercontent.com/joshhighet/ransomwatch/main/posts.json"

MANIFEST = Manifest(
    name="ransomwatch",
    version="1.0.0",
    kind="http_api",
    taint_max="A",
    description="Ransomwatch community index of ransomware leak-site claims",
    source="https://github.com/joshhighet/ransomwatch",
    license="MIT",
    hosts=["raw.githubusercontent.com"],
    rate_limit_rps=0.2,
    timeout_s=45.0,
    max_bytes=16 * 1024 * 1024,
    params={
        "endpoint": "/joshhighet/ransomwatch/main/posts.json",
        "tier": "A",
        "payload_policy": "metadata-only; never fetch victim files or screenshots",
    },
)

# Upstream has used both spellings across releases.
_GROUP_KEYS = ("group_name", "group", "name")
_LINK_KEYS = ("link", "post_url", "url")
_SCREEN_KEYS = ("screen", "screenshot", "screen_url")
_DATE_KEYS = ("discovered", "published", "date", "posted")
_TITLE_KEYS = ("post_title", "victim", "title", "company")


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
    if not value:
        return None
    if "://" not in value:
        value = "http://" + value
    host = urllib.parse.urlsplit(value).hostname or ""
    host = host.lower().strip(".")
    if host.startswith("www."):
        host = host[4:]
    return host or None


def dedupe_key(item: dict[str, Any]) -> str:
    """Stable identity: group plus post URL, falling back to group/title/date."""
    group = _slug(_first(item, _GROUP_KEYS))
    link = _first(item, _LINK_KEYS)
    if link:
        basis = f"ransomwatch|{group}|{link}"
    else:
        basis = "ransomwatch|".join(
            [
                group,
                (_first(item, _TITLE_KEYS) or "").lower(),
                (_first(item, _DATE_KEYS) or "")[:10],
            ]
        )
    return stable_hash({"dedupe_key": basis})


def normalize(item: dict[str, Any], *, api_url: str = API_URL) -> dict[str, Any]:
    """Map one ransomwatch record to the canonical DLS claim payload."""
    group_name = _first(item, _GROUP_KEYS) or "unknown"
    victim = _first(item, _TITLE_KEYS) or "unknown"
    published = _first(item, _DATE_KEYS)
    description = item.get("description")
    if not isinstance(description, str):
        description = ""

    payload: dict[str, Any] = {
        "kind": "dls_claim",
        "group_slug": _slug(group_name),
        "group_name": group_name,
        "victim_name": victim,
        "victim_domain": _domain(item.get("website")),
        "victim_sector": None,
        "victim_country": None,
        "status": "published",
        "published_at": published,
        "post_url": _first(item, _LINK_KEYS),
        "description": description.strip()[:2000],
        "screenshot_uri": _first(item, _SCREEN_KEYS),
        "dedupe_key": dedupe_key(item),
        "source": "ransomwatch",
        "source_api": api_url,
        # Structure only. Never a payload; never file contents.
        "files": [],
        "taint": "A",
        "collected_at": now_iso(),
    }
    return payload


class Ransomwatch(Adapter):
    manifest = MANIFEST

    def __init__(self, limit: int | None = None):
        self.limit = limit

    def run(self, ctx: Context) -> Iterable[Observation]:
        data = ctx.get_json(API_URL)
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
    first = (argv if argv is not None else sys.argv[1:])
    # `--limit N` is parsed by run_adapter; build the adapter after parsing it.
    return run_adapter(
        lambda args: Ransomwatch(limit=args.limit),
        first,
        description="Fetch ransomwatch community claims",
    )


if __name__ == "__main__":
    sys.exit(main())
