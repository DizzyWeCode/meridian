# Security Policy

MERIDIAN handles investigative case data, source identities, and evidence. It is a
local-first tool, but its threat model includes network observers, malicious targets,
compromised dependencies, and an operator who makes a mistake under pressure. This
document explains how to report a problem and which guarantees must never regress.

---

## 1. Supported versions

MERIDIAN is pre-1.0 and not yet tagged. Only the `master` branch is supported.
Security fixes are applied there; there are no maintenance branches or backports.

Include the commit hash from `git rev-parse HEAD` in every report. A report against
an unknown or modified tree cannot be reproduced reliably.

---

## 2. Reporting a vulnerability

**Do not open a public issue with exploit details, case data, or a working payload.**

Use GitHub's private vulnerability reporting for this repository
(**Security → Report a vulnerability → Advisories**). If private reporting is not
available in your environment, contact the maintainer through the private channel
already used for the engagement and state that you have a security report.

Please include:

- affected commit and component (adapter, API, policy, SQL, ops script);
- a minimal reproduction or test case;
- the security property you believe is broken, and why it matters;
- whether the issue is already public or known to a third party;
- any suggested fix, if you have one.

Do **not** attach real victim data, credentials, CSAM, or unredacted evidence. Use
synthetic values or the fixtures already in the repository. If a real secret is
involved, rotate it first and describe it rather than pasting it.

### Response targets

This is a small, part-time project. These are targets, not contractual SLAs:

| Stage | Target |
|---|---|
| Acknowledge receipt | 3 business days |
| Initial triage and severity | 10 business days |
| Fix or documented mitigation for critical/high | as soon as practical, coordinated with the reporter |
| Public advisory | after a fix is available, or by mutual agreement |

We will credit reporters who want credit and will coordinate disclosure timing. We
will not take legal action against good-faith research that follows this policy and
does not access, retain, or publish third-party data.

---

## 3. Scope

### In scope

- MERIDIAN code: `packages/`, `scripts/`, `sql/`, `policy/`, `infra/`, `Makefile`.
- Bypass of the taint boundary, payload gate, egress guard, or approval gate.
- De-anonymization caused by MERIDIAN behavior (DNS leak, direct egress, clearnet
  fallback, fingerprintable client, proxy credential reuse).
- Authentication or authorization flaws in the API, including the internal-token
  boundary and workspace scoping once the console lands.
- Command injection, path traversal, unsafe deserialization, or SSRF in adapters.
- Secret leakage in logs, error messages, fixtures, or committed files.
- Supply-chain issues in code we ship, as opposed to upstream tools we wrap.

### Out of scope

- Vulnerabilities in upstream tools (Tor, Postgres, Meilisearch, OPA, ArchiveBox,
  subfinder, httpx, exiftool, ripgrep, sherlock, holehe, and similar). Report those
  upstream; if MERIDIAN's integration makes the impact worse, tell us as well.
- Attacks that require root, physical access, or an already-compromised host. Host
  compromise is handled by the incident runbook, not as a product vulnerability.
- Denial of service against a local, loopback-bound development stack.
- Missing hardening headers or best-practice findings with no demonstrated impact.
- Social engineering of maintainers or users.
- Reports that require accessing data you are not authorized to access.

The API binds to `127.0.0.1` and is not a public service. A report that depends on
exposing it to the internet should explain the deployment assumption that makes that
exposure realistic.

---

## 4. Threat model in brief

The full model, including residual risk, is in
[`docs/05-anonymity.md`](docs/05-anonymity.md).

**Assets**

- case data and investigative notes;
- evidence in the content-addressed store;
- source identities, credentials, and Tor circuits;
- the integrity of the provenance ledger;
- the operator's host and local network.

**Adversaries**

- a network observer or target website trying to identify the investigator;
- a malicious or compromised upstream dependency;
- a local attacker or stolen device;
- an operator error that stores prohibited content or leaks a secret;
- a future multi-user deployment with an over-privileged role.

