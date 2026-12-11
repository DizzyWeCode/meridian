"""Phase 4 Merge Safety & Graph Export OPA policy contract tests."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
POLICY_DIR = ROOT / "policy"


def _find_opa() -> str | None:
    for candidate in (
        os.environ.get("OPA_BIN", "opa"),
        str(ROOT / "bin" / "opa"),
        "/tmp/opencode/opa",
    ):
        if not candidate:
            continue
        path = shutil.which(candidate) if os.sep not in candidate else candidate
        if path and Path(path).is_file() and os.access(path, os.X_OK):
            return path
    return None


class PolicyContractTests(unittest.TestCase):
    """Validates Phase 4 OPA merge safety & graph export invariants."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.opa = _find_opa()

    def _require_opa(self) -> str:
        if not self.opa:
            self.skipTest("OPA binary not installed")
        return self.opa

    def _eval(self, payload: dict) -> dict:
        opa = self._require_opa()
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
            json.dump(payload, fh)
            path = fh.name
        try:
            proc = subprocess.run(
                [
                    opa,
                    "eval",
                    "-i",
                    path,
                    "-d",
                    str(POLICY_DIR),
                    "data.meridian.authz",
                    "--format",
                    "json",
                ],
                capture_output=True,
                text=True,
                timeout=30,
            )
        finally:
            os.unlink(path)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)["result"][0]["expressions"][0]["value"]

    def _base(self, action: str, **over) -> dict:
        doc = {
            "action": action,
            "actor": {"id": "u1", "role": "analyst"},
            "resource": {"taint": "A"},
            "tool": {"name": "meridian", "taint_max": "B"},
            "case": {
                "id": "c1",
                "auth_reference": "AUTH-1",
                "classification": "confidential",
                "authorized_targets": ["example.org"],
            },
            "context": {},
        }
        doc.update(over)
        return doc

    def test_opa_bundle_unit_suite(self) -> None:
        opa = self._require_opa()
        proc = subprocess.run(
            [opa, "test", str(POLICY_DIR), "-v"],
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_merge_person_requires_approval_human_confirm_and_role(self) -> None:
        # Missing approval & human_confirmed
        out = self._eval(self._base("merge_person"))
        self.assertFalse(out["allow"])
        self.assertIn("person_merge_requires_approval", out["deny"])
        self.assertIn("person_merge_requires_human_confirmation", out["deny"])

        # Allowed for analyst and owner with approval, human_confirmed, reversible=true
        for role in ("analyst", "owner"):
            out = self._eval(
                self._base(
                    "merge_person",
                    actor={"id": f"u_{role}", "role": role},
                    context={
                        "approval_id": "ap1",
                        "human_confirmed": True,
                        "reversible": True,
                    },
                )
            )
            self.assertTrue(out["allow"], (role, out))

        # Denied for reviewer and readonly
        for role in ("reviewer", "readonly"):
            out = self._eval(
                self._base(
                    "merge_person",
                    actor={"id": f"u_{role}", "role": role},
                    context={
                        "approval_id": "ap1",
                        "human_confirmed": True,
                        "reversible": True,
                    },
                )
            )
            self.assertFalse(out["allow"], (role, out))
            self.assertIn("person_merge_role_insufficient", out["deny"])

    def test_merge_person_rejects_non_reversible(self) -> None:
        out = self._eval(
            self._base(
                "merge_person",
                actor={"id": "u_owner", "role": "owner"},
                context={
                    "approval_id": "ap1",
                    "human_confirmed": True,
                    "reversible": False,
                },
            )
        )
        self.assertFalse(out["allow"])
        self.assertIn("merge_must_be_reversible", out["deny"])

    def test_as_of_temporal_non_leakage(self) -> None:
        for action in ("graph_export", "export_evidence"):
            # Future recorded_at relative to as_of must be denied
            out = self._eval(
                self._base(
                    action,
                    actor={"id": "u_owner", "role": "owner"},
                    resource={"taint": "A", "recorded_at": "2026-12-11T00:00:01Z"},
                    context={"as_of": "2026-12-11T00:00:00Z"},
                )
            )
            self.assertFalse(out["allow"], (action, out))
            self.assertIn("as_of_future_leak", out["deny"])

            # Past or equal recorded_at is allowed
            out = self._eval(
                self._base(
                    action,
                    actor={"id": "u_rev", "role": "reviewer"},
                    resource={"taint": "A", "recorded_at": "2026-12-11T00:00:00Z"},
                    context={"as_of": "2026-12-11T00:00:00Z"},
                )
            )
            self.assertTrue(out["allow"], (action, out))

    def test_graph_export_tier_c_and_roles(self) -> None:
        # Tier-C without approval fails closed
        out = self._eval(
            self._base(
                "graph_export",
                actor={"id": "u_owner", "role": "owner"},
                resource={"taint": "C"},
            )
        )
        self.assertFalse(out["allow"])
        self.assertIn("tier_c_graph_export_requires_approval", out["deny"])

        # Tier-C with approval allowed for owner and reviewer
        for role in ("owner", "reviewer"):
            out = self._eval(
                self._base(
                    "graph_export",
                    actor={"id": f"u_{role}", "role": role},
                    resource={"taint": "C"},
                    context={"approval_id": "ap1"},
                )
            )
            self.assertTrue(out["allow"], (role, out))

        # readonly and analyst never allowed to export graph
        for role in ("readonly", "analyst"):
            out = self._eval(
                self._base(
                    "graph_export",
                    actor={"id": f"u_{role}", "role": role},
                    resource={"taint": "A"},
                    context={"approval_id": "ap1"},
                )
            )
            self.assertFalse(out["allow"], (role, out))
            self.assertIn("export_role_insufficient", out["deny"])

    def test_fail_closed_unknown_action_and_missing_role(self) -> None:
        out = self._eval(self._base("unknown_action"))
        self.assertFalse(out["allow"])
        self.assertIn("unknown_action", out["deny"])

        out = self._eval(self._base("graph_export", actor={"id": "u_none"}))
        self.assertFalse(out["allow"])
        self.assertIn("actor_role_missing", out["deny"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
