# 01 — Architecture

This document defines the fabric: the layers, the contracts that cross them, and the
rules that make the whole thing trustworthy. If a component cannot be described as one
of these layers, it doesn't belong in MERIDIAN.

---

## 1. Layers

```
┌──────────────────────────────────────────────────────────────────────────┐
│ L5  CONSOLE          Next.js app. Rendering only. No business logic.     │
├──────────────────────────────────────────────────────────────────────────┤
│ L4  API              FastAPI. AuthN/Z, case scoping, SSE, BFF for UI.    │
├──────────────────────────────────────────────────────────────────────────┤
│ L3  DOMAIN           Cases, entities, edges, ER, plays, approvals.       │
│                      Pure Python, no I/O. Fully unit-testable.           │
├──────────────────────────────────────────────────────────────────────────┤
│ L2  FABRIC           Adapter registry · orchestrator · egress governor   │
│                      · policy gate · evidence store · search router.     │
├──────────────────────────────────────────────────────────────────────────┤
│ L1  ADAPTERS         Wrap/glue to external tools. Emit Observations.     │
├──────────────────────────────────────────────────────────────────────────┤
│ L0  SUBSTRATE        Postgres · filesystem CAS · Meilisearch · OPA · Tor │
└──────────────────────────────────────────────────────────────────────────┘
```

**Dependency rule:** L(n) may call L(n-1). Never upward. L1 adapters never touch the
database directly; they yield observations to the fabric. L3 domain code never performs
network I/O. This is what makes adapters replaceable and the domain testable.

---

## 2. The Observation envelope (the one contract everything speaks)

Every adapter, regardless of whether it wraps a CLI, an HTTP API, or a library, emits
the same object. This is the single most important design decision in the system.

```jsonc
{
  "schema": "meridian.observation/1",
  "id": "obs_01J9Z8K4...",              // ULID, assigned by fabric
  "case_id": "case_01J9...",             // nullable for global monitoring
  "adapter": "ransomware_live",
  "adapter_version": "1.2.0",
  "tool": { "name": "ransomware.live", "kind": "api", "license": "public-data" },

  "source": {
    "uri": "https://api.ransomware.live/recentvictims",
    "query": null,
    "retrieved_at": "2026-12-09T10:14:03Z",
    "http_status": 200,
    "response_hash": "sha256:9f2c...",   // hash of raw bytes, always
    "raw_ref": "cas:sha256:9f2c..."      // optional pointer into evidence CAS
  },

  "observed_at": "2026-12-09T00:00:00Z", // when the fact was true (bitemporal)
  "recorded_at": "2026-12-09T10:14:03Z", // when we learned it

  "taint": "A",                          // A | B | C  (all three storable)
  "confidence": 0.9,                     // 0..1, adapter-declared + policy-adjusted
  "legal_basis": "public_api_tos",       // controlled vocabulary, see §9

  "entities": [                          // what the fact is about
    { "type": "ransomware_group", "key": "lockbit3", "role": "claimant" },
    { "type": "organization", "key": "acme.example", "role": "victim" }
  ],

  "claims": [                            // normalized, typed facts
    { "predicate": "claimed_victim", "subject": 0, "object": 1,
      "valid_from": "2026-12-08", "value": null },
    { "predicate": "victim_sector", "subject": 1, "object": null,
      "value": "Manufacturing" }
  ],

  "payload": { /* adapter-specific normalized JSON, small */ },
  "notes": null
}
```

Rules:

- `id`, `recorded_at` are assigned by the fabric, not the adapter.
- `response_hash` is mandatory for any network-derived observation. If you can't hash it, you can't cite it.
- `payload` is capped at 256 KB. Big artifacts go to the evidence CAS and are referenced.
- `taint` is validated against the adapter's declared maximum taint. An adapter may
  never emit *more* permissive than its manifest allows. A taint outside `A|B|C` is
  rejected outright; `C` is storable but only at a `taint_max: C` ceiling.
- `entities[].key` is a *raw* key. Canonicalization happens in the fabric, not the adapter.

### Why this shape

It gives us, in one object: provenance (source + hashes), time (both kinds), legality
(taint + basis), trust (confidence), structure (entities + claims), and raw material
(payload). Every downstream feature — graph, timeline, report, export, sharing — is a
projection of this table. Nothing else needs its own notion of "a fact".

---

## 3. Canonical entity model

Entities are stable, typed, deduplicated nodes. The model is deliberately small and
extensible via `attrs`.

