"""Pure domain models.

`ObservationEnvelope` is the tolerant reader for the one contract everything
speaks (architecture §2, adapter SDK `Observation.envelope()`). It accepts both
the flat adapter form and the richer documented form, but it always produces
one canonical internal shape.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping

from .vocab import STORABLE_TAINTS, EntityType, KeyKind

SCHEMA_VERSIONS = ("observation/1", "meridian.observation/1")
MAX_PAYLOAD_BYTES = 256 * 1024

_HEX64 = re.compile(r"^[a-f0-9]{64}$")


class EnvelopeError(ValueError):
    """The observation envelope is malformed or violates a boundary."""


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def parse_timestamp(value: Any, *, field_name: str = "timestamp") -> datetime | None:
    """Parse ISO-8601 (with or without Z) into an aware datetime."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, (int, float)):
        dt = datetime.fromtimestamp(value, tz=timezone.utc)
    elif isinstance(value, str):
        raw = value.strip()
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(raw)
        except ValueError as exc:
            raise EnvelopeError(f"{field_name}: not ISO-8601: {value!r}") from exc
    else:
        raise EnvelopeError(f"{field_name}: unsupported type {type(value).__name__}")

    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


@dataclass(frozen=True)
class NormalizedKey:
    """A deterministic, type-scoped identifier.

    `value_norm` is globally unique per kind in `entity_key`; `canonical_name`
    is the human-facing label stored on the entity.
    """

    kind: str
    value_norm: str
    canonical_name: str
    entity_type: str
    confidence: float = 0.800

    def __post_init__(self) -> None:
        if self.kind not in {k.value for k in KeyKind}:
            raise EnvelopeError(f"unknown key kind: {self.kind!r}")
        if self.entity_type not in {t.value for t in EntityType}:
            raise EnvelopeError(f"unknown entity type: {self.entity_type!r}")
        if not self.value_norm:
            raise EnvelopeError("value_norm may not be empty")
        if not 0.0 <= self.confidence <= 1.0:
            raise EnvelopeError("confidence must be within [0,1]")


@dataclass(frozen=True)
class EntityRef:
    """An entity mentioned by an observation, already normalised."""

    key: NormalizedKey
    role: str | None = None

    @property
    def kind(self) -> str:
        return self.key.kind

    @property
    def value_norm(self) -> str:
        return self.key.value_norm