**What MERIDIAN tries to guarantee**

- every network path exits through Tor by default and fails closed;
- DNS resolves at the exit, not locally;
- each run uses isolated SOCKS credentials and a distinct circuit;
- payload content is never fetched; a tool's own reports are stored only under a taint label;
- the taint vocabulary is closed: only A, B, and C exist, and all three are stored;
- every stored fact carries provenance and a taint label;
- secrets stay out of git, logs, and fixtures.

**What MERIDIAN cannot guarantee**

- anonymity against a global traffic-correlation adversary;
- safety of a compromised host or browser;
- correctness of upstream data;
- that an operator follows the law or the runbook;
- that a determined user with database credentials cannot bypass application logic.

---

## 5. Invariants that must never regress

A change that weakens any of these is a security bug, even if all tests pass.

| Invariant | Enforced in |
|---|---|
| The taint vocabulary is closed: only A/B/C are storable | SQL `CHECK (taint IN ('A','B','C'))` on `evidence` and `observation`; OPA `taint_not_storable`; `ObservationEnvelope` and `Context.emit()` raise on unknown taints |
| An adapter cannot exceed its taint ceiling | OPA `adapter_exceeds_taint_ceiling`; `Context.emit()` compares `manifest.taint_max` |
| Payload extensions are refused | OPA `payload_extension_forbidden`; `Context._guard()` rejects payload suffixes before the request |
| Payload content-types and oversize responses are refused | `Context.request()` checks `Content-Type` and response size |
| Egress goes through Tor by default | `Context` defaults to `EGRESS_MODE=tor`; `direct` raises unless `MERIDIAN_ALLOW_CLEARNET=1` |
| DNS resolves at the exit | `Context` configures `rdns=True`; `make anon-check` verifies `IsTor: true` |
| Per-run circuit isolation | random SOCKS credentials feed Tor's `IsolateSOCKSAuth` |
| Cleartext clearnet HTTP is refused | `Context._guard()` rejects clearnet `http://`; onion HTTP remains allowed |
| Redirects are re-validated | guarded redirect handler re-runs `_guard()` on every hop |
| The client is not fingerprintable | fixed generic UA, no product string, query strings redacted from logs |
| Secrets never enter git or logs | `.gitignore`, fixture review, log redaction; `.env` is `0600` |
| The API is loopback-only | systemd unit and compose publish `127.0.0.1` only |
| Mutations require the internal token when configured | `require_internal` on all write routes |
| Approval is required before Tier B fetches | OPA `tier_b_requires_approval`, `tier_b_requires_tor`, `tier_b_onion_only` |

If you find a path around one of these, treat it as a security report even if the
practical impact looks small.

---

## 6. Handling secrets and sensitive data

- `.env` is created with `chmod 600` and is never committed. Rotate
  `POSTGRES_PASSWORD`, `MERIDIAN_SECRET`, and `MERIDIAN_INTERNAL_TOKEN` if exposure
  is suspected.
- The restic backup password lives outside the repository
  (`~/.config/meridian/restic-password`, mode `0600`). Losing it loses every
  snapshot; leaking it compromises every snapshot.
- Never put credentials, cookies, API keys, or victim PII in fixtures, test names,
  screenshots, issues, or commit messages.
- Adapter logs record metadata and decisions, not response bodies or query strings.
  If you add logging, preserve that property.
- If a secret was committed, rotate it first, then remove it from history with the
  team's agreed procedure. Deleting the file in a new commit is not enough.

---

## 7. Prohibited content

If you encounter CSAM or clearly illegal material:

1. Stop. Do not download, copy, open, or further inspect it.
2. Record only that the URL or claim existed, with the minimum metadata needed.
3. Follow the governance and reporting procedure in
   [`docs/04-delivery-plan.md`](docs/04-delivery-plan.md).
4. Do not include the material in a security report, fixture, or reproduction case.

This rule overrides every other instruction in this repository.