| Type | Canonical key scheme | Examples | Merge policy |
|---|---|---|---|
| `person` | `person:<normalized name>` + DOB/identifiers | "John A. Smith" | probabilistic, human-confirmed |
| `organization` | `org:<normalized legal name>` | "Acme Holdings Ltd" | probabilistic |
| `domain` | `domain:<registrable>` | `acme.example` | deterministic |
| `email` | `email:<lowercased>` | `jsmith@acme.example` | deterministic |
| `phone` | `phone:<E.164>` | `+14155550123` | deterministic |
| `username` | `username:<platform>/<handle>` | `github/torvalds` | deterministic per platform |
| `ip` | `ip:<addr>` | `203.0.113.7` | deterministic |
| `wallet` | `wallet:<chain>/<addr>` | `btc/bc1q...` | deterministic |
| `onion` | `onion:<v3host>` | `lockbit...onion` | deterministic |
| `document` | `doc:<sha256>` | evidence-backed | deterministic |
| `location` | `geo:<lat>,<lon>` or `place:<geonames id>` | | deterministic / resolved |
| `ransomware_group` | `rgroup:<slug>` | `lockbit3` | alias table |
| `victim_claim` | `claim:<group>/<victim-slug>/<date>` | | deterministic |
| `account` | `acct:<provider>/<id>` | | deterministic |
| `crypto_tx` | `tx:<chain>/<hash>` | | deterministic |
| `image` | `img:<phash>` | perceptual hash | deterministic + human confirm |

**Deterministic keys** are unique-indexed: two observations with the same key are the
same entity, full stop. **Probabilistic types** (person, organization) use candidate
generation + scoring + a human confirmation queue. Never auto-merge a person.

`entity_key` table:

```sql
entity_key(entity_id, scheme, value_norm, confidence, first_seen, last_seen)
UNIQUE (scheme, value_norm)   -- one key belongs to exactly one entity
```

Aliases (e.g. ransomware group rename) are `entity_alias(entity_id, alias_norm, source)`.
Merges are recorded in `entity_merge` (from_id, into_id, reason, actor, decided_at) and
the losing entity is soft-deleted, never hard-deleted. This is how you un-merge a bad
decision later.

---

## 4. Edges and bitemporality

Edges are claims about relationships, not facts in a vacuum:

```sql
edge(
  id, src_entity, dst_entity, predicate,
  confidence, observation_id,
  valid_from, valid_to,      -- when the relationship was true
  recorded_at,               -- when we learned it
  attrs jsonb
)
```

- `predicate` is a controlled vocabulary: `owns`, `registered`, `resolves_to`,
  `employed_by`, `member_of`, `claimed_victim`, `uses_wallet`, `mirrors`, `contact_of`,
  `mentioned_in`, `same_as`.
- Superseding an edge does **not** delete it. It sets `valid_to`. The graph view shows
  current state; the timeline view shows history. This is what "bitemporal" buys you:
  you can answer "what did we believe on 3 Nov, and what do we believe now".
- `observed_at` on the observation drives `valid_from` when the adapter knows the true
  date; otherwise `valid_from = recorded_at` and confidence is docked.

---

## 5. Provenance and the evidence store

### Content-addressed storage (CAS)

Mirrors ARTEX `evidence/store.go`, which is the right pattern:

```
cas/ab/cd/abcdef...        # sharded by first 4 hex chars
```

- Path = `sha256` of bytes. Write is atomic: temp file → fsync → rename.
- Verification on read: recompute hash, compare length. Corrupt file = hard error, never silent.
- Every evidence row records: `sha256`, `bytes`, `mime`, `storage_path`, `taint`,
  `case_id`, `source_uri`, `acquired_at`, `acquired_by`, `custody jsonb` (append-only
  list of transfers).
- Evidence is **immutable**. Derived artifacts (thumbnails, extracted text, OCR) are
  separate rows with `derived_from` pointing at the original.

### Chain of custody

For anything that might reach a court, a regulator, or a client:

```
evidence → bagit package (bagit-python) → manifest-sha256.txt → restic snapshot
```

`bagit-python` is MIT-licensed and does exactly this. We do not invent a custody format.
Export produces a BagIt bag; import verifies it before admitting anything.

### The ledger

The `observation` table *is* the provenance ledger. Every entity, edge, and evidence
link is traceable to one or more observations, each of which has a source URI and a
hash. "Show me why you believe X" is a single recursive query, and the UI's evidence
viewer renders it. Nothing in MERIDIAN may claim a fact without a lineage.

---

## 6. The integration fabric (L2)

