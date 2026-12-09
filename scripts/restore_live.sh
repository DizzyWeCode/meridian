#!/usr/bin/env bash
# Restore a restic snapshot into the LIVE system (destructive).
#
#   scripts/restore_live.sh latest
#   scripts/restore_live.sh <snapshot-id>
#
# What it restores:
#   - the newest pg_dump in the snapshot -> live database (--clean --if-exists)
#   - env.bak -> .env (mode 0600) IF it differs from the current .env
#   - data/cas, data/exports, data/cases from the snapshot
#
# Safety:
#   - refuses to run if the stack is not up (cannot restore into a dead DB)
#   - takes a pre-restore backup first, so a bad snapshot is recoverable
#   - requires CONFIRM=restore to proceed
#
# This is the disaster-recovery path, not the routine one. Rehearse with
# `make restore-drill-db` before you ever need it.

set -Eeuo pipefail
IFS=$'\n\t'

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

SNAP="${1:-}"
[[ -n "$SNAP" ]] || { echo "usage: $0 <snapshot-id|latest>" >&2; exit 2; }
[[ "${CONFIRM:-}" == "restore" ]] || {
  echo "refusing: set CONFIRM=restore to acknowledge this is destructive" >&2; exit 1; }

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

log() { printf '[restore] %s\n' "$*"; }
die() { printf '[restore] ERROR: %s\n' "$*" >&2; exit 1; }

command -v restic >/dev/null 2>&1 || die "restic not installed"
[[ -f "$RESTIC_PASSWORD_FILE" ]] || die "missing restic password file: $RESTIC_PASSWORD_FILE"
restic snapshots >/dev/null 2>&1 || die "cannot open repository $RESTIC_REPOSITORY"
"${COMPOSE[@]}" exec -T postgres pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB" >/dev/null 2>&1 \
  || die "database not reachable; run: make up"

log "pre-restore safety backup"
"$ROOT/scripts/backup.sh" --no-prune || die "pre-restore backup failed; aborting"

STAGE="$(mktemp -d "${TMPDIR:-/tmp}/meridian-restore-live.XXXXXX")"
cleanup() { rm -rf "$STAGE"; }
trap cleanup EXIT

restic ls --json "$SNAP" > "$STAGE/ls.json"
mapfile -t DUMPS < <(python3 - "$STAGE/ls.json" <<'PY'
import json, sys
for line in open(sys.argv[1], encoding="utf-8"):
    try: node = json.loads(line)
    except json.JSONDecodeError: continue
    p = node.get("path", "")
    if node.get("type") == "file" and p.endswith(".dump") and "meridian-" in p:
        print(p)
PY
)
[[ ${#DUMPS[@]} -gt 0 ]] || die "no dump in snapshot $SNAP"
DUMP_PATH="${DUMPS[-1]}"
log "restoring database from $DUMP_PATH"
restic dump "$SNAP" "$DUMP_PATH" > "$STAGE/db.dump"
[[ -s "$STAGE/db.dump" ]] || die "restored dump is empty"

"${COMPOSE[@]}" exec -T postgres pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  --clean --if-exists --no-owner < "$STAGE/db.dump"
log "database restored"

ENV_PATH="$(dirname "$DUMP_PATH")/env.bak"
if restic dump "$SNAP" "$ENV_PATH" > "$STAGE/env.bak" 2>/dev/null && [[ -s "$STAGE/env.bak" ]]; then
  install -m 0600 "$STAGE/env.bak" "$ENV_FILE"
  log "restored .env (mode 0600)"
else
  log "WARN: snapshot has no env.bak; keeping current .env"
fi

# Restore artifact trees if they are present in the snapshot.
for tree in data/cas data/exports data/cases; do
  if restic ls "$SNAP" "$ROOT/$tree" >/dev/null 2>&1; then
    log "restoring $tree"
    restic restore "$SNAP" --target "$ROOT" --include "$ROOT/$tree"
  fi
done

log "PASS: live restore from $SNAP complete"
log "verify with: make db-check && make anon-check"
