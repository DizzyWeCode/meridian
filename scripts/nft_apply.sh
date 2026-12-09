#!/usr/bin/env bash
# Apply the MERIDIAN host egress allowlist. Requires root.
#
#   sudo scripts/nft_apply.sh
#
# This denies all host-originated clearnet egress. It does NOT stop Docker
# containers from forwarding traffic (Tor needs that). Make sure images are
# already pulled: `make up && make tor-up` before applying.
#
# Rollback: sudo scripts/nft_rollback.sh

set -Eeuo pipefail
IFS=$'\n\t'

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RULESET="$ROOT/infra/nftables/meridian-egress.nft"
NFT="${NFT:-/usr/sbin/nft}"
command -v nft >/dev/null 2>&1 && NFT="$(command -v nft)"

[[ "$(id -u)" -eq 0 ]] || { echo "must run as root: sudo $0" >&2; exit 1; }
[[ -f "$RULESET" ]] || { echo "missing ruleset: $RULESET" >&2; exit 1; }

echo "[nft] validating $RULESET"
"$NFT" -c -f "$RULESET"

echo "[nft] applying"
"$NFT" -f "$RULESET"

echo
echo "[nft] active:"
"$NFT" list table inet meridian_egress
echo
echo "Host clearnet egress is now denied. Tor container egress still works."
echo "Verify with: sudo scripts/nft_verify.sh"
echo "Rollback with: sudo scripts/nft_rollback.sh"
