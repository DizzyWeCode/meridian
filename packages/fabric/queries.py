"""Read models for the API and CLI.

Every observation returned here comes with its provenance: source URI, source
hash, collection and observation times, legal basis, and the evidence row when
one exists. "Show me why you believe X" is a join, not a guess.
"""

from __future__ import annotations

import datetime as dt
import decimal
import uuid
from typing import Any

from ..core.normalizers import normalize_key

ObservationRow = dict[str, Any]


def to_jsonable(value: Any) -> Any:
    """Recursively convert psycopg values into JSON-safe primitives."""
    if isinstance(value, dict):
        return {str(k): to_jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_jsonable(v) for v in value]
    if isinstance(value, (dt.datetime, dt.date, dt.time)):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, decimal.Decimal):
        return float(value)
    if isinstance(value, memoryview):
        return bytes(value).hex()
    return value


_OBS_COLUMNS = """
    o.id, o.case_id, o.adapter, o.adapter_version, o.schema_version,
    o.source_uri, o.source_hash, o.collected_at, o.observed_at, o.taint,
    o.legal_basis, o.payload, o.created_at,
    e.sha256 AS evidence_sha256, e.size_bytes AS evidence_size,
    e.storage_path AS evidence_path
"""


def get_entity(conn, kind: str, value: str) -> dict[str, Any] | None:
    key = normalize_key(kind, value)
    row = conn.execute(
        """
        SELECT e.id, e.workspace_id, e.type, e.canonical_name, e.confidence,
               e.risk, e.taint, e.summary_md, e.created_at, e.updated_at,
               k.kind, k.value_norm
        FROM entity_key k
        JOIN entity e ON e.id = k.entity_id
        WHERE k.kind = %s AND k.value_norm = %s AND e.merged_into IS NULL
        """,
        (key.kind, key.value_norm),
    ).fetchone()
    if row is None:
        return None

    entity = dict(row)
    entity["keys"] = [
        dict(r)
        for r in conn.execute(
            """
            SELECT kind, value_norm, value_raw, confidence
            FROM entity_key WHERE entity_id = %s ORDER BY kind
            """,
            (entity["id"],),
        ).fetchall()
    ]
    entity["observation_count"] = conn.execute(
        "SELECT count(*) AS n FROM observation_entity WHERE entity_id = %s",
        (entity["id"],),
    ).fetchone()["n"]
    return entity


def get_entity_by_id(conn, entity_id: str) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT id, type, canonical_name FROM entity WHERE id = %s AND merged_into IS NULL",
        (entity_id,),
    ).fetchone()
    return dict(row) if row else None


def entity_observations(conn, entity_id: str, limit: int = 100) -> list[ObservationRow]:
    rows = conn.execute(
        f"""
        SELECT {_OBS_COLUMNS}, oe.role
        FROM observation_entity oe
        JOIN observation o ON o.id = oe.observation_id
        LEFT JOIN evidence e ON e.id = o.raw_evidence_id
        WHERE oe.entity_id = %s
        ORDER BY o.collected_at DESC, o.id
        LIMIT %s
        """,
        (entity_id, max(1, min(limit, 1000))),
    ).fetchall()
    return [dict(r) for r in rows]


def entity_neighbors(conn, entity_id: str, limit: int = 100) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT ed.id, ed.predicate, ed.confidence, ed.taint,
               ed.valid_from, ed.valid_to, ed.recorded_at, ed.observation_id,
               subj.id AS subject_id, subj.canonical_name AS subject_name,
               subj.type AS subject_type,
               obj.id AS object_id, obj.canonical_name AS object_name,
               obj.type AS object_type,
               CASE WHEN ed.subject_id = %s THEN 'out' ELSE 'in' END AS direction
        FROM entity_edge ed
        JOIN entity subj ON subj.id = ed.subject_id
        JOIN entity obj ON obj.id = ed.object_id
        WHERE ed.subject_id = %s OR ed.object_id = %s
        ORDER BY ed.recorded_at DESC
        LIMIT %s
        """,
        (entity_id, entity_id, entity_id, max(1, min(limit, 1000))),
    ).fetchall()
    return [dict(r) for r in rows]


def search_observations(conn, query: str, limit: int = 50) -> list[ObservationRow]:
    limit = max(1, min(limit, 500))
    rows = conn.execute(
        f"""
        SELECT {_OBS_COLUMNS},
               ts_rank(to_tsvector('simple', o.payload::text),
                       plainto_tsquery('simple', %s)) AS rank
        FROM observation o
        LEFT JOIN evidence e ON e.id = o.raw_evidence_id
        WHERE to_tsvector('simple', o.payload::text) @@ plainto_tsquery('simple', %s)
        ORDER BY rank DESC, o.collected_at DESC
        LIMIT %s
        """,
        (query, query, limit),
    ).fetchall()
    return [dict(r) for r in rows]


def search_observations_like(conn, query: str, limit: int = 50) -> list[ObservationRow]:
    """Last-resort substring search when FTS cannot parse the query."""
    limit = max(1, min(limit, 500))
    rows = conn.execute(
        f"""
        SELECT {_OBS_COLUMNS}, 0.0::float AS rank
        FROM observation o
        LEFT JOIN evidence e ON e.id = o.raw_evidence_id
        WHERE o.payload::text ILIKE %s
        ORDER BY o.collected_at DESC
        LIMIT %s
        """,
        (f"%{query}%", limit),
    ).fetchall()
    return [dict(r) for r in rows]


def search_entities(conn, query: str, limit: int = 20) -> list[dict[str, Any]]:
    limit = max(1, min(limit, 200))
    rows = conn.execute(
        """
        SELECT e.id, e.type, e.canonical_name, e.confidence,
               max(similarity(e.canonical_name, %s)) AS score
        FROM entity e
        LEFT JOIN entity_key k ON k.entity_id = e.id
        WHERE e.merged_into IS NULL
          AND (e.canonical_name ILIKE %s OR k.value_norm ILIKE %s
               OR similarity(e.canonical_name, %s) > 0.25)
        GROUP BY e.id
        ORDER BY score DESC NULLS LAST, e.canonical_name
        LIMIT %s
        """,
        (query, f"%{query}%", f"%{query}%", query, limit),
    ).fetchall()
    return [dict(r) for r in rows]


def list_cases(conn, workspace_id: str, limit: int = 100) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT c.id, c.code, c.title, c.status, c.classification, c.client_ref,
               c.jurisdiction, c.legal_basis, c.auth_reference, c.created_at,
               c.updated_at, c.closed_at,
               (SELECT count(*) FROM observation o WHERE o.case_id = c.id) AS observation_count
        FROM investigation_case c
        WHERE c.workspace_id = %s
        ORDER BY c.created_at DESC
        LIMIT %s
        """,
        (workspace_id, max(1, min(limit, 500))),
    ).fetchall()
    return [dict(r) for r in rows]


