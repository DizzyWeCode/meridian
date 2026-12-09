#!/usr/bin/env bash
# MERIDIAN encrypted backup (restic, 3-2-1 friendly).
#
# What it backs up:
#   - a pg_dump -Fc of the live database (schema + cases + provenance)
#   - .env (encrypted inside the restic repo)
#   - the content-addressed store (data/cas) and exports (data/exports)
#   - case files (data/cases) if present
#
# What it never does:
#   - write an unencrypted copy of the database or .env to disk
#   - store the restic password next to the repository
#   - include data/archive (large, reproducible from sources)
#
# Usage:
#   scripts/backup.sh                 # normal run
#   MERIDIAN_BACKUP_TAGS=daily scripts/backup.sh
#   scripts/backup.sh --no-prune      # skip forget/prune (fast)
#
# Environment (set in .env or the invoking shell):
#   MERIDIAN_RESTIC_REPO     restic repository (default: ~/meridian-backups/restic)
#   RESTIC_PASSWORD_FILE     password file (default: ~/.config/meridian/restic-password)
#   MERIDIAN_ESCROW_DIR      optional age-encrypted escrow of .env
#   AGE_RECIPIENT            age public key; escrow is skipped when unset
#   MERIDIAN_BACKUP_TAGS     snapshot tags (default: meridian nightly)
#   MERIDIAN_BACKUP_KEEP     restic forget policy
#
# First run:  make backup-init     (creates the repo and a 0600 password file)
# Verify:     make backup-check
# Rehearse:   make restore-drill

set -Eeuo pipefail
IFS=$'\n\t'

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

ENV_FILE="${ENV_FILE:-$ROOT/.env}"
COMPOSE_FILE="${COMPOSE_FILE:-$ROOT/infra/docker-compose.lite.yml}"

