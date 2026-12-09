#!/usr/bin/env bash
# Create (or rotate) the restic repository password and initialise the repo.
#
# The password is written to $RESTIC_PASSWORD_FILE (mode 0600) and is NOT
# stored in the repository directory. Copy it into a password manager and an
# offline escrow before you rely on the backup. Lose it and the backup is gone.

set -Eeuo pipefail
IFS=$'\n\t'

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

RESTIC_REPOSITORY="${MERIDIAN_RESTIC_REPO:-${RESTIC_REPOSITORY:-$HOME/meridian-backups/restic}}"
export RESTIC_REPOSITORY
RESTIC_PASSWORD_FILE="${RESTIC_PASSWORD_FILE:-$HOME/.config/meridian/restic-password}"
export RESTIC_PASSWORD_FILE

command -v restic >/dev/null 2>&1 || { echo "restic not installed" >&2; exit 1; }

mkdir -p "$(dirname "$RESTIC_PASSWORD_FILE")"
chmod 0700 "$(dirname "$RESTIC_PASSWORD_FILE")"

if [[ -f "$RESTIC_PASSWORD_FILE" && "${FORCE:-0}" != "1" ]]; then
  echo "password file already exists: $RESTIC_PASSWORD_FILE"
  echo "refusing to overwrite (set FORCE=1 to rotate; existing backups become unreadable)"
else
  umask 077
  if command -v openssl >/dev/null 2>&1; then
    openssl rand -base64 48 > "$RESTIC_PASSWORD_FILE"
  else
    head -c 48 /dev/urandom | base64 > "$RESTIC_PASSWORD_FILE"
  fi
  chmod 0600 "$RESTIC_PASSWORD_FILE"
  echo "wrote new restic password: $RESTIC_PASSWORD_FILE"
  echo "ACTION REQUIRED: copy it to your password manager and an offline escrow now."
fi

mkdir -p "$RESTIC_REPOSITORY"
if restic snapshots >/dev/null 2>&1; then
  echo "repository already initialised: $RESTIC_REPOSITORY"
else
  restic init
  echo "initialised restic repository: $RESTIC_REPOSITORY"
fi

echo
echo "Next:"
echo "  make backup          # first encrypted backup"
echo "  make backup-check    # restic check + latest snapshot"
echo "  make restore-drill   # rehearse a restore into a scratch area"