### 6.1 Adapter registry — `ToolManifest`

Adapters are discovered, not hard-coded. Each ships a manifest:

```yaml
# packages/adapters/ransomware_live/manifest.yaml
name: ransomware_live
version: 1.2.0
kind: api                       # api | cli | service | library
upstream: https://www.ransomware.live
license: public-data
description: Recent ransomware victim claims (Tier A metadata).
capabilities: [dls_claims, group_metadata]
taint_max: A                    # adapter may never emit above this
egress:
  hosts: [api.ransomware.live]
  via_tor: false
  rate: { rps: 0.2, burst: 2 }
inputs:
  - { name: since, type: duration, default: 24h }
  - { name: group, type: string, required: false }
outputs: [observation/1]
secrets: []
health: { type: http, url: https://api.ransomware.live/healthz, timeout_s: 5 }
```

CLI adapters add `command: { bin: sherlock, version_cmd: "sherlock --version" }` and a
`requires: [sherlock]` list. Service adapters add `base_url` and a health probe.

The registry table stores the manifest JSON plus observed version, last run, success
rate, and a kill switch. The Tools screen in the UI reads straight from it.

### 6.2 Egress governor

Port of ARTEX `egress/egress.go`, which already solves the "don't get the operator
banned" problem:

- **Per-host token bucket** + jitter + global concurrency cap.
- **Robots.txt** respected for web fetches; explicit `--ignore-robots` requires approval.
- **User-Agent** identifies the tool and contact URL (or a configured alias).
- **Kill switch** per host and global, flipped from UI or CLI, checked before every request.
- **Route control:** `direct` vs `tor`. Tier B adapters are *only* allowed `tor`; the
  governor refuses to start them otherwise.
- **Response budget:** max bytes per fetch, max requests per run, max runtime per run.
- **Hash on read:** every response is hashed and journaled before parsing, so a later
  parse failure still leaves citable evidence.

Implementation: `httpx` client wrapper + `asyncio.Semaphore` + Redis or in-process
bucket (single-node lite = in-process; full = Redis).

### 6.3 Orchestrator and plays

A **play** is a declarative workflow. It is data, not code, so it can be edited,
versioned, reviewed, and exported.

```yaml
# plays/dls_watch.yaml
name: dls_watch
version: 3
schedule: "0 */6 * * *"        # every 6h
scope: global                  # not case-bound; findings attach to cases by watch rule
steps:
  - id: recent
    adapter: ransomware_live
    params: { since: 6h }
  - id: recent2
    adapter: ransomlook
    params: { since: 6h }
  - id: watchfile
    adapter: ransomwatch
    params: { files: [posts.json, groups.json] }
  - id: normalize
    op: normalize               # fabric operation, not an adapter
    needs: [recent, recent2, watchfile]
  - id: resolve
    op: resolve_entities
    needs: [normalize]
  - id: index
    op: index_search
    needs: [resolve]
  - id: alert
    op: evaluate_watch_rules
    needs: [resolve]
```

Step outcomes are rows in `run_step`. A step that needs human approval pauses the run
with status `awaiting_approval`; the Approvals screen resolves it and the run resumes.
Retries are per-step with exponential backoff and an idempotency key so re-running a
play never duplicates observations (dedup on `source.response_hash` + `adapter`).

No Temporal. A Postgres table + `FOR UPDATE SKIP LOCKED` worker + APScheduler for
cron is enough for one machine and one operator. Temporal is a full-profile upgrade if
fan-out ever justifies it.

### 6.4 Policy gate (OPA)

Single static binary (`opa`), Apache-2.0, ~60 MB, no runtime deps. Rego is the source of
truth; tests run in CI (`make opa-test`). See `policy/meridian.rego`.

Decision input:

```jsonc
{
  "action": "fetch_url",          // collect | fetch_url | store_evidence | export | share | llm | open_case
  "actor": { "id": "u_1", "roles": ["analyst"], "workspace": "w_1" },
  "case": { "id": "case_1", "classification": "client_confidential" },
  "tool": { "name": "tor_fetcher", "taint_max": "B" },
  "resource": { "url": "http://lockbit...onion/", "taint": "B", "bytes": 8123 },
  "context": { "approval_id": "apr_9", "destination": "internal" }
}
```

Decision output: `{ "allow": false, "reasons": ["payload_extension_forbidden"], "obligations": ["log","notify"] }`.

The API calls policy **before** every consequential action. There is no "trusted path"
that skips it. If OPA is down, the default is deny (fail-closed).

