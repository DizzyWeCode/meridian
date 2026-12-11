"""Password hashing and signed session cookies (HANDOFF 4.4).

Two formats live here, both standard-library only so a deployment never needs an
extra dependency to log an operator in:

* **Password** — ``pbkdf2_sha256$<iterations>$<salt_hex>$<digest_hex>``. The
  algorithm name is part of the stored string so the parameters (and one day the
  algorithm) can be rotated without a migration. 210k iterations of PBKDF2-HMAC
  SHA-256 with a 16-byte random salt is the current guidance for a
  interactive-login secret.
* **Session** — the cookie value ``<user_id>.<expiry_unix>.<hmac_sha256_hex>``,
  HMAC-signed with :func:`_session_secret`. The signature covers both the user
  id and the expiry, so neither can be edited without invalidating the token.

Session secret: ``MERIDIAN_SESSION_SECRET`` when set — put it in ``.env`` for
anything that must survive a restart. When it is absent a random key is
generated once per process, which means every restart invalidates all
outstanding cookies. That is acceptable for development and never correct for
production; this module never prints or logs the key or a token.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import time
from datetime import datetime, timezone

# Cookie contract (HANDOFF 4.4): HttpOnly, SameSite=Lax, Path=/, 12 hours.
COOKIE_NAME = "meridian_session"
COOKIE_MAX_AGE = 43_200
COOKIE_SAMESITE = "lax"
COOKIE_PATH = "/"

# Only owner and analyst may write (HANDOFF 4.4); reviewer and readonly are read
# only in every mode.
WRITE_ROLES = ("owner", "analyst")
ALL_ROLES = ("owner", "analyst", "reviewer", "readonly")

HASH_NAME = "pbkdf2_sha256"
PBKDF2_ITERATIONS = 210_000
SALT_BYTES = 16

_fallback_secret: bytes | None = None


def _session_secret() -> bytes:
    """Key that signs session cookies.

    ``MERIDIAN_SESSION_SECRET`` wins when it is set. Otherwise a random key is
    generated lazily and reused for the life of the process: cookies then stop
    verifying across a restart, which is the safe direction to fail in
    development and the reason the env var must be set in production.
    """
    global _fallback_secret
    configured = os.environ.get("MERIDIAN_SESSION_SECRET", "")
    if configured:
        return configured.encode("utf-8")
    if _fallback_secret is None:
        _fallback_secret = secrets.token_bytes(32)
    return _fallback_secret


def hash_password(password: str) -> str:
    """Return the stored form of ``password`` (``pbkdf2_sha256$iter$salt$hash``)."""
    if not isinstance(password, str) or not password:
        raise ValueError("password must be a non-empty string")
    salt = secrets.token_bytes(SALT_BYTES)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS
    )
    return f"{HASH_NAME}${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    """Constant-time check of ``password`` against a stored hash string.

    Anything unrecognised (missing field, unknown algorithm, truncated digest)
    is a failed verification, never an error, so a malformed row cannot 500 a
    login attempt.
    """
    if not isinstance(password, str) or not isinstance(stored, str):
        return False
    try:
        algorithm, iterations, salt_hex, digest_hex = stored.split("$")
        if algorithm != HASH_NAME:
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            bytes.fromhex(salt_hex),
            int(iterations),
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(digest_hex, digest.hex())


def _sign(payload: str) -> str:
    return hmac.new(
        _session_secret(), payload.encode("utf-8"), hashlib.sha256
    ).hexdigest()


def sign_session(user_id: str, expires_at: datetime) -> str:
    """Build the cookie value ``<user_id>.<expiry_unix>.<sig>``."""
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    payload = f"{user_id}.{int(expires_at.timestamp())}"
    return f"{payload}.{_sign(payload)}"


def verify_session(token: str | None, now: float | None = None) -> tuple[str, int] | None:
    """Validate a cookie value; returns ``(user_id, expiry_unix)`` or ``None``.

    Fails closed: a malformed token, a bad signature or an expired session all
    return ``None``. The signature comparison uses ``hmac.compare_digest`` so
    timing does not reveal how much of a forged token matched. The caller never
    learns anything about the secret, and no part of this function logs the
    token.
    """
    if not token or token.count(".") != 2:
        return None
    user_id, expiry_raw, signature = token.split(".")
    if not user_id or not expiry_raw:
        return None
    payload = f"{user_id}.{expiry_raw}"
    if not hmac.compare_digest(_sign(payload), signature):
        return None
    try:
        expiry = int(expiry_raw)
    except ValueError:
        return None
    if expiry < (time.time() if now is None else now):
        return None
    return user_id, expiry
