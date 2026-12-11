"""Graph queries, networkx analytics, and reversible entity resolution.

Layer 2 (fabric): talks to Postgres via psycopg and delegates pure ER scoring
and merge-policy checks to ``packages.core.er``.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import networkx as nx
from psycopg.types.json import Jsonb

from ..core.er import (
    ER_ENTITY_TYPES,
    EntityProfile,
    score_candidates,
    validate_merge_policy,
)
from . import queries

_MAX_SUBGRAPH_NODES = 2000


def _parse_as_of(as_of: datetime | str | None) -> datetime | None:
    if as_of is None:
        return None
    if isinstance(as_of, datetime):
        return as_of if as_of.tzinfo is not None else as_of.replace(tzinfo=timezone.utc)
    text = str(as_of).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _as_of_edge_clause(alias: str, as_of_dt: datetime | None) -> tuple[str, list[Any]]:
    if as_of_dt is None:
        return "", []
    clause = (
        f" AND ({alias}.valid_from IS NULL OR {alias}.valid_from <= %s)"
        f" AND ({alias}.valid_to IS NULL OR {alias}.valid_to >= %s)"
        f" AND {alias}.recorded_at <= %s"
    )
    return clause, [as_of_dt, as_of_dt, as_of_dt]


def get_subgraph(
    conn,
    workspace_id: str,
    *,
    case_id: str | None = None,
    entity_type: str | None = None,
    predicate: str | None = None,
    min_confidence: float = 0.0,
    as_of: datetime | str | None = None,
    hide_isolates: bool = False,
    limit: int = _MAX_SUBGRAPH_NODES,
) -> dict[str, Any]:
    """Return a workspace-scoped subgraph (<= 2,000 nodes) with optional bitemporal filtering."""
    clamped_limit = max(1, min(int(limit), _MAX_SUBGRAPH_NODES))
    as_of_dt = _parse_as_of(as_of)

    node_where = ["e.workspace_id = %s", "e.merged_into IS NULL", "e.confidence >= %s"]
    node_params: list[Any] = [workspace_id, float(min_confidence)]

    if entity_type:
        node_where.append("e.type = %s")
        node_params.append(entity_type)

    if case_id:
        node_where.append(
            "e.id IN ("
            "SELECT entity_id FROM case_entity WHERE case_id = %s "
            "UNION "
            "SELECT oe.entity_id FROM observation_entity oe "
            "JOIN observation o ON o.id = oe.observation_id "
            "WHERE o.case_id = %s"
            ")"
        )
        node_params.extend([case_id, case_id])

    node_params.append(clamped_limit)
    node_rows = conn.execute(
        f"""
        SELECT e.id, e.type, e.canonical_name, e.confidence, e.risk, e.taint
        FROM entity e
        WHERE {' AND '.join(node_where)}
        ORDER BY e.confidence DESC, e.id
        LIMIT %s
        """,
        tuple(node_params),
    ).fetchall()
    nodes = [dict(r) for r in node_rows]

    if not nodes:
        return {
            "nodes": [],
            "edges": [],
            "node_count": 0,
            "edge_count": 0,
            "as_of": as_of_dt.isoformat() if as_of_dt else None,
        }

    node_ids = [str(n["id"]) for n in nodes]
    edge_where = [
        "ed.workspace_id = %s",
        "ed.subject_id = ANY(%s)",
        "ed.object_id = ANY(%s)",
        "ed.confidence >= %s",
    ]
    edge_params: list[Any] = [workspace_id, node_ids, node_ids, float(min_confidence)]

    if predicate:
        edge_where.append("ed.predicate = %s")
        edge_params.append(predicate)

    as_of_sql, as_of_params = _as_of_edge_clause("ed", as_of_dt)
    edge_params.extend(as_of_params)

    edge_rows = conn.execute(
        f"""
        SELECT ed.id, ed.subject_id, ed.predicate, ed.object_id,
               ed.confidence, ed.taint, ed.observation_id,
               ed.valid_from, ed.valid_to, ed.recorded_at
        FROM entity_edge ed
        WHERE {' AND '.join(edge_where)} {as_of_sql}
        ORDER BY ed.recorded_at DESC
        """,
        tuple(edge_params),
    ).fetchall()
    edges = [dict(r) for r in edge_rows]

    if hide_isolates:
        connected: set[str] = set()
        for ed in edges:
            connected.add(str(ed["subject_id"]))
            connected.add(str(ed["object_id"]))
        nodes = [n for n in nodes if str(n["id"]) in connected]

    return {
        "nodes": nodes,
        "edges": edges,
        "node_count": len(nodes),
        "edge_count": len(edges),
        "as_of": as_of_dt.isoformat() if as_of_dt else None,
    }


def get_neighbors(
    conn,
    workspace_id: str,
    entity_id: str,
    *,
    as_of: datetime | str | None = None,
    limit: int = 100,
) -> dict[str, Any] | None:
    """Return 1-hop neighborhood for ``entity_id`` within ``workspace_id``."""
    entity = conn.execute(
        """
        SELECT id, type, canonical_name, confidence, risk, taint, merged_into
        FROM entity
        WHERE workspace_id = %s AND id = %s
        """,
        (workspace_id, entity_id),
    ).fetchone()
    if entity is None:
        return None

    as_of_dt = _parse_as_of(as_of)
    as_of_sql, as_of_params = _as_of_edge_clause("ed", as_of_dt)
    clamped_limit = max(1, min(int(limit), 1000))

    rows = conn.execute(
        f"""
        SELECT ed.id, ed.predicate, ed.confidence, ed.taint,
               ed.valid_from, ed.valid_to, ed.recorded_at, ed.observation_id,
               ed.subject_id, ed.object_id,
               subj.canonical_name AS subject_name, subj.type AS subject_type,
               subj.confidence AS subject_confidence, subj.risk AS subject_risk,
               obj.canonical_name AS object_name, obj.type AS object_type,
               obj.confidence AS object_confidence, obj.risk AS object_risk,
               CASE WHEN ed.subject_id = %s THEN 'out' ELSE 'in' END AS direction
        FROM entity_edge ed
        JOIN entity subj ON subj.id = ed.subject_id
        JOIN entity obj ON obj.id = ed.object_id
        WHERE ed.workspace_id = %s
          AND (ed.subject_id = %s OR ed.object_id = %s)
          AND subj.merged_into IS NULL
          AND obj.merged_into IS NULL
          {as_of_sql}
        ORDER BY ed.recorded_at DESC
        LIMIT %s
        """,
        (entity_id, workspace_id, entity_id, entity_id, *as_of_params, clamped_limit),
    ).fetchall()

    edges: list[dict[str, Any]] = []
    neighbors_by_id: dict[str, dict[str, Any]] = {}
    for row in rows:
        r = dict(row)
        edges.append(
            {
                "id": r["id"],
                "subject_id": r["subject_id"],
                "predicate": r["predicate"],
                "object_id": r["object_id"],
                "confidence": r["confidence"],
                "taint": r["taint"],
                "observation_id": r["observation_id"],
                "valid_from": r["valid_from"],
                "valid_to": r["valid_to"],
                "recorded_at": r["recorded_at"],
                "direction": r["direction"],
            }
        )
        if str(r["subject_id"]) == str(entity_id):
            nid = str(r["object_id"])
            neighbors_by_id.setdefault(
                nid,
                {
                    "id": r["object_id"],
                    "type": r["object_type"],
                    "canonical_name": r["object_name"],
                    "confidence": r.get("object_confidence"),
                    "risk": r.get("object_risk"),
                },
            )
        else:
            nid = str(r["subject_id"])
            neighbors_by_id.setdefault(
                nid,
                {
                    "id": r["subject_id"],
                    "type": r["subject_type"],
                    "canonical_name": r["subject_name"],
                    "confidence": r.get("subject_confidence"),
                    "risk": r.get("subject_risk"),
                },
            )

    return {
        "entity": dict(entity),
        "neighbors": list(neighbors_by_id.values()),
        "edges": edges,
        "count": len(edges),
        "as_of": as_of_dt.isoformat() if as_of_dt else None,
    }


def shortest_path(
    conn,
    workspace_id: str,
    src_id: str,
    dst_id: str,
    *,
    as_of: datetime | str | None = None,
) -> dict[str, Any]:
    """Find shortest path between ``src_id`` and ``dst_id`` using networkx,
    returning the ordered node/edge chain AND supporting ``observation`` rows.
    """
    as_of_dt = _parse_as_of(as_of)
    if str(src_id) == str(dst_id):
        node = conn.execute(
            """
            SELECT id, type, canonical_name, confidence, risk, taint
            FROM entity
            WHERE workspace_id = %s AND id = %s AND merged_into IS NULL
            """,
            (workspace_id, src_id),
        ).fetchone()
        if node is None:
            return {
                "found": False,
                "length": None,
                "nodes": [],
                "edges": [],
                "observations": [],
                "as_of": as_of_dt.isoformat() if as_of_dt else None,
            }
        return {
            "found": True,
            "length": 0,
            "nodes": [dict(node)],
            "edges": [],
            "observations": [],
            "as_of": as_of_dt.isoformat() if as_of_dt else None,
        }

    as_of_sql, as_of_params = _as_of_edge_clause("ed", as_of_dt)
    edge_rows = conn.execute(
        f"""
        SELECT ed.id, ed.subject_id, ed.predicate, ed.object_id,
               ed.confidence, ed.taint, ed.observation_id,
               ed.valid_from, ed.valid_to, ed.recorded_at
        FROM entity_edge ed
        JOIN entity s ON s.id = ed.subject_id
        JOIN entity o ON o.id = ed.object_id
        WHERE ed.workspace_id = %s
          AND s.merged_into IS NULL
          AND o.merged_into IS NULL
          {as_of_sql}
        ORDER BY ed.confidence DESC, ed.recorded_at DESC
        """,
        (workspace_id, *as_of_params),
    ).fetchall()

    graph = nx.Graph()
    for row in edge_rows:
        ed = dict(row)
        u = str(ed["subject_id"])
        v = str(ed["object_id"])
        if not graph.has_edge(u, v):
            graph.add_edge(u, v, edge=ed)

    try:
        path_ids = nx.shortest_path(graph, str(src_id), str(dst_id))
    except (nx.NetworkXNoPath, nx.NodeNotFound):
        return {
            "found": False,
            "length": None,
            "nodes": [],
            "edges": [],
            "observations": [],
            "as_of": as_of_dt.isoformat() if as_of_dt else None,
        }

    node_rows = conn.execute(
        """
        SELECT id, type, canonical_name, confidence, risk, taint
        FROM entity
        WHERE workspace_id = %s AND id = ANY(%s)
        """,
        (workspace_id, path_ids),
    ).fetchall()
    nodes_by_id = {str(r["id"]): dict(r) for r in node_rows}
    ordered_nodes = [nodes_by_id[nid] for nid in path_ids if nid in nodes_by_id]

    path_edges: list[dict[str, Any]] = []
    obs_ids: list[str] = []
    seen_obs: set[str] = set()
    for u, v in zip(path_ids, path_ids[1:]):
        ed = dict(graph[u][v]["edge"])
        path_edges.append(ed)
        oid = ed.get("observation_id")
        if oid is not None:
            oid_str = str(oid)
            if oid_str not in seen_obs:
                seen_obs.add(oid_str)
                obs_ids.append(oid_str)

    observations: list[dict[str, Any]] = []
    if obs_ids:
        obs_rows = conn.execute(
            """
            SELECT id, workspace_id, case_id, adapter, adapter_version,
                   source_uri, source_hash, collected_at, observed_at,
                   taint, legal_basis, payload
            FROM observation
            WHERE workspace_id = %s AND id = ANY(%s)
            ORDER BY collected_at DESC
            """,
            (workspace_id, obs_ids),
        ).fetchall()
        observations = [dict(r) for r in obs_rows]

    return {
        "found": True,
        "length": len(path_edges),
        "nodes": ordered_nodes,
        "edges": path_edges,
        "observations": observations,
        "as_of": as_of_dt.isoformat() if as_of_dt else None,
    }


def compute_centrality(
    conn,
    workspace_id: str,
    *,
    case_id: str | None = None,
    as_of: datetime | str | None = None,
    limit: int = 100,
) -> dict[str, Any]:
    """Compute degree and betweenness centrality on the workspace/case subgraph."""
    sub = get_subgraph(
        conn,
        workspace_id,
        case_id=case_id,
        as_of=as_of,
        limit=_MAX_SUBGRAPH_NODES,
    )
    nodes = sub["nodes"]
    edges = sub["edges"]

    graph = nx.Graph()
    node_meta: dict[str, dict[str, Any]] = {}
    for n in nodes:
        nid = str(n["id"])
        graph.add_node(nid)
        node_meta[nid] = n
    for ed in edges:
        graph.add_edge(str(ed["subject_id"]), str(ed["object_id"]))

    if graph.number_of_nodes() == 0:
        return {"items": [], "node_count": 0, "edge_count": 0}

    deg_cent = nx.degree_centrality(graph)
    bet_cent = nx.betweenness_centrality(graph)

    ranked: list[dict[str, Any]] = []
    for nid in graph.nodes():
        meta = node_meta.get(nid, {})
        ranked.append(
            {
                "entity_id": nid,
                "canonical_name": meta.get("canonical_name"),
                "type": meta.get("type"),
                "degree": int(graph.degree(nid)),
                "degree_centrality": round(float(deg_cent.get(nid, 0.0)), 6),
                "betweenness_centrality": round(float(bet_cent.get(nid, 0.0)), 6),
            }
        )

    ranked.sort(
        key=lambda item: (
            -item["betweenness_centrality"],
            -item["degree"],
            str(item["entity_id"]),
        )
    )
    clamped_limit = max(1, min(int(limit), _MAX_SUBGRAPH_NODES))
    return {
        "items": ranked[:clamped_limit],
        "node_count": graph.number_of_nodes(),
        "edge_count": graph.number_of_edges(),
    }


def list_er_candidates(
    conn,
    workspace_id: str,
    *,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """Return scored ER candidate pairs for ``person`` and ``organization`` entities."""
    entity_rows = conn.execute(
        """
        SELECT id, type, canonical_name
        FROM entity
        WHERE workspace_id = %s
          AND merged_into IS NULL
          AND type = ANY(%s)
        ORDER BY updated_at DESC, id
        LIMIT 500
        """,
        (workspace_id, sorted(ER_ENTITY_TYPES)),
    ).fetchall()
    if not entity_rows:
        return []

    entity_ids = [str(r["id"]) for r in entity_rows]
    key_rows = conn.execute(
        """
        SELECT entity_id, kind, value_norm
        FROM entity_key
        WHERE entity_id = ANY(%s)
        """,
        (entity_ids,),
    ).fetchall()

    keys_by_entity: dict[str, list[tuple[str, str]]] = {}
    for kr in key_rows:
        keys_by_entity.setdefault(str(kr["entity_id"]), []).append(
            (str(kr["kind"]), str(kr["value_norm"]))
        )

    profiles = [
        EntityProfile(
            id=str(r["id"]),
            type=str(r["type"]),
            canonical_name=str(r["canonical_name"]),
            keys=tuple(keys_by_entity.get(str(r["id"]), [])),
        )
        for r in entity_rows
    ]
    return [c.to_dict() for c in score_candidates(profiles, limit=limit)]


def _fetch_entity_keys(conn, entity_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT id, kind, value_norm, value_raw, confidence
        FROM entity_key
        WHERE entity_id = %s
        ORDER BY kind, value_norm
        """,
        (entity_id,),
    ).fetchall()
    return [queries.to_jsonable(dict(r)) for r in rows]