Phase 4 merge-safety and graph-export invariants enforced in `policy/meridian.rego`:

- **Person merge (`merge_person`)**: never automatic; requires `context.approval_id`,
  `context.human_confirmed == true`, and `actor.role in {"owner", "analyst"}` (never
  `reviewer` or `readonly`). Rejects non-reversible merges (`context.reversible == false`
  -> `merge_must_be_reversible`).
- **Graph export (`graph_export`)**: restricted to `export_roles` (`{"owner", "reviewer"}`;
  `readonly` and `analyst` are denied). Tier-B and Tier-C rows fail closed unless
  `context.approval_id` is present (`tier_b_export_requires_approval`,
  `tier_c_graph_export_requires_approval`).
- **Bitemporal `as_of` non-leakage (`graph_export`, `export_evidence`)**: when
  `context.as_of` and `resource.recorded_at` are set, any row with
  `recorded_at > as_of` is denied (`as_of_future_leak`).

### 6.5 Search router

Bazzell's DataTool idea, generalized. One search bar, several backends, chosen by
intent and availability:

| Intent | Backend | Why |
|---|---|---|
| Find an entity by name / identifier | Postgres trigram + `entity_key` | exact + fuzzy |
| Full-text across observations & notes | Meilisearch (or Postgres FTS) | fast ranked search |
| Search inside captured files (PDF, HTML, logs) | `ripgrep` over the CAS mount | regex, no index needed |
| Structured questions over tabular data | DuckDB / Datasette | SQL without a warehouse |
| Semantic-ish recall | optional embeddings in Postgres (`pgvector`) | only if needed |

The router returns *unified result cards* with source, taint badge, and a "why" snippet.
Every result links back to its observation. The UI never shows a search hit without
provenance.

### 6.6 Entity resolution

Deterministic first, probabilistic second, human last.

1. Exact `entity_key` match → attach.
2. Deterministic derivation (email → domain, phone → E.164) → attach with derived edge.
3. Candidate generation for persons/orgs: blocking on name n-grams + shared identifiers
   + co-occurrence, scored with `rapidfuzz` (MIT) and optional `splink` (MIT) for larger
   datasets.
4. Candidates above threshold go to **`er_candidate`** queue. A human confirms or
   rejects in the UI. Confirmed merges are auditable and reversible.

Never auto-merge a natural person. The cost of a false merge (defaming the wrong
person) is asymmetric and unrecoverable.

---

## 7. API surface (L4)

REST, JSON, case-scoped. SSE for live run/alert events. No GraphQL — the domain is
small and REST is easier to authorize per-route.

```
POST   /api/cases
GET    /api/cases?status=&q=
GET    /api/cases/{id}
POST   /api/cases/{id}/entities
GET    /api/entities/{id}
GET    /api/entities/{id}/neighbors?depth=2&as_of=
GET    /api/entities/{id}/observations
POST   /api/entities/merge         (requires approval)
GET    /api/graph?case=&predicate=&min_conf=
GET    /api/search?q=&mode=entity|fulltext|raw|sql
POST   /api/observations           (used by adapters via internal token)
GET    /api/evidence/{id}
POST   /api/evidence/{id}/export   (policy-gated, BagIt)
GET    /api/dls/groups
GET    /api/dls/claims?since=&sector=&country=&group=
GET    /api/dls/claims/{id}
POST   /api/plays/{name}/run
GET    /api/runs/{id}
POST   /api/approvals/{id}/decide
GET    /api/tools
GET    /api/audit?actor=&action=&since=
```

Auth: session cookie for the console, bearer token for adapters, both scoped to
workspace + role. Roles: `owner`, `analyst`, `viewer`, `adapter`. Approval-gated
actions are the only ones a `viewer` can never perform regardless of role assignment.

---

## 8. Data model (core tables)