def get_case(conn, workspace_id: str, ref: str) -> dict[str, Any] | None:
    row = conn.execute(
        """
        SELECT c.*, 
               (SELECT count(*) FROM observation o WHERE o.case_id = c.id) AS observation_count
        FROM investigation_case c
        WHERE c.workspace_id = %s AND (c.code = %s OR c.id::text = %s)
        """,
        (workspace_id, ref, ref),
    ).fetchone()
    return dict(row) if row else None


def create_case(
    conn,
    workspace_id: str,
    *,
    code: str,
    title: str,
    legal_basis: str,
    auth_reference: str,
    client_ref: str | None = None,
    jurisdiction: str | None = None,
    classification: str = "confidential",
    scope_note: str | None = None,
) -> dict[str, Any]:
    row = conn.execute(
        """
        INSERT INTO investigation_case (
            workspace_id, code, title, status, classification, client_ref,
            legal_basis, auth_reference, jurisdiction, scope_note
        )
        VALUES (%s, %s, %s, 'active', %s, %s, %s, %s, %s, %s)
        RETURNING *
        """,
        (
            workspace_id,
            code,
            title,
            classification,
            client_ref,
            legal_basis,
            auth_reference,
            jurisdiction,
            scope_note,
        ),
    ).fetchone()
    return dict(row)


def case_observations(conn, case_id: str, limit: int = 200) -> list[ObservationRow]:
    rows = conn.execute(
        f"""
        SELECT {_OBS_COLUMNS}
        FROM observation o
        LEFT JOIN evidence e ON e.id = o.raw_evidence_id
        WHERE o.case_id = %s
        ORDER BY o.collected_at DESC, o.id
        LIMIT %s
        """,
        (case_id, max(1, min(limit, 2000))),
    ).fetchall()
    return [dict(r) for r in rows]


def counts(conn, workspace_id: str) -> dict[str, int]:
    row = conn.execute(
        """
        SELECT
          (SELECT count(*) FROM observation WHERE workspace_id = %s) AS observations,
          (SELECT count(*) FROM entity WHERE workspace_id = %s AND merged_into IS NULL) AS entities,
          (SELECT count(*) FROM entity_edge WHERE workspace_id = %s) AS edges,
          (SELECT count(*) FROM investigation_case WHERE workspace_id = %s) AS cases,
          (SELECT count(*) FROM evidence WHERE workspace_id = %s) AS evidence
        """,
        (workspace_id, workspace_id, workspace_id, workspace_id, workspace_id),
    ).fetchone()
    return {k: int(v) for k, v in row.items()}


def get_observation(conn, observation_id: str) -> dict[str, Any] | None:
    row = conn.execute(
        f"""
        SELECT {_OBS_COLUMNS}
        FROM observation o
        LEFT JOIN evidence e ON e.id = o.raw_evidence_id
        WHERE o.id = %s
        """,
        (observation_id,),
    ).fetchone()
    if row is None:
        return None
    result = dict(row)
    result["entities"] = [
        dict(r)
        for r in conn.execute(
            """
            SELECT oe.entity_id, oe.role, e.type, e.canonical_name,
                   k.kind, k.value_norm
            FROM observation_entity oe
            JOIN entity e ON e.id = oe.entity_id
            LEFT JOIN entity_key k ON k.id = oe.entity_key_id
            WHERE oe.observation_id = %s
            ORDER BY oe.role, e.canonical_name
            """,
            (observation_id,),
        ).fetchall()
    ]
    return result
