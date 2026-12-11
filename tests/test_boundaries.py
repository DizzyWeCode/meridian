"""MERIDIAN boundary tests.

These are the tests that must never regress: they assert the legal boundary and
the taint invariants at the boundary between an adapter and the fabric.

Run:
    python3 -m unittest discover -s tests -v

No network access is required. OPA-backed tests are skipped automatically when
the binary is not installed, so this suite is runnable on a bare checkout.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ADAPTERS = ROOT / "packages" / "adapters"
sys.path.insert(0, str(ADAPTERS))

import base as sdk  # noqa: E402
import ransomware_live as rl  # noqa: E402


def _manifest(**over) -> sdk.Manifest:
    fields = dict(
        name="test_adapter",
        version="1.0.0",
        kind="http_api",
        taint_max="A",
        hosts=["api.example.org"],
    )
    fields.update(over)
    return sdk.Manifest(**fields)


@contextmanager
def _env(**values):
    """Temporarily set/clear env vars; None clears."""
    saved = {k: os.environ.get(k) for k in values}
    try:
        for key, value in values.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        yield
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _obs(**over) -> sdk.Observation:
    fields = dict(
        adapter="test_adapter",
        adapter_version="1.0.0",
        source_uri="https://api.example.org/x",
        source_hash="a" * 64,
        taint="A",
        payload={"kind": "test"},
    )
    fields.update(over)
    return sdk.Observation(**fields)


class ManifestTests(unittest.TestCase):
    def test_accepts_tier_c_ceiling(self):
        m = _manifest(taint_max="C")
        self.assertEqual(m.taint_max, "C")

    def test_rejects_unknown_taint_ceiling(self):
        with self.assertRaises(sdk.ManifestError):
            _manifest(taint_max="Z")

    def test_rejects_bad_name(self):
        with self.assertRaises(sdk.ManifestError):
            _manifest(name="Test Adapter")

    def test_rejects_bad_version(self):
        with self.assertRaises(sdk.ManifestError):
            _manifest(version="1.0")

    def test_rejects_unknown_kind(self):
        with self.assertRaises(sdk.ManifestError):
            _manifest(kind="carrier_pigeon")

    def test_rejects_non_positive_rate(self):
        with self.assertRaises(sdk.ManifestError):
            _manifest(rate_limit_rps=0)

    def test_host_allowlist_exact_and_suffix(self):
        m = _manifest(hosts=["api.example.org", ".example.net"])
        self.assertTrue(m.allows_host("api.example.org"))
        self.assertTrue(m.allows_host("API.EXAMPLE.ORG"))
        self.assertTrue(m.allows_host("deep.example.net"))
        self.assertTrue(m.allows_host("example.net"))
        self.assertFalse(m.allows_host("evil.example.org.attacker.tld"))
        self.assertFalse(m.allows_host("example.org"))


class EmitTests(unittest.TestCase):
    def setUp(self):
        self.ctx = sdk.Context(_manifest(), egress_mode="tor")

    def test_tier_c_observation_accepted(self):
        # Tier C is storable: credential findings are kept, not dropped.
        ctx = sdk.Context(_manifest(taint_max="C"), egress_mode="tor")
        ok = ctx.emit(_obs(taint="C"))
        self.assertEqual(ok["taint"], "C")
        # ...but only within its own ceiling.
        with self.assertRaises(sdk.TaintViolation):
            self.ctx.emit(_obs(taint="C"))

    def test_taint_above_ceiling_rejected(self):
        ctx = sdk.Context(_manifest(taint_max="B"), egress_mode="tor")
        # Adapter is capped at A, so a B observation is above the ceiling.
        ctx_a = sdk.Context(_manifest(taint_max="A"), egress_mode="tor")
        with self.assertRaises(sdk.TaintViolation):
            ctx_a.emit(_obs(taint="B"))
        # Sanity: B is accepted at a B ceiling.
        ok = ctx.emit(_obs(taint="B"))
        self.assertEqual(ok["taint"], "B")

    def test_adapter_mismatch_rejected(self):
        with self.assertRaises(sdk.AdapterError):
            self.ctx.emit(_obs(adapter="someone_else"))

    def test_bad_source_hash_rejected(self):
        with self.assertRaises(sdk.AdapterError):
            self.ctx.emit(_obs(source_hash="not-a-hash"))
        with self.assertRaises(sdk.AdapterError):
            self.ctx.emit(_obs(source_hash="A" * 64))  # uppercase

    def test_payload_must_be_object(self):
        with self.assertRaises(sdk.AdapterError):
            self.ctx.emit(_obs(payload=["a", "list"]))

    def test_envelope_shape(self):
        env = self.ctx.emit(_obs())
        for key in (
            "schema_version",
            "adapter",
            "adapter_version",
            "source_uri",
            "source_hash",
            "collected_at",
            "taint",
            "payload",
        ):
            self.assertIn(key, env)
        self.assertEqual(env["schema_version"], sdk.SCHEMA_VERSION)
        self.assertEqual(env["taint"], "A")

    def test_case_bound_run_requires_legal_basis(self):
        ctx = sdk.Context(_manifest(), case_id="c1", egress_mode="tor")
        # Context refuses at fetch time; assert the guard directly.
        with self.assertRaises(sdk.PolicyDenied):
            ctx._guard("https://api.example.org/x")


class EgressGuardTests(unittest.TestCase):
    def test_payload_extension_denied(self):
        ctx = sdk.Context(_manifest(), egress_mode="tor")
        for url in (
            "https://api.example.org/leak.zip",
            "https://api.example.org/dump.sql",
            "https://api.example.org/archive.tar.gz?token=1",
            "https://api.example.org/data.CSV#frag",
        ):
            with self.subTest(url=url), self.assertRaises(sdk.PolicyDenied):
                ctx._guard(url)

    def test_non_http_scheme_denied(self):
        ctx = sdk.Context(_manifest(), egress_mode="tor")
        for url in ("file:///etc/passwd", "gopher://api.example.org/", "ftp://api.example.org/x"):
            with self.subTest(url=url), self.assertRaises(sdk.EgressError):
                ctx._guard(url)

    def test_host_not_allowlisted_denied(self):
        ctx = sdk.Context(_manifest(), egress_mode="tor")
        with self.assertRaises(sdk.EgressError):
            ctx._guard("https://evil.example.net/x")

    def test_tor_allows_clearnet_via_tor(self):
        ctx = sdk.Context(_manifest(), egress_mode="tor")
        self.assertEqual(ctx._guard("https://api.example.org/x"), "api.example.org")

    def test_tor_strict_refuses_clearnet(self):
        with _env(MERIDIAN_TOR_STRICT="1"):
            ctx = sdk.Context(_manifest(), egress_mode="tor")
            with self.assertRaises(sdk.EgressError):
                ctx._guard("https://api.example.org/x")

    def test_tor_strict_allows_onion(self):
        with _env(MERIDIAN_TOR_STRICT="1"):
            ctx = sdk.Context(_manifest(hosts=["abc.onion"]), egress_mode="tor")
            self.assertEqual(ctx._guard("http://abc.onion/topic"), "abc.onion")

    def test_default_egress_mode_is_tor(self):
        with _env(EGRESS_MODE=None, MERIDIAN_ALLOW_CLEARNET=None):
            ctx = sdk.Context(_manifest())
            self.assertEqual(ctx.egress_mode, "tor")

    def test_direct_denied_by_default(self):
        with _env(MERIDIAN_ALLOW_CLEARNET=None):
            with self.assertRaises(sdk.EgressError):
                sdk.Context(_manifest(), egress_mode="direct")

    def test_direct_allowed_with_explicit_opt_in(self):
        with _env(MERIDIAN_ALLOW_CLEARNET="1"):
            ctx = sdk.Context(_manifest(), egress_mode="direct")
            self.assertEqual(ctx.egress_mode, "direct")

    def test_tier_b_requires_tor(self):
        with _env(MERIDIAN_ALLOW_CLEARNET="1"):
            with self.assertRaises(sdk.EgressError):
                sdk.Context(_manifest(taint_max="B"), egress_mode="direct")

    def test_tier_b_cannot_use_implicit_direct(self):
        with _env(EGRESS_MODE="direct", MERIDIAN_ALLOW_CLEARNET="1"):
            with self.assertRaises(sdk.EgressError):
                sdk.Context(_manifest(taint_max="B"), egress_mode=None)

    def test_cleartext_http_denied_by_default(self):
        ctx = sdk.Context(_manifest(), egress_mode="tor")
        with self.assertRaises(sdk.EgressError):
            ctx._guard("http://api.example.org/x")

    def test_onion_http_allowed(self):
        ctx = sdk.Context(_manifest(hosts=["abc.onion"]), egress_mode="tor")
        self.assertEqual(ctx._guard("http://abc.onion/topic"), "abc.onion")

    def test_http_allowed_with_explicit_opt_in(self):
        with _env(MERIDIAN_ALLOW_HTTP="1"):
            ctx = sdk.Context(_manifest(), egress_mode="tor")
            self.assertEqual(ctx._guard("http://api.example.org/x"), "api.example.org")

    def test_killswitch(self):
        os.environ["MERIDIAN_EGRESS_KILLSWITCH"] = "1"
        try:
            ctx = sdk.Context(_manifest(), egress_mode="tor")
            with self.assertRaises(sdk.EgressError):
                ctx._guard("https://api.example.org/x")
        finally:
            os.environ.pop("MERIDIAN_EGRESS_KILLSWITCH", None)

    def test_unknown_egress_mode(self):
        with self.assertRaises(sdk.EgressError):
            sdk.Context(_manifest(), egress_mode="vpn")


class AnonymityTests(unittest.TestCase):
    def test_default_user_agent_is_browser_like(self):
        with _env(EGRESS_USER_AGENT=None):
            ctx = sdk.Context(_manifest(), egress_mode="tor")
            self.assertEqual(ctx.user_agent, sdk.DEFAULT_USER_AGENT)
            self.assertNotIn("MERIDIAN", ctx.user_agent)

    def test_caller_cannot_override_user_agent(self):
        ctx = sdk.Context(_manifest(), egress_mode="tor")
        hdrs = ctx._build_headers({"User-Agent": "fingerprint-me/9.9"})
        self.assertEqual(hdrs["User-Agent"], ctx.user_agent)
        self.assertIn("Accept-Language", hdrs)

    def test_each_context_gets_isolated_socks_credentials(self):
        a = sdk.Context(_manifest(), egress_mode="tor")
        b = sdk.Context(_manifest(), egress_mode="tor")
        self.assertNotEqual(a._socks_user, b._socks_user)
        self.assertNotEqual(a._socks_pass, b._socks_pass)

    def test_redirect_target_is_revalidated(self):
        ctx = sdk.Context(_manifest(), egress_mode="tor")
        handler = sdk._GuardedRedirectHandler(ctx._guard)
        with self.assertRaises(sdk.EgressError):
            handler.redirect_request(
                None, None, 302, None, None, "https://evil.example.net/x"
            )

    def test_redirects_are_capped(self):
        self.assertLessEqual(sdk.MAX_REDIRECTS, 10)

    def test_url_redaction_drops_query(self):
        out = sdk.redact_url("https://api.example.org/x?token=secret&a=1")
        self.assertNotIn("secret", out)
        self.assertIn("?<redacted>", out)


class RateLimitTests(unittest.TestCase):
    def test_bucket_rejects_zero_rate(self):
        with self.assertRaises(ValueError):
            sdk.TokenBucket(rate=0)

    def test_bucket_allows_burst_then_blocks(self):
        bucket = sdk.TokenBucket(rate=1.0, capacity=2)
        bucket.acquire()
        bucket.acquire()
        with self.assertRaises(sdk.EgressError):
            bucket.acquire(timeout=0.05)


class RansomwareLiveNormalizeTests(unittest.TestCase):
    ITEM = {
        "activity": "Manufacturing",
        "country": "gb",
        "data_size": None,
        "description": "A victim",
        "discovered": "2026-12-08T21:42:01.873356+00:00",
        "group_name": "play",
        "post_title": "Acme Ltd",
        "post_url": "http://abc.onion/topic.php?id=1",
        "published": "2026-12-08T21:41:46.662452+00:00",
        "ransom": None,
        "screenshot": "https://images.ransomware.live/victims/x.png",
        "website": "www.acme.example",
    }

    def test_payload_is_taint_a_and_metadata_only(self):
        p = rl.normalize(self.ITEM)
        self.assertEqual(p["taint"], "A")
        self.assertEqual(p["kind"], "dls_claim")
        self.assertEqual(p["group_slug"], "play")
        self.assertEqual(p["victim_domain"], "acme.example")
        self.assertEqual(p["victim_country"], "GB")
        # Sector is free text, lowercased by the adapter; the fabric canonicalizes
        # it against the sector vocabulary downstream (see docs/01-architecture.md).
        self.assertEqual(p["victim_sector"], "manufacturing")
        self.assertEqual(p["files"], [])
        # No field may carry file content.
        self.assertFalse(any(k in p for k in ("content", "bytes", "blob", "data_blob")))

    def test_dedupe_key_is_stable_and_source_independent(self):
        a = rl._dedupe_key(self.ITEM)
        b = rl._dedupe_key(dict(self.ITEM, description="changed"))
        self.assertEqual(a, b)
        c = rl._dedupe_key(dict(self.ITEM, post_url="http://abc.onion/topic.php?id=2"))
        self.assertNotEqual(a, c)

    def test_missing_fields_do_not_crash(self):
        p = rl.normalize({})
        self.assertEqual(p["group_slug"], "unknown")
        self.assertEqual(p["victim_name"], "unknown")

    def test_manifest_is_tier_a(self):
        self.assertEqual(rl.MANIFEST.taint_max, "A")
        self.assertIn("api.ransomware.live", rl.MANIFEST.hosts)


class PlayAndRegistryTests(unittest.TestCase):
    def test_play_is_parseable_and_ordered(self):
        try:
            import yaml  # type: ignore
        except ImportError:
            self.skipTest("PyYAML not installed")
        play = yaml.safe_load((ROOT / "plays" / "dls_watch.yaml").read_text())
        self.assertEqual(play["name"], "dls_watch")
        ids = [s["id"] for s in play["steps"]]
        self.assertEqual(len(ids), len(set(ids)), "step ids must be unique")
        known = set(ids)
        for step in play["steps"]:
            for dep in step.get("needs", []):
                self.assertIn(dep, known, f"{step['id']} needs unknown {dep}")
        self.assertIn("fetch_recent", ids)
        self.assertIn("evaluate_watch_rules", ids)

    def test_registry_tiers_are_valid(self):
        try:
            import yaml  # type: ignore
        except ImportError:
            self.skipTest("PyYAML not installed")
        reg = yaml.safe_load((ROOT / "packages" / "adapters" / "registry.yaml").read_text())
        for entry in reg["adapters"]:
            self.assertIn(entry["taint_max"], {"A", "B", "C"})
            self.assertIn(entry["status"], {"ready", "planned", "blocked"})
            self.assertIn(entry["disposition"], {"adopt", "wrap", "glue", "fork", "build"})


def _find_opa() -> str | None:
    for candidate in (os.environ.get("OPA_BIN", "opa"), str(ROOT / "bin" / "opa"),
                      "/tmp/opencode/opa"):
        if not candidate:
            continue
        path = shutil.which(candidate) if os.sep not in candidate else candidate
        if path and Path(path).is_file() and os.access(path, os.X_OK):
            return path
    return None


class PolicyTests(unittest.TestCase):
    """Drives the real Rego bundle when OPA is available."""

    @classmethod
    def setUpClass(cls):
        cls.opa = _find_opa()

    def _eval(self, payload: dict) -> dict:
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
            json.dump(payload, fh)
            path = fh.name
        try:
            out = subprocess.run(
                [self.opa, "eval", "-i", path, "-d", str(ROOT / "policy"),
                 "data.meridian.authz", "--format", "json"],
                capture_output=True, text=True, timeout=30,
            )
        finally:
            os.unlink(path)
        self.assertEqual(out.returncode, 0, out.stderr)
        result = json.loads(out.stdout)["result"][0]["expressions"][0]["value"]
        return result

    def _base(self, action: str, **over) -> dict:
        doc = {
            "action": action,
            "actor": {"id": "u1", "role": "analyst"},
            "resource": {},
            "tool": {"name": "t", "taint_max": "B"},
            "case": {"id": "c1", "auth_reference": "AUTH-1",
                     "classification": "confidential",
                     "authorized_targets": ["example.org"]},
            "context": {},
        }
        doc.update(over)
        return doc

    def test_tier_c_store_allowed(self):
        if not self.opa:
            self.skipTest("OPA not installed")
        # Tier C (breach content, credentials) is retained, not dropped.
        out = self._eval(self._base(
            "store_evidence",
            resource={"taint": "C", "sha256": "a" * 64, "size_bytes": 3},
        ))
        self.assertTrue(out["allow"], out)

    def test_unknown_taint_store_denied(self):
        if not self.opa:
            self.skipTest("OPA not installed")
        out = self._eval(self._base(
            "store_evidence",
            resource={"taint": "Z", "sha256": "a" * 64, "size_bytes": 3},
        ))
        self.assertFalse(out["allow"])
        self.assertIn("taint_not_storable", out["deny"])

    def test_payload_archive_fetch_denied(self):
        if not self.opa:
            self.skipTest("OPA not installed")
        out = self._eval(self._base(
            "fetch_url",
            resource={"taint": "A", "url": "https://example.org/leak.zip"},
        ))
        self.assertFalse(out["allow"])
        self.assertIn("payload_extension_forbidden", out["deny"])

    def test_tier_a_fetch_allowed(self):
        if not self.opa:
            self.skipTest("OPA not installed")
        out = self._eval(self._base(
            "fetch_url",
            resource={"taint": "A", "url": "https://api.ransomware.live/v1/recentvictims"},
        ))
        self.assertTrue(out["allow"], out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