@dataclass
class ObservationEnvelope:
    adapter: str
    adapter_version: str
    source_hash: str
    payload: dict[str, Any]
    taint: str = "A"
    source_uri: str | None = None
    observed_at: datetime | None = None
    collected_at: datetime | None = None
    legal_basis: str | None = None
    case_id: str | None = None
    schema_version: str = "observation/1"
    entities: list[dict[str, Any]] = field(default_factory=list)
    claims: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.adapter or not isinstance(self.adapter, str):
            raise EnvelopeError("adapter is required")
        if not self.adapter_version:
            raise EnvelopeError("adapter_version is required")
        if self.taint not in STORABLE_TAINTS:
            raise EnvelopeError(
                f"taint {self.taint!r} is not storable (expected one of "
                f"{'/'.join(STORABLE_TAINTS)})"
            )
        if not _HEX64.match(self.source_hash or ""):
            raise EnvelopeError("source_hash must be a lowercase sha256 hex digest")
        if not isinstance(self.payload, dict):
            raise EnvelopeError("payload must be an object")
        size = len(canonical_json(self.payload).encode("utf-8"))
        if size > MAX_PAYLOAD_BYTES:
            raise EnvelopeError(
                f"payload is {size} bytes; cap is {MAX_PAYLOAD_BYTES} (use the CAS)"
            )
        if self.schema_version not in SCHEMA_VERSIONS:
            raise EnvelopeError(f"unsupported schema: {self.schema_version!r}")
        self.collected_at = self.collected_at or utcnow()

    # -- construction ------------------------------------------------------

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ObservationEnvelope":
        if not isinstance(data, Mapping):
            raise EnvelopeError("observation must be an object")

        source = data.get("source") if isinstance(data.get("source"), Mapping) else {}
        schema = data.get("schema_version") or data.get("schema") or "observation/1"
        if schema == "meridian.observation/1":
            schema = "observation/1"

        raw_hash = (
            data.get("source_hash")
            or source.get("response_hash")
            or source.get("source_hash")
            or ""
        )
        if isinstance(raw_hash, str) and raw_hash.startswith("sha256:"):
            raw_hash = raw_hash.split(":", 1)[1]

        payload = data.get("payload")
        if payload is None:
            # Tolerate adapters that put normalised facts at the top level under
            # "data"; never silently hash-in a whole foreign object.
            payload = data.get("data")
        if not isinstance(payload, Mapping):
            raise EnvelopeError("payload must be an object")
        payload = dict(payload)

        entities = data.get("entities") or []
        claims = data.get("claims") or []
        if not isinstance(entities, list):
            raise EnvelopeError("entities must be a list")
        if not isinstance(claims, list):
            raise EnvelopeError("claims must be a list")

        return cls(
            adapter=str(data.get("adapter") or ""),
            adapter_version=str(data.get("adapter_version") or ""),
            source_hash=str(raw_hash),
            payload=payload,
            taint=str(data.get("taint") or "A"),
            source_uri=data.get("source_uri") or source.get("uri"),
            observed_at=parse_timestamp(
                data.get("observed_at") or source.get("observed_at"),
                field_name="observed_at",
            ),
            collected_at=parse_timestamp(
                data.get("collected_at") or source.get("retrieved_at"),
                field_name="collected_at",
            ),
            legal_basis=data.get("legal_basis"),
            case_id=data.get("case_id"),
            schema_version=schema,
            entities=[dict(e) for e in entities if isinstance(e, Mapping)],
            claims=[dict(c) for c in claims if isinstance(c, Mapping)],
        )

    # -- serialisation -----------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "adapter": self.adapter,
            "adapter_version": self.adapter_version,
            "case_id": self.case_id,
            "source_uri": self.source_uri,
            "source_hash": self.source_hash,
            "collected_at": self.collected_at.isoformat() if self.collected_at else None,
            "observed_at": self.observed_at.isoformat() if self.observed_at else None,
            "taint": self.taint,
            "legal_basis": self.legal_basis,
            "entities": list(self.entities),
            "claims": list(self.claims),
            "payload": self.payload,
        }

    @classmethod
    def from_json(cls, text: str) -> "ObservationEnvelope":
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise EnvelopeError(f"invalid JSON: {exc}") from exc
        if isinstance(data, list):
            raise EnvelopeError("expected one observation, got a list")
        return cls.from_dict(data)

    def source_preview(self, limit: int = 200) -> str:
        text = self.payload.get("description") or self.payload.get("victim_name") or ""
        if not isinstance(text, str):
            text = ""
        text = " ".join(text.split())
        return text[:limit]


def parse_observation_file(text: str) -> list[ObservationEnvelope]:
    """Parse a file containing one envelope, a list, `{observations:[...]}`, or NDJSON."""
    stripped = text.strip()
    if not stripped:
        return []

    try:
        data = json.loads(stripped)
    except json.JSONDecodeError:
        out: list[ObservationEnvelope] = []
        for lineno, line in enumerate(stripped.splitlines(), 1):
            line = line.strip()
            if not line:
                continue
            try:
                out.append(ObservationEnvelope.from_dict(json.loads(line)))
            except (json.JSONDecodeError, EnvelopeError) as exc:
                raise EnvelopeError(f"line {lineno}: {exc}") from exc
        return out

    if isinstance(data, list):
        return [ObservationEnvelope.from_dict(item) for item in data]
    if isinstance(data, Mapping) and "observations" in data:
        items = data["observations"]
        if not isinstance(items, list):
            raise EnvelopeError("observations must be a list")
        return [ObservationEnvelope.from_dict(item) for item in items]
    return [ObservationEnvelope.from_dict(data)]


@dataclass
class IngestResult:
    observation_id: str
    deduplicated: bool
    entity_ids: list[str] = field(default_factory=list)
    created_entities: int = 0
    edges: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "observation_id": self.observation_id,
            "deduplicated": self.deduplicated,
            "entity_ids": list(self.entity_ids),
            "created_entities": self.created_entities,
            "edges": self.edges,
        }


def dedupe_entity_refs(refs: Iterable[EntityRef]) -> list[EntityRef]:
    """Stable de-duplication by (kind, value); first role wins."""
    seen: dict[tuple[str, str], EntityRef] = {}
    for ref in refs:
        ident = (ref.kind, ref.value_norm)
        if ident not in seen:
            seen[ident] = ref
    return list(seen.values())
