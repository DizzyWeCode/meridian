#!/usr/bin/env bash
# Install MERIDIAN systemd *user* units with this checkout's absolute paths.
#
# Usage:
#   scripts/install_systemd.sh              # install + daemon-reload
#   scripts/install_systemd.sh --enable     # also enable target + timers
#   scripts/install_systemd.sh --uninstall  # remove units (data is untouched)
#
# Units land in ${XDG_CONFIG_HOME:-~/.config}/systemd/user. The stack runs as
# the invoking user (which must be in the docker group); nothing here needs root.
# Root-level network egress enforcement is separate: infra/nftables/ and
# infra/systemd-root/ (install with: sudo make nft-install).

set -Eeuo pipefail
IFS=$'\n\t'

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SRC="$ROOT/infra/systemd"
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
ENV_FILE="${ENV_FILE:-$ROOT/.env}"

UNITS=(
  meridian.target
  meridian-stack.service
  meridian-tor.service
  meridian-api.service
  meridian-web.service
  meridian-backup.service
  meridian-backup.timer
  meridian-anoncheck.service
  meridian-anoncheck.timer
)

log() { printf '[systemd] %s\n' "$*"; }
die() { printf '[systemd] ERROR: %s\n' "$*" >&2; exit 1; }

[[ -d "$SRC" ]] || die "missing $SRC"

if [[ "${1:-}" == "--uninstall" ]]; then
  for unit in "${UNITS[@]}"; do
    systemctl --user disable --now "$unit" 2>/dev/null || true
    rm -f "$UNIT_DIR/$unit"
  done
  systemctl --user daemon-reload
  log "units removed from $UNIT_DIR (data, containers and backups untouched)"
  exit 0
fi

command -v systemctl >/dev/null 2>&1 || die "systemctl not found"
systemctl --user show-environment >/dev/null 2>&1 || die "systemd user manager not available"
mkdir -p "$UNIT_DIR"

for unit in "${UNITS[@]}"; do
  src="$SRC/$unit"
  [[ -f "$src" ]] || die "missing unit: $src"
  sed \
    -e "s|@MERIDIAN_ROOT@|$ROOT|g" \
    -e "s|@ENV_FILE@|$ENV_FILE|g" \
    "$src" > "$UNIT_DIR/$unit"
  chmod 0644 "$UNIT_DIR/$unit"
  log "installed $unit"
done

systemctl --user daemon-reload

if [[ "${1:-}" == "--enable" ]]; then
  systemctl --user enable --now meridian.target
  systemctl --user enable --now meridian-backup.timer meridian-anoncheck.timer
  log "enabled meridian.target + backup/anoncheck timers"
  log "API/web stay inactive until apps/ exists (ConditionPathExists)"
else
  log "installed. Enable with: systemctl --user enable --now meridian.target"
  log "timers: systemctl --user enable --now meridian-backup.timer meridian-anoncheck.timer"
fi

cat <<EOF

Status:
  systemctl --user status meridian.target
  systemctl --user list-timers 'meridian-*'
  journalctl --user -u meridian-backup -u meridian-anoncheck -n 50

Caveat: a user unit stops when the user logs out unless lingering is enabled:
  sudo loginctl enable-linger $USER
EOF
