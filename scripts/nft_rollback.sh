#!/usr/bin/env bash
# Remove the MERIDIAN host egress allowlist. Requires root.
# Restores normal host networking immediately.

set -Eeuo pipefail
NFT="${NFT:-/usr/sbin/nft}"
command -v nft >/dev/null 2>&1 && NFT="$(command -v nft)"

[[ "$(id -u)" -eq 0 ]] || { echo "must run as root: sudo $0" >&2; exit 1; }

if "$NFT" list table inet meridian_egress >/dev/null 2>&1; then
  "$NFT" delete table inet meridian_egress
  echo "[nft] removed table inet meridian_egress; host egress restored"
else
  echo "[nft] table inet meridian_egress was not loaded"
fi
