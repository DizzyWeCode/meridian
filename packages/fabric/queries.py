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

from psycopg.types.json import Jsonb

from ..core.normalizers import normalize_key
from ..core.vocab import STORABLE_TAINTS

ObservationRow = dict[str, Any]

# The five case states, in the order the board shows them. Also the closed
# vocabulary the API accepts; anything else is normalised to "active".
CASE_STATUSES = ("intake", "triage", "active", "closed", "archived")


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


def get_entity(
    conn, kind: str, value: str, *, workspace_id: str | None = None
) -> dict[str, Any] | None:
    key = normalize_key(kind, value)
    if workspace_id is not None:
        row = conn.execute(
            """
            SELECT e.id, e.workspace_id, e.type, e.canonical_name, e.confidence,
                   e.risk, e.taint, e.summary_md, e.created_at, e.updated_at,
                   k.kind, k.value_norm
            FROM entity_key k
            JOIN entity e ON e.id = k.entity_id
            WHERE k.kind = %s AND k.value_norm = %s
              AND e.workspace_id = %s AND e.merged_into IS NULL
            """,
            (key.kind, key.value_norm, workspace_id),
        ).fetchone()
    else:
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


def search_observations(
    conn, query: str, limit: int = 50, *, workspace_id: str | None = None
) -> list[ObservationRow]:
    limit = max(1, min(limit, 500))
    where = "to_tsvector('simple', o.payload::text) @@ plainto_tsquery('simple', %s)"
    params: list[Any] = [query, query]
    if workspace_id is not None:
        where += " AND o.workspace_id = %s"
        params.append(workspace_id)
    params.append(limit)
    rows = conn.execute(
        f"""
        SELECT {_OBS_COLUMNS},
               ts_rank(to_tsvector('simple', o.payload::text),
                       plainto_tsquery('simple', %s)) AS rank
        FROM observation o
        LEFT JOIN evidence e ON e.id = o.raw_evidence_id
        WHERE {where}
        ORDER BY rank DESC, o.collected_at DESC
        LIMIT %s
        """,
        params,
    ).fetchall()
    return [dict(r) for r in rows]


def search_observations_like(
    conn, query: str, limit: int = 50, *, workspace_id: str | None = None
) -> list[ObservationRow]:
    """Last-resort substring search when FTS cannot parse the query."""
    limit = max(1, min(limit, 500))
    where = "o.payload::text ILIKE %s"
    params: list[Any] = [f"%{query}%"]
    if workspace_id is not None:
        where += " AND o.workspace_id = %s"
        params.append(workspace_id)
    params.append(limit)
    rows = conn.execute(
        f"""
        SELECT {_OBS_COLUMNS}, 0.0::float AS rank
        FROM observation o
        LEFT JOIN evidence e ON e.id = o.raw_evidence_id
        WHERE {where}
        ORDER BY o.collected_at DESC
        LIMIT %s
        """,
        params,
    ).fetchall()
    return [dict(r) for r in rows]


