"""Authentication, RBAC, workspace isolation, and Phase 3 API tests.

Pure-stdlib tests for ``packages.api.auth`` always run. HTTP-level tests run
when both FastAPI/httpx and Postgres are reachable, skipping cleanly otherwise
just like ``tests/test_api.py``.
"""

from __future__ import annotations

import os
import sys
import time
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from packages.api import auth  # noqa: E402
from packages.core.models import sha256_text  # noqa: E402

try:
    from fastapi.testclient import TestClient  # noqa: E402
    from packages.fabric.db import connect, is_available  # noqa: E402

    _HAS_API_DEPS = True
except ImportError:
    _HAS_API_DEPS = False

    def is_available() -> bool:  # type: ignore[misc]
        return False


class AuthCryptoUnitTests(unittest.TestCase):
    """Stdlib-only tests for password hashing and HMAC session cookies."""

    def test_password_hash_and_verify_round_trip(self):
        stored = auth.hash_password("correct-horse-battery-staple")
        self.assertTrue(stored.startswith("pbkdf2_sha256$210000$"))
        self.assertTrue(auth.verify_password("correct-horse-battery-staple", stored))
        self.assertFalse(auth.verify_password("wrong-password", stored))

    def test_verify_password_fails_closed_on_malformed_hashes(self):
        for bad in ("", "plain", "bcrypt$10$aa$bb", "pbkdf2_sha256$notint$aa$bb", None):
            self.assertFalse(auth.verify_password("pw", bad))  # type: ignore[arg-type]

    def test_session_cookie_sign_and_verify_round_trip(self):
        prev = os.environ.get("MERIDIAN_SESSION_SECRET")
        os.environ["MERIDIAN_SESSION_SECRET"] = "unit-test-secret-do-not-use"
        try:
            expires = datetime.now(timezone.utc) + timedelta(hours=1)
            token = auth.sign_session("user-123", expires)
            verified = auth.verify_session(token)
            self.assertIsNotNone(verified)
            self.assertEqual(verified[0], "user-123")

            # Tampering with user_id or signature must fail closed.
            parts = token.split(".")
            self.assertIsNone(auth.verify_session(f"user-999.{parts[1]}.{parts[2]}"))
            self.assertIsNone(auth.verify_session(f"{parts[0]}.{parts[1]}.{'0' * 64}"))
            self.assertIsNone(auth.verify_session("malformed"))
            self.assertIsNone(auth.verify_session(None))

            # Expired token must fail closed.
            past = datetime.now(timezone.utc) - timedelta(seconds=10)
            expired_token = auth.sign_session("user-123", past)
            self.assertIsNone(auth.verify_session(expired_token, now=time.time()))
        finally:
            if prev is None:
                os.environ.pop("MERIDIAN_SESSION_SECRET", None)
            else:
                os.environ["MERIDIAN_SESSION_SECRET"] = prev


