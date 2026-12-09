#!/usr/bin/env bash
# Verify backup health without restoring: repo opens, latest snapshot exists,
# a data sample checks out, and the repository is encrypted (restic always is,
# but we assert the config has no plaintext dump lying around).

set -Eeuo pipefail
IFS=$'\n\t'

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

RESTIC_REPOSITORY="${MERIDIAN_RESTIC_REPO:-${RESTIC_REPOSITORY:-$HOME/meridian-backups/restic}}"
export RESTIC_REPOSITORY
RESTIC_PASSWORD_FILE="${RESTIC_PASSWORD_FILE:-$HOME/.config/meridian/restic-password}"
export RESTIC_PASSWORD_FILE

command -v restic >/dev/null 2>&1 || { echo "FAIL: restic not installed" >&2; exit 1; }
[[ -f "$RESTIC_PASSWORD_FILE" ]] || { echo "FAIL: missing $RESTIC_PASSWORD_FILE" >&2; exit 1; }

restic snapshots --latest 1 >/dev/null 2>&1 \
  || { echo "FAIL: cannot read repository $RESTIC_REPOSITORY" >&2; exit 1; }

echo "repository: $RESTIC_REPOSITORY"
restic snapshots --latest 1 --compact
echo
echo "checking metadata + 2% of pack data..."
restic check --read-data-subset=2% >/dev/null
echo "PASS: repository opens, latest snapshot present, sampled data verifies"

# Warn about plaintext dumps that should have been produced only transiently.
if compgen -G "$ROOT/data/backups/*.dump" >/dev/null; then
  echo "WARN: plaintext dumps found in data/backups; remove them once verified:" >&2
  ls -1 "$ROOT/data/backups"/*.dump >&2
fi
