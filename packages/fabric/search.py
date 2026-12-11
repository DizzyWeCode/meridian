"""Search routing.

Postgres is the source of truth and the fallback of record. Meilisearch is tried
first because it gives better relevance and typo tolerance; if it is down, empty,
or returns an error the router silently uses Postgres full-text search. Search
never fails because a mirror is missing.
"""

from __future__ import annotations

from typing import Any

from . import indexer, queries


class SearchRouter:
    def __init__(self, *, prefer_meili: bool = True):
        self.prefer_meili = prefer_meili

    def status(self) -> dict[str, Any]:
        return {
            "postgres": True,
            "meilisearch": bool(self.prefer_meili and indexer.is_available()),
            "fallback": "postgres-fts",
        }

    def search(
        self, conn, query: str, limit: int = 50, *, workspace_id: str | None = None
    ) -> dict[str, Any]:
        query = (query or "").strip()
        if not query:
            return {
                "query": query,
                "backend": "postgres",
                "observations": [],
                "entities": [],
            }

        entities = queries.search_entities(
            conn, query, limit=min(limit, 20), workspace_id=workspace_id
        )

        if self.prefer_meili:
            hits = indexer.search(query, limit=limit)
            if hits:
                return {
                    "query": query,
                    "backend": "meilisearch",
                    "observations": hits,
                    "entities": entities,
                }

        rows = queries.search_observations(
            conn, query, limit=limit, workspace_id=workspace_id
        )
        backend = "postgres-fts"
        if not rows:
            rows = queries.search_observations_like(
                conn, query, limit=limit, workspace_id=workspace_id
            )
            backend = "postgres-ilike" if rows else "postgres-fts"

        return {
            "query": query,
            "backend": backend,
            "observations": rows,
            "entities": entities,
        }


def search_all(
    conn,
    query: str,
    limit: int = 50,
    *,
    prefer_meili: bool = True,
    workspace_id: str | None = None,
) -> dict[str, Any]:
    return SearchRouter(prefer_meili=prefer_meili).search(
        conn, query, limit=limit, workspace_id=workspace_id
    )
