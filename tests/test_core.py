"""Unit tests for the pure core: vocab, models, normalizers, extraction.

Nothing here touches a database or the network. These tests pin the identity
contract — the behaviour the Phase 1 acceptance criteria are written against.
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from packages.core import (  # noqa: E402
    NormalizationError,
    ObservationEnvelope,
    extract_entity_refs,
    normalize_domain,
    normalize_email,
    normalize_ip,
    normalize_key,
    normalize_phone,
    parse_observation_file,
    relation_pairs,
)
from packages.core.models import EnvelopeError, MAX_PAYLOAD_BYTES, sha256_text  # noqa: E402


def _hash() -> str:
    return sha256_text("payload")


def _envelope(**over) -> ObservationEnvelope:
    fields = dict(
        adapter="test",
        adapter_version="1.0.0",
        source_hash=_hash(),
        payload={"victim_domain": "acme.example"},
    )
    fields.update(over)
    return ObservationEnvelope(**fields)


class NormalizerTests(unittest.TestCase):
    def test_email_identity_is_case_insensitive(self):
        self.assertEqual(
            normalize_email("JSmith@Acme.Example"),
            normalize_email("jsmith@acme.example"),
        )
        self.assertEqual(normalize_email("JSmith@Acme.Example"), "jsmith@acme.example")

    def test_domain_strips_www_and_lowercases(self):
        self.assertEqual(normalize_domain("WWW.Acme.Example"), "acme.example")
        self.assertEqual(normalize_domain("https://acme.example/path"), "acme.example")

    def test_domain_keeps_subdomains(self):
        self.assertEqual(normalize_domain("mail.acme.example"), "mail.acme.example")
        self.assertNotEqual(
            normalize_domain("mail.acme.example"),
            normalize_domain("acme.example"),
        )

    def test_domain_rejects_single_label_and_ip(self):
        with self.assertRaises(NormalizationError):
            normalize_domain("localhost")
        with self.assertRaises(NormalizationError):
            normalize_domain("192.0.2.10")

    def test_email_derives_domain_but_strips_www_off(self):
        # Emails must not silently drop a leading label.
        self.assertEqual(normalize_email("a@www.acme.example"), "a@www.acme.example")

    def test_phone_defaults_to_nanp(self):
        self.assertEqual(normalize_phone("(212) 555-0100"), "+12125550100")
        self.assertEqual(normalize_phone("+442071838750"), "+442071838750")

    def test_ip_canonicalises(self):
        self.assertEqual(
            normalize_ip("2001:0DB8:0000:0000:0000:0000:0000:0001"),
            "2001:db8::1",
        )

    def test_normalize_key_sets_entity_type(self):
        key = normalize_key("email", "JSmith@Acme.Example")
        self.assertEqual(key.kind, "email")
        self.assertEqual(key.value_norm, "jsmith@acme.example")
        self.assertEqual(key.entity_type, "email")

    def test_unknown_kind_raises(self):
        with self.assertRaises(NormalizationError):
            normalize_key("nonsense", "x")


class ModelTests(unittest.TestCase):
    def test_accepts_tier_c(self):
        # Tier C is storable: credential findings are kept, not dropped.
        env = _envelope(taint="C")
        self.assertEqual(env.taint, "C")

    def test_rejects_unknown_taint(self):
        with self.assertRaises(EnvelopeError):
            _envelope(taint="Z")

    def test_rejects_non_sha256_source_hash(self):
        with self.assertRaises(EnvelopeError):
            _envelope(source_hash="not-a-hash")

    def test_rejects_oversize_payload(self):
        big = {"blob": "x" * (MAX_PAYLOAD_BYTES + 10)}
        with self.assertRaises(EnvelopeError):
            _envelope(payload=big)

    def test_accepts_flat_and_nested_source(self):
        flat = _envelope().to_dict()
        nested = {
            "adapter": "test",
            "adapter_version": "1.0.0",
            "source": {"response_hash": "sha256:" + _hash(), "uri": "https://x"},
            "payload": {"victim_domain": "acme.example"},
        }
        a = ObservationEnvelope.from_dict(flat)
        b = ObservationEnvelope.from_dict(nested)
        self.assertEqual(a.source_hash, b.source_hash)
        self.assertEqual(b.source_uri, "https://x")
        self.assertEqual(a.source_hash, _hash())


class ParsingTests(unittest.TestCase):
    def test_parse_single_list_and_wrapped(self):
        one = _envelope().to_dict()
        self.assertEqual(len(parse_observation_file(json.dumps(one))), 1)
        self.assertEqual(len(parse_observation_file(json.dumps([one, one]))), 2)
        self.assertEqual(
            len(parse_observation_file(json.dumps({"observations": [one]}))), 1
        )

    def test_parse_ndjson(self):
        line = json.dumps(_envelope().to_dict())
        self.assertEqual(len(parse_observation_file(line + "\n" + line)), 2)

    def test_parse_empty(self):
        self.assertEqual(parse_observation_file("   \n"), [])


class ExtractionTests(unittest.TestCase):
    def test_typed_fields_and_group_relation(self):
        env = _envelope(
            payload={
                "victim_domain": "https://www.acme.example",
                "group_slug": "LockBit",
                "victim_country": "GB",
            }
        )
        refs = extract_entity_refs(env)
        by_role = {r.role: r for r in refs}
        self.assertIn("claim_group", by_role)
        self.assertIn("victim_domain", by_role)
        self.assertEqual(by_role["victim_domain"].value_norm, "acme.example")
        self.assertEqual(by_role["claim_group"].value_norm, "lockbit")

        pairs = relation_pairs(refs)
        self.assertEqual(len(pairs), 1)
        subject, predicate, obj, confidence = pairs[0]
        self.assertEqual(predicate, "claimed_victim")
        self.assertEqual(subject.value_norm, "lockbit")
        self.assertEqual(obj.value_norm, "acme.example")
        self.assertGreater(confidence, 0)

    def test_email_yields_domain(self):
        env = _envelope(payload={"description": "contact jsmith@acme.example"})
        refs = extract_entity_refs(env)
        kinds = {(r.kind, r.value_norm) for r in refs}
        self.assertIn(("email", "jsmith@acme.example"), kinds)
        self.assertIn(("domain", "acme.example"), kinds)

    def test_explicit_entities_win(self):
        env = _envelope(
            payload={"victim_domain": "acme.example"},
            entities=[{"kind": "domain", "value": "other.example", "role": "victim_domain"}],
        )
        refs = extract_entity_refs(env)
        victims = [r for r in refs if r.role == "victim_domain"]
        self.assertEqual(len(victims), 1)
        self.assertEqual(victims[0].value_norm, "other.example")

    def test_extraction_is_deduplicated(self):
        env = _envelope(
            payload={
                "victim_domain": "acme.example",
                "website": "https://acme.example/",
            }
        )
        refs = extract_entity_refs(env)
        matches = [r for r in refs if r.kind == "domain" and r.value_norm == "acme.example"]
        self.assertEqual(len(matches), 1)

    def test_no_group_means_no_relation(self):
        env = _envelope(payload={"victim_domain": "acme.example"})
        self.assertEqual(relation_pairs(extract_entity_refs(env)), [])


if __name__ == "__main__":
    unittest.main()
