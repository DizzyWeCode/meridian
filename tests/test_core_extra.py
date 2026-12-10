"""Branch coverage for the pure core.

`test_core.py` pins the identity contract; this module drives the error paths and
less-common branches of the normalizers, models and extractor so that the core
package stays above the Phase 1 coverage target (>=85%).
"""

from __future__ import annotations

import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from packages.core import (  # noqa: E402
    NormalizationError,
    ObservationEnvelope,
    extract_entity_refs,
    normalize_domain,
    normalize_email,
    normalize_generic,
    normalize_ip,
    normalize_key,
    normalize_onion,
    normalize_phone,
    normalize_username,
    normalize_wallet,
    relation_pairs,
)
from packages.core.models import (  # noqa: E402
    EnvelopeError,
    IngestResult,
    NormalizedKey,
    dedupe_entity_refs,
    parse_observation_file,
    parse_timestamp,
    sha256_text,
)
from packages.core.extract import _strings  # noqa: E402

H = sha256_text("payload")


def _env(**over) -> ObservationEnvelope:
    fields = dict(
        adapter="test",
        adapter_version="1.0.0",
        source_hash=H,
        payload={"victim_domain": "acme.example"},
    )
    fields.update(over)
    return ObservationEnvelope(**fields)


class TextAndDomainTests(unittest.TestCase):
    def test_text_rejects_non_string_and_empty(self):
        for bad in (None, 5, ["x"]):
            with self.assertRaises(NormalizationError):
                normalize_domain(bad)  # type: ignore[arg-type]
        with self.assertRaises(NormalizationError):
            normalize_domain("   ")

    def test_domain_from_url_scheme_relative_and_email(self):
        self.assertEqual(normalize_domain("https://acme.example/x?y=1"), "acme.example")
        self.assertEqual(normalize_domain("//acme.example/x"), "acme.example")
        self.assertEqual(normalize_domain("user@acme.example"), "acme.example")

    def test_domain_trailing_and_leading_dots_stripped(self):
        self.assertEqual(normalize_domain(".acme.example."), "acme.example")

    def test_domain_empty_after_parse(self):
        with self.assertRaises(NormalizationError):
            normalize_domain("https://")

    def test_domain_too_long(self):
        with self.assertRaises(NormalizationError):
            normalize_domain(("a" * 60 + ".") * 5 + "com")

    def test_domain_empty_label(self):
        with self.assertRaises(NormalizationError):
            normalize_domain("acme..example")

    def test_domain_invalid_label(self):
        with self.assertRaises(NormalizationError):
            normalize_domain("-bad.example")

    def test_domain_onion_label_preserved(self):
        self.assertEqual(normalize_domain("abc.onion"), "abc.onion")

    def test_domain_idna(self):
        self.assertEqual(normalize_domain("münchen.example"), "xn--mnchen-3ya.example")

    def test_generic_rejects_whitespace(self):
        self.assertEqual(normalize_generic("rgroup", "LockBit"), "lockbit")
        with self.assertRaises(NormalizationError):
            normalize_generic("rgroup", "two words")


class EmailTests(unittest.TestCase):
    def test_email_requires_single_at(self):
        for bad in ("a@@b.com", "nope", "a@b@c.com"):
            with self.assertRaises(NormalizationError):
                normalize_email(bad)

    def test_email_local_errors(self):
        for bad in (
            "@acme.example",             # empty local
            ("a" * 65) + "@acme.example",  # too long
            ".a@acme.example",           # leading dot
            "a.@acme.example",           # trailing dot
            "a..b@acme.example",         # double dot
            'a"b@acme.example',          # invalid char
        ):
            with self.assertRaises(NormalizationError):
                normalize_email(bad)

    def test_email_too_long(self):
        local = "a" * 64
        domain = ".".join(["long"] * 40) + ".example"
        with self.assertRaises(NormalizationError):
            normalize_email(f"{local}@{domain}")


class PhoneTests(unittest.TestCase):
    def test_phone_no_digits(self):
        with self.assertRaises(NormalizationError):
            normalize_phone("not a phone")

    def test_phone_explicit_out_of_range(self):
        with self.assertRaises(NormalizationError):
            normalize_phone("+123")
        with self.assertRaises(NormalizationError):
            normalize_phone("+1234567890123456")

    def test_phone_ten_digits_needs_country(self):
        with self.assertRaises(NormalizationError):
            normalize_phone("2125550100", default_country="")

    def test_phone_eleven_digit_nanp(self):
        self.assertEqual(normalize_phone("12125550100"), "+12125550100")

    def test_phone_bare_country_code_range(self):
        self.assertEqual(normalize_phone("442071838750"), "+442071838750")

    def test_phone_unparseable(self):
        with self.assertRaises(NormalizationError):
            normalize_phone("12345")


