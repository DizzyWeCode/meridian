"""HTTP-level tests for the FastAPI surface (Phase 1 acceptance).

These close the last Phase 1 acceptance item that was only proven at the DB
layer: `GET /v1/entities/{kind}/{value}/observations` must return the full
provenance chain over the wire. They also pin the double-ingest idempotence and
the degraded (Postgres-only) search path as the API sees them.

Skipped automatically when Postgres is unreachable, so a bare checkout still
runs `make test`:

    make up && make migrate && make test
"""

from __future__ import annotations

import os
import sys
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from packages.core.models import sha256_text  # noqa: E402
from packages.fabric.db import connect, is_available  # noqa: E402
from packages.fabric.writer import ensure_workspace  # noqa: E402

ADAPTER = "pytest_api"
TOKEN = f"apitoken{uuid.uuid4().hex[:10]}"
DOMAIN = f"{TOKEN}.example"


def _envelope() -> dict:
    return {
        "adapter": ADAPTER,
        "adapter_version": "1.0.0",
        "source_hash": sha256_text(f"api-{TOKEN}"),
        "source_uri": "https://dls.example/leak/api-fixture",
        "legal_basis": "Authorized API test fixture",
        "payload": {
            "victim_name": f"{TOKEN} Holdings",
            "victim_domain": f"https://www.{DOMAIN}/claim/1",
            "description": f"fixture payload carrying {TOKEN}",
        },
    }


def _cleanup(conn) -> None:
    conn.execute("DELETE FROM entity_edge WHERE observation_id IN "
                 "(SELECT id FROM observation WHERE adapter = %s)", (ADAPTER,))
    conn.execute("DELETE FROM observation WHERE adapter = %s", (ADAPTER,))
    conn.execute(
        "DELETE FROM entity WHERE id IN "
        "(SELECT entity_id FROM entity_key WHERE value_norm = %s)",
        (DOMAIN,),
    )
    conn.execute("DELETE FROM entity_key WHERE value_norm = %s", (DOMAIN,))


@unittest.skipUnless(is_available(), "Postgres is not reachable (run `make up && make migrate`)")
class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with connect() as conn:
            ensure_workspace(conn)
            _cleanup(conn)
            conn.commit()

        # Reads are open on loopback; mutating routes only need a token when
        # one is configured. Pin it off so the test exercises the default path.
        cls._saved_token = os.environ.pop("MERIDIAN_INTERNAL_TOKEN", None)
        from packages.api.app import app

        cls.client_cm = TestClient(app)
        cls.client = cls.client_cm.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client_cm.__exit__(None, None, None)
        if cls._saved_token is not None:
            os.environ["MERIDIAN_INTERNAL_TOKEN"] = cls._saved_token
        with connect() as conn:
            _cleanup(conn)
            conn.commit()

    # -- helpers ----------------------------------------------------------

    def _ingest(self, body) -> dict:
        resp = self.client.post("/v1/observations", json=body)
        self.assertEqual(resp.status_code, 200, resp.text)
        return resp.json()

    # -- health -----------------------------------------------------------

    def test_healthz_reports_db_and_search(self):
        resp = self.client.get("/healthz")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["status"], "ok", body)
        self.assertTrue(body["db"])
        self.assertIn("search", body)

    # -- Phase 1: double-ingest is idempotent over HTTP -------------------

    def test_double_ingest_deduplicates(self):
        envelope = _envelope()
        first = self._ingest(envelope)
        second = self._ingest(envelope)
        self.assertEqual(first["deduplicated"], 0, first)
        self.assertEqual(second["deduplicated"], 1, second)
        self.assertEqual(
            first["items"][0]["observation_id"],
            second["items"][0]["observation_id"],
        )

    # -- Phase 1: entity observations return full provenance --------------

    def test_entity_observations_return_full_provenance(self):
        self._ingest(_envelope())

        with connect() as conn:
            rows = conn.execute(
                "SELECT k.kind, k.value_norm FROM entity_key k "
                "WHERE k.value_norm = %s",
                (DOMAIN,),
            ).fetchall()
            self.assertTrue(rows, "expected the victim_domain entity to exist")
            kind, value = rows[0]["kind"], rows[0]["value_norm"]

        resp = self.client.get(f"/v1/entities/{kind}/{value}/observations")
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        self.assertGreaterEqual(body["count"], 1, body)

        item = next(
            (i for i in body["items"] if i["adapter"] == ADAPTER),
            None,
        )
        self.assertIsNotNone(item, f"{ADAPTER} row missing from {body}")

        provenance = [
            "adapter",
            "adapter_version",
            "schema_version",
            "source_uri",
            "source_hash",
            "collected_at",
            "observed_at",
            "taint",
            "legal_basis",
            "evidence_sha256",
            "evidence_size",
            "role",
        ]
        missing = [k for k in provenance if k not in item]
        self.assertEqual(missing, [], f"provenance fields missing: {missing}")
        self.assertEqual(item["source_hash"], sha256_text(f"api-{TOKEN}"))
        self.assertEqual(item["taint"], "A")
        self.assertTrue(item["legal_basis"])

        # The observation itself is reachable by id, with its payload.
        obs = self.client.get(f"/v1/observations/{item['id']}")
        self.assertEqual(obs.status_code, 200, obs.text)
        self.assertIn(TOKEN, obs.json()["payload"]["description"])

    # -- the entity catch-all must not shadow the sub-routes ---------------

    def test_entity_catch_all_and_neighbors_resolve(self):
        self._ingest(_envelope())
        base = f"/v1/entities/domain/{DOMAIN}"

        single = self.client.get(base)
        self.assertEqual(single.status_code, 200, single.text)
        self.assertEqual(single.json()["type"], "domain")

        neighbors = self.client.get(f"{base}/neighbors")
        self.assertEqual(neighbors.status_code, 200, neighbors.text)
        self.assertIn("count", neighbors.json())

        # Unknown entity still 404s on every shape, rather than falling
        # through to the catch-all and returning the wrong document.
        missing = self.client.get("/v1/entities/domain/does-not-exist.example/observations")
        self.assertEqual(missing.status_code, 404, missing.text)

    # -- Phase 1: search degrades to Postgres when Meili is bypassed ------

    def test_search_falls_back_to_postgres(self):
        self._ingest(_envelope())
        resp = self.client.get("/v1/search", params={"q": TOKEN, "meili": "false"})
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        self.assertTrue(body["backend"].startswith("postgres"), body["backend"])
        self.assertTrue(body["observations"], "Postgres FTS should find the fixture")

    # -- tools registry is exposed ----------------------------------------

    def test_tools_endpoint_lists_registry(self):
        resp = self.client.get("/v1/tools")
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        self.assertIn("items", body)
        self.assertIn("count", body)


if __name__ == "__main__":
    unittest.main()