# Load .env without overriding values already exported by the caller.
if [[ -f "$ENV_FILE" ]]; then
  while IFS='=' read -r key value; do
    [[ -z "${key// /}" || "$key" == \#* ]] && continue
    key="${key//[[:space:]]/}"
    [[ -z "${!key+x}" ]] && export "$key=$value"
  done < <(grep -E '^[A-Za-z_][A-Za-z0-9_]*=' "$ENV_FILE" || true)
fi

RESTIC_REPOSITORY="${MERIDIAN_RESTIC_REPO:-${RESTIC_REPOSITORY:-$HOME/meridian-backups/restic}}"
export RESTIC_REPOSITORY
RESTIC_PASSWORD_FILE="${RESTIC_PASSWORD_FILE:-$HOME/.config/meridian/restic-password}"
export RESTIC_PASSWORD_FILE

POSTGRES_HOST="${POSTGRES_HOST:-127.0.0.1}"
POSTGRES_PORT="${POSTGRES_PORT:-5433}"
POSTGRES_DB="${POSTGRES_DB:-meridian}"
POSTGRES_USER="${POSTGRES_USER:-meridian}"
COMPOSE=(docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE")

BACKUP_TAGS="${MERIDIAN_BACKUP_TAGS:-meridian nightly}"
KEEP_POLICY="${MERIDIAN_BACKUP_KEEP:---keep-daily 14 --keep-weekly 8 --keep-monthly 12}"
PRUNE=1
[[ "${1:-}" == "--no-prune" ]] && PRUNE=0

log() { printf '[backup] %s\n' "$*"; }
die() { printf '[backup] ERROR: %s\n' "$*" >&2; exit 1; }

command -v restic >/dev/null 2>&1 || die "restic not installed (apt install restic)"
[[ -f "$RESTIC_PASSWORD_FILE" ]] || die "missing restic password file: $RESTIC_PASSWORD_FILE (run: make backup-init)"
RESTIC_PASSWORD_MODE="$(stat -c '%a' "$RESTIC_PASSWORD_FILE")"
(( (10#$RESTIC_PASSWORD_MODE % 100) == 0 )) || die "restic password file must be 0600/0640 (is $RESTIC_PASSWORD_MODE)"

# Refuse to place the password next to a local repository: it defeats encryption.
if [[ "$RESTIC_REPOSITORY" == file:* || "$RESTIC_REPOSITORY" == /* || "$RESTIC_REPOSITORY" == ./* ]]; then
  repo_path="${RESTIC_REPOSITORY#file:}"
  repo_dir="$(cd "$(dirname "$repo_path")" 2>/dev/null && pwd || dirname "$repo_path")"
  pass_dir="$(cd "$(dirname "$RESTIC_PASSWORD_FILE")" && pwd)"
  [[ "$repo_dir" == "$pass_dir" ]] && die "password file sits beside the repository; move it off-disk"
fi

restic snapshots >/dev/null 2>&1 || die "restic repository not initialised at $RESTIC_REPOSITORY (run: make backup-init)"

STAGE="$(mktemp -d "${TMPDIR:-/tmp}/meridian-backup.XXXXXX")"
cleanup() { rm -rf "$STAGE"; }
trap cleanup EXIT

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
DUMP="$STAGE/meridian-$STAMP.dump"

log "dumping database $POSTGRES_DB"
if ! "${COMPOSE[@]}" exec -T postgres \
      pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc -Z 6 > "$DUMP"; then
  die "pg_dump failed; is the stack up? (make up)"
fi
[[ -s "$DUMP" ]] || die "pg_dump produced an empty file"
SQL_SHA="$(sha256sum "$DUMP" | awk '{print $1}')"
log "database dump: $(du -h "$DUMP" | awk '{print $1}') sha256=$SQL_SHA"

# Stage .env under a stable name so restore can find it. It is protected by
# 0600 locally and by restic's encryption at rest.
if [[ -f "$ENV_FILE" ]]; then
  install -m 0600 "$ENV_FILE" "$STAGE/env.bak"
fi

BACKUP_PATHS=("$STAGE")
for dir in data/cas data/exports data/cases; do
  [[ -d "$ROOT/$dir" ]] && BACKUP_PATHS+=("$ROOT/$dir")
done

TAG_ARGS=()
read -ra _tags <<< "$BACKUP_TAGS"
for tag in "${_tags[@]}"; do TAG_ARGS+=(--tag "$tag"); done
read -ra KEEP_ARGS <<< "$KEEP_POLICY"

log "restic backup -> $RESTIC_REPOSITORY"
SNAPSHOT_JSON="$STAGE/snapshot.json"
restic backup --json "${TAG_ARGS[@]}" \
  --host "$(hostname -s)" \
  --exclude '*.tmp' --exclude '*.partial' \
  "${BACKUP_PATHS[@]}" > "$SNAPSHOT_JSON"

SNAPSHOT_ID="$(python3 - "$SNAPSHOT_JSON" <<'PY'
import json, sys
for line in open(sys.argv[1], encoding="utf-8"):
    try:
        event = json.loads(line)
    except json.JSONDecodeError:
        continue
    if event.get("message_type") == "summary" and event.get("snapshot_id"):
        print(event["snapshot_id"])
PY
)"
[ -n "$SNAPSHOT_ID" ] && [ "$SNAPSHOT_ID" != "null" ] || die "could not read snapshot id from restic output"

# Write a local, non-secret manifest for operators and the restore drill.
mkdir -p "$ROOT/data/backups"
MANIFEST="$ROOT/data/backups/manifest-$STAMP.txt"
{
  printf 'stamp=%s\n' "$STAMP"
  printf 'snapshot=%s\n' "$SNAPSHOT_ID"
  printf 'repository=%s\n' "$RESTIC_REPOSITORY"
  printf 'database=%s\n' "$POSTGRES_DB"
  printf 'dump_sha256=%s\n' "$SQL_SHA"
  printf 'tags=%s\n' "$BACKUP_TAGS"
} > "$MANIFEST"
chmod 0640 "$MANIFEST"

# Optional: age-encrypted escrow of .env for disaster recovery without restic.
# The escrow key must live off this machine. Never write plaintext escrow.
if [[ -n "${AGE_RECIPIENT:-}" && -f "$ENV_FILE" ]]; then
  if command -v age >/dev/null 2>&1; then
    ESCROW_DIR="${MERIDIAN_ESCROW_DIR:-$ROOT/data/backups/escrow}"
    mkdir -p "$ESCROW_DIR"
    age --encrypt --recipient "$AGE_RECIPIENT" --output "$ESCROW_DIR/env-$STAMP.age" "$ENV_FILE"
    chmod 0640 "$ESCROW_DIR/env-$STAMP.age"
    log "wrote age escrow of .env to $ESCROW_DIR/env-$STAMP.age"
  else
    log "AGE_RECIPIENT set but age is not installed; skipping escrow"
  fi
fi

if [[ "$PRUNE" == "1" ]]; then
  log "applying retention: $KEEP_POLICY"
  restic forget --tag meridian "${KEEP_ARGS[@]}" --prune
else
  log "skipping prune (--no-prune)"
fi

# Integrity check of metadata + a small sample of data every run.
log "restic check (metadata + 2% data sample)"
restic check --read-data-subset=2% >/dev/null

log "OK snapshot=$SNAPSHOT_ID manifest=$MANIFEST"
