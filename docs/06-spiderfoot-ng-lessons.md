# 06 — spiderfoot-ng: what to adopt, what to refuse

**Status:** design note. Registered as `planned`, Tier B, in
`packages/adapters/registry.yaml`; no adapter code is implemented yet.
**Reviewed:** `sammothxc/spiderfoot-ng` at `master`, December 2026. MIT.
Primary sources read: `README.md`, `sf.py`, `sflib.py`, `sfwebui.py`,
`spiderfoot/plugin.py`, `spiderfoot/event.py`, `spiderfoot/correlation.py`,
`correlations/README.md`, `correlations/template.yaml`, `modules/sfp_dnsresolve.py`,
`modules/sfp__stor_stdout.py`, `modules/sfp_haveibeenpwned.py`.

---

## 0. Verdict

**Adopt SpiderFoot as a governed service adapter. Do not fork it, vendor its
modules, or import its runtime model.**

Two ideas are worth borrowing at the design level:

1. **A producer/consumer module contract.** Modules declare what they watch and
   what they produce; the engine wires the graph. This is the cleanest part of
   SpiderFoot and maps directly onto MERIDIAN's adapter registry.
2. **Declarative correlation packs.** Rules are YAML: collect, aggregate,
   analyse, headline. The separation of *matching* from *presentation* is right,
   and the file format is small enough to read in review.

Everything else — the event hash, the confidence/risk numbers, the SQLite
runtime, the optional-auth web UI, and especially the egress model — fails
MERIDIAN's bar and must be replaced by the adapter boundary, not trusted.

This does **not** consume any of the seven from-scratch artifacts. The adapter is
ordinary `Glue`; the event mapper is part of the canonical normalizer; the
correlation lesson is a schema question, not a new engine.

---

## 1. What it gets right

| Mechanism | How it works | Lesson for MERIDIAN |
|---|---|---|
| **Module contract** | `SpiderFootPlugin.watchedEvents()` / `producedEvents()` / `handleEvent()`; `notifyListeners()` chains output to interested modules; listeners are priority-sorted. | Add optional `consumes` / `produces` capability sets to `Manifest`. The orchestrator can then select modules by capability instead of hard-coding every module in a play. |
| **Capability metadata** | Each module declares `meta.useCases` (`Footprint`, `Investigate`, `Passive`) and `meta.categories` (`DNS`, `Social`, …). | Registry rows already carry `tier`, `kind`, `disposition`. Add `capabilities` so the UI can explain *why* a tool is eligible for a play. |
| **Event graph** | Every event points at its parent (`sourceEvent`, `sourceEventHash`), so a finding can be walked back to the seed. | The intent is right. The implementation is not reproducible (§2.1), so MERIDIAN must rebuild lineage rather than copy the hash. |
| **Declarative analysis** | YAML rules use `collections` (match events) → `aggregation.field` (bucket) → `analysis` (`threshold`, `outlier`, `first_collection_only`, `match_all_to_first_collection`) → `headline` template. | Keep watch rules as data. Do not bury detection logic in Python. |
| **Broad, shallow coverage** | 200+ modules, including wrappers for Nmap, Nuclei, WhatWeb, dnstwist, TruffleHog, and Tor search engines. | Breadth is the reason to Adopt. MERIDIAN should not rebuild these collectors; it should govern their output. |
| **Export surfaces** | CLI `-o json`, `-o csv`, `-o tab`; web UI; SQLite tables (`tbl_scan_results`, `tbl_scan_correlation_results`). | A JSON stream is enough for the adapter. Do not couple to the web UI or the correlation tables. |

### 1.1 The module contract, concretely

```python
class sfp_example(SpiderFootPlugin):
    def watchedEvents(self):   return ["DOMAIN_NAME", "INTERNET_NAME"]
    def producedEvents(self):  return ["IP_ADDRESS", "EMAILADDR"]
    def handleEvent(self, event): ...
```

The engine only invokes `handleEvent` for declared inputs, and only downstream
modules that declared the emitted type receive it. That is a capability graph,
not a fixed pipeline.

**MERIDIAN translation:** a play step should say `capability: dns.resolve`, not
`adapter: spiderfoot`. The registry resolves capability → adapter(s), checks
taint and policy, and records which implementation ran. This keeps plays stable
when a tool is swapped.

### 1.2 The correlation rule shape

The useful skeleton, stripped of SpiderFoot-specific field names:

```yaml
id: open_port_version
version: 1
meta:   { name: ..., description: ..., risk: INFO }
collections:
  - collect:
      - { method: exact, field: type, value: TCP_PORT_OPEN_BANNER }
      - { method: regex, field: data, value: ".*[0-9]\\.[0-9].*" }
aggregation: { field: data }
analysis:    { method: threshold, minimum: 2 }
headline: "Software version revealed on open port: {data}"
```

