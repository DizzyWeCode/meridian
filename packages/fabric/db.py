"""Database connection configuration.

Reads the repo `.env` once (without overriding a real environment), then builds a
psycopg DSN. The `.env` is the same file docker compose uses, so there is one
place to change the port and password.
"""

from __future__ import annotations

import os
import urllib.parse
from pathlib import Path

_DEFAULT_ENV = Path(__file__).resolve().parents[2] / ".env"
_loaded = False


def load_env_file(path: str | Path | None = None, *, override: bool = False) -> dict[str, str]:
    """Load `KEY=VALUE` lines into os.environ. Returns the parsed mapping."""
    global _loaded
    target = Path(path) if path else _DEFAULT_ENV
    parsed: dict[str, str] = {}
    if not target.exists():
        _loaded = True
        return parsed
    for raw in target.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        parsed[key] = value
        if override or key not in os.environ:
            os.environ[key] = value
    _loaded = True
    return parsed


def _ensure_env() -> None:
    if not _loaded:
        load_env_file()


def dsn() -> str:
    _ensure_env()
    explicit = os.environ.get("DATABASE_URL")
    if explicit:
        return explicit

    user = os.environ.get("POSTGRES_USER", "meridian")
    password = os.environ.get("POSTGRES_PASSWORD", "change-me-db-password")
    host = os.environ.get("POSTGRES_HOST", "127.0.0.1")
    port = os.environ.get("POSTGRES_PORT", "5433")
    database = os.environ.get("POSTGRES_DB", "meridian")
    return (
        f"postgresql://{urllib.parse.quote(user, safe='')}:"
        f"{urllib.parse.quote(password, safe='')}@{host}:{port}/{database}"
    )


def connect(*, autocommit: bool = False):
    """Open a connection with dict rows. Import psycopg lazily for test skips."""
    import psycopg
    from psycopg.rows import dict_row

    return psycopg.connect(dsn(), row_factory=dict_row, autocommit=autocommit)


def is_available(timeout: float = 1.0) -> bool:
    """True if the database accepts connections. Used to skip integration tests."""
    try:
        with connect() as conn:
            conn.execute("SELECT 1")
        return True
    except Exception:
        return False
