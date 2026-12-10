"""MERIDIAN integration fabric.

The fabric is the only component that writes canonical facts. It takes an
`ObservationEnvelope`, resolves its entity references deterministically, records
provenance, and keeps search (Postgres FTS, optionally Meilisearch) in sync.

Postgres is authoritative. Nothing here requires Meilisearch to be running.
"""

from .db import connect, dsn, is_available, load_env_file
from .search import SearchRouter, search_all
from .writer import ensure_workspace, ingest_envelopes, ingest_observation

__all__ = [
    "SearchRouter",
    "connect",
    "dsn",
    "ensure_workspace",
    "ingest_envelopes",
    "ingest_observation",
    "is_available",
    "load_env_file",
    "search_all",
]
