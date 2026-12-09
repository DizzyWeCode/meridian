#!/usr/bin/env python3
"""MERIDIAN anonymity audit.

Runs the checks that back the anonymity claims in docs/05-anonymity.md. This is
not a proof of anonymity — no such proof is possible — but it is a tripwire for
the failure modes that are easy to reintroduce: direct egress, published ports
on a non-loopback interface, a weak .env, a Tor config that lost circuit
isolation, or DNS that resolves locally instead of at the exit.

Usage:
    python3 scripts/anon_check.py            # full audit (needs Tor running)
    python3 scripts/anon_check.py --no-net   # config-only; skip Tor fetch

Exit code 0 = all hard checks passed, 1 = at least one hard check failed.
"""

from __future__ import annotations

import argparse
import os
import re
import stat
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "packages" / "adapters"))

import base as sdk  # noqa: E402

RESULTS: list[tuple[str, str, str]] = []  # status, name, detail
HARD_FAILURES = 0


def record(ok: bool, name: str, detail: str = "", *, hard: bool = True) -> None:
    global HARD_FAILURES
    status = "PASS" if ok else ("FAIL" if hard else "WARN")
    if not ok and hard:
        HARD_FAILURES += 1
    RESULTS.append((status, name, detail))


# ---------------------------------------------------------------------------
# Static configuration checks
# ---------------------------------------------------------------------------

TORRC_REQUIRED = {
    "ClientOnly": r"(?m)^\s*ClientOnly\s+1\s*$",
    "IsolateSOCKSAuth": r"(?m)^\s*SocksPort\b.*\bIsolateSOCKSAuth\b",
    "SocksPolicy default-reject": r"(?m)^\s*SocksPolicy\s+reject\s+\*\s*$",
    "SafeLogging": r"(?m)^\s*SafeLogging\s+1\s*$",
    "AvoidDiskWrites": r"(?m)^\s*AvoidDiskWrites\s+1\s*$",
    "EnforceDistinctSubnets": r"(?m)^\s*EnforceDistinctSubnets\s+1\s*$",
    "ControlPort disabled": r"(?m)^\s*ControlPort\s+0\s*$",
    "ConnectionPadding": r"(?m)^\s*ConnectionPadding\s+1\s*$",
}


def check_torrc() -> None:
    path = ROOT / "infra" / "torrc.hardened"
    if not path.exists():
        record(False, "torrc present", f"missing {path}")
        return
    text = path.read_text(encoding="utf-8")
    for name, pattern in TORRC_REQUIRED.items():
        record(bool(re.search(pattern, text)), f"torrc: {name}")
    # SocksPolicy must never contain a blanket accept before the reject.
    record(
        "SocksPolicy accept 0.0.0.0/0" not in text
        and "SocksPolicy accept *" not in text,
        "torrc: no blanket SOCKS accept",
    )


def check_compose_loopback() -> None:
    path = ROOT / "infra" / "docker-compose.lite.yml"
    if not path.exists():
        record(False, "compose present", f"missing {path}")
        return
    text = path.read_text(encoding="utf-8")
    # Every published port mapping must be pinned to loopback.
    mappings = re.findall(r'^\s*-\s*"([^"]*:\d+)"\s*$', text, re.MULTILINE)
    if not mappings:
        record(False, "compose: ports are loopback-bound", "no port mappings found")
        return
    offenders = [m for m in mappings if not m.startswith("127.0.0.1:")]
    record(
        not offenders,
        "compose: ports are loopback-bound",
        f"{len(mappings)} mappings" if not offenders else f"non-loopback: {offenders}",
    )
    # Tor must be read-only and drop capabilities.
    record("read_only: true" in text, "compose: tor read_only")
    record("cap_drop:" in text and "no-new-privileges:true" in text,
           "compose: tor drops capabilities")


