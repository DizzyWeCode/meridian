#!/usr/bin/env python3
"""Set or update the PBKDF2-SHA256 password on an existing ``app_user``.

Usage:
    python scripts/set_password.py analyst@example.org
    python scripts/set_password.py --user 00000000-0000-0000-0000-000000000002 --password '...'
"""

from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from packages.api import auth  # noqa: E402
from packages.fabric import queries  # noqa: E402
from packages.fabric.db import connect, load_env_file  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Set or update the password for an existing app_user."
    )
    parser.add_argument(
        "identifier",
        nargs="?",
        help="User UUID, email, or display_name",
    )
    parser.add_argument(
        "--user",
        dest="user_flag",
        help="User UUID, email, or display_name (alternative to positional arg)",
    )
    parser.add_argument(
        "--password",
        help="New password (if omitted, prompts securely via TTY)",
    )
    parser.add_argument(
        "--workspace",
        default=None,
        help="Optional workspace UUID to disambiguate matching users",
    )
    args = parser.parse_args(argv)

    identifier = (args.user_flag or args.identifier or "").strip()
    if not identifier:
        parser.error("provide a user identifier (UUID, email, or display_name)")

    password = args.password
    if password is None:
        first = getpass.getpass("New password: ")
        second = getpass.getpass("Confirm password: ")
        if first != second:
            print("error: passwords do not match", file=sys.stderr)
            return 1
        password = first

    if not password:
        print("error: password must not be empty", file=sys.stderr)
        return 1

    load_env_file()
    pw_hash = auth.hash_password(password)

    with connect() as conn:
        user = queries.set_user_password(
            conn,
            identifier,
            pw_hash,
            workspace_id=args.workspace,
        )
        if user is None:
            conn.rollback()
            print(f"error: no app_user found matching {identifier!r}", file=sys.stderr)
            return 1

        queries.write_audit(
            conn,
            str(user["workspace_id"]),
            actor_id=str(user["id"]),
            actor_label="cli:set_password",
            action="user.password_set",
            resource_type="app_user",
            resource_id=str(user["id"]),
            detail={"email": user.get("email"), "role": user.get("role")},
        )
        conn.commit()

    print(
        f"updated password for {user.get('email') or user['display_name']} "
        f"(id={user['id']}, role={user['role']})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