def merge_entities(
    conn,
    workspace_id: str,
    *,
    from_id: str,
    into_id: str,
    reason: str,
    actor_id: str | None = None,
    actor_label: str | None = None,
    approval_id: str | None = None,
    human_confirmed: bool = False,
) -> dict[str, Any]:
    """Merge ``from_id`` into ``into_id`` and record an audit_log entry with before/after keys."""
    if str(from_id) == str(into_id):
        raise ValueError("from_id and into_id must be distinct")

    src = conn.execute(
        """
        SELECT id, type, canonical_name, merged_into
        FROM entity
        WHERE workspace_id = %s AND id = %s
        """,
        (workspace_id, from_id),
    ).fetchone()
    if src is None:
        raise ValueError(f"source entity not found: {from_id}")
    if src.get("merged_into") is not None:
        raise ValueError(f"source entity already merged: {from_id}")

    dst = conn.execute(
        """
        SELECT id, type, canonical_name, merged_into
        FROM entity
        WHERE workspace_id = %s AND id = %s
        """,
        (workspace_id, into_id),
    ).fetchone()
    if dst is None:
        raise ValueError(f"target entity not found: {into_id}")
    if dst.get("merged_into") is not None:
        raise ValueError(f"target entity already merged: {into_id}")

    validate_merge_policy(
        str(src["type"]),
        str(dst["type"]),
        approval_id=approval_id,
        human_confirmed=human_confirmed,
    )

    before_from_keys = _fetch_entity_keys(conn, from_id)
    before_into_keys = _fetch_entity_keys(conn, into_id)
    before_keys = {
        "from_entity_id": str(from_id),
        "into_entity_id": str(into_id),
        "from_keys": before_from_keys,
        "into_keys": before_into_keys,
    }

    conn.execute(
        """
        UPDATE entity_key
        SET entity_id = %s
        WHERE entity_id = %s
        """,
        (into_id, from_id),
    )

    conn.execute(
        """
        UPDATE entity
        SET merged_into = %s, updated_at = now()
        WHERE id = %s AND workspace_id = %s
        """,
        (into_id, from_id, workspace_id),
    )

    merge_row = conn.execute(
        """
        INSERT INTO entity_merge (
            workspace_id, source_entity, target_entity,
            moved_keys, moved_edges, rationale, actor_id, approval_id
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id, created_at
        """,
        (
            workspace_id,
            from_id,
            into_id,
            Jsonb(before_from_keys),
            Jsonb([]),
            reason,
            actor_id,
            approval_id,
        ),
    ).fetchone()
    merge_id = str(merge_row["id"])

    after_keys = {
        "from_entity_id": str(from_id),
        "into_entity_id": str(into_id),
        "from_keys": [],
        "into_keys": before_into_keys + before_from_keys,
    }

    queries.write_audit(
        conn,
        workspace_id,
        actor_id=actor_id,
        actor_label=actor_label or "system",
        action="entity.merged",
        resource_type="entity_merge",
        resource_id=merge_id,
        detail={
            "from_id": str(from_id),
            "into_id": str(into_id),
            "entity_type": str(src["type"]),
            "reason": reason,
            "approval_id": approval_id,
            "human_confirmed": human_confirmed,
            "before_keys": before_keys,
            "after_keys": after_keys,
        },
    )

    return {
        "merge_id": merge_id,
        "from_id": str(from_id),
        "into_id": str(into_id),
        "moved_keys": before_from_keys,
        "before_keys": before_keys,
        "after_keys": after_keys,
        "created_at": merge_row.get("created_at"),
    }


