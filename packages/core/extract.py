"""Deterministic entity extraction.

An observation carries facts; the fabric needs entities. Two sources feed this:

  1. explicit `entities[]` on the envelope — the adapter already knows what it
     means and says so;
  2. the payload — typed fields (`victim_domain`, `group_slug`, ...) plus a
     conservative regex sweep for unambiguous identifier shapes.

The rule is the same as the normalizers': never guess. A bare word is not a
domain, a random 40-character string is not a wallet, and a description is not
a person. Extraction that over-fires pollutes the graph permanently, because
deterministic keys merge observations by design.
"""

from __future__ import annotations

import re
from dataclasses import replace
from typing import Any, Iterable, Mapping

from .models import EntityRef, ObservationEnvelope, dedupe_entity_refs
from .normalizers import NormalizationError, normalize_key

# Shapes that are unambiguous in free text.
_RE_EMAIL = re.compile(r"(?<![\w.+-])([a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+)", re.I)
_RE_IPV4 = re.compile(r"(?<![\d.])((?:\d{1,3}\.){3}\d{1,3})(?![\d.])")
_RE_ONION = re.compile(r"(?<![a-z2-7])([a-z2-7]{16}|[a-z2-7]{56})\.onion\b", re.I)
_RE_ETH = re.compile(r"(?<![0-9a-zA-Z])(0x[0-9a-fA-F]{40})(?![0-9a-zA-Z])")
_RE_BTC = re.compile(r"(?<![0-9A-Za-z])((?:bc1[02-9ac-hj-np-z]{11,71}|[13][1-9A-HJ-NP-Za-km-z]{25,34}))(?![0-9A-Za-z])")

# Payload field names that are domains by contract, not by parsing.
_DOMAIN_FIELDS = ("victim_domain", "domain", "hostname", "host", "website")
_EMAIL_FIELDS = ("email", "contact_email", "victim_email")
_PHONE_FIELDS = ("phone", "contact_phone")
_IP_FIELDS = ("ip", "ip_address", "source_ip")
_WALLET_FIELDS = ("wallet", "wallet_address", "crypto_address")

_MAX_SCAN_STRING = 512
_MAX_REFS = 200


def _add(refs: list[EntityRef], seen: set[tuple[str, str]], kind: str, value: Any,
         role: str, confidence: float) -> None:
    if not isinstance(value, str) or not value.strip():
        return
    try:
        key = normalize_key(kind, value.strip())
    except (NormalizationError, ValueError):
        return
    key = replace(key, confidence=confidence)
    ident = (key.kind, key.value_norm)
    if ident in seen:
        return
    seen.add(ident)
    refs.append(EntityRef(key=key, role=role))


def _strings(value: Any, depth: int = 0) -> Iterable[str]:
    """Yield short leaf strings; long prose fields are skipped deliberately."""
    if depth > 4:
        return
    if isinstance(value, str):
        if 0 < len(value) <= _MAX_SCAN_STRING:
            yield value
    elif isinstance(value, Mapping):
        for item in value.values():
            yield from _strings(item, depth + 1)
    elif isinstance(value, (list, tuple)):
        for item in value[:50]:
            yield from _strings(item, depth + 1)


def _explicit_entities(env: ObservationEnvelope) -> Iterable[tuple[str, str, str, float]]:
    for item in env.entities:
        kind = item.get("kind") or item.get("type")
        value = item.get("value") or item.get("value_raw") or item.get("name")
        role = item.get("role") or "mentioned"
        try:
            confidence = float(item.get("confidence", 0.9))
        except (TypeError, ValueError):
            confidence = 0.9
        if isinstance(kind, str) and value is not None:
            yield kind, str(value), str(role), confidence


def extract_entity_refs(env: ObservationEnvelope, *, scan_text: bool = True) -> list[EntityRef]:
    """Return the de-duplicated entity references implied by one observation.

    Explicit entities win over inferred ones; typed payload fields win over the
    regex sweep; an email always yields its domain with role `email_domain`.
    """
    refs: list[EntityRef] = []
    seen: set[tuple[str, str]] = set()
    explicit_roles: set[str] = set()

    for kind, value, role, confidence in _explicit_entities(env):
        explicit_roles.add(role)
        _add(refs, seen, kind, value, role, confidence)

    payload = env.payload

    def field_missing(role: str) -> bool:
        # An explicit entity with the same role outranks a payload inference.
        return role not in explicit_roles

    for field in _DOMAIN_FIELDS:
        if isinstance(payload.get(field), str) and field_missing("victim_domain"):
            _add(refs, seen, "domain", payload[field], "victim_domain", 0.85)
    for field in _EMAIL_FIELDS:
        if isinstance(payload.get(field), str) and field_missing("victim_contact"):
            _add(refs, seen, "email", payload[field], "victim_contact", 0.85)
    for field in _PHONE_FIELDS:
        if isinstance(payload.get(field), str) and field_missing("victim_contact"):
            _add(refs, seen, "phone", payload[field], "victim_contact", 0.8)
    for field in _IP_FIELDS:
        for value in payload.get(field, []) if isinstance(payload.get(field), list) else [payload.get(field)]:
            _add(refs, seen, "ip", value, "mentioned", 0.8)
    for field in _WALLET_FIELDS:
        if isinstance(payload.get(field), str):
            _add(refs, seen, "wallet", payload[field], "uses_wallet", 0.8)

    if field_missing("claim_group"):
        group = payload.get("group_slug") or payload.get("group_name")
        _add(refs, seen, "rgroup", group, "claim_group", 0.9)

    if scan_text:
        for text in _strings(payload):
            for match in _RE_EMAIL.finditer(text):
                _add(refs, seen, "email", match.group(1), "mentioned", 0.7)
            for match in _RE_ONION.finditer(text):
                _add(refs, seen, "onion", match.group(0), "mentioned", 0.7)
            for match in _RE_ETH.finditer(text):
                _add(refs, seen, "wallet", match.group(1), "uses_wallet", 0.65)
            for match in _RE_BTC.finditer(text):
                _add(refs, seen, "wallet", match.group(1), "uses_wallet", 0.65)
            for match in _RE_IPV4.finditer(text):
                _add(refs, seen, "ip", match.group(1), "mentioned", 0.6)

    # An email implies its domain. Do this last so an explicit victim_domain
    # keeps its stronger role.
    derived: list[EntityRef] = []
    for ref in refs:
        if ref.kind != "email":
            continue
        domain = ref.value_norm.split("@", 1)[1]
        _add(derived, seen, "domain", domain, "email_domain", 0.75)

    return dedupe_entity_refs(refs + derived)[:_MAX_REFS]


def relation_pairs(refs: Iterable[EntityRef]) -> list[tuple[EntityRef, str, EntityRef, float]]:
    """Return `(subject_ref, predicate, object_ref, confidence)`.

    Phase 1 knows exactly one relation: a DLS claim says group X claims victim Y.
    Edges are only emitted when both endpoints are already present as entities.
    """
    by_role: dict[str, EntityRef] = {}
    for ref in refs:
        by_role.setdefault(ref.role or "", ref)

    group = by_role.get("claim_group")
    victim = by_role.get("claim_victim") or by_role.get("victim_domain")
    if not group or not victim:
        return []
    if (group.kind, group.value_norm) == (victim.kind, victim.value_norm):
        return []
    confidence = min(float(group.key.confidence), float(victim.key.confidence))
    return [(group, "claimed_victim", victim, confidence)]
