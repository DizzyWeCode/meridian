"""Deterministic normalizers.

Architecture §3: deterministic key types are unique-indexed — two observations
with the same key are the same entity, full stop. These functions are therefore
the trust boundary for entity identity. They are conservative: when a value
cannot be normalised unambiguously they raise instead of guessing.

Known limitation: registrable-domain reduction needs a public-suffix list. Phase
1 lowercases and strips `www.` but keeps subdomains (`mail.acme.example` stays
distinct from `acme.example`). PSL-backed reduction is a later refinement; it is
better to keep two nodes than to merge two unrelated organisations.
"""

from __future__ import annotations

import ipaddress
import re
import unicodedata
import urllib.parse

from .models import NormalizedKey
from .vocab import KEY_KIND_ENTITY_TYPE, KeyKind

MAX_DOMAIN_LEN = 253
MAX_EMAIL_LEN = 254

_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_LOCAL_PART = re.compile(r"^[a-z0-9.!#$%&'*+/=?^_`{|}~-]+$")
_USERNAME = re.compile(r"^[a-z0-9._-]{1,64}$")
_PLATFORM = re.compile(r"^[a-z0-9._-]{1,32}$")
_HEX = re.compile(r"^[a-f0-9]+$")
_HEX64 = re.compile(r"^[a-f0-9]{64}$")


class NormalizationError(ValueError):
    """The input cannot be normalised without guessing."""


def _text(value: object, *, what: str) -> str:
    if not isinstance(value, str):
        raise NormalizationError(f"{what} must be a string")
    # NFKC folds full-width characters and other compatibility forms, which are
    # a common impersonation trick in handles and domains.
    value = unicodedata.normalize("NFKC", value).strip()
    if not value:
        raise NormalizationError(f"{what} is empty")
    return value


def _host_from(value: str) -> str:
    raw = value.strip()
    if not raw:
        raise NormalizationError("domain is empty")
    if "://" in raw or raw.startswith("//"):
        candidate = raw if "://" in raw else "http:" + raw
        host = urllib.parse.urlsplit(candidate).hostname or ""
    elif "@" in raw:
        host = raw.rsplit("@", 1)[1]
    else:
        host = urllib.parse.urlsplit("//" + raw).hostname or raw
    return host


def normalize_domain(raw: str, *, strip_www: bool = True) -> str:
    """Return a lowercase, IDNA-encoded hostname, or raise.

    Accepts a bare host, a URL, or an email address. Rejects IP literals and
    single-label hosts so a display name can never become a domain entity.
    """
    value = _text(raw, what="domain")
    host = _host_from(value).strip().rstrip(".").lstrip(".")
    if not host:
        raise NormalizationError(f"unparseable domain: {raw!r}")
    host = host.lower()

    if strip_www and host.startswith("www."):
        host = host[4:]

    # Reject IP literals: those are their own entity type.
    try:
        ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        pass
    else:
        raise NormalizationError(f"expected a domain, got an IP literal: {raw!r}")

    if len(host) > MAX_DOMAIN_LEN:
        raise NormalizationError(f"domain exceeds {MAX_DOMAIN_LEN} characters")

    labels: list[str] = []
    for label in host.split("."):
        if not label:
            raise NormalizationError(f"empty label in domain: {raw!r}")
        try:
            ascii_label = label.encode("idna").decode("ascii")
        except UnicodeError as exc:
            raise NormalizationError(f"invalid IDNA label {label!r}") from exc
        ascii_label = ascii_label.lower()
        # `.onion` labels are base32 and intentionally not conventional labels.
        if ascii_label == "onion":
            labels.append(ascii_label)
            continue
        if not _LABEL.match(ascii_label):
            raise NormalizationError(f"invalid domain label: {label!r}")
        labels.append(ascii_label)

    normalized = ".".join(labels)
    if "." not in normalized:
        raise NormalizationError(f"single-label host is not a domain: {raw!r}")
    return normalized


def normalize_email(raw: str) -> str:
    """Lowercase the whole address (per the MERIDIAN identity contract)."""
    value = _text(raw, what="email")
    if value.count("@") != 1:
        raise NormalizationError(f"email must contain exactly one @: {raw!r}")
    local, _, domain = value.partition("@")
    local = local.strip().lower()
    if not local or len(local) > 64:
        raise NormalizationError(f"invalid email local part: {raw!r}")
    if local.startswith(".") or local.endswith(".") or ".." in local:
        raise NormalizationError(f"invalid dot placement in email: {raw!r}")
    if not _LOCAL_PART.match(local):
        raise NormalizationError(f"invalid characters in email local part: {raw!r}")
    normalized = f"{local}@{normalize_domain(domain, strip_www=False)}"
    if len(normalized) > MAX_EMAIL_LEN:
        raise NormalizationError("email exceeds 254 characters")
    return normalized


def normalize_phone(raw: str, *, default_country: str = "1") -> str:
    """Return an E.164 string.

    An explicit `+` is trusted (7–15 digits). A bare 10-digit number is treated
    as NANP (`+1`) unless `default_country` is changed; longer digits starting
    with the country code are accepted. Anything else raises.
    """
    value = _text(raw, what="phone")
    explicit = value.startswith("+")
    digits = re.sub(r"\D", "", value)
    if not digits:
        raise NormalizationError(f"phone has no digits: {raw!r}")
    if explicit:
        if not 7 <= len(digits) <= 15:
            raise NormalizationError(f"E.164 length out of range: {raw!r}")
        return "+" + digits
    if len(digits) == 10:
        if not default_country:
            raise NormalizationError(f"phone needs a country code: {raw!r}")
        return f"+{default_country}{digits}"
    if len(digits) == 11 and digits.startswith("1"):
        return "+" + digits
    if 7 <= len(digits) <= 15:
        # Already carries a country code even without the plus.
        return "+" + digits
    raise NormalizationError(f"unparseable phone: {raw!r}")


