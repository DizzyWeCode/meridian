"""Tests for packages.fabric.graph and graph/entity API routes.

Exercises shortest path + observation provenance chains, bitemporal as_of edge
filtering, networkx centrality, ER candidates, reversible merge/split with
audit_log before/after keys, saved views, 2,000-node subgraph performance (< 2s),
and FastAPI HTTP endpoints.
"""

from __future__ import annotations

import sys
import time
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from packages.api import app as api_app  # noqa: E402
from packages.fabric import graph  # noqa: E402


class _FakeResult:
    def __init__(self, rows: list[dict[str, Any]] | None = None):
        self._rows = rows or []

    def fetchone(self) -> dict[str, Any] | None:
        return self._rows[0] if self._rows else None

    def fetchall(self) -> list[dict[str, Any]]:
        return list(self._rows)


def _unwrap_param(val: Any) -> Any:
    # Unwrap psycopg Jsonb wrapper if present.
    if hasattr(val, "obj"):
        return val.obj
    return val


class FakeGraphConn:
    """In-memory relational stub for graph & ER fabric operations."""

    def __init__(self, workspace_id: str = "ws-1"):
        self.workspace_id = workspace_id
        self.entities: dict[str, dict[str, Any]] = {}
        self.entity_keys: list[dict[str, Any]] = []
        self.edges: list[dict[str, Any]] = []
        self.observations: dict[str, dict[str, Any]] = {}
        self.merges: dict[str, dict[str, Any]] = {}
        self.saved_views: list[dict[str, Any]] = []
        self.audit_log: list[dict[str, Any]] = []
        self.committed = False
        self.rolled_back = False

    def commit(self) -> None:
        self.committed = True

    def rollback(self) -> None:
        self.rolled_back = True

    def add_entity(
        self,
        entity_id: str,
        entity_type: str,
        canonical_name: str,
        *,
        workspace_id: str | None = None,
        confidence: float = 0.9,
        risk: str = "low",
        taint: str = "A",
    ) -> None:
        self.entities[entity_id] = {
            "id": entity_id,
            "workspace_id": workspace_id or self.workspace_id,
            "type": entity_type,
            "canonical_name": canonical_name,
            "confidence": confidence,
            "risk": risk,
            "taint": taint,
            "merged_into": None,
            "updated_at": datetime.now(timezone.utc),
        }

    def add_key(
        self,
        key_id: str,
        entity_id: str,
        kind: str,
        value_norm: str,
        *,
        value_raw: str | None = None,
        confidence: float = 0.9,
    ) -> None:
        self.entity_keys.append(
            {
                "id": key_id,
                "entity_id": entity_id,
                "kind": kind,
                "value_norm": value_norm,
                "value_raw": value_raw or value_norm,
                "confidence": confidence,
            }
        )

    def add_observation(self, obs_id: str, adapter: str = "test_adapter", payload: dict | None = None) -> None:
        now = datetime.now(timezone.utc)
        self.observations[obs_id] = {
            "id": obs_id,
            "workspace_id": self.workspace_id,
            "case_id": None,
            "adapter": adapter,
            "adapter_version": "1.0.0",
            "source_uri": f"https://example.org/{obs_id}",
            "source_hash": "a" * 64,
            "collected_at": now,
            "observed_at": now,
            "taint": "A",
            "legal_basis": "authorized_investigation",
            "payload": payload or {"obs": obs_id},
        }

    def add_edge(
        self,
        edge_id: str,
        subject_id: str,
        predicate: str,
        object_id: str,
        *,
        observation_id: str | None = None,
        confidence: float = 0.9,
        valid_from: datetime | None = None,
        valid_to: datetime | None = None,
        recorded_at: datetime | None = None,
    ) -> None:
        self.edges.append(
            {
                "id": edge_id,
                "workspace_id": self.workspace_id,
                "subject_id": subject_id,
                "predicate": predicate,
                "object_id": object_id,
                "confidence": confidence,
                "taint": "A",
                "observation_id": observation_id,
                "valid_from": valid_from,
                "valid_to": valid_to,
                "recorded_at": recorded_at or datetime.now(timezone.utc),
            }
        )

    @staticmethod
    def _edge_matches_as_of(ed: dict[str, Any], as_of: datetime | None) -> bool:
        if as_of is None:
            return True
        vf = ed.get("valid_from")
        vt = ed.get("valid_to")
        rec = ed.get("recorded_at")
        if vf is not None and vf > as_of:
            return False
        if vt is not None and vt < as_of:
            return False
        if rec is not None and rec > as_of:
            return False
        return True

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> _FakeResult:
        q = " ".join(sql.split())

        if q.startswith("SELECT e.id, e.type, e.canonical_name, e.confidence, e.risk, e.taint FROM entity e"):
            ws_id = params[0]
            min_conf = float(params[1])
            idx = 2
            etype = None
            if "e.type = %s" in q:
                etype = params[idx]
                idx += 1
            limit = int(params[-1])
            rows = [
                {
                    "id": e["id"],
                    "type": e["type"],
                    "canonical_name": e["canonical_name"],
                    "confidence": e["confidence"],
                    "risk": e["risk"],
                    "taint": e["taint"],
                }
                for e in self.entities.values()
                if e["workspace_id"] == ws_id
                and e["merged_into"] is None
                and float(e["confidence"]) >= min_conf
                and (etype is None or e["type"] == etype)
            ]
            rows.sort(key=lambda r: (-float(r["confidence"]), str(r["id"])))
            return _FakeResult(rows[:limit])

        if q.startswith("SELECT ed.id, ed.subject_id, ed.predicate, ed.object_id"):
            ws_id = params[0]
            if "ed.subject_id = ANY(%s)" in q:
                subj_ids = set(params[1])
                obj_ids = set(params[2])
                min_conf = float(params[3])
                idx = 4
                pred = None
                if "ed.predicate = %s" in q:
                    pred = params[idx]
                    idx += 1
                as_of = params[idx] if "ed.recorded_at <= %s" in q else None
                rows = [
                    dict(ed)
                    for ed in self.edges
                    if ed["workspace_id"] == ws_id
                    and str(ed["subject_id"]) in subj_ids
                    and str(ed["object_id"]) in obj_ids
                    and float(ed["confidence"]) >= min_conf
                    and (pred is None or ed["predicate"] == pred)
                    and self._edge_matches_as_of(ed, as_of)
                ]
                rows.sort(key=lambda r: r["recorded_at"], reverse=True)
                return _FakeResult(rows)
            else:
                as_of = params[1] if "ed.recorded_at <= %s" in q else None
                rows = [
                    dict(ed)
                    for ed in self.edges
                    if ed["workspace_id"] == ws_id
                    and self.entities.get(str(ed["subject_id"]), {}).get("merged_into") is None
                    and self.entities.get(str(ed["object_id"]), {}).get("merged_into") is None
                    and self._edge_matches_as_of(ed, as_of)
                ]
                rows.sort(key=lambda r: (-float(r["confidence"]), r["recorded_at"]), reverse=False)
                return _FakeResult(rows)

        if q.startswith("SELECT id, type, canonical_name, confidence, risk, taint, merged_into FROM entity"):
            ws_id, eid = params[0], params[1]
            e = self.entities.get(str(eid))
            if e and e["workspace_id"] == ws_id:
                return _FakeResult([dict(e)])
            return _FakeResult([])

        if q.startswith("SELECT ed.id, ed.predicate, ed.confidence, ed.taint"):
            eid, ws_id = str(params[0]), params[1]
            as_of = params[4] if "ed.recorded_at <= %s" in q else None
            limit = int(params[-1])
            rows = []
            for ed in self.edges:
                if ed["workspace_id"] != ws_id:
                    continue
                if str(ed["subject_id"]) != eid and str(ed["object_id"]) != eid:
                    continue
                subj = self.entities.get(str(ed["subject_id"]))
                obj = self.entities.get(str(ed["object_id"]))
                if not subj or not obj or subj["merged_into"] is not None or obj["merged_into"] is not None:
                    continue
                if not self._edge_matches_as_of(ed, as_of):
                    continue
                rows.append(
                    {
                        **ed,
                        "subject_name": subj["canonical_name"],
                        "subject_type": subj["type"],
                        "subject_confidence": subj["confidence"],
                        "subject_risk": subj["risk"],
                        "object_name": obj["canonical_name"],
                        "object_type": obj["type"],
                        "object_confidence": obj["confidence"],
                        "object_risk": obj["risk"],
                        "direction": "out" if str(ed["subject_id"]) == eid else "in",
                    }
                )
            rows.sort(key=lambda r: r["recorded_at"], reverse=True)
            return _FakeResult(rows[:limit])

        if q.startswith("SELECT id, type, canonical_name, confidence, risk, taint FROM entity WHERE workspace_id = %s AND id = ANY(%s)"):
            ws_id, ids = params[0], set(params[1])
            rows = [dict(e) for e in self.entities.values() if e["workspace_id"] == ws_id and str(e["id"]) in ids]
            return _FakeResult(rows)

        if q.startswith("SELECT id, workspace_id, case_id, adapter"):
            ws_id, ids = params[0], set(params[1])
            rows = [dict(o) for o in self.observations.values() if o["workspace_id"] == ws_id and str(o["id"]) in ids]
            return _FakeResult(rows)

        if q.startswith("SELECT id, type, canonical_name FROM entity WHERE workspace_id = %s AND merged_into IS NULL AND type = ANY(%s)"):
            ws_id, types = params[0], set(params[1])
            rows = [
                {"id": e["id"], "type": e["type"], "canonical_name": e["canonical_name"]}
                for e in self.entities.values()
                if e["workspace_id"] == ws_id and e["merged_into"] is None and e["type"] in types
            ]
            return _FakeResult(rows)

        if q.startswith("SELECT entity_id, kind, value_norm FROM entity_key"):
            ids = set(params[0])
            rows = [dict(k) for k in self.entity_keys if str(k["entity_id"]) in ids]
            return _FakeResult(rows)

        if q.startswith("SELECT id, type, canonical_name, merged_into FROM entity"):
            ws_id, eid = params[0], str(params[1])
            e = self.entities.get(eid)
            if e and e["workspace_id"] == ws_id:
                return _FakeResult([dict(e)])
            return _FakeResult([])

        if q.startswith("SELECT id, kind, value_norm, value_raw, confidence FROM entity_key"):
            eid = str(params[0])
            rows = [dict(k) for k in self.entity_keys if str(k["entity_id"]) == eid]
            rows.sort(key=lambda r: (r["kind"], r["value_norm"]))
            return _FakeResult(rows)

        if q.startswith("UPDATE entity_key SET entity_id = %s WHERE entity_id = %s"):
            into_id, from_id = str(params[0]), str(params[1])
            for k in self.entity_keys:
                if str(k["entity_id"]) == from_id:
                    k["entity_id"] = into_id
            return _FakeResult([])

        if q.startswith("UPDATE entity_key SET entity_id = %s WHERE id = ANY(%s)"):
            target_id, key_ids = str(params[0]), set(params[1])
            for k in self.entity_keys:
                if str(k["id"]) in key_ids:
                    k["entity_id"] = target_id
            return _FakeResult([])

        if q.startswith("UPDATE entity SET merged_into = %s"):
            into_id, from_id, ws_id = params[0], str(params[1]), params[2]
            e = self.entities.get(from_id)
            if e and e["workspace_id"] == ws_id:
                e["merged_into"] = into_id
            return _FakeResult([])

        if q.startswith("UPDATE entity SET merged_into = NULL"):
            from_id, ws_id = str(params[0]), params[1]
            e = self.entities.get(from_id)
            if e and e["workspace_id"] == ws_id:
                e["merged_into"] = None
            return _FakeResult([])

        if q.startswith("INSERT INTO entity_merge"):
            merge_id = f"merge-{uuid.uuid4().hex[:8]}"
            now = datetime.now(timezone.utc)
            row = {
                "id": merge_id,
                "workspace_id": params[0],
                "source_entity": params[1],
                "target_entity": params[2],
                "moved_keys": _unwrap_param(params[3]),
                "moved_edges": _unwrap_param(params[4]),
                "rationale": params[5],
                "actor_id": params[6],
                "approval_id": params[7],
                "reversed_at": None,
                "created_at": now,
            }
            self.merges[merge_id] = row
            return _FakeResult([{"id": merge_id, "created_at": now}])

        if q.startswith("SELECT id, source_entity, target_entity, moved_keys, reversed_at FROM entity_merge"):
            merge_id, ws_id = str(params[0]), params[1]
            m = self.merges.get(merge_id)
            if m and m["workspace_id"] == ws_id:
                return _FakeResult([dict(m)])
            return _FakeResult([])

        if q.startswith("UPDATE entity_merge SET reversed_at = now()"):
            merge_id, ws_id = str(params[0]), params[1]
            m = self.merges.get(merge_id)
            if m and m["workspace_id"] == ws_id:
                m["reversed_at"] = datetime.now(timezone.utc)
            return _FakeResult([])

        if q.startswith("INSERT INTO saved_view"):
            view_id = f"view-{uuid.uuid4().hex[:8]}"
            now = datetime.now(timezone.utc)
            row = {
                "id": view_id,
                "workspace_id": params[0],
                "name": params[1],
                "surface": params[2],
                "config": _unwrap_param(params[3]),
                "created_by": params[4],
                "created_at": now,
            }
            self.saved_views.append(row)
            return _FakeResult([dict(row)])

        if q.startswith("SELECT id, workspace_id, name, surface, config, created_by, created_at FROM saved_view"):
            ws_id = params[0]
            surface = params[1] if "AND surface = %s" in q else None
            limit = int(params[-1])
            rows = [
                dict(v)
                for v in self.saved_views
                if v["workspace_id"] == ws_id and (surface is None or v["surface"] == surface)
            ]
            rows.sort(key=lambda r: r["created_at"], reverse=True)
            return _FakeResult(rows[:limit])

        if q.startswith("INSERT INTO audit_log"):
            self.audit_log.append(
                {
                    "workspace_id": params[0],
                    "actor_id": params[1],
                    "actor_label": params[2],
                    "action": params[3],
                    "resource_type": params[4],
                    "resource_id": params[5],
                    "detail": _unwrap_param(params[6]),
                    "at": datetime.now(timezone.utc),
                }
            )
            return _FakeResult([])

        raise AssertionError(f"Unexpected SQL in FakeGraphConn: {q}")