The four analysis methods SpiderFoot implements are:

| Method | Semantics | SQL analogue |
|---|---|---|
| `threshold` | keep buckets with at least N events | `GROUP BY … HAVING count(*) >= N` |
| `outlier` | keep buckets outside a percentage band | `HAVING count(*) <= noisy_percent` (weak; see §6.3) |
| `first_collection_only` | restrict to events from the first collection | `WHERE collection_rank = 1` |
| `match_all_to_first_collection` | keep first-collection events present in every other collection | repeated `INTERSECT` / `EXISTS` |

That is a small, comprehensible set. It is also the entire analysis vocabulary —
there are no temporal windows, no absence rules, and no cross-scan state.

---

## 2. Where it fails MERIDIAN's bar

### 2.1 The event hash is not a content hash

`SpiderFootEvent.hash` is:

```python
digestStr = self.__id.encode('raw_unicode_escape')
# __id = f"{eventType}{generated}{module}{random.SystemRandom().randint(0, 99999999)}"
return hashlib.sha256(digestStr).hexdigest()
```

It includes wall-clock time and a random integer. Consequences:

- the same observation from two scans has a different hash;
- re-running a scan cannot dedupe against the first;
- the hash proves nothing about the bytes that produced the event;
- `sourceEventHash` gives a parent pointer, but the parent is equally unstable.

**MERIDIAN must compute its own `source_hash`** over the normalized value plus
stable source identity, exactly as `packages/adapters/base.py:stable_hash` does.
The SpiderFoot hash may be retained as an opaque `upstream_id` for debugging,
never as a dedupe key.

### 2.2 No provenance, no taint, no legal basis

There is no field for the URI fetched, the HTTP status, the retrieval time, the
transform applied, or the legal basis under which collection occurred. There is
also no notion of taint at all. A module can return `LEAKSITE_CONTENT` or breach
material with the same standing as a DNS record.

MERIDIAN's envelope is the opposite: `source_uri`, `source_hash`, `taint`
(`A`/`B`/`C` — the vocabulary is closed), `case_id`, `collected_at`, 256 KB
payload cap, CAS for bytes. The adapter must be a **lossy, policy-filtered
projector** from SpiderFoot events into that envelope — not a pass-through.

### 2.3 Egress is optional, and DNS bypasses it entirely

This is the most important operational finding.

- SOCKS is configured globally (`_socks1type`, `_socks2addr`, `_socks3port`) but
  is **optional**; modules with their own clients can go direct.
- `sflib.isHostInProxyBypassList()` deliberately **bypasses the proxy for
  RFC1918 addresses, localhost, and local hostnames**. A DNS answer that points
  inward becomes a direct connection.
- `resolveHost()` uses `socket.gethostbyname_ex()`; `sflib` imports
  `dns.resolver` and can override the system resolver. Neither path traverses a
  SOCKS5 proxy. **DNS leaks by design.**
- Modules wrap external binaries (Nmap, Nuclei, …) whose traffic is outside
  SpiderFoot's control.

**Therefore:** do not rely on SpiderFoot's proxy settings as the anonymity
boundary. Run it in a network namespace whose only reachable destinations are
the Tor SOCKS port and a Tor DNSPort, with a default-drop firewall and no host
resolver. Verify with a canary hostname and a packet capture before trusting a
single scan. This is a runbook item, not an adapter option.

### 2.4 The runtime is a monolith

- SQLite is the scan store; the web UI and scanner share it; writes are
  single-writer.
- The web UI password is optional (`--pass` / `SPIDERFOOT_PASSWORD`). There is
  no RBAC, no per-case authorization, no hash-chained audit log.
- Scans are in-process threads; there is no durable queue, no idempotency key,
  no resumable step.
- Raw HTTP bodies and `RAW_DATA` events can be large and are retained in the
  scan DB.

MERIDIAN already owns the durable parts (Postgres, orchestrator, OPA, audit).
SpiderFoot must be reduced to: **one ephemeral scan process, one JSON stream,
one CAS artifact, then discard the process and its DB.**

### 2.5 Scores are uncalibrated

`confidence`, `visibility`, and `risk` are integers 0–100 set by module authors,
mostly defaulting to 100/100/0. They are not probabilities and are not comparable
across modules. Do not map them to MERIDIAN confidence bands. Keep the raw
numbers in `payload.upstream` for transparency, and assign MERIDIAN confidence
from the source class and corroboration count.

