#!/usr/bin/env bash
# MERIDIAN restore drill.
#
# Proves that the latest restic snapshot can be read, that the database dump is
# structurally valid, and that .env can be recovered. Optionally restores into
# a scratch database and compares row counts with the live database.
#
# Usage:
#   scripts/restore_drill.sh                # read + verify latest snapshot
#   scripts/restore_drill.sh --with-db      # also restore into meridian_restore_drill
#   SNAPSHOT=<id|latest> scripts/restore_drill.sh
#
# This never touches the live database or .env. The scratch database is dropped
# at the end unless --keep-scratch is passed.

set -Eeuo pipefail
IFS=$'\n\t'

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

ENV_FILE="${ENV_FILE:-$ROOT/.env}"
COMPOSE_FILE="${COMPOSE_FILE:-$ROOT/infra/docker-compose.lite.yml}"

while IFS='=' read -r key value; do
  [[ -z "${key// /}" || "$key" == \#* ]] && continue
  key="${key//[[:space:]]/}"
  [[ -z "${!key+x}" ]] && export "$key=$value"
done < <(grep -E '^[A-Za-z_][A-Za-z0-9_]*=' "$ENV_FILE" 2>/dev/null || true)

RESTIC_REPOSITORY="${MERIDIAN_RESTIC_REPO:-${RESTIC_REPOSITORY:-$HOME/meridian-backups/restic}}"
export RESTIC_REPOSITORY
RESTIC_PASSWORD_FILE="${RESTIC_PASSWORD_FILE:-$HOME/.config/meridian/restic-password}"
export RESTIC_PASSWORD_FILE

POSTGRES_DB="${POSTGRES_DB:-meridian}"
POSTGRES_USER="${POSTGRES_USER:-meridian}"
COMPOSE=(docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE")

SNAP="${SNAPSHOT:-latest}"
WITH_DB=0
KEEP_SCRATCH=0
for arg in "$@"; do
  case "$arg" in
    --with-db) WITH_DB=1 ;;
    --keep-scratch) KEEP_SCRATCH=1 ;;
    *) echo "unknown option: $arg" >&2; exit 2 ;;
  esac
done

log() { printf '[restore-drill] %s\n' "$*"; }
die() { printf '[restore-drill] FAIL: %s\n' "$*" >&2; exit 1; }

command -v restic >/dev/null 2>&1 || die "restic not installed"
[[ -f "$RESTIC_PASSWORD_FILE" ]] || die "missing restic password file: $RESTIC_PASSWORD_FILE"
restic snapshots >/dev/null 2>&1 || die "cannot open restic repository $RESTIC_REPOSITORY"

STAGE="$(mktemp -d "${TMPDIR:-/tmp}/meridian-restore.XXXXXX")"
cleanup() { rm -rf "$STAGE"; }
trap cleanup EXIT

log "listing snapshot $SNAP"
LIST_JSON="$STAGE/ls.json"
restic ls --json "$SNAP" > "$LIST_JSON"

mapfile -t DUMPS < <(python3 - "$LIST_JSON" <<'PY'
import json, sys
for line in open(sys.argv[1], encoding="utf-8"):
    try:
        node = json.loads(line)
    except json.JSONDecodeError:
        continue
    path = node.get("path", "")
    if node.get("type") == "file" and path.endswith(".dump") and "meridian-" in path:
        print(path)
PY
)
[[ ${#DUMPS[@]} -gt 0 ]] || die "no database dump found in snapshot $SNAP"
DUMP_PATH="${DUMPS[-1]}"
log "dump: $DUMP_PATH"

restic dump "$SNAP" "$DUMP_PATH" > "$STAGE/db.dump"
[[ -s "$STAGE/db.dump" ]] || die "restored dump is empty"
DUMP_SHA="$(sha256sum "$STAGE/db.dump" | awk '{print $1}')"
log "restored $(du -h "$STAGE/db.dump" | awk '{print $1}') sha256=$DUMP_SHA"

ENV_PATH="$(dirname "$DUMP_PATH")/env.bak"
if restic dump "$SNAP" "$ENV_PATH" > "$STAGE/env.bak" 2>/dev/null && [[ -s "$STAGE/env.bak" ]]; then
  grep -q '^MERIDIAN_SECRET=' "$STAGE/env.bak" || die "recovered .env is missing MERIDIAN_SECRET"
  log "recovered .env ($(wc -l < "$STAGE/env.bak") lines)"
else
  log "WARN: snapshot has no env.bak (was .env present at backup time?)"
fi

# Structural validation of the pg_dump custom-format archive.
if command -v pg_restore >/dev/null 2>&1; then
  pg_restore --list "$STAGE/db.dump" > "$STAGE/db.list" || die "pg_restore cannot read the dump"
else
  "${COMPOSE[@]}" exec -T postgres pg_restore --list - < "$STAGE/db.dump" > "$STAGE/db.list" \
    || die "pg_restore (container) cannot read the dump"
fi
TABLES="$(grep -cE 'TABLE DATA' "$STAGE/db.list" || true)"
[[ "$TABLES" -gt 0 ]] || die "dump contains no table data"
log "dump is structurally valid: $TABLES table-data entries"

if [[ "$WITH_DB" == "1" ]]; then
  SCRATCH="meridian_restore_drill"
  log "restoring into scratch database $SCRATCH"
  "${COMPOSE[@]}" exec -T postgres psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d postgres \
    -c "DROP DATABASE IF EXISTS $SCRATCH WITH (FORCE);" \
    -c "CREATE DATABASE $SCRATCH OWNER $POSTGRES_USER;" >/dev/null
  "${COMPOSE[@]}" exec -T postgres pg_restore -U "$POSTGRES_USER" -d "$SCRATCH" \
    --no-owner < "$STAGE/db.dump" >/dev/null

  LIVE_ROWS="$("${COMPOSE[@]}" exec -T postgres psql -At -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
    -c "SELECT count(*) FROM evidence;" 2>/dev/null | tr -d '[:space:]')"
  SCRATCH_ROWS="$("${COMPOSE[@]}" exec -T postgres psql -At -U "$POSTGRES_USER" -d "$SCRATCH" \
    -c "SELECT count(*) FROM evidence;" 2>/dev/null | tr -d '[:space:]')"
  [[ "$SCRATCH_ROWS" =~ ^[0-9]+$ ]] || die "restored database has no queryable evidence table"
  log "evidence rows: live=${LIVE_ROWS:-?} restored=$SCRATCH_ROWS"
  # A legitimately empty archive restores zero rows; that is not a failure. Only
  # a mismatch between source and restore indicates data loss.
  if [[ "$LIVE_ROWS" =~ ^[0-9]+$ && "$LIVE_ROWS" != "$SCRATCH_ROWS" ]]; then
    die "row-count mismatch: live=$LIVE_ROWS restored=$SCRATCH_ROWS"
  fi
  if [[ "$KEEP_SCRATCH" != "1" ]]; then
    "${COMPOSE[@]}" exec -T postgres psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d postgres \
      -c "DROP DATABASE IF EXISTS $SCRATCH WITH (FORCE);" >/dev/null
    log "scratch database dropped"
  else
    log "scratch database kept: $SCRATCH"
  fi
fi

log "PASS: snapshot $SNAP restored and verified"
