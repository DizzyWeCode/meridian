# 05 — Anonymity model

**Threat model, what is enforced, what is not, and how to verify it.**

This document describes the anonymity posture of MERIDIAN. It is deliberately
specific about the boundary between *engineered guarantees* — properties the code
enforces and the audit script checks — and *residual risk* that no local tool can
remove. Read §2 before trusting the platform; read §5 before believing you are
anonymous in a given situation.

---

## 1. Threat model

### Who we defend against

| Adversary | Capability | What matters |
|---|---|---|
| **The data source** (leak-site operator, feed vendor) | Sees the connecting IP, TLS fingerprint, request timing, and any query string or headers you send. Can log, correlate, and retaliate. | Your real IP and identity must never reach the source. |
| **A passive network observer** (ISP, hotel Wi-Fi, VPS provider) | Sees destination IPs and volumes, not Tor payload. | No direct clearnet connections that reveal the targets you investigate. |
| **A malicious Tor exit node** | Sees plaintext HTTP and can tamper with it; sees SNI for HTTPS. | Plaintext HTTP must be refused; HTTPS is mandatory on clearnet. |
| **Cross-run correlation** | Runs the same adapter repeatedly and tries to link sessions to one operator. | Separate Tor circuits per run; no stable client fingerprint. |
| **Local snooping on the host** | Other local users, backup tools, logs, shell history. | Secrets stay out of logs; services bind loopback; `.env` is 0600. |

### Who we do **not** claim to defend against

- A **global passive adversary** who can watch both ends of a Tor circuit
  (nation-state traffic correlation). Tor is not designed to defeat this and
  neither is MERIDIAN.
- **Compromise of the host itself.** If the machine is owned, anonymity is over.
- **Account-level identification.** If you log in to a source, reuse a handle, pay
  with a traceable instrument, or paste in identity-revealing text, Tor does not
  help.
- **Browser/JS exploitation** in a real browser you open to a hostile site.

---

## 2. What MERIDIAN enforces

### 2.1 Tor is the default egress path for *every* adapter

`Context` defaults to `EGRESS_MODE=tor`. This includes Tier-A clearnet feeds
(ransomware.live, ransomlook, crt.sh, …) — not just Tier-B `.onion` sites.
Rationale: the *pattern* of which public feeds you poll is itself intelligence,
and it should not leak from a residential IP.

- **Fail-closed:** if `tor` is requested but the SOCKS listener is unreachable,
  the fetch raises before any connection is attempted. There is no silent
  fallback to clearnet.
- **Direct egress is denied by default.** `EGRESS_MODE=direct` raises unless
  `MERIDIAN_ALLOW_CLEARNET=1` is *explicitly* set. That flag is a deliberate
  acceptance of lost anonymity, not a convenience switch.
- **Tier-B requires Tor.** A manifest with `taint_max="B"` refuses to construct a
  Context in any mode other than `tor`.

### 2.2 Remote DNS

All name resolution happens **at the Tor exit**, not locally. The SDK passes
`rdns=True` to the SOCKS5 handler, so the local resolver never sees the hostnames
you investigate and `DNS-over-HTTPS` is not needed as a workaround. This closes
the classic "Tor for TCP but DNS leaks locally" failure.

### 2.3 Per-run circuit isolation

Tor's `IsolateSOCKSAuth` derives a distinct circuit for each unique SOCKS
username/password pair. MERIDIAN generates **random SOCKS credentials per
`Context`** (`mrd-<random>` / 16-byte random password). Consequences:

- Concurrent adapter runs never share a circuit.
- A second run cannot be trivially correlated with the first through the same
  SOCKS listener.
- A new run does not inherit a circuit that a source may have fingerprinted.

The hardened torrc additionally sets `IsolateDestAddr`, `IsolateDestPort`,
`NewCircuitPeriod 30`, `MaxCircuitDirtiness 600`, and `EnforceDistinctSubnets`.

### 2.4 No stable client fingerprint

- The default `User-Agent` is a **generic browser string** (Firefox 128 on
  Windows), not `MERIDIAN/0.1 (+contact: …)`. A product UA links every request to
  this deployment and to your contact address.
- `Accept-Language` is configurable but generic by default.
- **Callers cannot override the UA.** Adapters may add headers, but
  `_build_headers` re-asserts the configured UA last.
- URL query strings and fragments are **redacted from errors and logs**
  (`redact_url`), so `?token=…` never lands in a traceback.

### 2.5 Cleartext HTTP refused on clearnet

- `http://` to a clearnet host is denied unless `MERIDIAN_ALLOW_HTTP=1` is set
  deliberately, because a malicious exit sees and can modify plaintext.