### 2.6 The event taxonomy is flat and overlapping

Hundreds of flat types (`INTERNET_NAME`, `DOMAIN_NAME`, `SIMILARDOMAIN`,
`AFFILIATE_INTERNET_NAME`, …) encode both *what the thing is* and *how it was
found*. MERIDIAN's entity types and predicates are deliberately small and
closed. Map into the canonical model; do not import the type list.

---

## 3. Disposition against the seven-artifact budget

| From-scratch artifact | Impact of this review | Net new code |
|---|---|---|
| Tool contract + registry | Add optional `consumes` / `produces` / `denied_events` to `Manifest`. | Small extension, not a new artifact |
| Canonical schema + normalizer | Add a SpiderFoot event → payload/entity mapper. | Mapper module + fixtures |
| Provenance & taint ledger | Reuse as-is; adapter supplies stable hashes and batch lineage. | None |
| ER policy + human queue | No change. SpiderFoot names are candidates, never merges. | None |
| OPA bundle | Add a module-allowlist / tier rule for service adapters. | One policy rule |
| Orchestrator / plays | One `service` adapter; one play step pattern. | Adapter |
| Console | No change; “spiderfoot” appears as a tool/run source. | None |

**Conclusion:** the review adds glue, not scope. If adopting SpiderFoot starts
to require a fork, stop — the disposition is wrong.

---

## 4. Concrete adapter design

### 4.1 Manifest

```python
Manifest(
    name="spiderfoot",
    version="1.0.0",
    kind="service",
    taint_max="B",            # B only when the approved module set touches Tier B
    description="Governed SpiderFoot scan; projects selected events into envelopes",
    source="https://github.com/sammothxc/spiderfoot-ng",
    license="MIT",
    hosts=(),                 # adapter itself makes no HTTP calls
    requires=("spiderfoot",), # or a pinned container image
    max_bytes=8 * 1024 * 1024,
    params={
        "module_allowlist": [...],   # explicit, tier-scoped
        "event_denylist": [...],     # raw-payload / high-risk types, see §7
        "max_threads": 4,
        "scan_timeout_s": 900,
    },
)
```

`hosts=()` means “any host” in the current SDK. For a service adapter that
delegates fetching, that is misleading. Either interpret `kind="service"` as
“hosts are enforced by the jail, not by this manifest” and document it, or add a
`network_boundary` field. Do not leave the reader thinking the allowlist applies.

### 4.2 Invocation

```text
spiderfoot -s <target> -m <comma-separated allowlist> -o json \
           -max-threads 4 -q
```

- **Never** `-u all`. The approved module list is tier-scoped and reviewed.
- No `-l`: the web UI is not started. There is no reason to expose it.
- Run with a hard timeout and a memory cap. 200+ modules are not free.
- Use a fresh scan directory and a fresh SQLite DB per run. Delete both after
  the JSON is ingested and the raw stream is hashed into CAS.

### 4.3 Parsing

`-o json` does **not** emit a JSON array. `sfp__stor_stdout` prints one object
per event separated by `,\n`, with no enclosing `[ ]` and no trailing newline
guarantee. `asDict()` yields only:

```json
{"generated": 1760000000, "type": "EMAILADDR",
 "data": "a@example.org", "module": "sfp_hunter", "source": "example.org"}
```

There is no `confidence`, `risk`, `hash`, or `sourceEventHash` in this stream.
Options:

1. **Stream reconstruction (preferred):** split on `,\n` / parse incrementally,
   drop malformed records, record counts. Cheap and version-tolerant.
2. **DB enrichment (optional):** after the scan, read the ephemeral SQLite
   `tbl_scan_results` for `hash`, `source_event_hash`, and the score columns.
   Pin this to a schema version and fail soft. It improves lineage but couples
   the adapter to internals; do not make it the only path.

### 4.4 Event → canonical mapping