class GraphFabricTests(unittest.TestCase):
    def setUp(self):
        self.conn = FakeGraphConn()
        self.ws = "ws-1"
        self.t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.t1 = self.t0 + timedelta(days=1)
        self.t2 = self.t0 + timedelta(days=2)
        self.t3 = self.t0 + timedelta(days=3)
        self.t4 = self.t0 + timedelta(days=4)

        for eid, etype, name in [
            ("e1", "organization", "Alpha Corp"),
            ("e2", "domain", "alpha.example"),
            ("e3", "ip", "192.0.2.10"),
            ("e4", "organization", "Beta Corp"),
        ]:
            self.conn.add_entity(eid, etype, name)

        self.conn.add_observation("obs-1", payload={"fact": "alpha owns domain"})
        self.conn.add_observation("obs-2", payload={"fact": "domain resolves to ip"})
        self.conn.add_observation("obs-3", payload={"fact": "beta resolves to ip later"})

        self.conn.add_edge(
            "ed-1", "e1", "owns", "e2",
            observation_id="obs-1", valid_from=self.t1, valid_to=self.t3, recorded_at=self.t1,
        )
        self.conn.add_edge(
            "ed-2", "e2", "resolves_to", "e3",
            observation_id="obs-2", valid_from=self.t1, valid_to=None, recorded_at=self.t1,
        )
        self.conn.add_edge(
            "ed-3", "e4", "resolves_to", "e3",
            observation_id="obs-3", valid_from=self.t1, valid_to=None, recorded_at=self.t4,
        )

    def test_shortest_path_returns_ordered_chain_and_observations(self):
        res = graph.shortest_path(self.conn, self.ws, "e1", "e3")
        self.assertTrue(res["found"])
        self.assertEqual(res["length"], 2)
        self.assertEqual([n["id"] for n in res["nodes"]], ["e1", "e2", "e3"])
        self.assertEqual([e["id"] for e in res["edges"]], ["ed-1", "ed-2"])
        obs_ids = {o["id"] for o in res["observations"]}
        self.assertEqual(obs_ids, {"obs-1", "obs-2"})

    def test_as_of_bitemporal_edge_filtering(self):
        # At t2: ed-1 and ed-2 are valid & recorded; ed-3 is not recorded until t4
        sub_t2 = graph.get_subgraph(self.conn, self.ws, as_of=self.t2)
        self.assertEqual({e["id"] for e in sub_t2["edges"]}, {"ed-1", "ed-2"})

        # At t4: ed-1 expired at t3; ed-2 and ed-3 are active
        sub_t4 = graph.get_subgraph(self.conn, self.ws, as_of=self.t4)
        self.assertEqual({e["id"] for e in sub_t4["edges"]}, {"ed-2", "ed-3"})

        # Path e1 -> e3 exists at t2, not at t4 (since ed-1 expired at t3)
        self.assertTrue(graph.shortest_path(self.conn, self.ws, "e1", "e3", as_of=self.t2)["found"])
        self.assertFalse(graph.shortest_path(self.conn, self.ws, "e1", "e3", as_of=self.t4)["found"])

        # Neighbors of e3 at t2 only include e2 (not e4)
        nb_t2 = graph.get_neighbors(self.conn, self.ws, "e3", as_of=self.t2)
        self.assertEqual([n["id"] for n in nb_t2["neighbors"]], ["e2"])

    def test_centrality_identifies_bridge_nodes(self):
        cent = graph.compute_centrality(self.conn, self.ws)
        self.assertEqual(cent["node_count"], 4)
        by_id = {item["entity_id"]: item for item in cent["items"]}
        self.assertGreater(by_id["e2"]["betweenness_centrality"], 0.0)
        self.assertGreater(by_id["e3"]["betweenness_centrality"], 0.0)
        self.assertEqual(by_id["e1"]["betweenness_centrality"], 0.0)

    def test_reversible_merge_and_split_writes_audit_before_after_keys(self):
        self.conn.add_entity("org-a", "organization", "Acme Holdings LLC")
        self.conn.add_entity("org-b", "organization", "Acme Holdings")
        self.conn.add_key("k-1", "org-a", "domain", "acme.example")
        self.conn.add_key("k-2", "org-b", "email", "info@acme.example")

        merged = graph.merge_entities(
            self.conn,
            self.ws,
            from_id="org-a",
            into_id="org-b",
            reason="same organization",
            actor_label="analyst@local",
        )
        merge_id = merged["merge_id"]
        self.assertEqual(self.conn.entities["org-a"]["merged_into"], "org-b")
        self.assertTrue(all(k["entity_id"] == "org-b" for k in self.conn.entity_keys))

        merge_audit = [a for a in self.conn.audit_log if a["action"] == "entity.merged"][-1]
        self.assertEqual(len(merge_audit["detail"]["before_keys"]["from_keys"]), 1)
        self.assertEqual(len(merge_audit["detail"]["before_keys"]["into_keys"]), 1)
        self.assertEqual(merge_audit["detail"]["after_keys"]["from_keys"], [])
        self.assertEqual(len(merge_audit["detail"]["after_keys"]["into_keys"]), 2)

        split = graph.split_entity(
            self.conn,
            self.ws,
            merge_id=merge_id,
            reason="false positive",
            actor_label="analyst@local",
        )
        self.assertTrue(split["reverted"])
        self.assertIsNone(self.conn.entities["org-a"]["merged_into"])
        key_owners = {k["id"]: k["entity_id"] for k in self.conn.entity_keys}
        self.assertEqual(key_owners["k-1"], "org-a")
        self.assertEqual(key_owners["k-2"], "org-b")

        split_audit = [a for a in self.conn.audit_log if a["action"] == "entity.split"][-1]
        self.assertEqual(len(split_audit["detail"]["before_keys"]["into_keys"]), 2)
        self.assertEqual(len(split_audit["detail"]["after_keys"]["from_keys"]), 1)
        self.assertEqual(len(split_audit["detail"]["after_keys"]["into_keys"]), 1)

        with self.assertRaises(ValueError):
            graph.split_entity(self.conn, self.ws, merge_id=merge_id, reason="double split")

    def test_person_merge_requires_approval_and_confirmation(self):
        self.conn.add_entity("p-1", "person", "Alice")
        self.conn.add_entity("p-2", "person", "Alice")
        with self.assertRaises(PermissionError):
            graph.merge_entities(
                self.conn,
                self.ws,
                from_id="p-1",
                into_id="p-2",
                reason="unconfirmed",
            )
        res = graph.merge_entities(
            self.conn,
            self.ws,
            from_id="p-1",
            into_id="p-2",
            reason="verified",
            approval_id="apr-42",
            human_confirmed=True,
        )
        self.assertEqual(res["into_id"], "p-2")

    def test_subgraph_2000_nodes_performance_under_2s(self):
        big_conn = FakeGraphConn()
        for i in range(2000):
            big_conn.add_entity(f"n-{i}", "domain", f"host-{i}.example")
        for i in range(1999):
            big_conn.add_edge(f"edge-{i}", f"n-{i}", "resolves_to", f"n-{i+1}")

        start = time.perf_counter()
        sub = graph.get_subgraph(big_conn, "ws-1", limit=2000)
        elapsed = time.perf_counter() - start

        self.assertEqual(sub["node_count"], 2000)
        self.assertEqual(sub["edge_count"], 1999)
        self.assertLess(elapsed, 2.0)