- `http://` to a `.onion` is allowed: onion traffic is end-to-end encrypted and
  never leaves the Tor network, so there is no exit to expose it.

### 2.6 Redirects are re-validated

An allowlisted host could `302` to an unlisted host or to a payload. The guarded
redirect handler re-runs the full egress guard on **every hop** and caps redirects
at `MAX_REDIRECTS = 5`. The allowlist, scheme, payload-extension, and Tor policy
are all re-checked at each hop.

### 2.7 Payload gate (legal, also an anonymity control)

`.zip/.7z/.rar/.tar/.gz/.sql/.csv/.dump/...` and oversize responses are refused
before storage. This is primarily the Tier-C boundary, but it also means MERIDIAN
never pulls a victim dump that would be both illegal and identifying.

### 2.8 Hardened Tor container

`infra/tor.Dockerfile` + `infra/torrc.hardened` produce a **client-only** Tor:

| Setting | Effect |
|---|---|
| `ClientOnly 1` | Cannot relay or exit traffic. |
| `SocksPolicy reject *` after RFC1918/loopback accepts | Only the compose network can use the proxy. |
| `SafeLogging 1` | Scrubs connection metadata from logs. |
| `AvoidDiskWrites 1` | Minimises on-disk state. |
| `ConnectionPadding` / `CircuitPadding` | Pads traffic against analysis. |
| `ControlPort 0` | No control socket to abuse. |
| `EnforceDistinctSubnets 1` | Entry/middle/exit in distinct /16s. |
| `ClientUseIPv6 0` | No IPv6 egress bypass. |
| `MaxMemInQueues 96 MB` | Fits the lite profile. |

The container itself runs `read_only`, with a `tmpfs` for `/tmp`, `cap_drop:
ALL` plus only `CHOWN/SETUID/SETGID` (needed to drop to the `tor` user), and
`no-new-privileges`. The SOCKS port is published on `127.0.0.1` **only**.

### 2.9 Local service exposure

Every published compose port is bound to `127.0.0.1` (Postgres 5433, Redis 6380,
Meilisearch 7701, Tor 9052, ArchiveBox 8100). `make anon-check` fails if any
mapping stops being loopback-bound.

### 2.10 UI leaks

- Remote fonts, analytics, CDN scripts, and third-party embeds are **forbidden**
  in the console. The UI is self-hosted and works offline.
- Leak-site `.onion` links are **not** `<a href>`. They are copy buttons plus an
  "open in isolated browser" action routed through the approved fetcher, so a
  click never launches a real browser directly to a hostile site.
- External links open only in Tor Browser, never an ordinary browser.

---

## 3. Operating modes

| `EGRESS_MODE` | `MERIDIAN_ALLOW_CLEARNET` | Behaviour |
|---|---|---|
| `tor` (default) | `0` | **Recommended.** Everything through Tor. |
| `tor` + `MERIDIAN_TOR_STRICT=1` | `0` | Onion-only; clearnet hosts refused entirely. |
| `direct` | `1` | Explicitly disabled anonymity. Only for a controlled, non-sensitive environment. |
| `direct` | `0` | **Refused.** Fails closed. |

Tier-B manifests work only in `tor` mode regardless of the flags.

---

## 4. Verification

```bash
make tor-up             # build + start hardened Tor (loopback SOCKS)
make anon-check         # full audit incl. Tor exit check
make anon-check-config  # static config audit, no network
```

`scripts/anon_check.py` asserts:

1. Hardened torrc directives (`ClientOnly`, `IsolateSOCKSAuth`, `SafeLogging`,
   `SocksPolicy reject *`, `EnforceDistinctSubnets`, padding, no control port).
2. Every compose port mapping starts with `127.0.0.1:`; Tor is read-only and
   drops capabilities.
3. `.env` is not group/world-readable and contains no `change-me` placeholders.
4. SDK resolves DNS remotely (`rdns=True`) and uses per-run SOCKS credentials.
5. Default egress is `tor`; `direct` is denied; cleartext clearnet HTTP and
   payload extensions are denied.
6. **Live:** fetches `https://check.torproject.org/api/ip` *through the adapter
   path* and asserts `IsTor: true`, printing the exit IP.

Run the full suite (boundary + policy + static anonymity) with `make test`.

### 4.1 Host-level egress allowlist (defence in depth)

Tor inside Docker is not the only path off the machine: a stray host process,
dependency, or operator typo can still reach the clearnet directly. The nftables
ruleset `infra/nftables/meridian-egress.nft` closes that gap for host-originated
traffic:

