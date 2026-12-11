"""Entity resolution (ER) candidate scoring and merge policy.

Pure Python, zero I/O, zero third-party dependencies.
The fabric layer loads entity profiles from Postgres, passes them here for
deterministic scoring, and enforces the merge policy returned by this module.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any, Sequence

ER_ENTITY_TYPES = frozenset({"person", "organization"})

_ORG_SUFFIXES = frozenset(
    {
        "inc",
        "incorporated",
        "llc",
        "ltd",
        "limited",
        "corp",
        "corporation",
        "co",
        "company",
        "gmbh",
        "plc",
        "sa",
        "ag",
        "bv",
        "nv",
        "holdings",
        "group",
    }
)

_NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]+")
_WS_RE = re.compile(r"\s+")


@dataclass(frozen=True)
class EntityProfile:
    """In-memory projection of an entity and its strong identifiers."""

    id: str
    type: str
    canonical_name: str
    keys: tuple[tuple[str, str], ...] = ()
    domains: tuple[str, ...] = ()
    emails: tuple[str, ...] = ()
    phones: tuple[str, ...] = ()
    neighbor_ids: tuple[str, ...] = ()

    def all_emails(self) -> set[str]:
        out = {e.strip().lower() for e in self.emails if e and e.strip()}
        for kind, val in self.keys:
            if kind == "email" and val:
                out.add(val.strip().lower())
        return out

    def all_phones(self) -> set[str]:
        out = {p.strip() for p in self.phones if p and p.strip()}
        for kind, val in self.keys:
            if kind == "phone" and val:
                out.add(val.strip())
        return out

    def all_domains(self) -> set[str]:
        out = {d.strip().lower() for d in self.domains if d and d.strip()}
        for kind, val in self.keys:
            if kind == "domain" and val:
                out.add(val.strip().lower())
        return out

    def other_keys(self) -> set[tuple[str, str]]:
        return {
            (k.strip().lower(), v.strip().lower())
            for k, v in self.keys
            if k not in {"email", "phone", "domain"} and k and v
        }


@dataclass(frozen=True)
class ReasonItem:
    """Single explainable signal contributing to an ER candidate score."""

    signal: str
    weight: float
    detail: str
    values: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "signal": self.signal,
            "weight": round(self.weight, 4),
            "detail": self.detail,
            "values": list(self.values),
        }


@dataclass(frozen=True)
class ERCandidate:
    """Scored candidate pair for entity resolution."""

    source_id: str
    target_id: str
    entity_type: str
    score: float
    reasons: tuple[ReasonItem, ...] = field(default_factory=tuple)
    requires_approval: bool = True
    auto_merge_eligible: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_id": self.source_id,
            "target_id": self.target_id,
            "entity_type": self.entity_type,
            "score": round(self.score, 4),
            "reasons": [r.to_dict() for r in self.reasons],
            "requires_approval": self.requires_approval,
            "auto_merge_eligible": self.auto_merge_eligible,
        }


def normalize_name(name: str, *, entity_type: str = "") -> str:
    """Normalize a display name for comparison."""
    cleaned = _NON_ALNUM_RE.sub(" ", (name or "").lower())
    tokens = [t for t in _WS_RE.sub(" ", cleaned).strip().split(" ") if t]
    if entity_type == "organization" and len(tokens) > 1:
        stripped = [t for t in tokens if t not in _ORG_SUFFIXES]
        if stripped:
            tokens = stripped
    return " ".join(tokens)


def name_similarity(left: str, right: str, *, entity_type: str = "") -> float:
    """Return [0, 1] similarity combining sequence ratio and token Jaccard."""
    norm_a = normalize_name(left, entity_type=entity_type)
    norm_b = normalize_name(right, entity_type=entity_type)
    if not norm_a or not norm_b:
        return 0.0
    if norm_a == norm_b:
        return 1.0

    seq_ratio = SequenceMatcher(None, norm_a, norm_b).ratio()
    tokens_a = set(norm_a.split())
    tokens_b = set(norm_b.split())
    union = tokens_a | tokens_b
    jaccard = len(tokens_a & tokens_b) / len(union) if union else 0.0
    return round(min(1.0, 0.65 * seq_ratio + 0.35 * jaccard), 4)


def validate_merge_policy(
    source_type: str,
    target_type: str,
    *,
    approval_id: str | None,
    human_confirmed: bool,
) -> None:
    """Enforce merge safety rules.

    Person entities can never be auto-merged: merging a person requires both
    an explicit ``approval_id`` and ``human_confirmed=True``.
    """
    if source_type != target_type:
        raise ValueError(
            f"cannot merge different entity types: {source_type!r} -> {target_type!r}"
        )
    if source_type == "person" or target_type == "person":
        if not human_confirmed or not (approval_id and str(approval_id).strip()):
            raise PermissionError(
                "person merge requires approval_id and human_confirmed=True"
            )


def score_pair(
    left: EntityProfile,
    right: EntityProfile,
    *,
    min_score: float = 0.35,
    approval_threshold: float = 0.85,
) -> ERCandidate | None:
    """Score two entity profiles for potential merge.

    Returns None when types differ, are outside ``ER_ENTITY_TYPES``, or score
    falls below ``min_score``. Never marks ``person`` as auto-merge eligible.
    """
    if left.id == right.id:
        return None
    if left.type != right.type or left.type not in ER_ENTITY_TYPES:
        return None

    entity_type = left.type
    reasons: list[ReasonItem] = []
    total = 0.0

    shared_emails = sorted(left.all_emails() & right.all_emails())
    if shared_emails:
        w = min(0.65, 0.55 + 0.10 * (len(shared_emails) - 1))
        total += w
        reasons.append(
            ReasonItem(
                signal="shared_email",
                weight=w,
                detail=f"shared email ({len(shared_emails)})",
                values=tuple(shared_emails),
            )
        )

    shared_phones = sorted(left.all_phones() & right.all_phones())
    if shared_phones:
        w = min(0.65, 0.55 + 0.10 * (len(shared_phones) - 1))
        total += w
        reasons.append(
            ReasonItem(
                signal="shared_phone",
                weight=w,
                detail=f"shared phone ({len(shared_phones)})",
                values=tuple(shared_phones),
            )
        )

    shared_domains = sorted(left.all_domains() & right.all_domains())
    if shared_domains:
        base = 0.45 if entity_type == "organization" else 0.30
        w = min(0.60, base + 0.08 * (len(shared_domains) - 1))
        total += w
        reasons.append(
            ReasonItem(
                signal="shared_domain",
                weight=w,
                detail=f"shared domain ({len(shared_domains)})",
                values=tuple(shared_domains),
            )
        )

    shared_other = sorted(left.other_keys() & right.other_keys())
    if shared_other:
        w = min(0.55, 0.45 + 0.05 * (len(shared_other) - 1))
        total += w
        reasons.append(
            ReasonItem(
                signal="shared_key",
                weight=w,
                detail=f"shared identifier ({len(shared_other)})",
                values=tuple(f"{k}:{v}" for k, v in shared_other),
            )
        )

    sim = name_similarity(left.canonical_name, right.canonical_name, entity_type=entity_type)
    if sim >= 0.60:
        w = round(0.40 * sim, 4)
        total += w
        reasons.append(
            ReasonItem(
                signal="name_similarity",
                weight=w,
                detail=f"name similarity {sim:.2f}",
                values=(left.canonical_name, right.canonical_name),
            )
        )

    if left.neighbor_ids and right.neighbor_ids:
        shared_neighbors = sorted(set(left.neighbor_ids) & set(right.neighbor_ids))
        if shared_neighbors:
            w = min(0.15, 0.05 * len(shared_neighbors))
            total += w
            reasons.append(
                ReasonItem(
                    signal="shared_neighbors",
                    weight=w,
                    detail=f"shared neighbors ({len(shared_neighbors)})",
                    values=tuple(shared_neighbors[:10]),
                )
            )

    score = round(min(1.0, total), 4)
    if score < min_score or not reasons:
        return None

    requires_approval = (entity_type == "person") or (score >= approval_threshold)
    auto_merge_eligible = (entity_type != "person") and (not requires_approval)

    src_id, dst_id = (left.id, right.id) if left.id < right.id else (right.id, left.id)
    return ERCandidate(
        source_id=src_id,
        target_id=dst_id,
        entity_type=entity_type,
        score=score,
        reasons=tuple(reasons),
        requires_approval=requires_approval,
        auto_merge_eligible=auto_merge_eligible,
    )


def score_candidates(
    profiles: Sequence[EntityProfile],
    *,
    min_score: float = 0.35,
    approval_threshold: float = 0.85,
    limit: int = 50,
) -> list[ERCandidate]:
    """Score all eligible pairs among ``profiles`` and return top ``limit``."""
    by_type: dict[str, list[EntityProfile]] = {}
    for prof in profiles:
        if prof.type in ER_ENTITY_TYPES:
            by_type.setdefault(prof.type, []).append(prof)

    candidates: list[ERCandidate] = []
    for group in by_type.values():
        n = len(group)
        for i in range(n):
            for j in range(i + 1, n):
                cand = score_pair(
                    group[i],
                    group[j],
                    min_score=min_score,
                    approval_threshold=approval_threshold,
                )
                if cand is not None:
                    candidates.append(cand)

    candidates.sort(key=lambda c: (-c.score, c.source_id, c.target_id))
    return candidates[: max(1, min(limit, 500))]