class GraphApiRouteTests(unittest.TestCase):
    def setUp(self):
        self.conn = FakeGraphConn()
        self.conn.add_entity("o1", "organization", "Northstar LLC")
        self.conn.add_entity("o2", "organization", "Northstar Inc")
        self.conn.add_entity("p1", "person", "Bob Jones")
        self.conn.add_entity("p2", "person", "Bob Jones")
        self.conn.add_key("k1", "o1", "domain", "northstar.example")
        self.conn.add_key("k2", "o2", "domain", "northstar.example")
        self.conn.add_observation("obs-10")
        self.conn.add_edge("e10", "o1", "owns", "p1", observation_id="obs-10")

        def _fake_conn():
            yield self.conn

        api_app.app.dependency_overrides[api_app.get_conn] = _fake_conn
        api_app.app.dependency_overrides[api_app.require_user] = lambda: {
            "id": "u-1",
            "workspace_id": "ws-1",
            "role": "analyst",
            "email": "analyst@local",
        }
        api_app.app.dependency_overrides[api_app.require_write] = lambda: {
            "id": "u-1",
            "workspace_id": "ws-1",
            "role": "analyst",
            "email": "analyst@local",
        }
        self.client = TestClient(api_app.app)

    def tearDown(self):
        api_app.app.dependency_overrides.clear()

    def test_graph_endpoints_and_saved_views(self):
        r_sub = self.client.get("/v1/graph/subgraph")
        self.assertEqual(r_sub.status_code, 200)
        self.assertEqual(r_sub.json()["node_count"], 4)

        r_nb = self.client.get("/v1/graph/neighbors/o1")
        self.assertEqual(r_nb.status_code, 200)
        self.assertEqual(r_nb.json()["count"], 1)

        r_path = self.client.get("/v1/graph/path?src=o1&dst=p1")
        self.assertEqual(r_path.status_code, 200)
        self.assertTrue(r_path.json()["found"])
        self.assertEqual(len(r_path.json()["observations"]), 1)

        r_cent = self.client.get("/v1/graph/centrality")
        self.assertEqual(r_cent.status_code, 200)
        self.assertEqual(r_cent.json()["node_count"], 4)

        r_create_view = self.client.post(
            "/v1/graph/views",
            json={"name": "Default view", "surface": "graph", "config": {"zoom": 1.2}},
        )
        self.assertEqual(r_create_view.status_code, 201)
        self.assertEqual(self.conn.audit_log[-1]["action"], "saved_view.created")

        r_views = self.client.get("/v1/graph/views")
        self.assertEqual(r_views.status_code, 200)
        self.assertEqual(r_views.json()["count"], 1)

    def test_er_and_merge_split_endpoints(self):
        r_cand = self.client.get("/v1/er/candidates")
        self.assertEqual(r_cand.status_code, 200)
        self.assertGreaterEqual(r_cand.json()["count"], 1)

        r_person_deny = self.client.post(
            "/v1/entities/merge",
            json={"from_id": "p1", "into_id": "p2", "reason": "test"},
        )
        self.assertEqual(r_person_deny.status_code, 403)

        r_merge = self.client.post(
            "/v1/entities/merge",
            json={"from_id": "o1", "into_id": "o2", "reason": "same org"},
        )
        self.assertEqual(r_merge.status_code, 200)
        merge_id = r_merge.json()["merge_id"]

        r_split = self.client.post(
            "/v1/entities/split",
            json={"merge_id": merge_id, "reason": "undo"},
        )
        self.assertEqual(r_split.status_code, 200)
        self.assertTrue(r_split.json()["reverted"])


if __name__ == "__main__":
    unittest.main()