def search_entities(
    conn, query: str, limit: int = 20, *, workspace_id: str | None = None
) -> list[dict[str, Any]]:
    limit = max(1, min(limit, 200))
    ws_clause = "AND e.workspace_id = %s" if workspace_id is not None else ""
    params: list[Any] = [query]
    if workspace_id is not None:
        params.append(workspace_id)
    params.extend([f"%{query}%", f"%{query}%", query, limit])
    rows = conn.execute(
        f"""
        SELECT e.id, e.type, e.canonical_name, e.confidence,
               max(similarity(e.canonical_name, %s)) AS score
        FROM entity e
        LEFT JOIN entity_key k ON k.entity_id = e.id
        WHERE e.merged_into IS NULL
          {ws_clause}
          AND (e.canonical_name ILIKE %s OR k.value_norm ILIKE %s
               OR similarity(e.canonical_name, %s) > 0.25)
        GROUP BY e.id
        ORDER BY score DESC NULLS LAST, e.canonical_name
        LIMIT %s
        """,
        params,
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


def get_observation(
    conn, observation_id: str, *, workspace_id: str | None = None
) -> dict[str, Any] | None:
    try:
        uuid.UUID(str(observation_id))
    except ValueError:
        return None
    if workspace_id is not None:
        row = conn.execute(
            f"""
            SELECT {_OBS_COLUMNS}
            FROM observation o
            LEFT JOIN evidence e ON e.id = o.raw_evidence_id
            WHERE o.id = %s AND o.workspace_id = %s
            """,
            (observation_id, workspace_id),
        ).fetchone()
    else:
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


# ---------------------------------------------------------------------------
# Phase 3 — operator console read models
# ---------------------------------------------------------------------------

class EvidenceAlreadyRegistered(Exception):
    """Raised when `(workspace_id, sha256)` already exists — maps to HTTP 409."""


def stats(conn, workspace_id: str) -> dict[str, Any]:
    """Every number the dashboard shows, in one round trip.

    Zero is a real answer: statuses and taints with no rows are reported as 0
    rather than omitted, so the UI can render a stable set of badges.
    """
    totals = conn.execute(
        """
        SELECT
          (SELECT count(*) FROM investigation_case WHERE workspace_id = %s) AS cases,
          (SELECT count(*) FROM entity
             WHERE workspace_id = %s AND merged_into IS NULL) AS entities,
          (SELECT count(*) FROM observation WHERE workspace_id = %s) AS observations,
          (SELECT count(*) FROM entity_edge WHERE workspace_id = %s) AS edges,
          (SELECT count(*) FROM evidence WHERE workspace_id = %s) AS evidence_count,
          (SELECT COALESCE(sum(size_bytes), 0) FROM evidence
             WHERE workspace_id = %s) AS evidence_bytes,
          (SELECT count(*) FROM approval
             WHERE workspace_id = %s AND status = 'pending') AS approvals_pending,
          (SELECT count(*) FROM run
             WHERE workspace_id = %s AND status IN ('queued', 'running')) AS runs_active,
          (SELECT count(*) FROM alert
             WHERE workspace_id = %s
               AND created_at >= now() - interval '24 hours') AS alerts_24h,
          (SELECT count(*) FROM dls_claim
             WHERE workspace_id = %s
               AND discovered_at >= now() - interval '24 hours') AS claims_24h,
          (SELECT count(*) FROM dls_group WHERE workspace_id = %s) AS groups_monitored
        """,
        (workspace_id,) * 11,
    ).fetchone()

    by_status = {status: 0 for status in CASE_STATUSES}
    for row in conn.execute(
        """
        SELECT status, count(*) AS n FROM investigation_case
        WHERE workspace_id = %s GROUP BY status
        """,
        (workspace_id,),
    ).fetchall():
        by_status[row["status"]] = int(row["n"])

    by_taint = {taint: 0 for taint in STORABLE_TAINTS}
    for row in conn.execute(
        "SELECT taint, count(*) AS n FROM evidence WHERE workspace_id = %s GROUP BY taint",
        (workspace_id,),
    ).fetchall():
        by_taint[row["taint"]] = int(row["n"])

    return {
        "cases": {"total": int(totals["cases"]), "by_status": by_status},
        "entities": int(totals["entities"]),
        "observations": int(totals["observations"]),
        "edges": int(totals["edges"]),
        "evidence": {
            "count": int(totals["evidence_count"]),
            "bytes": int(totals["evidence_bytes"]),
            "by_taint": by_taint,
        },
        "approvals_pending": int(totals["approvals_pending"]),
        "runs_active": int(totals["runs_active"]),
        "alerts_24h": int(totals["alerts_24h"]),
        "claims_24h": int(totals["claims_24h"]),
        "groups_monitored": int(totals["groups_monitored"]),
    }


def _audit_where(
    workspace_id: str,
    action: str | None = None,
    actor: str | None = None,
) -> tuple[str, list[Any]]:
    where = ["a.workspace_id = %s"]
    params: list[Any] = [workspace_id]
    if action:
        where.append("a.action = %s")
        params.append(action)
    if actor:
        where.append("(a.actor_label = %s OR a.actor_id::text = %s)")
        params.extend([actor, actor])
    return " AND ".join(where), params


def list_audit(
    conn,
    workspace_id: str,
    *,
    limit: int = 50,
    offset: int = 0,
    action: str | None = None,
    actor: str | None = None,
) -> list[dict[str, Any]]:
    """Audit rows, newest first, optionally filtered by action or actor."""
    where_sql, params = _audit_where(workspace_id, action=action, actor=actor)
    params.append(max(1, min(int(limit), 500)))
    params.append(max(0, int(offset)))
    rows = conn.execute(
        f"""
        SELECT a.id, a.at, a.actor_id, a.actor_label, a.action, a.resource_type,
               a.resource_id, a.detail, a.prev_hash, a.entry_hash
        FROM audit_log a
        WHERE {where_sql}
        ORDER BY a.at DESC, a.id DESC
        LIMIT %s OFFSET %s
        """,
        params,
    ).fetchall()
    return [dict(r) for r in rows]


def count_audit(
    conn,
    workspace_id: str,
    *,
    action: str | None = None,
    actor: str | None = None,
) -> int:
    """Total audit rows matching the filter, for pagination."""
    where_sql, params = _audit_where(workspace_id, action=action, actor=actor)
    row = conn.execute(
        f"SELECT count(*) AS n FROM audit_log a WHERE {where_sql}",
        params,
    ).fetchone()
    return int(row["n"])


def write_audit(
    conn,
    workspace_id: str,
    *,
    actor_id: str | None = None,
    actor_label: str = "system",
    action: str,
    resource_type: str | None = None,
    resource_id: str | None = None,
    detail: dict[str, Any] | None = None,
) -> None:
    """Append an entry to the hash-chained audit log."""
    conn.execute(
        """
        INSERT INTO audit_log (
            workspace_id, actor_id, actor_label, action,
            resource_type, resource_id, detail
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        """,
        (
            workspace_id,
            actor_id,
            actor_label,
            action,
            resource_type,
            resource_id,
            Jsonb(detail or {}),
        ),
    )


def audit_activity(conn, workspace_id: str, limit: int = 20) -> list[dict[str, Any]]:
    """The dashboard's "recent activity" strip: the last `limit` audit rows."""
    rows = conn.execute(
        """
        SELECT at, actor_label, action, resource_type, resource_id, detail
        FROM audit_log
        WHERE workspace_id = %s
        ORDER BY at DESC, id DESC
        LIMIT %s
        """,
        (workspace_id, max(1, min(int(limit), 200))),
    ).fetchall()
    return [dict(r) for r in rows]


_EVIDENCE_COLUMNS = """
    ev.id, ev.workspace_id, ev.case_id, ev.sha256, ev.size_bytes, ev.mime,
    ev.original_name, ev.origin_uri, ev.taint, ev.storage_path, ev.verified_at,
    ev.custody_count, ev.created_at, c.code AS case_code
"""


def list_evidence(conn, workspace_id: str, *, limit: int = 50) -> list[dict[str, Any]]:
    rows = conn.execute(
        f"""
        SELECT {_EVIDENCE_COLUMNS}
        FROM evidence ev
        LEFT JOIN investigation_case c ON c.id = ev.case_id
        WHERE ev.workspace_id = %s
        ORDER BY ev.created_at DESC, ev.id
        LIMIT %s
        """,
        (workspace_id, max(1, min(int(limit), 500))),
    ).fetchall()
    return [dict(r) for r in rows]


def custody_events(conn, evidence_id: str) -> list[dict[str, Any]]:
    """Chain of custody, oldest event first.

    `actor_label` comes from a LEFT JOIN: a custody row can exist before (or
    without) a resolvable user, and the record must still be shown.
    """
    rows = conn.execute(
        """
        SELECT c.action, c.actor_id, u.display_name AS actor_label, c.note,
               c.sha256_at_event, c.at
        FROM evidence_custody c
        LEFT JOIN app_user u ON u.id = c.actor_id
        WHERE c.evidence_id = %s
        ORDER BY c.at, c.id
        """,
        (evidence_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def get_evidence(conn, workspace_id: str, evidence_id: str) -> dict[str, Any] | None:
    try:
        uuid.UUID(str(evidence_id))
    except ValueError:
        return None
    row = conn.execute(
        f"""
        SELECT {_EVIDENCE_COLUMNS}
        FROM evidence ev
        LEFT JOIN investigation_case c ON c.id = ev.case_id
        WHERE ev.workspace_id = %s AND ev.id = %s
        """,
        (workspace_id, evidence_id),
    ).fetchone()
    if row is None:
        return None
    result = dict(row)
    result["custody"] = custody_events(conn, evidence_id)
    return result


def create_evidence(
    conn,
    workspace_id: str,
    *,
    sha256: str,
    size_bytes: int,
    taint: str,
    case_id: str | None = None,
    storage_path: str | None = None,
    mime: str | None = None,
    original_name: str | None = None,
    origin_uri: str | None = None,
    actor_id: str | None = None,
    actor_label: str = "system",
    note: str | None = None,
) -> dict[str, Any]:
    """Register evidence metadata: the row, its first custody event, its audit row.

    Metadata only — Phase 3 never moves file bytes, so `storage_path` is a
    content-addressed pointer (`evidence/<sha256>`) by default.
    """
    from psycopg.errors import UniqueViolation

    storage_path = storage_path or f"evidence/{sha256}"
    try:
        row = conn.execute(
            """
            INSERT INTO evidence (
                workspace_id, case_id, sha256, size_bytes, mime, original_name,
                origin_uri, taint, storage_path, custody_count
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 1)
            RETURNING *
            """,
            (
                workspace_id,
                case_id,
                sha256,
                int(size_bytes),
                mime,
                original_name,
                origin_uri,
                taint,
                storage_path,
            ),
        ).fetchone()
    except UniqueViolation as exc:
        raise EvidenceAlreadyRegistered(sha256) from exc

    evidence_id = str(row["id"])
    conn.execute(
        """
        INSERT INTO evidence_custody (evidence_id, action, actor_id, note, sha256_at_event)
        VALUES (%s, 'acquired', %s, %s, %s)
        """,
        (evidence_id, actor_id, note, sha256),
    )
    conn.execute(
        """
        INSERT INTO audit_log (
            workspace_id, actor_id, actor_label, action, resource_type,
            resource_id, detail
        )
        VALUES (%s, %s, %s, 'evidence.registered', 'evidence', %s, %s)
        """,
        (
            workspace_id,
            actor_id,
            actor_label,
            evidence_id,
            Jsonb(
                {
                    "sha256": sha256,
                    "taint": taint,
                    "size_bytes": int(size_bytes),
                    "case_id": case_id,
                    "storage_path": storage_path,
                }
            ),
        ),
    )
    return get_evidence(conn, workspace_id, evidence_id)


def list_approvals(conn, workspace_id: str, *, limit: int = 200) -> list[dict[str, Any]]:
    """Pending-first approval queue. Empty is an honest answer, not an error."""
    rows = conn.execute(
        """
        SELECT ap.id, ap.case_id, c.code AS case_code, ap.run_id, ap.step_id,
               ap.action, ap.resource, ap.reason, ap.status, ap.decided_by,
               u.display_name AS decided_by_name, ap.decided_at,
               ap.decision_note, ap.expires_at, ap.created_at
        FROM approval ap
        LEFT JOIN investigation_case c ON c.id = ap.case_id
        LEFT JOIN app_user u ON u.id = ap.decided_by
        WHERE ap.workspace_id = %s
        ORDER BY CASE WHEN ap.status = 'pending' THEN 0 ELSE 1 END,
                 ap.created_at DESC, ap.id DESC
        LIMIT %s
        """,
        (workspace_id, max(1, min(int(limit), 500))),
    ).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Phase 3 — users & authentication
# ---------------------------------------------------------------------------

_USER_PUBLIC_COLUMNS = (
    "id, workspace_id, email, display_name, role, is_active, created_at"
)


def get_user_by_id(conn, user_id: str) -> dict[str, Any] | None:
    """Return active/inactive user metadata without password_hash."""
    try:
        uuid.UUID(str(user_id))
    except ValueError:
        return None
    row = conn.execute(
        f"SELECT {_USER_PUBLIC_COLUMNS} FROM app_user WHERE id = %s",
        (user_id,),
    ).fetchone()
    return dict(row) if row else None


def get_user_for_login(
    conn, identifier: str, *, workspace_id: str | None = None
) -> dict[str, Any] | None:
    """Look up a user by email or display_name for password verification."""
    ident = (identifier or "").strip()
    if not ident:
        return None
    ws_clause = "AND workspace_id = %s" if workspace_id is not None else ""
    params: list[Any] = [ident, ident]
    if workspace_id is not None:
        params.append(workspace_id)
    row = conn.execute(
        f"""
        SELECT {_USER_PUBLIC_COLUMNS}, password_hash
        FROM app_user
        WHERE (lower(email) = lower(%s) OR display_name = %s)
          {ws_clause}
        ORDER BY is_active DESC, created_at ASC
        LIMIT 1
        """,
        params,
    ).fetchone()
    return dict(row) if row else None


def set_user_password(
    conn,
    identifier: str,
    password_hash: str,
    *,
    workspace_id: str | None = None,
) -> dict[str, Any] | None:
    """Set password_hash on an existing app_user (matched by id, email, or display_name)."""
    ident = (identifier or "").strip()
    if not ident:
        return None
    is_uuid = False
    try:
        uuid.UUID(ident)
        is_uuid = True
    except ValueError:
        pass

    ws_clause = "AND workspace_id = %s" if workspace_id is not None else ""
    if is_uuid:
        where = f"id = %s {ws_clause}"
        params: list[Any] = [password_hash, ident]
    else:
        where = f"(lower(email) = lower(%s) OR display_name = %s) {ws_clause}"
        params = [password_hash, ident, ident]
    if workspace_id is not None:
        params.append(workspace_id)

    row = conn.execute(
        f"""
        UPDATE app_user
        SET password_hash = %s
        WHERE {where}
        RETURNING {_USER_PUBLIC_COLUMNS}
        """,
        params,
    ).fetchone()
    return dict(row) if row else None