```sql
workspace(id, name, created_at)
app_user(id, workspace_id, email, password_hash, roles text[], created_at, disabled_at)
case(id, workspace_id, code, title, status, classification, opened_at, closed_at, summary, attrs)
case_member(case_id, user_id, role)
entity(id, workspace_id, type, canonical_name, attrs jsonb, risk, created_at, merged_into)
entity_key(id, entity_id, scheme, value_norm, confidence, first_seen, last_seen)
entity_alias(entity_id, alias_norm, source)
entity_merge(id, from_id, into_id, reason, actor, decided_at)
observation(id, case_id, adapter, adapter_version, source_uri, source_hash,
            retrieved_at, observed_at, recorded_at, payload jsonb, taint,
            confidence, legal_basis, run_id)
observation_entity(observation_id, entity_id, role)
edge(id, workspace_id, src_entity, dst_entity, predicate, confidence,
     observation_id, valid_from, valid_to, recorded_at, attrs)
evidence(id, workspace_id, case_id, sha256, bytes, mime, storage_path, taint,
         source_uri, acquired_at, acquired_by, custody jsonb, derived_from)
evidence_link(evidence_id, observation_id, entity_id, role)
tool(name, kind, version, manifest jsonb, enabled, last_health, last_run_at)
play(name, version, spec jsonb, enabled, created_by)
run(id, play_name, play_version, case_id, status, params jsonb, started_at,
    finished_at, error, idempotency_key)
run_step(id, run_id, seq, adapter, status, input jsonb, output_ref,
         started_at, finished_at, error, approval_id)
approval(id, run_id, step_id, action, resource jsonb, rationale,
         status, requested_by, decided_by, decided_at, expires_at, decision jsonb)
er_candidate(id, workspace_id, a_entity, b_entity, score, features jsonb, status)
alert_rule(id, workspace_id, name, predicate, params jsonb, channel, enabled)
alert(id, rule_id, observation_id, severity, created_at, acknowledged_at)
audit_log(id, workspace_id, actor, action, resource, decision jsonb, at, prev_hash, hash)
saved_view(id, workspace_id, user_id, name, spec jsonb)
```

Constraints that matter (full DDL in `sql/001_core.sql`):

- `CHECK (taint IN ('A','B','C'))` on `evidence`, `observation`, and `tool.taint_max`
  — the vocabulary is closed; C (breach content) is classified and retained, not dropped
- `UNIQUE (scheme, value_norm)` on `entity_key`
- `UNIQUE (adapter, source_hash)` on `observation` → idempotent re-runs
- `UNIQUE (play_name, idempotency_key)` on `run`
- `audit_log` append-only via trigger; `hash = sha256(prev_hash || row_json)`

---

## 9. Controlled vocabularies

**`legal_basis`** (keep small; every collection must pick one):
`public_api_tos`, `public_web_tos`, `client_authorization`, `court_order`,
`subject_consent`, `legitimate_interest_assessment`, `internal_authorized_test`.

**`taint`**: `A` public aggregate · `B` isolated sensitive metadata · `C` breach content (credentials, PII dumps) — stored under `taint='C'`, never fetched as a payload.

**`confidence`** bands (Bazzell-derived lexicon, applied consistently in reports):
`0.95–1.00 confirmed` · `0.80–0.94 probable` · `0.60–0.79 possible` · `0.40–0.59 unconfirmed` · `<0.40 lead only`.

**`predicate`** list lives in `packages/core/vocab.py` and is validated on write.

---

## 10. Failure and degradation policy

| Failure | Behaviour |
|---|---|
| OPA unavailable | **Deny all consequential actions** (fail-closed), alert operator |
| Meilisearch down | fall back to Postgres FTS, badge results as "degraded index" |
| Tor down | Tier B plays pause; Tier A continues; UI shows egress status |
| Adapter crashes | run_step = failed, partial observations retained (they're valid), retry per policy |
| Disk > 85% | block archive jobs, warn, offer retention run; evidence writes still allowed until 95% |
| Postgres down | console shows last-known cache only; no writes; no fake success |
| Hash mismatch on evidence read | hard fail, quarantine the file, alert; never serve |

The system is designed to be **honest about degradation**. A silent partial result is
worse than a visible error in investigative work.

---

## 11. Why not X (recorded decisions)

- **Go core** — no Go toolchain, and Python is the ecosystem of nearly every OSINT
  wrapper. Keep Go only as prebuilt binaries (OPA). Revisit if throughput demands it.
- **Neo4j** — Postgres recursive CTEs handle graphs to ~millions of edges with indexes;
  the UI needs 2-hop views, not global traversal. Neo4j is full-profile only.
- **OpenSearch/Elastic** — 1–2 GB RAM minimum, JVM tuning, operational weight. Meilisearch
  does 95% of the job at ~100 MB.
- **Temporal** — a workflow engine for one operator is over-engineering. Postgres queue
  + APScheduler + explicit `run_step` rows gives observability without the cluster.
- **Kafka** — no.
- **Building a scraper for every site** — that is the trap. Wrap, or don't collect.
- **Maltego as the center** — it wants to be the hub and is closed. We export to it,
  and optionally ingest its CSV, but MERIDIAN owns the graph.
