"""Idempotent ingestion into the canonical fabric.

One rule drives everything: `(adapter, source_hash)` is the observation's
identity. Re-ingesting the same bytes is a no-op that returns the existing row —
that is what makes an interrupted crawl safely restartable and what the Phase 1
acceptance test checks.

Entity identity is likewise deterministic: `(kind, value_norm)` is globally
unique, so the same normalised value cannot become two nodes.
"""

from __future__ import annotations

import os
import uuid
from typing import Iterable

from psycopg.types.json import Jsonb

from ..core.extract import extract_entity_refs, relation_pairs
from ..core.models import EntityRef, IngestResult, ObservationEnvelope

ACTOR_SYSTEM = "system"


def _as_uuid(value: object) -> str | None:
    if value is None or value == "":
        return None
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, AttributeError, TypeError):
        return None


def ensure_workspace(conn, slug: str | None = None, name: str | None = None) -> str:
    """Return the workspace id, creating a lite workspace if it is absent."""
    slug = slug or os.environ.get("MERIDIAN_WORKSPACE_SLUG", "demo")
    row = conn.execute("SELECT id FROM workspace WHERE slug = %s", (slug,)).fetchone()
    if row:
        return str(row["id"])
    row = conn.execute(
        """
        INSERT INTO workspace (slug, name, timezone, profile)
        VALUES (%s, %s, %s, 'lite')
        ON CONFLICT (slug) DO UPDATE SET slug = EXCLUDED.slug
        RETURNING id
        """,
        (slug, name or f"MERIDIAN {slug}", os.environ.get("TZ", "UTC")),
    ).fetchone()
    return str(row["id"])


def _case_for(conn, workspace_id: str, candidate: object) -> str | None:
    case_id = _as_uuid(candidate)
    if not case_id:
        return None
    row = conn.execute(
        "SELECT id FROM investigation_case WHERE id = %s AND workspace_id = %s",
        (case_id, workspace_id),
    ).fetchone()
    return str(row["id"]) if row else None


def _acquire_entity(conn, workspace_id: str, ref: EntityRef, taint: str) -> tuple[str, str, bool]:
    """Resolve a ref to `(entity_id, entity_key_id, created)`.

    An advisory lock serialises the check-then-insert for one key, so concurrent
    ingests cannot create two entities for the same value.
    """
    lock_key = f"entity:{ref.kind}:{ref.value_norm}"
    conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (lock_key,))

    row = conn.execute(
        "SELECT id, entity_id FROM entity_key WHERE kind = %s AND value_norm = %s",
        (ref.kind, ref.value_norm),
    ).fetchone()
    if row:
        if taint == "B":
            conn.execute(
                "UPDATE entity SET taint = 'B' WHERE id = %s AND taint = 'A'",
                (row["entity_id"],),
            )
        return str(row["entity_id"]), str(row["id"]), False

    entity = conn.execute(
        """
        INSERT INTO entity (workspace_id, type, canonical_name, confidence, taint)
        VALUES (%s, %s, %s, %s, %s)
        RETURNING id
        """,
        (
            workspace_id,
            ref.key.entity_type,
            ref.key.canonical_name,
            float(ref.key.confidence),
            "B" if taint == "B" else "A",
        ),
    ).fetchone()
    key = conn.execute(
        """
        INSERT INTO entity_key (entity_id, kind, value_norm, value_raw, confidence)
        VALUES (%s, %s, %s, %s, %s)
        RETURNING id
        """,
        (
            entity["id"],
            ref.kind,
            ref.value_norm,
            ref.key.canonical_name,
            float(ref.key.confidence),
        ),
    ).fetchone()
    return str(entity["id"]), str(key["id"]), True


def _existing_entity_ids(conn, observation_id: str) -> list[str]:
    rows = conn.execute(
        "SELECT entity_id FROM observation_entity WHERE observation_id = %s ORDER BY entity_id",
        (observation_id,),
    ).fetchall()
    return [str(r["entity_id"]) for r in rows]