def check_env() -> None:
    path = ROOT / ".env"
    if not path.exists():
        record(False, ".env exists", "no .env; copy .env.example (stack cannot run)",
               hard=False)
        return
    mode = path.stat().st_mode
    record(
        stat.S_IMODE(mode) & 0o077 == 0,
        ".env permissions are 0600/0640",
        f"mode={oct(stat.S_IMODE(mode))}",
    )
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        values[key.strip()] = val.strip()
    placeholders = {
        "MERIDIAN_SECRET": "change-me",
        "POSTGRES_PASSWORD": "change-me",
        "MEILI_MASTER_KEY": "change-me",
    }
    for key, marker in placeholders.items():
        val = values.get(key, "")
        record(
            bool(val) and marker not in val.lower(),
            f".env: {key} is not a placeholder",
            "" if val else "unset",
        )
    egress = values.get("EGRESS_MODE", "tor").lower()
    record(egress == "tor", ".env: EGRESS_MODE=tor", f"got {egress!r}")


def check_sdk_rdns() -> None:
    src = (ROOT / "packages" / "adapters" / "base.py").read_text(encoding="utf-8")
    record("rdns=True" in src, "sdk: SOCKS remote DNS (rdns=True)")
    record("SocksiPyHandler" in src, "sdk: fetches through SOCKS5")
    record("IsolateSOCKSAuth" in src or "secrets.token_hex" in src,
           "sdk: per-run circuit isolation credentials")


# ---------------------------------------------------------------------------
# Runtime checks against the SDK itself
# ---------------------------------------------------------------------------

def _manifest() -> sdk.Manifest:
    return sdk.Manifest(
        name="anon_check",
        version="1.0.0",
        kind="http_api",
        taint_max="A",
        hosts=["check.torproject.org"],
    )


def check_egress_defaults() -> None:
    saved = {k: os.environ.get(k) for k in
             ("EGRESS_MODE", "MERIDIAN_ALLOW_CLEARNET", "MERIDIAN_ALLOW_HTTP")}
    try:
        for key in saved:
            os.environ.pop(key, None)
        ctx = sdk.Context(_manifest())
        record(ctx.egress_mode == "tor", "sdk: default egress is tor",
               f"got {ctx.egress_mode!r}")
        try:
            sdk.Context(_manifest(), egress_mode="direct")
        except sdk.EgressError:
            record(True, "sdk: direct egress denied by default")
        else:
            record(False, "sdk: direct egress denied by default")

        ctx = sdk.Context(_manifest(), egress_mode="tor")
        try:
            ctx._guard("http://check.torproject.org/")
        except sdk.EgressError:
            record(True, "sdk: cleartext clearnet HTTP denied")
        else:
            record(False, "sdk: cleartext clearnet HTTP denied")

        try:
            ctx._guard("https://check.torproject.org/leak.zip")
        except sdk.PolicyDenied:
            record(True, "sdk: payload extensions denied")
        else:
            record(False, "sdk: payload extensions denied")
    finally:
        for key, val in saved.items():
            if val is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = val


def check_tor_exit() -> None:
    """Fetch the Tor Project's own exit check through the adapter path."""
    ctx = sdk.Context(_manifest(), egress_mode="tor")
    try:
        data = ctx.get_json("https://check.torproject.org/api/ip", timeout=30)
    except Exception as exc:  # noqa: BLE001 - report any failure
        record(False, "tor: exit check reachable", f"{type(exc).__name__}: {exc}")
        return
    is_tor = bool(data.get("IsTor"))
    ip = data.get("IP", "?")
    record(is_tor, "tor: traffic exits through Tor (IsTor=true)", f"exit IP {ip}")


def load_dotenv() -> None:
    """Populate os.environ from .env without overriding an existing value."""
    path = ROOT / ".env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key, val = key.strip(), val.strip()
        if key and key not in os.environ:
            os.environ[key] = val


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(description="MERIDIAN anonymity audit")
    parser.add_argument("--no-net", action="store_true",
                        help="skip the Tor exit fetch (config checks only)")
    args = parser.parse_args()

    load_dotenv()
    check_torrc()
    check_compose_loopback()
    check_env()
    check_sdk_rdns()
    check_egress_defaults()
    if not args.no_net:
        check_tor_exit()

    width = max(len(name) for _, name, _ in RESULTS)
    for status, name, detail in RESULTS:
        line = f"[{status}] {name.ljust(width)}"
        if detail:
            line += f"  ({detail})"
        print(line)

    print()
    if HARD_FAILURES:
        print(f"anonymity audit FAILED: {HARD_FAILURES} hard check(s) failed")
        return 1
    print("anonymity audit passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