def split_entity(
    conn,
    workspace_id: str,
    *,
    merge_id: str,
    reason: str,
    actor_id: str | None = None,
    actor_label: str | None = None,
) -> dict[str, Any]:
    """Reverse an earlier ``entity_merge``, restoring keys and ``merged_into = NULL``."""
    merge_row = conn.execute(
        """
        SELECT id, source_entity, target_entity, moved_keys, reversed_at
        FROM entity_merge
        WHERE id = %s AND workspace_id = %s
        """,
        (merge_id, workspace_id),
    ).fetchone()
    if merge_row is None:
        raise ValueError(f"merge record not found: {merge_id}")
    if merge_row.get("reversed_at") is not None:
        raise ValueError(f"merge record already reverted: {merge_id}")

    from_id = str(merge_row["source_entity"])
    into_id = str(merge_row["target_entity"])
    moved_keys = list(merge_row.get("moved_keys") or [])
    key_ids = [str(k["id"]) for k in moved_keys if isinstance(k, dict) and k.get("id")]

    before_keys = {
        "from_entity_id": from_id,
        "into_entity_id": into_id,
        "from_keys": _fetch_entity_keys(conn, from_id),
        "into_keys": _fetch_entity_keys(conn, into_id),
    }

    conn.execute(
        """
        UPDATE entity
        SET merged_into = NULL, updated_at = now()
        WHERE id = %s AND workspace_id = %s
        """,
        (from_id, workspace_id),
    )

    if key_ids:
        conn.execute(
            """
            UPDATE entity_key
            SET entity_id = %s
            WHERE id = ANY(%s)
            """,
            (from_id, key_ids),
        )

    conn.execute(
        """
        UPDATE entity_merge
        SET reversed_at = now()
        WHERE id = %s AND workspace_id = %s
        """,
        (merge_id, workspace_id),
    )

    after_keys = {
        "from_entity_id": from_id,
        "into_entity_id": into_id,
        "from_keys": _fetch_entity_keys(conn, from_id),
        "into_keys": _fetch_entity_keys(conn, into_id),
    }

    queries.write_audit(
        conn,
        workspace_id,
        actor_id=actor_id,
        actor_label=actor_label or "system",
        action="entity.split",
        resource_type="entity_merge",
        resource_id=str(merge_id),
        detail={
            "merge_id": str(merge_id),
            "from_id": from_id,
            "into_id": into_id,
            "reason": reason,
            "restored_key_ids": key_ids,
            "before_keys": before_keys,
            "after_keys": after_keys,
        },
    )

    return {
        "merge_id": str(merge_id),
        "from_id": from_id,
        "into_id": into_id,
        "restored_key_ids": key_ids,
        "before_keys": before_keys,
        "after_keys": after_keys,
        "reverted": True,
    }


