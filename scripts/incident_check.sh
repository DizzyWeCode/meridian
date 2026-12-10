#!/usr/bin/env bash
# MERIDIAN incident check.
#
# A fast, non-destructive sweep you run the moment you suspect host compromise
# or an anonymity regression. It does not "fix" anything; it establishes the
# current posture so you can act with evidence. Follow it with the full runbook:
#   docs/runbooks/suspected-host-compromise.md
#
# Usage:
#   make incident-check
#   scripts/incident_check.sh --no-net   # skip live Tor fetch
#
# Exit code 0 = posture looks intact; 1 = at least one hard check failed.

set -Eeuo pipefail
IFS=$'\n\t'

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

NO_NET=0
for arg in "$@"; do
  case "$arg" in
    --no-net) NO_NET=1 ;;
    *) echo "unknown option: $arg" >&2; exit 2 ;;
  esac
done

ENV_FILE="${ENV_FILE:-$ROOT/.env}"
COMPOSE_FILE="${COMPOSE_FILE:-$ROOT/infra/docker-compose.lite.yml}"
COMPOSE=(docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE")

fail=0
ok()   { printf '[PASS] %s\n' "$*"; }
bad()  { printf '[FAIL] %s\n' "$*" >&2; fail=1; }
warn() { printf '[WARN] %s\n' "$*" >&2; }

section() { printf '\n== %s ==\n' "$*"; }

section "git state"
if git -C "$ROOT" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  if [[ -n "$(git -C "$ROOT" status --porcelain --untracked-files=no 2>/dev/null)" ]]; then
    warn "working tree has uncommitted changes; capture the diff before rotating anything"
    git -C "$ROOT" status --short --untracked-files=no >&2 || true
  else
    ok "working tree clean"
  fi
  if git -C "$ROOT" ls-files --error-unmatch .env >/dev/null 2>&1; then
    bad "'.env' is tracked by git; rotate every secret in it and purge history"
  else
    ok ".env is not tracked"
  fi
else
  warn "not a git repository; can't check tracked secrets"
fi

section ".env hygiene"
if [[ -f "$ENV_FILE" ]]; then
  mode="$(stat -c '%a' "$ENV_FILE")"
  if (( (10#$mode % 100) == 0 )); then ok ".env mode $mode"
  else bad ".env mode $mode is group/other-readable (chmod 600)"; fi
  if grep -qE 'change-me|changeme|placeholder' "$ENV_FILE"; then
    bad ".env still contains placeholder secrets"
  else ok ".env has no obvious placeholders"
  fi
else
  bad "missing $ENV_FILE"
fi

section "processes and listening ports"
if command -v ss >/dev/null 2>&1; then
  # Anything non-loopback listening is a red flag for a local-first platform.
  if ss -H -ltn 2>/dev/null | awk '{print $4}' | grep -vqE '^(127\.|\[::1\]|0\.0\.0\.0:22|\[::\]:22)'; then
    warn "listener(s) on a non-loopback address — verify each is intentional:"
    ss -H -ltnp 2>/dev/null | grep -vE '127\.0\.0\.1|\[::1\]' >&2 || true
  else
    ok "no unexpected non-loopback listeners"
  fi
else
  warn "ss not available; inspect listeners manually"
fi

section "container state"
if "${COMPOSE[@]}" ps >/dev/null 2>&1; then
  "${COMPOSE[@]}" ps || true
  # A shell in a running container is suspicious on a passive collector host.
  for svc in $("${COMPOSE[@]}" ps --services 2>/dev/null); do
    if "${COMPOSE[@]}" exec -T "$svc" sh -c 'command -v curl >/dev/null 2>&1' 2>/dev/null; then
      warn "$svc has curl available; ensure nothing fetches outside the adapter SDK"
    fi
  done
else
  warn "stack is not running (or compose failed); cannot inspect containers"
fi

section "Tor / egress"
if [[ "$NO_NET" == "1" ]]; then
  warn "skipping live Tor check (--no-net)"
else
  if python3 "$ROOT/scripts/anon_check.py" >/dev/null 2>&1; then
    ok "anon_check passed end-to-end (Tor exit reports IsTor=true)"
  else
    bad "anon_check FAILED — run 'make anon-check' and read docs/runbooks/suspected-host-compromise.md"
  fi
fi

if command -v nft >/dev/null 2>&1; then
  # Reading the ruleset needs root. Never turn "not permitted" into "insecure":
  # only assert absence when we can actually read the table, or when the boot
  # unit itself reports failure.
  nft_loaded="unknown"
  if [[ "$(id -u)" -eq 0 ]]; then
    nft list table inet meridian_egress >/dev/null 2>&1 && nft_loaded="yes" || nft_loaded="no"
  elif command -v sudo >/dev/null 2>&1 && sudo -n nft list table inet meridian_egress >/dev/null 2>&1; then
    nft_loaded="yes"
  fi
  unit_state="$(systemctl is-active meridian-egress.service 2>/dev/null || true)"

  if [[ "$nft_loaded" == "yes" ]]; then
    ok "host egress allowlist is loaded"
  elif [[ "$nft_loaded" == "no" ]]; then
    bad "host egress allowlist table is NOT loaded — host may have clearnet egress"
  elif [[ "$unit_state" == "failed" ]]; then
    bad "meridian-egress.service failed — host may have clearnet egress; run 'systemctl status meridian-egress'"
  elif [[ "$unit_state" == "active" ]]; then
    ok "host egress allowlist unit is active (rules applied at boot; re-check as root with: sudo make nft-verify)"
  elif [[ -f /etc/systemd/system/meridian-egress.service ]]; then
    warn "cannot read the ruleset without root — confirm with: sudo make nft-verify"
  else
    warn "host egress allowlist not loaded (persist it with: sudo make nft-install)"
  fi
fi

section "backups"
if command -v restic >/dev/null 2>&1 && [[ -f "${RESTIC_PASSWORD_FILE:-$HOME/.config/meridian/restic-password}" ]]; then
  if ( export RESTIC_REPOSITORY="${MERIDIAN_RESTIC_REPO:-$HOME/meridian-backups/restic}"; \
       export RESTIC_PASSWORD_FILE="${RESTIC_PASSWORD_FILE:-$HOME/.config/meridian/restic-password}"; \
       restic snapshots --latest 1 >/dev/null 2>&1 ); then
    ok "restic repository opens and has a snapshot"
    ( export RESTIC_REPOSITORY="${MERIDIAN_RESTIC_REPO:-$HOME/meridian-backups/restic}"; \
      export RESTIC_PASSWORD_FILE="${RESTIC_PASSWORD_FILE:-$HOME/.config/meridian/restic-password}"; \
      restic snapshots --latest 1 --compact ) || true
  else
    bad "restic repository unreachable; you may be one incident away from data loss"
  fi
else
  warn "restic or password file not configured; backups unverified"
fi

section "result"
if [[ "$fail" -ne 0 ]]; then
  echo "INCIDENT CHECK FAILED — preserve evidence before remediation." >&2
  echo "Runbook: docs/runbooks/suspected-host-compromise.md" >&2
  exit 1
fi
echo "incident check passed"
