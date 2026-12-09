#!/usr/bin/env bash
# Verify the MERIDIAN host egress allowlist. Requires root (to read the ruleset).
#
#   sudo scripts/nft_verify.sh
#
# PASS means:
#   1. the table exists with an output policy of drop;
#   2. a direct host clearnet fetch FAILS;
#   3. a fetch through the loopback Tor SOCKS proxy SUCCEEDS and reports IsTor.

set -Eeuo pipefail
IFS=$'\n\t'

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TOR_SOCKS="${TOR_SOCKS:-127.0.0.1:9052}"
NFT="${NFT:-/usr/sbin/nft}"
command -v nft >/dev/null 2>&1 && NFT="$(command -v nft)"

[[ "$(id -u)" -eq 0 ]] || { echo "must run as root: sudo $0" >&2; exit 2; }

fail=0
ok()  { printf '[PASS] %s\n' "$*"; }
bad() { printf '[FAIL] %s\n' "$*" >&2; fail=1; }

if "$NFT" list table inet meridian_egress >/dev/null 2>&1; then
  ok "table inet meridian_egress exists"
else
  bad "table inet meridian_egress is not loaded (run: sudo make nft-apply)"
fi

CHAIN="$("$NFT" list chain inet meridian_egress output 2>/dev/null || true)"
if grep -q 'policy drop' <<<"$CHAIN"; then
  ok "output chain policy is drop"
else
  bad "output chain is not policy drop"
fi

if grep -q 'oifname "lo" accept' <<<"$CHAIN"; then
  ok "loopback is allowed"
else
  bad "loopback accept rule missing"
fi

echo
echo "[test] direct host egress must fail"
if env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY -u ALL_PROXY \
     curl -fsS --max-time 6 https://check.torproject.org/api/ip >/dev/null 2>&1; then
  bad "a direct clearnet fetch SUCCEEDED; allowlist is not blocking"
else
  ok "direct clearnet fetch was blocked"
fi

echo "[test] Tor SOCKS egress must work and report IsTor=true"
tor_body="$(curl -fsS --max-time 25 --socks5-hostname "$TOR_SOCKS" \
  https://check.torproject.org/api/ip 2>/dev/null || true)"
if grep -q '"IsTor":true' <<<"$tor_body"; then
  ok "Tor egress verified ($tor_body)"
else
  bad "Tor egress failed (is tor-up? body: ${tor_body:-<empty>})"
fi

echo
if [[ "$fail" -ne 0 ]]; then
  echo "egress verification FAILED"
  exit 1
fi
echo "egress verification passed"