class UsernameTests(unittest.TestCase):
    def test_username_from_url(self):
        self.assertEqual(
            normalize_username("https://www.twitter.com/SomeUser/"),
            "twitter/someuser",
        )

    def test_username_platform_slash(self):
        self.assertEqual(normalize_username("github/OctoCat"), "github/octocat")

    def test_username_at_handle_global(self):
        self.assertEqual(normalize_username("@Handle"), "global/handle")

    def test_username_explicit_platform(self):
        self.assertEqual(normalize_username("Handle", platform="Keybase"), "keybase/handle")

    def test_username_www_platform_becomes_global(self):
        self.assertEqual(normalize_username("www/handle"), "global/handle")

    def test_username_invalid_platform_and_handle(self):
        with self.assertRaises(NormalizationError):
            normalize_username("bad platform/handle")
        with self.assertRaises(NormalizationError):
            normalize_username("github/")
        with self.assertRaises(NormalizationError):
            normalize_username("github/has spaces")


class IpAndWalletTests(unittest.TestCase):
    def test_ip_invalid(self):
        with self.assertRaises(NormalizationError):
            normalize_ip("999.1.1.1")

    def test_wallet_chain_prefix(self):
        addr = "0x" + "A" * 40
        self.assertEqual(normalize_wallet(f"eth/{addr}"), f"eth/{addr.lower()}")

    def test_wallet_unsupported_chain(self):
        with self.assertRaises(NormalizationError):
            normalize_wallet("abc", chain="doge")

    def test_wallet_empty(self):
        with self.assertRaises(NormalizationError):
            normalize_wallet(" ")

    def test_wallet_eth_invalid(self):
        with self.assertRaises(NormalizationError):
            normalize_wallet("0xnothex", chain="eth")

    def test_wallet_btc_bech32_and_legacy(self):
        self.assertEqual(
            normalize_wallet("bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq", chain="btc"),
            "btc/bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq",
        )
        self.assertEqual(
            normalize_wallet("1BoatSLRHtKNngkdXEeobR76b53LETtpyT", chain="btc"),
            "btc/1BoatSLRHtKNngkdXEeobR76b53LETtpyT",
        )

    def test_wallet_btc_invalid(self):
        with self.assertRaises(NormalizationError):
            normalize_wallet("not-a-btc-address", chain="btc")

    def test_wallet_xmr_valid_and_invalid(self):
        good = "4" + "A" * 94
        self.assertEqual(normalize_wallet(good, chain="xmr"), f"xmr/{good}")
        with self.assertRaises(NormalizationError):
            normalize_wallet("4short", chain="xmr")

    def test_wallet_trx_valid_and_invalid(self):
        good = "T" + "A" * 33
        self.assertEqual(normalize_wallet(good, chain="trx"), f"trx/{good}")
        with self.assertRaises(NormalizationError):
            normalize_wallet("Xbad", chain="trx")

    def test_wallet_other_chain_passthrough(self):
        self.assertEqual(normalize_wallet("abc123", chain="other"), "other/abc123")


class OnionTests(unittest.TestCase):
    def test_onion_forms(self):
        self.assertEqual(normalize_onion("abcdefghijklmnop"), "abcdefghijklmnop.onion")
        self.assertEqual(
            normalize_onion("http://abcdefghijklmnop.onion/path"),
            "abcdefghijklmnop.onion",
        )

    def test_onion_invalid(self):
        with self.assertRaises(NormalizationError):
            normalize_onion("short.onion")


class NormalizeKeyTests(unittest.TestCase):
    def test_every_kind_resolves(self):
        cases = {
            "domain": "acme.example",
            "email": "a@acme.example",
            "phone": "+12125550100",
            "username": "github/octocat",
            "ip": "192.0.2.1",
            "wallet": "0x" + "a" * 40,
            "onion": "abcdefghijklmnop.onion",
            "doc": "sha256:" + "a" * 64,
            "rgroup": "LockBit",
            "acct": "SomeAccount",
        }
        for kind, value in cases.items():
            key = normalize_key(kind, value)
            self.assertEqual(key.kind, kind)
            self.assertTrue(key.value_norm)

    def test_username_display_is_handle(self):
        key = normalize_key("username", "github/OctoCat")
        self.assertEqual(key.value_norm, "github/octocat")
        self.assertEqual(key.canonical_name, "octocat")

    def test_doc_bad_digest(self):
        with self.assertRaises(NormalizationError):
            normalize_key("doc", "nothex")


