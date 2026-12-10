#!/usr/bin/env bash
# Install the MERIDIAN host egress allowlist as a *root* systemd unit so a reboot
# cannot silently restore clearnet egress. Requires root.
#
# Usage:
#   sudo scripts/install_egress_unit.sh              # install + enable + start
#   sudo scripts/install_egress_unit.sh --no-start    # install + enable only
#   sudo scripts/install_egress_unit.sh --uninstall   # stop + remove (restores egress)
#
# The unit applies infra/nftables/meridian-egress.nft before docker.service on
# every boot. Installing it severs host-originated clearnet egress immediately,
# so pull images and install packages first. `make nft-rollback` / `--uninstall`
# restores normal host networking.

set -Eeuo pipefail
IFS=$'\n\t'

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SRC="$ROOT/infra/systemd-root/meridian-egress.service"
UNIT_NAME="meridian-egress.service"
UNIT_DIR="/etc/systemd/system"
RULESET="$ROOT/infra/nftables/meridian-egress.nft"

log() { printf '[egress] %s\n' "$*"; }
die() { printf '[egress] ERROR: %s\n' "$*" >&2; exit 1; }

[[ "$(id -u)" -eq 0 ]] || die "must run as root: sudo $0"

command -v systemctl >/dev/null 2>&1 || die "systemctl not found"

if [[ "${1:-}" == "--uninstall" ]]; then
  systemctl disable --now "$UNIT_NAME" 2>/dev/null || true
  rm -f "$UNIT_DIR/$UNIT_NAME"
  systemctl daemon-reload
  log "removed $UNIT_NAME; host egress allowlist is no longer enforced"
  exit 0
fi

[[ -f "$SRC" ]] || die "missing unit template: $SRC"
[[ -f "$RULESET" ]] || die "missing ruleset: $RULESET"

NFT="$(command -v nft || true)"
[[ -n "$NFT" ]] || die "nft not found (install nftables first)"

# Refuse to persist a ruleset that does not even parse.
"$NFT" -c -f "$RULESET" || die "ruleset failed validation: $RULESET"

mkdir -p "$UNIT_DIR"
sed \
  -e "s|@MERIDIAN_ROOT@|$ROOT|g" \
  -e "s|@NFT@|$NFT|g" \
  "$SRC" > "$UNIT_DIR/$UNIT_NAME"
chmod 0644 "$UNIT_DIR/$UNIT_NAME"
log "installed $UNIT_DIR/$UNIT_NAME (nft=$NFT, root=$ROOT)"

systemctl daemon-reload
systemctl enable "$UNIT_NAME"

if [[ "${1:-}" == "--no-start" ]]; then
  log "enabled for boot; not started now"
else
  systemctl start "$UNIT_NAME"
  log "started; host clearnet egress is now denied"
fi

cat <<EOF

Status:
  systemctl status $UNIT_NAME
  sudo nft list table inet meridian_egress
  sudo make nft-verify        # direct fetch must fail, Tor must still work

Rollback:
  sudo scripts/install_egress_unit.sh --uninstall
  # or, without uninstalling: sudo systemctl stop $UNIT_NAME
EOF