@unittest.skipUnless(
    _HAS_API_DEPS and is_available(),
    "FastAPI/psycopg/Postgres not available (run `make up && make migrate`)",
)
class ApiAuthIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._saved_require_auth = os.environ.get("MERIDIAN_REQUIRE_AUTH")
        cls._saved_secret = os.environ.get("MERIDIAN_SESSION_SECRET")
        cls._saved_internal = os.environ.pop("MERIDIAN_INTERNAL_TOKEN", None)

        os.environ["MERIDIAN_SESSION_SECRET"] = "test-session-secret-" + uuid.uuid4().hex

        cls.ws_x = str(uuid.uuid4())
        cls.ws_y = str(uuid.uuid4())
        cls.tag = uuid.uuid4().hex[:8]
        cls.password = "meridian-test-pw-" + cls.tag

        cls.users: dict[str, dict[str, str]] = {}
        pw_hash = auth.hash_password(cls.password)

        with connect() as conn:
            conn.execute(
                "INSERT INTO workspace (id, slug, name) VALUES (%s, %s, %s)",
                (cls.ws_x, f"test-ws-x-{cls.tag}", f"Test WS X {cls.tag}"),
            )
            conn.execute(
                "INSERT INTO workspace (id, slug, name) VALUES (%s, %s, %s)",
                (cls.ws_y, f"test-ws-y-{cls.tag}", f"Test WS Y {cls.tag}"),
            )

            specs = [
                ("x_owner", cls.ws_x, "owner", True),
                ("x_analyst", cls.ws_x, "analyst", True),
                ("x_reviewer", cls.ws_x, "reviewer", True),
                ("x_readonly", cls.ws_x, "readonly", True),
                ("x_inactive", cls.ws_x, "owner", False),
                ("y_owner", cls.ws_y, "owner", True),
            ]
            for key, ws_id, role, active in specs:
                uid = str(uuid.uuid4())
                email = f"{key}-{cls.tag}@example.test"
                conn.execute(
                    """
                    INSERT INTO app_user (id, workspace_id, email, display_name, role, password_hash, is_active)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    (uid, ws_id, email, key, role, pw_hash, active),
                )
                cls.users[key] = {
                    "id": uid,
                    "workspace_id": ws_id,
                    "email": email,
                    "role": role,
                }
            conn.commit()

        from packages.api.app import app

        cls.app = app

    @classmethod
    def tearDownClass(cls):
        if cls._saved_require_auth is None:
            os.environ.pop("MERIDIAN_REQUIRE_AUTH", None)
        else:
            os.environ["MERIDIAN_REQUIRE_AUTH"] = cls._saved_require_auth

        if cls._saved_secret is None:
            os.environ.pop("MERIDIAN_SESSION_SECRET", None)
        else:
            os.environ["MERIDIAN_SESSION_SECRET"] = cls._saved_secret

        if cls._saved_internal is not None:
            os.environ["MERIDIAN_INTERNAL_TOKEN"] = cls._saved_internal

        with connect() as conn:
            # Clean up mutable test rows without deleting `workspace` or `audit_log`,
            # since `audit_log` is append-only (`audit_log_immutable` rejects CASCADE deletes).
            ws_ids = (cls.ws_x, cls.ws_y)
            conn.execute(
                "DELETE FROM entity_edge WHERE workspace_id IN (%s, %s)", ws_ids
            )
            conn.execute(
                "DELETE FROM observation WHERE workspace_id IN (%s, %s)", ws_ids
            )
            conn.execute("DELETE FROM entity WHERE workspace_id IN (%s, %s)", ws_ids)
            conn.execute(
                "DELETE FROM evidence WHERE workspace_id IN (%s, %s)", ws_ids
            )
            conn.execute(
                "DELETE FROM investigation_case WHERE workspace_id IN (%s, %s)", ws_ids
            )
            conn.execute("DELETE FROM tool WHERE workspace_id IN (%s, %s)", ws_ids)
            conn.execute(
                "UPDATE app_user SET is_active = false WHERE workspace_id IN (%s, %s)",
                ws_ids,
            )
            conn.commit()

    def _client(self, *, require_auth: bool = True) -> TestClient:
        if require_auth:
            os.environ["MERIDIAN_REQUIRE_AUTH"] = "1"
        else:
            os.environ.pop("MERIDIAN_REQUIRE_AUTH", None)
        return TestClient(self.app)

    def _login(self, client: TestClient, key: str, password: str | None = None):
        return client.post(
            "/v1/auth/login",
            json={
                "email": self.users[key]["email"],
                "password": password if password is not None else self.password,
            },
        )

    # -- auth-off parity ----------------------------------------------------

    def test_auth_off_preserves_dev_open_endpoints(self):
        with self._client(require_auth=False) as client:
            for path in (
                "/healthz",
                "/v1/auth/me",
                "/v1/stats",
                "/v1/audit",
                "/v1/evidence",
                "/v1/approvals",
                "/v1/cases",
            ):
                resp = client.get(path)
                self.assertEqual(resp.status_code, 200, f"{path}: {resp.text}")

    # -- login / me / logout ------------------------------------------------

    def test_login_success_failure_cookie_roundtrip_and_logout(self):
        with self._client(require_auth=True) as client:
            # Unauthenticated protected routes reject with 401; /healthz stays open.
            self.assertEqual(client.get("/healthz").status_code, 200)
            self.assertEqual(client.get("/v1/auth/me").status_code, 401)
            self.assertEqual(client.get("/v1/stats").status_code, 401)

            # Wrong password / unknown user / inactive user all fail with 401.
            self.assertEqual(
                self._login(client, "x_owner", password="wrong").status_code, 401
            )
            self.assertEqual(
                client.post(
                    "/v1/auth/login",
                    json={"email": "nobody@example.test", "password": self.password},
                ).status_code,
                401,
            )
            self.assertEqual(self._login(client, "x_inactive").status_code, 401)

            # Valid login sets cookie and never returns password_hash.
            login_resp = self._login(client, "x_owner")
            self.assertEqual(login_resp.status_code, 200, login_resp.text)
            self.assertIn(auth.COOKIE_NAME, login_resp.cookies)
            self.assertNotIn("password_hash", login_resp.json()["user"])

            # Cookie round-trip succeeds on /v1/auth/me and /v1/stats.
            me_resp = client.get("/v1/auth/me")
            self.assertEqual(me_resp.status_code, 200, me_resp.text)
            self.assertTrue(me_resp.json()["authenticated"])
            self.assertEqual(me_resp.json()["user"]["id"], self.users["x_owner"]["id"])
            self.assertEqual(client.get("/v1/stats").status_code, 200)

            # Logout clears cookie and blocks subsequent /v1/auth/me.
            logout_resp = client.post("/v1/auth/logout")
            self.assertEqual(logout_resp.status_code, 200)
            self.assertEqual(client.get("/v1/auth/me").status_code, 401)

    # -- RBAC: reviewer / readonly denied writes with 403 -------------------

    def test_reviewer_and_readonly_denied_writes_with_403(self):
        obs_payload = {
            "adapter": "pytest_auth",
            "adapter_version": "1.0.0",
            "source_hash": sha256_text(f"rbac-{self.tag}"),
            "source_uri": "https://example.test/obs",
            "legal_basis": "Authorized RBAC test",
            "payload": {"victim_domain": f"rbac-{self.tag}.example"},
        }
        ev_payload = {
            "sha256": sha256_text(f"rbac-ev-{self.tag}"),
            "size_bytes": 128,
            "taint": "A",
        }
        case_payload = {
            "code": f"RBAC-{self.tag}",
            "title": "RBAC denied case",
            "legal_basis": "Authorized test",
            "auth_reference": "AUTH-RBAC",
        }

        for role_key in ("x_reviewer", "x_readonly"):
            with self._client(require_auth=True) as client:
                self.assertEqual(self._login(client, role_key).status_code, 200)
                # Reads succeed.
                for path in ("/v1/stats", "/v1/audit", "/v1/evidence", "/v1/approvals", "/v1/cases"):
                    self.assertEqual(client.get(path).status_code, 200, f"{role_key} {path}")

                # Writes are 403.
                self.assertEqual(client.post("/v1/cases", json=case_payload).status_code, 403)
                self.assertEqual(client.post("/v1/observations", json=obs_payload).status_code, 403)
                self.assertEqual(client.post("/v1/tools/sync").status_code, 403)
                self.assertEqual(client.post("/v1/evidence", json=ev_payload).status_code, 403)

    # -- evidence metadata + custody + taint 422 + workspace isolation ------

    def test_evidence_custody_taint_validation_and_workspace_isolation(self):
        ev_sha = sha256_text(f"ev-{self.tag}")
        case_code = f"ISO-{self.tag}"

        with self._client(require_auth=True) as client_x:
            self.assertEqual(self._login(client_x, "x_analyst").status_code, 200)

            # Create case in ws_x.
            c_resp = client_x.post(
                "/v1/cases",
                json={
                    "code": case_code,
                    "title": "Workspace X case",
                    "legal_basis": "Authorized test",
                    "auth_reference": "AUTH-ISO",
                },
            )
            self.assertEqual(c_resp.status_code, 200, c_resp.text)
            case_x_id = c_resp.json()["id"]

            # Invalid taint rejected with 422.
            bad_taint = client_x.post(
                "/v1/evidence",
                json={"sha256": ev_sha, "size_bytes": 10, "taint": "D"},
            )
            self.assertEqual(bad_taint.status_code, 422, bad_taint.text)

            # Valid taint A|B|C (test C) registers metadata + custody + audit.
            ev_resp = client_x.post(
                "/v1/evidence",
                json={
                    "sha256": ev_sha,
                    "size_bytes": 4096,
                    "taint": "C",
                    "case_id": case_x_id,
                    "original_name": "dump.txt",
                    "note": "initial acquisition",
                },
            )
            self.assertEqual(ev_resp.status_code, 201, ev_resp.text)
            ev_body = ev_resp.json()
            ev_id = ev_body["id"]
            self.assertEqual(ev_body["taint"], "C")
            self.assertEqual(ev_body["custody_count"], 1)
            self.assertEqual(len(ev_body["custody"]), 1)
            self.assertEqual(ev_body["custody"][0]["action"], "acquired")

            # Duplicate sha256 in same workspace -> 409.
            dup = client_x.post(
                "/v1/evidence",
                json={"sha256": ev_sha, "size_bytes": 4096, "taint": "C"},
            )
            self.assertEqual(dup.status_code, 409)

            # GET /v1/evidence/{id} returns it.
            self.assertEqual(client_x.get(f"/v1/evidence/{ev_id}").status_code, 200)

        # User in workspace Y cannot see workspace X's case, evidence, or stats.
        with self._client(require_auth=True) as client_y:
            self.assertEqual(self._login(client_y, "y_owner").status_code, 200)

            self.assertEqual(client_y.get(f"/v1/cases/{case_x_id}").status_code, 404)
            self.assertEqual(client_y.get(f"/v1/evidence/{ev_id}").status_code, 404)
            self.assertEqual(client_y.get("/v1/cases").json()["count"], 0)
            self.assertEqual(client_y.get("/v1/evidence").json()["count"], 0)
            self.assertEqual(client_y.get("/v1/approvals").json()["count"], 0)

            stats_y = client_y.get("/v1/stats").json()
            self.assertEqual(stats_y["cases"]["total"], 0)
            self.assertEqual(stats_y["evidence"]["count"], 0)

            # Cannot attach ws_y evidence to ws_x case.
            cross = client_y.post(
                "/v1/evidence",
                json={
                    "sha256": sha256_text(f"ev-y-{self.tag}"),
                    "size_bytes": 10,
                    "taint": "A",
                    "case_id": case_x_id,
                },
            )
            self.assertEqual(cross.status_code, 404)

    # -- audit_log rows for every state-changing route ----------------------

    def test_state_changing_routes_write_audit_log_rows(self):
        with self._client(require_auth=True) as client:
            self.assertEqual(self._login(client, "x_owner").status_code, 200)

            self.assertEqual(
                client.post(
                    "/v1/cases",
                    json={
                        "code": f"AUD-{self.tag}",
                        "title": "Audit case",
                        "legal_basis": "Authorized test",
                        "auth_reference": "AUTH-AUD",
                    },
                ).status_code,
                200,
            )
            self.assertEqual(
                client.post(
                    "/v1/evidence",
                    json={
                        "sha256": sha256_text(f"aud-ev-{self.tag}"),
                        "size_bytes": 64,
                        "taint": "B",
                    },
                ).status_code,
                201,
            )
            self.assertEqual(
                client.post(
                    "/v1/observations",
                    json={
                        "adapter": "pytest_auth_audit",
                        "adapter_version": "1.0.0",
                        "source_hash": sha256_text(f"aud-obs-{self.tag}"),
                        "source_uri": "https://example.test/aud",
                        "legal_basis": "Authorized audit test",
                        "payload": {"victim_domain": f"aud-{self.tag}.example"},
                    },
                ).status_code,
                200,
            )
            self.assertEqual(client.post("/v1/tools/sync").status_code, 200)
            self.assertEqual(client.post("/v1/auth/logout").status_code, 200)

            # Re-login to inspect /v1/audit.
            self.assertEqual(self._login(client, "x_owner").status_code, 200)
            audit_resp = client.get("/v1/audit", params={"limit": 100})
            self.assertEqual(audit_resp.status_code, 200, audit_resp.text)
            actions = {row["action"] for row in audit_resp.json()["items"]}
            for expected in (
                "auth.login",
                "case.created",
                "evidence.registered",
                "observation.ingest",
                "tools.synced",
                "auth.logout",
            ):
                self.assertIn(expected, actions, f"missing {expected} in {actions}")

    # -- scripts/set_password.py --------------------------------------------

    def test_set_password_script_updates_hash_and_allows_login(self):
        from scripts import set_password

        new_pw = "rotated-pw-" + self.tag
        rc = set_password.main(
            ["--user", self.users["x_readonly"]["id"], "--password", new_pw]
        )
        self.assertEqual(rc, 0)

        with self._client(require_auth=True) as client:
            self.assertEqual(self._login(client, "x_readonly", password=new_pw).status_code, 200)
            # Restore original password for any subsequent tests.
            set_password.main(
                ["--user", self.users["x_readonly"]["id"], "--password", self.password]
            )


if __name__ == "__main__":
    unittest.main()