class TimestampTests(unittest.TestCase):
    def test_none_and_empty(self):
        self.assertIsNone(parse_timestamp(None))
        self.assertIsNone(parse_timestamp(""))

    def test_datetime_and_epoch(self):
        dt = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.assertEqual(parse_timestamp(dt), dt)
        self.assertEqual(parse_timestamp(0).year, 1970)

    def test_z_suffix_and_naive(self):
        self.assertEqual(parse_timestamp("2026-01-01T00:00:00Z").tzinfo, timezone.utc)
        naive = parse_timestamp("2026-01-01T00:00:00")
        self.assertEqual(naive.tzinfo, timezone.utc)

    def test_invalid_string_and_type(self):
        with self.assertRaises(EnvelopeError):
            parse_timestamp("not-a-date")
        with self.assertRaises(EnvelopeError):
            parse_timestamp([1, 2])


class NormalizedKeyValidationTests(unittest.TestCase):
    def test_bad_kind(self):
        with self.assertRaises(EnvelopeError):
            NormalizedKey(kind="nope", value_norm="x", canonical_name="x", entity_type="domain")

    def test_bad_entity_type(self):
        with self.assertRaises(EnvelopeError):
            NormalizedKey(kind="domain", value_norm="x", canonical_name="x", entity_type="nope")

    def test_empty_value(self):
        with self.assertRaises(EnvelopeError):
            NormalizedKey(kind="domain", value_norm="", canonical_name="x", entity_type="domain")

    def test_confidence_range(self):
        with self.assertRaises(EnvelopeError):
            NormalizedKey(
                kind="domain", value_norm="a.example", canonical_name="a",
                entity_type="domain", confidence=2.0,
            )


class EnvelopeValidationTests(unittest.TestCase):
    def test_missing_adapter_and_version(self):
        with self.assertRaises(EnvelopeError):
            _env(adapter="")
        with self.assertRaises(EnvelopeError):
            _env(adapter_version="")

    def test_payload_must_be_dict(self):
        with self.assertRaises(EnvelopeError):
            _env(payload=["not", "a", "dict"])  # type: ignore[arg-type]

    def test_bad_schema(self):
        with self.assertRaises(EnvelopeError):
            _env(schema_version="observation/999")

    def test_from_dict_rejects_non_mapping(self):
        with self.assertRaises(EnvelopeError):
            ObservationEnvelope.from_dict(["x"])  # type: ignore[arg-type]

    def test_from_dict_data_fallback_and_hash_prefix(self):
        env = ObservationEnvelope.from_dict(
            {
                "adapter": "a",
                "adapter_version": "1",
                "source": {"response_hash": "sha256:" + H, "uri": "u",
                           "observed_at": "2026-01-01T00:00:00Z",
                           "retrieved_at": 0},
                "data": {"victim_domain": "acme.example"},
            }
        )
        self.assertEqual(env.source_hash, H)
        self.assertEqual(env.source_uri, "u")
        self.assertEqual(env.payload, {"victim_domain": "acme.example"})
        self.assertIsNotNone(env.observed_at)

    def test_from_dict_list_fields_type_check(self):
        base = {"adapter": "a", "adapter_version": "1", "source_hash": H,
                "payload": {"x": "y"}}
        with self.assertRaises(EnvelopeError):
            ObservationEnvelope.from_dict({**base, "entities": "nope"})
        with self.assertRaises(EnvelopeError):
            ObservationEnvelope.from_dict({**base, "claims": "nope"})

    def test_from_dict_meridian_schema_alias(self):
        env = ObservationEnvelope.from_dict(
            {"adapter": "a", "adapter_version": "1", "source_hash": H,
             "schema_version": "meridian.observation/1", "payload": {"x": "y"}}
        )
        self.assertEqual(env.schema_version, "observation/1")

    def test_from_json_rejects_list_and_bad_json(self):
        with self.assertRaises(EnvelopeError):
            ObservationEnvelope.from_json("[1,2,3]")
        with self.assertRaises(EnvelopeError):
            ObservationEnvelope.from_json("{bad json")

    def test_source_preview_variants(self):
        self.assertEqual(_env(payload={"description": "a   b"}).source_preview(), "a b")
        self.assertEqual(_env(payload={"victim_name": "Acme"}).source_preview(), "Acme")
        self.assertEqual(_env(payload={"description": 5}).source_preview(), "")
        self.assertEqual(_env(payload={"description": "x" * 300}).source_preview(10), "x" * 10)


