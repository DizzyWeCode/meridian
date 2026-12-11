"""Pure unit tests for packages.core.er (entity resolution scoring & merge safety)."""

from __future__ import annotations

import ast
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from packages.core.er import (  # noqa: E402
    EntityProfile,
    name_similarity,
    normalize_name,
    score_candidates,
    score_pair,
    validate_merge_policy,
)


class ErPureBoundaryTests(unittest.TestCase):
    def test_er_module_has_no_io_imports(self):
        er_path = ROOT / "packages" / "core" / "er.py"
        tree = ast.parse(er_path.read_text(encoding="utf-8"))
        forbidden = {"os", "io", "pathlib", "psycopg", "socket", "urllib", "httpx", "requests", "subprocess"}
        imported: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        self.assertEqual(imported & forbidden, set())


class NameSimilarityTests(unittest.TestCase):
    def test_organization_suffix_stripping(self):
        self.assertEqual(
            normalize_name("Acme Holdings, LLC", entity_type="organization"),
            "acme",
        )
        sim = name_similarity(
            "Acme Holdings, LLC",
            "Acme Corp.",
            entity_type="organization",
        )
        self.assertGreaterEqual(sim, 0.99)

    def test_person_name_similarity(self):
        sim_close = name_similarity("Jane A. Doe", "Jane Doe", entity_type="person")
        sim_diff = name_similarity("Jane Doe", "Robert Smith", entity_type="person")
        self.assertGreater(sim_close, 0.70)
        self.assertLess(sim_diff, 0.40)

    def test_empty_names_return_zero(self):
        self.assertEqual(name_similarity("", "Acme"), 0.0)


class ErScoringTests(unittest.TestCase):
    def test_organization_shared_domain_and_name_scores_high(self):
        a = EntityProfile(
            id="org-1",
            type="organization",
            canonical_name="Northstar Logistics LLC",
            keys=(("domain", "northstar.example"),),
        )
        b = EntityProfile(
            id="org-2",
            type="organization",
            canonical_name="Northstar Logistics Inc",
            domains=("northstar.example",),
        )
        cand = score_pair(a, b)
        self.assertIsNotNone(cand)
        assert cand is not None
        self.assertEqual(cand.entity_type, "organization")
        self.assertGreaterEqual(cand.score, 0.80)
        signals = {r.signal for r in cand.reasons}
        self.assertIn("shared_domain", signals)
        self.assertIn("name_similarity", signals)
        self.assertTrue(cand.requires_approval)
        self.assertFalse(cand.auto_merge_eligible)

    def test_organization_moderate_score_is_auto_merge_eligible(self):
        a = EntityProfile(
            id="org-1",
            type="organization",
            canonical_name="Beta Trading",
            domains=("beta.example",),
        )
        b = EntityProfile(
            id="org-2",
            type="organization",
            canonical_name="Beta Global",
            domains=("beta.example",),
        )
        cand = score_pair(a, b, approval_threshold=0.90)
        self.assertIsNotNone(cand)
        assert cand is not None
        self.assertLess(cand.score, 0.90)
        self.assertFalse(cand.requires_approval)
        self.assertTrue(cand.auto_merge_eligible)

    def test_person_never_auto_merges_even_at_max_score(self):
        a = EntityProfile(
            id="p-1",
            type="person",
            canonical_name="Alice Vance",
            emails=("alice@example.org",),
            phones=("+15550100",),
        )
        b = EntityProfile(
            id="p-2",
            type="person",
            canonical_name="Alice Vance",
            keys=(("email", "alice@example.org"), ("phone", "+15550100")),
        )
        cand = score_pair(a, b, approval_threshold=0.99)
        self.assertIsNotNone(cand)
        assert cand is not None
        self.assertEqual(cand.score, 1.0)
        self.assertTrue(cand.requires_approval)
        self.assertFalse(cand.auto_merge_eligible)

    def test_mismatched_or_unsupported_types_return_none(self):
        person = EntityProfile(id="p-1", type="person", canonical_name="Acme")
        org = EntityProfile(id="o-1", type="organization", canonical_name="Acme")
        dom1 = EntityProfile(id="d-1", type="domain", canonical_name="acme.example")
        dom2 = EntityProfile(id="d-2", type="domain", canonical_name="acme.example")
        self.assertIsNone(score_pair(person, org))
        self.assertIsNone(score_pair(dom1, dom2))
        self.assertIsNone(score_pair(person, person))

    def test_score_candidates_orders_and_limits(self):
        profiles = [
            EntityProfile(id="p-1", type="person", canonical_name="John Smith", emails=("j@x.org",)),
            EntityProfile(id="p-2", type="person", canonical_name="John Smith", emails=("j@x.org",)),
            EntityProfile(id="o-1", type="organization", canonical_name="Delta Co", domains=("delta.io",)),
            EntityProfile(id="o-2", type="organization", canonical_name="Delta Ltd", domains=("delta.io",)),
            EntityProfile(id="o-3", type="organization", canonical_name="Unrelated", domains=("other.io",)),
        ]
        cands = score_candidates(profiles, limit=2)
        self.assertEqual(len(cands), 2)
        self.assertGreaterEqual(cands[0].score, cands[1].score)
        for cand in cands:
            if cand.entity_type == "person":
                self.assertTrue(cand.requires_approval)
                self.assertFalse(cand.auto_merge_eligible)


class PersonMergeSafetyTests(unittest.TestCase):
    def test_person_merge_requires_approval_and_confirmation(self):
        with self.assertRaises(PermissionError):
            validate_merge_policy("person", "person", approval_id=None, human_confirmed=False)
        with self.assertRaises(PermissionError):
            validate_merge_policy("person", "person", approval_id="apr-1", human_confirmed=False)
        with self.assertRaises(PermissionError):
            validate_merge_policy("person", "person", approval_id=None, human_confirmed=True)
        # Succeeds only when both are provided
        validate_merge_policy("person", "person", approval_id="apr-1", human_confirmed=True)

    def test_org_merge_allowed_without_approval_id(self):
        validate_merge_policy("organization", "organization", approval_id=None, human_confirmed=False)

    def test_cross_type_merge_rejected(self):
        with self.assertRaises(ValueError):
            validate_merge_policy("person", "organization", approval_id="apr-1", human_confirmed=True)


if __name__ == "__main__":
    unittest.main()
