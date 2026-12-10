"""Best-effort Meilisearch mirror.

Meilisearch is a convenience index, never a dependency. It is populated from
Postgres and can be deleted at any time; `SearchRouter` falls back to Postgres
full-text search. That is why the compose file gives it its own volume and why
losing it is not an incident.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Iterable

INDEX = os.environ.get("MEILI_INDEX", "observations")
TIMEOUT = 4.0


def config() -> dict[str, str]:
    return {
        "url": os.environ.get("MEILI_URL", "http://127.0.0.1:7701").rstrip("/"),
        "key": os.environ.get("MEILI_MASTER_KEY", ""),
        "index": INDEX,
    }


def _request(method: str, path: str, data: Any = None, *, timeout: float = TIMEOUT) -> Any:
    cfg = config()
    url = cfg["url"] + path
    body = None
    headers = {"Content-Type": "application/json"}
    if cfg["key"]:
        headers["Authorization"] = f"Bearer {cfg['key']}"
    if data is not None:
        body = json.dumps(data).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
    return json.loads(raw) if raw else None


def is_available(timeout: float = 1.5) -> bool:
    try:
        _request("GET", "/health", timeout=timeout)
        return True
    except Exception:
        return False


def ensure_index() -> bool:
    cfg = config()
    try:
        _request("PUT", f"/indexes/{cfg['index']}", {"uid": cfg["index"], "primaryKey": "id"})
        _request(
            "PATCH",
            f"/indexes/{cfg['index']}/settings",
            {
                "searchableAttributes": ["text", "adapter", "source_uri", "victim_name"],
                "filterableAttributes": ["adapter", "taint", "case_id", "entity_ids"],
                "sortableAttributes": ["collected_at"],
            },
        )
        return True
    except urllib.error.HTTPError as exc:
        # 409 == already exists, which is fine.
        if exc.code in (400, 409):
            return True
        return False
    except Exception:
        return False


def _document(row: dict[str, Any]) -> dict[str, Any]:
    payload = row.get("payload") or {}
    text = " ".join(
        str(payload.get(k) or "")
        for k in ("victim_name", "victim_domain", "group_name", "group_slug",
                  "description", "victim_sector", "victim_country")
    ).strip()
    return {
        "id": str(row["id"]),
        "adapter": row.get("adapter"),
        "adapter_version": row.get("adapter_version"),
        "source_uri": row.get("source_uri"),
        "source_hash": row.get("source_hash"),
        "taint": row.get("taint"),
        "case_id": str(row["case_id"]) if row.get("case_id") else None,
        "collected_at": row["collected_at"].isoformat() if row.get("collected_at") else None,
        "observed_at": row["observed_at"].isoformat() if row.get("observed_at") else None,
        "victim_name": payload.get("victim_name"),
        "text": text or json.dumps(payload, ensure_ascii=False)[:4000],
        "payload": payload,
    }


def index_documents(rows: Iterable[dict[str, Any]]) -> int:
    documents = [_document(row) for row in rows]
    if not documents:
        return 0
    if not ensure_index():
        return 0
    cfg = config()
    _request("POST", f"/indexes/{cfg['index']}/documents?primaryKey=id", documents, timeout=20.0)
    return len(documents)


def index_all(conn, limit: int = 5000) -> int:
    """Push observations into Meilisearch. Returns count indexed (0 if absent)."""
    if not is_available():
        return 0
    rows = conn.execute(
        """
        SELECT id, adapter, adapter_version, case_id, source_uri, source_hash,
               collected_at, observed_at, taint, payload
        FROM observation
        ORDER BY collected_at DESC
        LIMIT %s
        """,
        (limit,),
    ).fetchall()
    return index_documents(rows)


def index_observation(conn, observation_id: str) -> int:
    if not is_available():
        return 0
    row = conn.execute(
        """
        SELECT id, adapter, adapter_version, case_id, source_uri, source_hash,
               collected_at, observed_at, taint, payload
        FROM observation WHERE id = %s
        """,
        (observation_id,),
    ).fetchone()
    return index_documents([row]) if row else 0


def delete_index() -> bool:
    cfg = config()
    try:
        _request("DELETE", f"/indexes/{cfg['index']}")
        return True
    except Exception:
        return False


def search(query: str, limit: int = 50) -> list[dict[str, Any]]:
    cfg = config()
    try:
        result = _request(
            "POST",
            f"/indexes/{cfg['index']}/search",
            {"q": query, "limit": max(1, min(limit, 200))},
        )
    except Exception:
        return []
    return list(result.get("hits") or [])


def quote(value: str) -> str:
    return urllib.parse.quote(value, safe="")