| SpiderFoot event | Entity / key | Predicate | Notes |
|---|---|---|---|
| `DOMAIN_NAME`, `INTERNET_NAME`, `SIMILARDOMAIN` | `domain` | `registered` / `mentioned_in` | normalizer lowercases, strips trailing dot, IDNA |
| `IP_ADDRESS`, `IPV6_ADDRESS` | `ip` | `resolves_to` | pair with the parent name when known |
| `EMAILADDR`, `EMAILADDR_GENERIC` | `email` | `contact_of` / `mentioned_in` | generic addresses are not people |
| `PHONE_NUMBER` | `phone` | `contact_of` | E.164 normalization |
| `HUMAN_NAME` | `person` | `mentioned_in` | candidate only; never auto-merge |
| `USERNAME`, `TWITTER_HANDLE`, `LINKEDIN_ACCOUNT`, `ACCOUNT_EXTERNAL_KNOWN` | `social_account` | `same_as` candidate | platform-qualified key |
| `BITCOIN_ADDRESS`, `ETHEREUM_ADDRESS` | `wallet` | `uses_wallet` | validate checksum where possible |
| `URL`, `LINKED_URL_INTERNAL` | `document` / `other` | `mentioned_in` | strip tracking params; keep host |
| `EMAILADDR_COMPROMISED`, `PHONE_NUMBER_COMPROMISED` | `email` / `phone` | `mentioned_in` | catalog evidence only; no credentials |
| `LEAKSITE_URL` | `other` | `mentioned_in` | metadata; fetch is a separate Tier B step |
| `VULNERABILITY_*`, `TCP_PORT_OPEN*` | `other` | `mentioned_in` | retain as technical findings, not entities |
| **`LEAKSITE_CONTENT`, `LEAKED_CREDENTIALS`, `PASSWORD_COMPROMISED`, `CREDIT_CARD_NUMBER`, `SSN`** | **deny** | — | Adapter-level policy, not a schema rule: the schema stores `taint='C'`, but a scan run must not become a bulk-PII importer. Drop before envelope construction and count the drop; record the *finding* (count, source, type) instead. |

The denylist is not exhaustive; it is the minimum. Freeze the installed event
type list at adapter build time, review every type that can contain payloads, and
add a contract test that a `LEAKSITE_CONTENT` fixture is dropped by the adapter's
denylist (the schema itself would accept it under `taint='C'`).

### 4.5 Envelope construction

```python
payload = {
    "kind": kind,
    "value": normalized_value,
    "upstream": {
        "tool": "spiderfoot",
        "scan_id": scan_id,
        "event_type": sf_type,
        "module": sf_module,
        "generated": sf_generated,
        "confidence_raw": conf,   # optional, DB-enriched only
        "risk_raw": risk,
        "source_event": parent_value_truncated,
    },
}

source_hash = stable_hash({
    "adapter": "spiderfoot",
    "target": canonical_target,
    "event_type": sf_type,
    "value": normalized_value,
})
source_uri = f"spiderfoot://{scan_id}/{sf_module}/{short_hash}"
```

Deliberate choices:

- **Exclude `module` from `source_hash`.** The same email found by Hunter and by
  HIBP is one observation with two `observed_by` values, not two rows.
- **Include `target`.** A scan of `example.org` and a scan of `example.net` are
  different collection acts even if they surface the same shared datum.
- **Exclude timestamps.** Idempotent re-runs must dedupe.
- **Batch lineage, honestly labelled.** Per-event parent pointers from the JSON
  stream are approximate (parent is a string value, not a hash). Keep the whole
  scan stream as one CAS artifact and record `payload.upstream.scan_id`. Do not
  claim per-event lineage the data cannot support.

### 4.6 Policy and orchestration

Before the process starts, OPA evaluates:

```rego
allow {
  input.action == "adapter.run"
  input.adapter.kind == "service"
  input.adapter.name == "spiderfoot"
  input.run.taint_max == "A"
  input.module_set == data.spiderfoot.tier_a_modules
}
```

plus the existing case/legal-basis checks. After mapping, the envelope validator
re-checks taint, payload size, and the denylist. A run report records:

- modules requested and modules that actually ran;
- event counts by type;
- dropped events by reason (`denied_type`, `oversize`, `unmappable`);
- duration, bytes fetched, process exit status.

A scan that fetched nothing is `on_empty: continue`, not a failure. A scan that
was blocked by policy is `blocked`, not `error`.

---

## 5. What not to import

1. **Do not fork.** MIT permits it; maintenance does not. The fork would inherit
   the SQLite runtime, the event hash, and the egress model, and we would spend
   the next year patching them.
2. **Do not vendor modules into `packages/adapters/`.** They assume
   `SpiderFootPlugin`, global `sf`, and the scan DB. Wrapping the service is
   cheaper and keeps the trust boundary visible.
3. **Do not write to SpiderFoot's DB from MERIDIAN, or read it as a system of
   record.** One-way projection only.
4. **Do not expose the web UI.** Loopback-only if it must exist at all; no
   default credentials, no shared admin.
5. **Do not treat correlation output as a finding.** It is a lead. Re-derive it
   against MERIDIAN observations so the alert has local provenance and can be
   reproduced.
6. **Do not carry `confidence`/`risk` into ranking.** Use source class,
   corroboration, and recency; keep raw scores as metadata.

---

## 6. Correlation lessons for `watch_rule`

### 6.1 Keep the runtime contract small

