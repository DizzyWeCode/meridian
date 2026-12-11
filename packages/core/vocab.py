"""Controlled vocabularies.

These are the closed sets the database, policy engine and UI all agree on.
Anything not listed here is a bug, not an extension point: adding a term means
changing this file, the SQL CHECK constraint and the policy together.
"""

from __future__ import annotations

from enum import Enum

# Taint is ordered by permissiveness. All three tiers are storable: C (breach
# content, including credentials) is retained so that credential findings are
# kept rather than dropped. The three enforcement layers — this set, the SQL
# CHECK constraints, and the OPA policy — must be changed together.
TAINTS = ("A", "B", "C")
STORABLE_TAINTS = ("A", "B", "C")

# Must match entity.type CHECK in sql/001_core.sql.
ENTITY_TYPES = (
    "person",
    "organization",
    "domain",
    "email",
    "phone",
    "username",
    "ip",
    "wallet",
    "document",
    "location",
    "social_account",
    "other",
)

# Strong-identifier kinds. `entity_key.kind` is intentionally unrestricted in
# SQL so new deterministic schemes can ship without a migration; this list is
# the set the core normalizers understand.
KEY_KINDS = (
    "domain",
    "email",
    "phone",
    "username",
    "ip",
    "wallet",
    "onion",
    "doc",
    "acct",
    "tx",
    "image",
    "rgroup",
    "claim",
)

PREDICATES = (
    "owns",
    "registered",
    "resolves_to",
    "employed_by",
    "member_of",
    "claimed_victim",
    "uses_wallet",
    "mirrors",
    "contact_of",
    "mentioned_in",
    "same_as",
)

LEGAL_BASES = (
    "public_api_tos",
    "public_web",
    "authorized_investigation",
    "client_authorized",
    "public_dataset",
    "research_exemption",
)

# Map a strong key kind to the entity type it creates. The database CHECK does
# not know about ransomware groups or onion services yet, so those are `other`.
KEY_KIND_ENTITY_TYPE = {
    "domain": "domain",
    "email": "email",
    "phone": "phone",
    "username": "username",
    "ip": "ip",
    "wallet": "wallet",
    "doc": "document",
    "onion": "other",
    "acct": "other",
    "tx": "other",
    "image": "other",
    "rgroup": "other",
    "claim": "other",
}

# Entity type -> the key kind used to canonicalise it when a caller passes a
# bare value without a kind.
TYPE_KEY_KIND = {
    "domain": "domain",
    "email": "email",
    "phone": "phone",
    "username": "username",
    "ip": "ip",
    "wallet": "wallet",
    "document": "doc",
    "social_account": "username",
    "person": "username",  # never auto-merged; see architecture §3/§6.6
    "organization": "domain",
}


class Taint(str, Enum):
    A = "A"
    B = "B"
    C = "C"


class EntityType(str, Enum):
    person = "person"
    organization = "organization"
    domain = "domain"
    email = "email"
    phone = "phone"
    username = "username"
    ip = "ip"
    wallet = "wallet"
    document = "document"
    location = "location"
    social_account = "social_account"
    other = "other"


class KeyKind(str, Enum):
    domain = "domain"
    email = "email"
    phone = "phone"
    username = "username"
    ip = "ip"
    wallet = "wallet"
    onion = "onion"
    doc = "doc"
    acct = "acct"
    tx = "tx"
    image = "image"
    rgroup = "rgroup"
    claim = "claim"