def list_saved_views(
    conn,
    workspace_id: str,
    *,
    surface: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """List saved views for ``workspace_id``."""
    clamped_limit = max(1, min(int(limit), 500))
    if surface:
        rows = conn.execute(
            """
            SELECT id, workspace_id, name, surface, config, created_by, created_at
            FROM saved_view
            WHERE workspace_id = %s AND surface = %s
            ORDER BY created_at DESC
            LIMIT %s
            """,
            (workspace_id, surface, clamped_limit),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT id, workspace_id, name, surface, config, created_by, created_at
            FROM saved_view
            WHERE workspace_id = %s
            ORDER BY created_at DESC
            LIMIT %s
            """,
            (workspace_id, clamped_limit),
        ).fetchall()
    return [dict(r) for r in rows]


def create_saved_view(
    conn,
    workspace_id: str,
    *,
    name: str,
    surface: str = "graph",
    config: dict[str, Any] | None = None,
    actor_id: str | None = None,
    actor_label: str | None = None,
) -> dict[str, Any]:
    """Persist a saved view and write an audit_log entry with before/after keys."""
    cfg = dict(config or {})
    row = conn.execute(
        """
        INSERT INTO saved_view (workspace_id, name, surface, config, created_by)
        VALUES (%s, %s, %s, %s, %s)
        RETURNING id, workspace_id, name, surface, config, created_by, created_at
        """,
        (workspace_id, name, surface, Jsonb(cfg), actor_id),
    ).fetchone()
    view = dict(row)
    view_id = str(view["id"])

    queries.write_audit(
        conn,
        workspace_id,
        actor_id=actor_id,
        actor_label=actor_label or "system",
        action="saved_view.created",
        resource_type="saved_view",
        resource_id=view_id,
        detail={
            "before": None,
            "after": {
                "id": view_id,
                "name": name,
                "surface": surface,
                "config": cfg,
            },
        },
    )
    return view