`watch_rule.predicate` is already JSON:

```json
{"all":[{"field":"victim_country","op":"eq","value":"GB"},
        {"field":"victim_sector","op":"in","value":["legal","finance"]}]}
```

That is sufficient for per-claim alerts and is policy-checkable. SpiderFoot's
DSL is broader, but most of its 37 rules are per-scan heuristics, not cross-case
detection. Do not replace the predicate with a general DSL yet.

### 6.2 Add cross-record rules only when a real play needs them

If Phase 6 produces a requirement like “same wallet seen across two groups
within 30 days”, add a `correlation_rule` table or a `plays/correlations/*.yaml`
pack that **compiles** to SQL. Do not invent an interpreter.

Minimum additions that would make the format safe:

- structured negation (`{"not": {...}}`) instead of SpiderFoot's `"not "` string
  prefix, which is order-dependent and easy to misread;
- explicit `window` (`first_seen`, `last_seen`) rather than “the current scan”;
- explicit `group_by` and `having` with a named denominator;
- `absent` (left-join / `NOT EXISTS`) as a first-class operator;
- every alert carries the observation IDs that satisfied it;
- a dry-run/explain mode that prints the compiled SQL and the matched rows;
- a cost guard (max rows scanned, max groups) because the rules run on every
  scheduled tick.

### 6.3 Do not copy the `outlier` heuristic

SpiderFoot's outlier analysis compares buckets within one scan. MERIDIAN's
baseline is the workspace over time, not a single collection act. A scan-local
outlier is usually an artifact of which modules ran, not a property of the
target. If outlier detection ships, define the baseline window and the minimum
sample size, and label the alert as statistical, not factual.

### 6.4 Rule governance

SpiderFoot loads every YAML at startup and aborts on a syntax error. MERIDIAN
should instead:

- validate rules on write and on load, with a schema version;
- keep rules disabled by default when they require a tier or source that is not
  configured;
- record rule version in the alert so historical alerts remain explainable;
- never let a rule change retroactively rewrite an alert body.

---

## 7. Integration checklist

- [x] Register as `planned`, Tier B, in `packages/adapters/registry.yaml`
      (`enabled = false` until the contract tests pass).
- [ ] Pin the container image by digest or the package by version; record it in
      the run and in `tool.version`.
- [ ] Network namespace: default-drop, Tor SOCKS + DNSPort only, no host DNS.
      Canary test proves direct egress is impossible.
- [ ] Fresh scan dir and SQLite per run; delete after ingest, retain only the
      hashed JSON stream in CAS.
- [ ] Explicit module allowlist per tier; `-u all` is forbidden.
- [ ] `-o json`, streaming parser, per-record size cap, malformed-record count.
- [ ] Denylist enforced before envelope construction; drops counted and visible.
- [ ] Stable `source_hash`; re-run produces zero new observations.
- [ ] OPA gate before run and envelope validation after mapping.
- [ ] Timeout, memory cap, thread cap, and a hard kill path.
- [ ] Contract fixtures: normal event, duplicate across modules, oversized
      payload, `LEAKSITE_CONTENT` denial, malformed JSON, empty scan.
- [ ] Runbook entry: what to do when a module bypasses the jail or a scan hangs.

---

## 8. Suggested backlog order

1. **Manifest extension** — `consumes` / `produces` / `denied_events`. Small,
   useful for every future service adapter.
2. **`spiderfoot` adapter (Tier A only)** — CLI, allowlist, denylist, streaming
   parser, fixtures. Do not start with Tor/dark-web modules.
3. **Egress jail runbook + test** — before any Tier B module is enabled.
4. **Tier B module set + approval path** — only after the jail is proven.
5. **Correlation pack compiler** — only if a Phase 6 play cannot be expressed as
   a `watch_rule` predicate.

The ordering is deliberate: the adapter is easy; the anonymity boundary is the
part that must be right before the tool is allowed to touch a target.

---

## 9. One-paragraph summary

SpiderFoot's contribution to MERIDIAN is **breadth plus a declarative shape**:
many collectors behind a producer/consumer contract, and analysis expressed as
data rather than code. Its contribution is *not* its runtime. The event hash is
random, the scores are uncalibrated, the proxy is optional, DNS bypasses it, the
web UI is optionally authenticated, and the store is a single-writer SQLite file.
Adopt it as an ephemeral, network-jailed service; project a reviewed subset of
its events into MERIDIAN envelopes with our own stable hashes and taint; borrow
the collect → aggregate → analyse → headline pattern for watch rules, but keep
the runtime contract small and the baseline workspace-wide. That captures the
lessons without importing the liabilities.
