"""Core domain: controlled vocabularies, models and deterministic normalizers.

The core package has no I/O and no third-party dependencies. Everything here is
pure so it can be reasoned about and tested in isolation; the fabric persists
what these functions decide.
"""

from .extract import extract_entity_refs, relation_pairs
from .models import (
    EntityRef,
    IngestResult,
    NormalizedKey,
    ObservationEnvelope,
    parse_observation_file,
)
from .normalizers import (
    NormalizationError,
    normalize_domain,
    normalize_email,
    normalize_generic,
    normalize_ip,
    normalize_key,
    normalize_onion,
    normalize_phone,
    normalize_username,
    normalize_wallet,
)
from .vocab import (
    ENTITY_TYPES,
    KEY_KINDS,
    LEGAL_BASES,
    PREDICATES,
    TAINTS,
    EntityType,
    KeyKind,
    Taint,
)

__all__ = [
    "ENTITY_TYPES",
    "KEY_KINDS",
    "LEGAL_BASES",
    "PREDICATES",
    "TAINTS",
    "EntityRef",
    "EntityType",
    "IngestResult",
    "KeyKind",
    "NormalizationError",
    "NormalizedKey",
    "ObservationEnvelope",
    "Taint",
    "extract_entity_refs",
    "parse_observation_file",
    "relation_pairs",
    "normalize_domain",
    "normalize_email",
    "normalize_generic",
    "normalize_ip",
    "normalize_key",
    "normalize_onion",
    "normalize_phone",
    "normalize_username",
    "normalize_wallet",
]