def ingest_observation(
    conn,
    env: ObservationEnvelope,
    workspace_id: str,
    *,
    actor_label: str = ACTOR_SYSTEM,
    audit: bool = True,
) -> IngestResult:
    """Persist one envelope atomically. Safe to call twice with the same input."""
    refs = extract_entity_refs(env)
    case_id = _case_for(conn, workspace_id, env.case_id)

    row = conn.execute(
        """
        INSERT INTO observation (
            workspace_id, case_id, adapter, adapter_version, schema_version,
            source_uri, source_hash, collected_at, observed_at, taint,
            legal_basis, payload
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, coalesce(%s, now()), %s, %s, %s, %s)
        ON CONFLICT (adapter, source_hash) DO NOTHING
        RETURNING id
        """,
        (
            workspace_id,
            case_id,
            env.adapter,
            env.adapter_version,
            env.schema_version,
            env.source_uri,
            env.source_hash,
            env.collected_at,
            env.observed_at,
            env.taint,
            env.legal_basis,
            Jsonb(env.payload),
        ),
    ).fetchone()

    if row is None:
        existing = conn.execute(
            "SELECT id FROM observation WHERE adapter = %s AND source_hash = %s",
            (env.adapter, env.source_hash),
        ).fetchone()
        return IngestResult(
            observation_id=str(existing["id"]),
            deduplicated=True,
            entity_ids=_existing_entity_ids(conn, str(existing["id"])),
        )

    observation_id = str(row["id"])
    key_ids: dict[tuple[str, str], tuple[str, str]] = {}
    created = 0
    for ref in refs:
        entity_id, key_id, was_created = _acquire_entity(conn, workspace_id, ref, env.taint)
        created += int(was_created)
        key_ids[(ref.kind, ref.value_norm)] = (entity_id, key_id)
        conn.execute(
            """
            INSERT INTO observation_entity (observation_id, entity_id, entity_key_id, role)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (observation_id, entity_id) DO NOTHING
            """,
            (observation_id, entity_id, key_id, ref.role or "mentioned"),
        )

    edges = 0
    for subject, predicate, obj, confidence in relation_pairs(refs):
        subj = key_ids.get((subject.kind, subject.value_norm))
        target = key_ids.get((obj.kind, obj.value_norm))
        if not subj or not target:
            continue
        inserted = conn.execute(
            """
            INSERT INTO entity_edge (
                workspace_id, subject_id, predicate, object_id, confidence,
                taint, observation_id, valid_from
            )
            SELECT %s, %s, %s, %s, %s, %s, %s, %s
            WHERE NOT EXISTS (
                SELECT 1 FROM entity_edge
                WHERE subject_id = %s AND predicate = %s
                  AND object_id = %s AND observation_id = %s
            )
            RETURNING id
            """,
            (
                workspace_id,
                subj[0],
                predicate,
                target[0],
                confidence,
                env.taint,
                observation_id,
                env.observed_at,
                subj[0],
                predicate,
                target[0],
                observation_id,
            ),
        ).fetchone()
        edges += int(inserted is not None)

    if audit:
        conn.execute(
            """
            INSERT INTO audit_log (
                workspace_id, actor_label, action, resource_type, resource_id, detail
            )
            VALUES (%s, %s, 'observation.ingest', 'observation', %s, %s)
            """,
            (
                workspace_id,
                actor_label,
                observation_id,
                Jsonb(
                    {
                        "adapter": env.adapter,
                        "adapter_version": env.adapter_version,
                        "source_hash": env.source_hash,
                        "taint": env.taint,
                        "entities": len(refs),
                        "created_entities": created,
                        "edges": edges,
                    }
                ),
            ),
        )

    return IngestResult(
        observation_id=observation_id,
        deduplicated=False,
        entity_ids=sorted({e for e, _ in key_ids.values()}),
        created_entities=created,
        edges=edges,
    )


def ingest_envelopes(
    conn,
    envelopes: Iterable[ObservationEnvelope],
    workspace_id: str,
    *,
    actor_label: str = ACTOR_SYSTEM,
) -> list[IngestResult]:
    """Ingest many envelopes, each in its own transaction.

    A bad envelope cannot roll back observations that already landed, which is
    the behaviour a resumable crawl needs.
    """
    results: list[IngestResult] = []
    for env in envelopes:
        with conn.transaction():
            results.append(
                ingest_observation(conn, env, workspace_id, actor_label=actor_label)
            )
    return results