class FileParsingTests(unittest.TestCase):
    def test_observations_not_a_list(self):
        with self.assertRaises(EnvelopeError):
            parse_observation_file(json.dumps({"observations": {"bad": 1}}))

    def test_ndjson_bad_line_reports_lineno(self):
        good = json.dumps(_env().to_dict())
        with self.assertRaises(EnvelopeError) as ctx:
            parse_observation_file(good + "\n{bad\n")
        self.assertIn("line 2", str(ctx.exception))

    def test_ndjson_skips_blank_lines(self):
        good = json.dumps(_env().to_dict())
        self.assertEqual(len(parse_observation_file(good + "\n\n" + good)), 2)


class ResultAndDedupeTests(unittest.TestCase):
    def test_ingest_result_roundtrip(self):
        r = IngestResult(observation_id="x", deduplicated=True, entity_ids=["a"], created_entities=1, edges=2)
        self.assertEqual(
            r.to_dict(),
            {"observation_id": "x", "deduplicated": True, "entity_ids": ["a"],
             "created_entities": 1, "edges": 2},
        )

    def test_dedupe_keeps_first_role(self):
        refs = extract_entity_refs(_env(payload={"victim_domain": "acme.example"}))
        dup = refs + refs
        deduped = dedupe_entity_refs(dup)
        self.assertEqual(len(deduped), len(refs))


class ExtractionBranchTests(unittest.TestCase):
    def test_strings_depth_and_length_limits(self):
        deep = {"a": {"b": {"c": {"d": {"e": {"f": "too-deep"}}}}}}
        self.assertEqual(list(_strings(deep)), [])
        self.assertEqual(list(_strings("x" * 1000)), [])
        nested = {"k": ["acme.example", {"m": "b.example"}]}
        self.assertEqual(
            sorted(_strings(nested)), ["acme.example", "b.example"]
        )

    def test_explicit_type_and_name_fallbacks_and_bad_confidence(self):
        env = _env(
            entities=[
                {"type": "domain", "name": "one.example", "confidence": "bad"},
                {"kind": "email", "value_raw": "x@y.example"},
            ]
        )
        refs = extract_entity_refs(env, scan_text=False)
        kinds = {(r.kind, r.value_norm) for r in refs}
        self.assertIn(("domain", "one.example"), kinds)
        self.assertIn(("email", "x@y.example"), kinds)

    def test_scan_text_false_skips_regex(self):
        env = _env(payload={"description": "contact a@b.example"})
        refs = extract_entity_refs(env, scan_text=False)
        self.assertNotIn(("email", "a@b.example"), {(r.kind, r.value_norm) for r in refs})

    def test_text_sweep_finds_onion_wallet_and_ip(self):
        btc = "1BoatSLRHtKNngkdXEeobR76b53LETtpyT"
        eth = "0x" + "a" * 40
        env = _env(
            payload={
                "description": (
                    f"see abcdefghijklmnop.onion and {btc} and {eth} "
                    "and 192.0.2.55"
                )
            }
        )
        kinds = {(r.kind, r.value_norm) for r in extract_entity_refs(env)}
        self.assertIn(("onion", "abcdefghijklmnop.onion"), kinds)
        self.assertIn(("wallet", f"btc/{btc}"), kinds)
        self.assertIn(("wallet", f"eth/{eth}"), kinds)
        self.assertIn(("ip", "192.0.2.55"), kinds)

    def test_ip_field_list_and_wallet_field(self):
        env = _env(
            payload={
                "ip": ["192.0.2.1", "192.0.2.2"],
                "wallet_address": "0x" + "b" * 40,
            }
        )
        kinds = {(r.kind, r.value_norm) for r in extract_entity_refs(env, scan_text=False)}
        self.assertIn(("ip", "192.0.2.1"), kinds)
        self.assertIn(("ip", "192.0.2.2"), kinds)
        self.assertIn(("wallet", "eth/" + "0x" + "b" * 40), kinds)

    def test_relation_suppressed_when_same_entity(self):
        env = _env(
            payload={},
            entities=[
                {"kind": "domain", "value": "acme.example", "role": "claim_group"},
                {"kind": "domain", "value": "acme.example", "role": "victim_domain"},
            ],
        )
        self.assertEqual(relation_pairs(extract_entity_refs(env)), [])

    def test_relation_requires_victim(self):
        env = _env(payload={"group_slug": "lockbit"})
        self.assertEqual(relation_pairs(extract_entity_refs(env)), [])


if __name__ == "__main__":
    unittest.main()