```bash
sudo make nft-apply     # load the allowlist (severs host clearnet egress)
sudo make nft-verify    # assert direct egress is blocked and Tor still works
sudo make nft-rollback  # remove the allowlist and restore networking
sudo make nft-install   # persist it across reboots (root systemd unit)
sudo make nft-uninstall # remove the boot-time unit and restore networking
```

**The ruleset must be installed, not just applied.** nftables state is not
persistent across a reboot; a manually applied allowlist is silently gone after
the next boot, and the host is back on the clearnet with no warning.
`sudo make nft-install` renders `infra/systemd-root/meridian-egress.service` into
`/etc/systemd/system/`, validates the ruleset, applies it, and enables it at boot
with `Before=docker.service` so containers never start while the host is
unprotected. `sudo systemctl status meridian-egress` shows the current state;
`sudo systemctl stop meridian-egress` is the visible emergency rollback.

It sets `output` policy to `drop` and permits only loopback, established/related,
Docker bridge traffic, and the Tor container's own needs. Two important
limitations, stated plainly:

- It filters the **`output` hook only**. Container traffic traverses `forward`,
  which is left to Docker and the adapter SDK. The SDK's Tor default is what
  protects container egress; nftables protects the *host*.
- Applying it severs host-originated internet by design. Pull images and install
  packages **before** applying, or use `make nft-rollback` to investigate.

The ruleset cannot be syntax-checked without root (`nft -c -f` needs netlink), so
`make nft-apply` is the first real validation. `make nft-verify` re-runs the Tor
exit check with the allowlist loaded and fails if direct egress leaks.

### 4.2 Scheduled verification and incident response

Anonymity silently regresses: a config edit, an image bump, a Tor upgrade. Do not
rely on running the audit only when you remember to.

- `meridian-anoncheck.timer` runs `make anon-check` on a schedule; install units
  with `make systemd-enable`.
- `make incident-check` is the fast, offline sweep after anything suspicious —
  git/`.env` hygiene, non-loopback listeners, containers, Tor, nftables, backups.
- On any `IsTor: false` or unexpected egress, stop adapters and follow
  `docs/runbooks/suspected-host-compromise.md`. A failed anonymity check is
  equivalent to a possible de-anonymisation event.

---

## 5. Residual risk (read this before relying on anonymity)

MERIDIAN reduces the attack surface dramatically; it cannot make you
unlinkable. The following remain true even with everything above configured
correctly:

1. **Traffic correlation.** An adversary who can observe your upstream and the
   exit (ISP + exit operator, or a global passive adversary) can correlate
   timings. Only high-latency, cover-traffic systems attempt to resist this.
2. **Malicious exits and HTTPS metadata.** HTTPS protects content from the
   exit, but the exit still sees the destination and SNI unless ECH is in use.
   Plaintext HTTP is refused for this reason; do not re-enable it casually.
3. **The source logs Tor exits.** A leak-site operator sees a Tor exit IP in
   their logs. Tor hides *who* you are, not *that* you visited. Repeated visits
   from the same exit can still be profiled; circuit isolation limits but does
   not eliminate this.
4. **Browser and content exploitation.** Opening a hostile page in a normal
   browser can de-anonymise you via JS, WebRTC, fonts, or exploits. Use Tor
   Browser with its default hardening, or the constrained fetcher only.
5. **Identity and behaviour.** Reusing a handle, email, PGP key, wallet,
   writing style, timezone, or contact string defeats network anonymity. The
   platform cannot fix an operational-security mistake.
6. **Downloaded artifact metadata.** Documents carry author names, GPS, and
   revision history. MERIDIAN strips query strings from logs, not EXIF from
   evidence; treat collected files as sensitive and handle them accordingly.
7. **Host compromise.** Root on the machine sees the database, the case files,
   and the environment. Disk encryption and a clean host are prerequisites, not
   options.
8. **Tor itself.** Blocking, reduced exits, or a compromised Tor build are
   outside MERIDIAN's control. Keep Tor updated; `make tools-check` reports the
   installed version.

### Practical rules

- Keep `EGRESS_MODE=tor`; never set `MERIDIAN_ALLOW_CLEARNET=1` on a machine
  that handles real cases.
- Use `MERIDIAN_TOR_STRICT=1` when a case only needs onion sources.
- Never put a real contact string, name, or handle in `.env`, notes, or adapter
  manifests.
- Open `.onion` links only via the approved fetcher or Tor Browser.
- Run `make anon-check` after any change to egress code, compose, or torrc.
- Assume a determined global adversary can still correlate. If that is in your
  threat model, MERIDIAN is not sufficient on its own.
