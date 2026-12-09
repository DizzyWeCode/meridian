"""Tier-A adapter: ransomware.live recent victims.

Source: https://api.ransomware.live/v1/recentvictims (public aggregated feed)
License of data: see ransomware.live; adapter code is MERIDIAN-internal (MIT-style).

This is the reference adapter. It demonstrates the full contract:
  * manifest with host allowlist and rate limit
  * governed fetch through Context
  * deterministic per-item hashing for idempotent ingest
  * normalized DLS claim payload with no payload content whatsoever

Run it:

    cd packages/adapters
    python ransomware_live.py --limit 5
    python ransomware_live.py --limit 3 --json
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import urllib.parse
from typing import Any, Iterable

from base import Adapter, Context, Manifest, Observation, adapter_main, now_iso

API_URL = "https://api.ransomware.live/v1/recentvictims"

MANIFEST = Manifest(
    name="ransomware_live",
    version="1.0.0",
    kind="http_api",
    taint_max="A",
    description="Recent ransomware victim claims aggregated by ransomware.live",
    source="https://api.ransomware.live",
    license="Data: ransomware.live · Code: internal",
    hosts=["api.ransomware.live", ".ransomware.live"],
    rate_limit_rps=0.5,
    timeout_s=45.0,
    max_bytes=8 * 1024 * 1024,
    params={
        "endpoint": "/v1/recentvictims",
        "tier": "A",
        "payload_policy": "metadata-only; never fetch victim files",
    },
)

_COUNTRY = re.compile(r"^[A-Za-z]{2}$")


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


def _country(value: str | None) -> str | None:
    if value and _COUNTRY.match(value.strip()):
        return value.strip().upper()
    return None


def _canonical_hash(item: dict[str, Any]) -> str:
    blob = json.dumps(item, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _dedupe_key(item: dict[str, Any]) -> str:
    group = (item.get("group_name") or "unknown").strip().lower()
    post = (item.get("post_url") or "").strip()
    if post:
        basis = f"{group}|{post}"
    else:
        basis = "|".join([
            group,
            (item.get("post_title") or "").strip().lower(),
            (item.get("published") or item.get("discovered") or "")[:10],
        ])
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()


def normalize(item: dict[str, Any], *, api_url: str = API_URL) -> dict[str, Any]:
    """Map one upstream record to the canonical DLS claim payload."""
    group = (item.get("group_name") or "unknown").strip().lower()
    victim = (item.get("post_title") or "").strip() or "unknown"
    published = item.get("published") or item.get("discovered")
    sector = (item.get("activity") or "").strip().lower() or None
    if sector in {"", "not found", "other"}:
        sector = None if sector != "other" else "other"

    payload: dict[str, Any] = {
        "kind": "dls_claim",
        "group_slug": group,
        "group_name": (item.get("group_name") or group).strip(),
        "victim_name": victim,
        "victim_domain": _domain(item.get("website")),
        "victim_sector": sector,
        "victim_country": _country(item.get("country")),
        "status": "published",
        "published_at": published,
        "post_url": item.get("post_url"),
        "description": (item.get("description") or "").strip()[:2000],
        "data_size": item.get("data_size"),
        "ransom": item.get("ransom"),
        "screenshot_uri": item.get("screenshot"),
        "dedupe_key": _dedupe_key(item),
        "source": "ransomware.live",
        "source_api": api_url,
        # Structure only. Never a payload; never file contents.
        "files": [],
        "taint": "A",
        "collected_at": now_iso(),
    }
    return payload


class RansomwareLive(Adapter):
    manifest = MANIFEST

    def __init__(self, limit: int | None = None):
        self.limit = limit

    def run(self, ctx: Context) -> Iterable[Observation]:
        data = ctx.get_json(API_URL)
        if not isinstance(data, list):
            raise ValueError(f"unexpected payload type from {API_URL}: {type(data).__name__}")

        items = data[: self.limit] if self.limit else data
        for item in items:
            if not isinstance(item, dict):
                continue
            payload = normalize(item)
            yield Observation(
                adapter=self.manifest.name,
                adapter_version=self.manifest.version,
                source_uri=API_URL,
                source_hash=_canonical_hash(item),
                taint="A",
                payload=payload,
                observed_at=payload.get("published_at"),
            )


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Fetch recent ransomware.live claims")
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--env", default=".env")
    args = parser.parse_args(argv)

    from base import load_env_file

    load_env_file(args.env)
    ctx = Context(MANIFEST)
    envelopes = RansomwareLive(limit=args.limit).collect(ctx)

    if args.json:
        print(json.dumps(envelopes, indent=2, ensure_ascii=False))
    else:
        print(f"{len(envelopes)} claim observation(s) · taint A · source ransomware.live")
        for env in envelopes:
            p = env["payload"]
            print(
                f"  {p['published_at'][:10] if p.get('published_at') else '????-??-??'}  "
                f"{p['group_slug']:<14} {p['victim_name'][:38]:<38} "
                f"{p.get('victim_country') or '--'}  {p.get('victim_sector') or '--'}"
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