def normalize_username(raw: str, *, platform: str | None = None) -> str:
    """Canonical `platform/handle`, lowercase.

    If the input contains a URL, the host (sans `www.`) becomes the platform and
    the last path segment the handle. `@handle` is accepted.
    """
    value = _text(raw, what="username")
    if "://" in value:
        parts = urllib.parse.urlsplit(value)
        host = (parts.hostname or "").lower()
        if host.startswith("www."):
            host = host[4:]
        platform = platform or host.split(".")[0]
        handle = parts.path.rstrip("/").rsplit("/", 1)[-1]
    elif "/" in value and platform is None:
        head, _, tail = value.partition("/")
        platform, handle = head, tail
    else:
        handle = value

    handle = handle.strip().lstrip("@").lower()
    platform = (platform or "global").strip().lower()
    platform = "global" if platform == "www" else platform

    if not platform or not _PLATFORM.match(platform):
        raise NormalizationError(f"invalid platform: {platform!r}")
    if not handle or not _USERNAME.match(handle):
        raise NormalizationError(f"invalid username handle: {handle!r}")
    return f"{platform}/{handle}"


def normalize_ip(raw: str) -> str:
    value = _text(raw, what="ip").strip("[]")
    try:
        return str(ipaddress.ip_address(value))
    except ValueError as exc:
        raise NormalizationError(f"invalid IP address: {raw!r}") from exc


def normalize_wallet(raw: str, *, chain: str | None = None) -> str:
    """Canonical `chain/address`. Address case rules follow the chain."""
    value = _text(raw, what="wallet").replace(" ", "")
    if "/" in value and chain is None:
        head, _, tail = value.partition("/")
        chain, value = head.lower(), tail
    if chain is None:
        # Infix a sensible default: `0x…` is unambiguously Ethereum.
        chain = "eth" if value.lower().startswith("0x") else "btc"
    chain = chain.lower()
    if chain not in {"btc", "xmr", "eth", "trx", "other"}:
        raise NormalizationError(f"unsupported chain: {chain!r}")
    if not value:
        raise NormalizationError("wallet address is empty")
    if chain == "eth":
        if not re.match(r"^0x[0-9a-fA-F]{40}$", value):
            raise NormalizationError(f"invalid ETH address: {raw!r}")
        value = value.lower()
    elif chain == "btc":
        if value.lower().startswith("bc1"):
            value = value.lower()
        elif not re.match(r"^[13][a-km-zA-HJ-NP-Z1-9]{25,34}$", value):
            raise NormalizationError(f"invalid BTC address: {raw!r}")
    elif chain == "xmr":
        # Monero addresses are base58 and long; validate the shape loosely.
        if not re.match(r"^[48][1-9A-HJ-NP-Za-km-z]{94,105}$", value):
            raise NormalizationError(f"invalid XMR address: {raw!r}")
    elif chain == "trx":
        if not re.match(r"^T[1-9A-HJ-NP-Za-km-z]{33}$", value):
            raise NormalizationError(f"invalid TRX address: {raw!r}")
    return f"{chain}/{value}"


def normalize_onion(raw: str) -> str:
    value = _text(raw, what="onion").lower().strip().rstrip(".")
    value = value.removeprefix("http://").removeprefix("https://")
    value = value.split("/", 1)[0]
    if not value.endswith(".onion"):
        value = value + ".onion"
    host = value[:-6]
    if not re.match(r"^[a-z2-7]{16}$|^[a-z2-7]{56}$", host):
        raise NormalizationError(f"invalid onion host: {raw!r}")
    return value


def normalize_generic(kind: str, raw: str) -> str:
    value = _text(raw, what=kind).lower()
    if any(ch.isspace() for ch in value):
        raise NormalizationError(f"{kind} may not contain whitespace")
    return value


def normalize_key(kind: str, raw: str, **kwargs) -> NormalizedKey:
    """Normalise a raw key of a known kind into a storable deterministic key."""
    if kind not in {k.value for k in KeyKind}:
        raise NormalizationError(f"unknown key kind: {kind!r}")

    if kind == "domain":
        value = normalize_domain(raw)
        display = value
    elif kind == "email":
        value = normalize_email(raw)
        display = value
    elif kind == "phone":
        value = normalize_phone(raw, **kwargs)
        display = value
    elif kind == "username":
        value = normalize_username(raw, **kwargs)
        display = value.split("/", 1)[-1]
    elif kind == "ip":
        value = normalize_ip(raw)
        display = value
    elif kind == "wallet":
        value = normalize_wallet(raw, **kwargs)
        display = value
    elif kind == "onion":
        value = normalize_onion(raw)
        display = value
    elif kind == "doc":
        raw_value = _text(raw, what="doc").lower()
        if raw_value.startswith("sha256:"):
            raw_value = raw_value.split(":", 1)[1]
        if not _HEX64.match(raw_value):
            raise NormalizationError("doc key must be a sha256 hex digest")
        value = display = raw_value
    else:  # acct | tx | image | rgroup | claim
        value = normalize_generic(kind, raw)
        display = value

    entity_type = KEY_KIND_ENTITY_TYPE[kind]
    return NormalizedKey(
        kind=kind,
        value_norm=value,
        canonical_name=display,
        entity_type=entity_type,
    )
