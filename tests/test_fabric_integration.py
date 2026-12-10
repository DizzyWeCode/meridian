"""Integration tests for the fabric against a live Postgres.

These are skipped automatically when the database is not reachable, so a bare
checkout still runs `make test`. To run them:

    make up && make migrate && make test

They exercise the Phase 1 acceptance criteria: double-ingest idempotence, entity
reuse, full provenance on entity observations, and Postgres-only search.
"""

from __future__ import annotations

import sys
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from packages.core.models import ObservationEnvelope  # noqa: E402
from packages.core.models import sha256_text  # noqa: E402
from packages.fabric import queries  # noqa: E402
from packages.fabric.db import connect, is_available  # noqa: E402
from packages.fabric.search import search_all  # noqa: E402
from packages.fabric.writer import ensure_workspace, ingest_observation  # noqa: E402

ADAPTER = "pytest_fabric"
UNIQUE_TOKEN = "zetaquuxfabric"


def _cleanup(conn) -> None:
    conn.execute(
        "DELETE FROM entity_edge WHERE observation_id IN "
        "(SELECT id FROM observation WHERE adapter = %s)",
        (ADAPTER,),
    )
    conn.execute("DELETE FROM observation WHERE adapter = %s", (ADAPTER,))


def _envelope(*, source_hash: str, case_id: str | None = None) -> ObservationEnvelope:
    return ObservationEnvelope(
        adapter=ADAPTER,
        adapter_version="1.0.0",
        source_hash=source_hash,
        source_uri="https://dls.example/leak/1",
        legal_basis="Authorized test fixture",
        case_id=case_id,
        payload={
            "victim_name": f"{UNIQUE_TOKEN} Holdings",
            "victim_domain": "https://www.Acme-Integration.example/path",
            "victim_country": "GB",
            "group_slug": "TestGroup",
            "description": "fixture for the fabric integration tests",
        },
    )


@unittest.skipUnless(is_available(), "Postgres is not reachable (run `make up && make migrate`)")
class FabricIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with connect() as conn:
            cls.workspace_id = ensure_workspace(conn)
            _cleanup(conn)
            conn.commit()

    @classmethod
    def tearDownClass(cls):
        with connect() as conn:
            _cleanup(conn)
            conn.commit()

    def test_ingest_is_idempotent(self):
        source_hash = sha256_text("idempotence-fixture")
        with connect() as conn:
            first = ingest_observation(conn, _envelope(source_hash=source_hash), self.workspace_id)
            conn.commit()
        with connect() as conn:
            second = ingest_observation(conn, _envelope(source_hash=source_hash), self.workspace_id)
            conn.commit()

        self.assertFalse(first.deduplicated)
        self.assertTrue(second.deduplicated)
        self.assertEqual(first.observation_id, second.observation_id)
        self.assertTrue(first.entity_ids)

    def test_entity_reuse_and_provenance(self):
        source_hash = sha256_text("provenance-fixture")
        with connect() as conn:
            result = ingest_observation(conn, _envelope(source_hash=source_hash), self.workspace_id)
            conn.commit()

        with connect() as conn:
            entity = queries.get_entity(conn, "domain", "acme-integration.example")
            self.assertIsNotNone(entity)
            rows = queries.entity_observations(conn, str(entity["id"]))
            conn.commit()

        self.assertTrue(rows)
        row = rows[0]
        self.assertEqual(row["source_uri"], "https://dls.example/leak/1")
        self.assertEqual(row["source_hash"], source_hash)
        self.assertEqual(row["legal_basis"], "Authorized test fixture")
        self.assertEqual(row["adapter"], ADAPTER)
        self.assertIn("collected_at", row)
        self.assertIn("observed_at", row)

    def test_entity_is_reused_across_observations(self):
        a = sha256_text("reuse-a")
        b = sha256_text("reuse-b")
        with connect() as conn:
            r1 = ingest_observation(conn, _envelope(source_hash=a), self.workspace_id)
            r2 = ingest_observation(conn, _envelope(source_hash=b), self.workspace_id)
            conn.commit()
        # The domain entity is identical in both observations.
        self.assertTrue(set(r1.entity_ids) & set(r2.entity_ids))

    def test_postgres_search_without_meili(self):
        with connect() as conn:
            ingest_observation(conn, _envelope(source_hash=sha256_text("search-fixture")), self.workspace_id)
            conn.commit()
            result = search_all(conn, UNIQUE_TOKEN, limit=20, prefer_meili=False)
            conn.commit()

        self.assertFalse(result["backend"].startswith("meilisearch"))
        self.assertTrue(result["observations"], "Postgres FTS should find the fixture payload")

    def test_case_create_list_and_show(self):
        code = f"PYT-{uuid.uuid4().hex[:8]}"
        with connect() as conn:
            created = queries.create_case(
                conn,
                self.workspace_id,
                code=code,
                title="Fabric integration case",
                legal_basis="Authorized test fixture",
                auth_reference="AUTH-PYTEST",
                client_ref="TEST",
            )
            conn.commit()

            listed = queries.list_cases(conn, self.workspace_id, limit=500)
            self.assertIn(code, {c["code"] for c in listed})

            fetched = queries.get_case(conn, self.workspace_id, code)
            self.assertIsNotNone(fetched)
            self.assertEqual(fetched["id"], created["id"])
            conn.commit()

        with connect() as conn:
            conn.execute("DELETE FROM investigation_case WHERE id = %s", (created["id"],))
            conn.commit()


if __name__ == "__main__":
    unittest.main()
