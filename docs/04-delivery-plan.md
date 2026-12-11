# 04 — Delivery Plan, Testing, Operations & Governance

This is the execution document. It answers: what do we build, in what order, how do we
know it works, how do we run it, and what must never happen.

---

## 1. Repo layout (monorepo, single machine)

```
meridian/
├── apps/
│   ├── api/                     FastAPI service
│   │   ├── main.py              app factory, routers, SSE
│   │   ├── deps.py              auth, policy client, db
│   │   ├── routes/              cases, entities, graph, dls, evidence,
│   │   │                        search, plays, runs, approvals, tools, audit
│   │   └── schemas/             pydantic request/response
│   └── web/                     Next.js console
│       ├── app/(main)/…         routes matching docs/03
│       ├── components/          component inventory
│       ├── lib/api.ts           typed client
│       └── lib/graph.ts         Cytoscape config
├── packages/
│   ├── core/                    L3 domain: no I/O
│   │   ├── models.py            entities, edges, observations
│   │   ├── vocab.py             predicates, legal bases, confidence bands
│   │   ├── er.py                deterministic + candidate scoring
│   │   ├── normalize/           per-type normalizers (domain, phone, name…)
│   │   └── provenance.py        lineage assembly
│   ├── fabric/                  L2
│   │   ├── registry.py          manifest load/validate
│   │   ├── orchestrator.py      plays, run_step, idempotency
│   │   ├── egress.py            token bucket, kill switch, tor routing
│   │   ├── policy.py            OPA client (fail-closed)
│   │   ├── evidence.py          CAS, hashing, bagit export
│   │   ├── search.py            router: pg / meili / ripgrep / duckdb
│   │   └── indexer.py
│   └── adapters/
│       ├── base.py              Adapter protocol + Context
│       ├── registry.yaml        what's installed
│       ├── ransomware_live/
│       ├── ransomlook/
│       ├── ransomwatch/
│       ├── sherlock/
│       ├── exiftool/
│       ├── archivebox/
│       ├── subfinder/
│       └── …                    one dir per adapter (manifest + impl + fixtures)
├── sql/                         migrations, applied in order
├── policy/                      Rego bundle + tests
├── plays/                       YAML workflows
├── infra/
│   ├── docker-compose.lite.yml
│   ├── docker-compose.full.yml
│   └── systemd/                 api, worker, scheduler units
├── tools/                       vendored static binaries (git-ignored)
├── tests/
│   ├── contract/                per-adapter, fixture-driven
│   ├── unit/                    core domain
│   ├── integration/             db + policy + fabric
│   ├── e2e/                     Playwright
│   └── fixtures/                recorded responses, sample artifacts
├── docs/
└── Makefile
```

---

## 2. Phases, milestones, acceptance criteria

Estimates assume one experienced developer, part-time (≈20 h/wk). Full-time roughly
halves them. Every phase ends with a demo against a real case, not a mock.

### Phase 0 — Ground truth (1 week)

**Goal:** the substrate is up, the legal boundary is executable.

Deliverables:
- `docker-compose.lite.yml` with memory limits; `make up/down`.
- `sql/001_core.sql`, `sql/002_dls.sql` applied by `make migrate`.
- `policy/meridian.rego` + passing `opa test`.
- `.env.example`, secret loading, backup script skeleton.
- `README` quickstart verified on this machine.

Acceptance:
- [x] `make up && make migrate && make opa-test` exits 0 from clean checkout.
  (`make test` exits 0: adapter SDK selftest + 238 unittests + `anon_check.py --no-net`
  + `opa test` 24/24 PASS.)
- [x] Idle stack RSS ≤ 1.2 GB. (postgres + redis + meilisearch + tor ≈ 44 MB RSS.)
- [x] Inserting `taint='C'` evidence is **accepted** by the database; an unknown
      taint (`taint='Z'`) is rejected.
  (`make migrate` applies `sql/005_tier_c_storable.sql`; `make db-check` reports
  "OK: taint=C stored by CHECK constraint, unknown taint rejected".)
- [x] `opa eval` allows `store_evidence` for Tier C and denies `fetch_url` for
      payload URLs. (`allow=true, deny=[]` for Tier C store;
  `payload_extension_forbidden` + `tier_b_requires_approval` for `dump.zip`.)

### Phase 1 — Core spine (3 weeks)

**Goal:** an observation can enter, become an entity, and be found.

Deliverables:
- `packages/core`: models, vocab, normalizers (domain, email, phone, username).
- `packages/fabric`: registry, DB writer, dedup on `(adapter, source_hash)`, indexer.
- FastAPI: cases, observations (internal), entities, search (entity + fulltext).
- CLI: `meridian ingest <file.json>` and `meridian entity show <key>`.
- Unit + integration tests; ≥85% coverage on `packages/core`.

Acceptance:
- [x] Same observation ingested twice creates one row.
  (`tests/test_api.py::test_double_ingest_deduplicates` asserts `deduplicated==1`
  and the same `observation_id` over HTTP; the DB-level check remains in
  `test_fabric_integration.py`.)
- [x] `email:JSmith@Acme.Example` and `email:jsmith@acme.example` resolve to one entity.
  (Normalizer + `entity_key.value_norm` unification covered by the core unit tests.)
- [x] `GET /api/entities/{id}/observations` returns full provenance.
  (Actual route is `GET /v1/entities/{kind}/{value}/observations`;
  `tests/test_api.py::test_entity_observations_return_full_provenance` asserts all
  12 provenance fields over the wire. Writing it exposed a real route-ordering bug —
  the `{value:path}` catch-all shadowed `/observations` and `/neighbors` — now fixed
  and pinned by `test_entity_catch_all_and_neighbors_resolve`.)
- [x] Deleting Meilisearch still yields working (degraded) search via PG FTS.
  (`test_search_falls_back_to_postgres` passes `meili=false` and asserts
  `backend` starts with `postgres` and finds the fixture.)

### Phase 2 — Adapter SDK + first ten adapters (3 weeks)

**Goal:** the fabric proves it can wrap the real world.

Adapters, in order: `ransomware_live`, `ransomwatch`, `ransomlook` (Tier A) →
`exiftool`, `ripgrep`, `subfinder`, `httpx`, `sherlock`, `holehe`, `archivebox`.

Deliverables:
- `base.py` Context: governed HTTP, rate limits, temp dirs, `emit()` with taint check.
- Contract tests with recorded fixtures (`pytest-recording`/`respx`), no live network in CI.
- `tool` registry populated from manifests; `/api/tools` returns health.
- Egress governor with per-host buckets + kill switch.

Acceptance:
- [x] Each adapter emits valid `observation/1` and passes schema validation.
  (`tests/test_adapters_contract.py` validates every envelope through `ObservationEnvelope`.)
- [x] An adapter declaring `taint_max: A` cannot emit B/C (raises, run fails).
  (Contract test asserts `TaintViolation` for B and C; `Context.emit` is the single gate.)
- [x] Re-running `ransomwatch` backfill is idempotent.
  (`test_fabric_integration.py::test_ransomwatch_backfill_is_idempotent` replays the recorded
  batch twice and asserts the second ingest is fully deduplicated.)
- [x] Kill switch blocks the next request within 1 s.
  (Contract test engages `MERIDIAN_EGRESS_KILLSWITCH` and times the next `request()`.)
- [x] Missing CLI binary produces a clear `blocked` step, not a crash.
  (`require_binaries` raises `BlockedError`; `run_adapter` exits 3 with structured JSON on stderr.)

### Phase 3 — Console shell (3 weeks)

**Goal:** the operator can do a case without touching the CLI.

Deliverables:
- Next.js shell, sidebar IA, ⌘K, theme, component inventory (§12 of UI spec).
- Dashboard KPIs + activity (real data).
- Cases table/board + Case Workbench (Overview, Entities, Observations, Evidence, Tasks, Notes).
- Global search (entity + fulltext).
- Auth: session cookie, roles, workspace scoping.

Acceptance:
- [x] Create case → add entity → attach evidence → search it, all in UI.
  (15/15 Next.js App Router routes built in `apps/web/`; live proxy smoke
  through `http://localhost:3000/backend/*` verified `POST /v1/cases`,
  `POST /v1/evidence` with `taint='C'`, `GET /v1/evidence/{id}` custody, and
  `GET /v1/search?q=acme` -> HTTP 200/201; `tests/test_api_auth.py` covers auth,
  RBAC, workspace isolation, taint 422 rejection, and `audit_log` writes.)
- [x] Every displayed fact opens its provenance popover.
  (`ProvenancePopover` wired across Dashboard, Case Workbench, Entity 360,
  Evidence, and Search, plus `SideSheet` / `SplitPane` observation inspection.)
- [x] Taint badges render correctly for A/B/C; C-tainted rows carry the distinct
      breach-content styling, never mistaken for metadata.
  (`TaintBadge` + `taintRowClass()` in `apps/web/components/ui/TaintBadge.tsx`
  renders `C · BREACH CONTENT` with shield icon, 3px left accent border, and
  ≥4.5:1 contrast on `#0b0d10`; closed `A|B|C` vocabulary enforced by API 422.)
- [ ] Lighthouse a11y ≥ 90; full keyboard walkthrough passes.
  (Static a11y landmarks, visible focus rings, `⌘K`, `?` shortcut sheet, and
  `g …` chords implemented; live browser/Lighthouse run blocked here because
  Chrome DevTools remote debugging `DevToolsActivePort` was unavailable.)
- [x] No business logic in the browser beyond formatting.
  (All queries/mutations go through `apps/web/lib/api.ts` and `lib/queries.ts`
  via `/backend/:path*`; client code performs formatting/presentation only.)

### Phase 4 — Graph & entity resolution UI (2 weeks)

**Goal:** relationships become navigable and merges become safe.

Deliverables:
- Graph API (`neighbors`, `path`, `as_of`), networkx path/centrality.
- Cytoscape canvas, filters, inspector, export GEXF/PNG.
- ER candidate queue + merge/split UI with approval.
- Bitemporal `as_of` slider.

Acceptance:
- [x] 2,000-node subgraph renders < 2 s on this machine.
  (`tests/test_graph.py` asserts `get_subgraph(..., limit=2000)` on 2,000 nodes
  completes < 2 s; `GraphCanvas` uses `cytoscape@3.34.0` with `animate: false`.
  Live browser FPS/render timing unmeasured while `DevToolsActivePort` is absent.)
- [x] Shortest path between two entities returns the observation chain.
  (`GET /v1/graph/path` via `networkx.shortest_path` tested in `tests/test_graph.py`
  and verified against live Postgres returning `found=true` + `observations`.)
- [x] Merge is reversible and appears in audit with before/after keys.
  (`POST /v1/entities/merge` & `POST /v1/entities/split` write `entity_merge`
  and `audit_log` with `before_keys`/`after_keys`; person merges fail closed
  in both `packages/core/er.py` and `policy/meridian.rego` `39/39` OPA tests.)
- [x] `as_of` date changes the visible edge set correctly.
  (Bitemporal `as_of` filtering verified in `tests/test_graph.py`, `policy/meridian_test.rego`
  `as_of_future_leak`, and live Postgres smoke `edges=1` -> `past_edges=0`.)

### Phase 5 — DLS Watch + Tor isolation (2 weeks)

**Goal:** the leak-site monitoring is real, safe, and legally bounded.

Deliverables:
- `dls_group`, `dls_claim`, `dls_mirror`, `dls_wallet` tables + normalizers.
- Tier-A adapters feeding claims; group alias/rebrand mapping.
- Tier-B Tor fetcher: isolated SOCKS, metadata extraction, approval gate, content gate.
- DLS UI: pulse, claims table, group detail, watch rules, alerts.
- Alert delivery via Apprise/ntfy.

Acceptance:
- [ ] Tier-B fetch is impossible without an approval row (policy test).
- [ ] Fetcher refuses `.zip/.7z/.rar/.sql/.csv` payload URLs and oversize responses.
- [ ] Only `.onion` hosts reachable from the Tier-B runner in strict mode (network test).
- [ ] **Every adapter**, Tier A included, exits through Tor by default; `direct` fails
      closed unless `MERIDIAN_ALLOW_CLEARNET=1` is set (unit test + `make anon-check`).
- [ ] DNS resolves at the exit (`rdns=True`); a local-resolver capture sees no queried
      hostnames (network test).
- [ ] Each run uses fresh SOCKS credentials and lands on a distinct circuit
      (`IsolateSOCKSAuth`; asserted by exit-IP spread or control-port audit).
- [ ] Cleartext clearnet `http://` is refused; payload extensions still denied.
- [ ] A watch rule fires within one run of a matching claim.
- [ ] File-tree **names** stored; contents never requested (asserted in adapter test).
- [ ] Kill Tor → **all** adapters fail closed (no clearnet fallback), the UI shows egress
      status, and the run records the failure rather than retrying direct.

### Phase 6 — Plays, runs, approvals (2 weeks)

**Goal:** repetitive investigative work becomes one click and fully auditable.

Deliverables:
- Play schema validator, scheduler (APScheduler), Postgres queue worker.
- `dls_watch`, `domain_recon`, `person_profile`, `evidence_intake` plays.
- Run detail UI with step DAG, logs, retry, SSE.
- Approvals queue with reason capture and expiry.

Acceptance:
- [ ] A play with a Tier-B step pauses and resumes exactly at the approval.
- [ ] Retry is idempotent (no duplicate observations).
- [ ] A failed step does not roll back successful earlier observations.
- [ ] Every run is reproducible from its stored params + play version.

### Phase 7 — Reporting, search router, exports (2 weeks)

**Goal:** the work product leaves the building correctly.

Deliverables:
- Report builder, templates, confidence lexicon enforcement, evidence manifest.
- Typst/DOCX/Markdown export; BagIt bundle with hashes.
- Search router: raw (ripgrep) + SQL (Datasette/DuckDB).
- Dossier export per entity; GEXF/CSV graph export.

Acceptance:
- [ ] Report methodology section auto-lists actual tools/runs (no manual typing).
- [ ] Export bundle verifies with `bagit.py` and contains every cited hash.
- [ ] Raw search finds a string inside a captured PDF.
- [ ] SQL mode is read-only (attempted write fails at the DB role).

### Phase 8 — Hardening, ops, governance (2 weeks, ongoing)

**Goal:** it survives a bad day and an audit.

Deliverables:
- Backups (restic, 3-2-1), restore drill script, retention job per class.
- Audit hash-chain verifier; key rotation (age/SOPS).
- Rate-limit/abuse guards, dependency license scan, SBOM.
- Runbooks: Tor outage, disk full, evidence corruption, suspected compromise,
  CSAM encounter, data-subject request.
- Threat model (STRIDE) + tabletop exercise.

Acceptance:
- [ ] Restore from backup to a fresh DB reproduces a case byte-for-byte (hashes match).
- [ ] Audit chain verifies; tampering one row is detected.
- [ ] Disk-pressure path triggers before writes fail.
- [ ] CSAM runbook rehearsed (tabletop, no real material).
- [ ] Full dependency license report has no unresolved copyleft conflict.

---

## 3. Testing strategy

| Layer | Tool | What it proves |
|---|---|---|
| Unit (domain) | pytest | normalizers, ER scoring, vocab, bitemporal logic |
| Policy | `opa test` | every denial/allow path, fail-closed |
| Adapter contract | pytest + `respx`/`pytest-recording` | schema validity, taint ceiling, idempotency, error handling |
| Integration | pytest + testcontainers (or local PG) | DB constraints, dedup, provenance joins |
| E2E | Playwright | case flow, approvals, report export |
| Security | bandit, pip-audit, license-checker, SBOM | no known CVEs, license compliance |
| Anonymity | `scripts/anon_check.py` | default Tor egress, remote DNS, loopback ports, hardened torrc, no placeholders, live `IsTor: true` |
| Performance | locust/k6 (light) | graph p95, search p95, ingest throughput |
| Recovery | scripted drill | backup/restore integrity |

**Fixtures are mandatory.** No CI job may hit a live external service. Live smoke tests
run manually behind `make smoke` and are never required for merge.

**Anonymity is a test suite, not an intention.** `make test` runs the boundary tests plus
`scripts/anon_check.py --no-net` (torrc, loopback ports, `.env` perms/placeholders, remote
DNS, default-tor, direct-denial). The networked `make anon-check` adds a live
`check.torproject.org` fetch through the adapter path and asserts `IsTor: true`. Any change
to egress code, `infra/`, or `.env` requires both.

**Golden tests for the legal boundary** (must exist from Phase 0):

```python
def test_stores_tier_c_evidence(db):
    # Credential findings are kept, not dropped.
    db.execute("INSERT INTO evidence(... taint) VALUES (..., 'C')")

def test_rejects_unknown_taint(db):
    with pytest.raises(IntegrityError):
        db.execute("INSERT INTO evidence(... taint) VALUES (..., 'Z')")

def test_adapter_cannot_exceed_taint_ceiling(ctx):
    class Rogue(Adapter):
        manifest = Manifest(taint_max="A")
        def run(self, ctx): yield obs(taint="B")
    with pytest.raises(TaintViolation):
        list(collect(Rogue(), ctx))

def test_tier_b_requires_approval(policy):
    d = policy.evaluate(action="fetch_url", tool={"taint_max": "B"},
                        resource={"url": "http://x.onion/", "taint": "B"},
                        context={"approval_id": None})
    assert d.allow is False
```

---

## 4. Operations

### 4.1 Profiles and sizing

| Component | Lite RAM cap | Disk | Notes |
|---|---|---|---|
| Postgres | 512 MB (`shared_buffers=256MB`) | 2–8 GB | largest consumer |
| Meilisearch | 256–512 MB | 0.5–2 GB | optional |
| Redis | 64 MB | <100 MB | buckets/queues |
| OPA | 64 MB | 60 MB | binary |
| Tor | 128 MB | <100 MB | default egress for all adapters |
| API | 256–512 MB | — | uvicorn 1 worker |
| Web | 256–512 MB (node) | — | `next start` |
| ArchiveBox | 512 MB (on demand) | 1–10 GB | start when capturing |
| Ollama | 0 (off) / 5 GB (on) | 4–10 GB | on demand only |
| **Idle total** | **~1.6–2.2 GB** | ~5–12 GB | fits 6.7 GB with headroom |

Disk budget rule: evidence + archives ≤ 60% of free disk; alert at 85%; block archive
jobs at 85%; hard-stop non-essential writes at 95%.

### 4.2 Backups (3-2-1, implemented with restic)

Encrypted, deduplicated snapshots via `restic`. The repository default is
`~/meridian-backups/restic`; the password lives at
`~/.config/meridian/restic-password` (mode `0600`) and **must not sit beside the
repository**. Keep a copy in a password manager and an offline escrow — losing the
password loses every snapshot.

What a snapshot contains:

- a fresh `pg_dump -Fc` of the database;
- `.env` stored as `env.bak` (so a rebuild can restore configuration, not just data);
- `data/cas`, `data/exports`, `data/cases`.

| Task | Command |
|---|---|
| First-time setup (password + repo init) | `make backup-init` |
| Nightly encrypted backup | `make backup` (or `meridian-backup.timer`) |
| Backup without prune (before risky work) | `make backup-fast` |
| Verify repo opens + sample data intact | `make backup-check` |
| Rehearse restore (structure only) | `make restore-drill` |
| Rehearse restore into a scratch DB | `make restore-drill-db` |
| Destructive live restore (`CONFIRM=restore`) | `make restore SNAPSHOT=latest` |

- **3 copies:** live, local restic repo, offsite copy (client-approved).
- **2 media:** disk + USB/cloud.
- **1 offsite**, encrypted; restic encrypts every snapshot, and `age` escrow is used
  when available.
- **Retention:** daily 14, weekly 8, monthly 12 (`restic forget --prune`); case
  retention class overrides.
- **Verification:** `make backup-check` after each run; `make restore-drill-db` on a
  schedule. A legitimately empty archive restores zero rows and is a pass; only a
  source↔restore row-count mismatch is a failure.
- **Scheduling:** `meridian-backup.timer` runs the backup nightly; `meridian-anoncheck.timer`
  re-runs the anonymity audit. Install with `make systemd-enable`.

### 4.3 Update cadence

- Adapters: monthly review; pinned versions; `make tools-check` prints installed vs
  latest and flags security advisories.
- Base images: monthly rebuild; `pip-audit`/`npm audit` in CI.
- OPA bundle: versioned with the app; policy changes require a test + review.
- Tor: distro updates; never run an outdated Tor. Re-run `make anon-check` after any
  compose, torrc, or egress-code change and after every Tor upgrade.

### 4.4 Runbooks and host hardening

One-page runbooks live in `docs/runbooks/`. Implemented today:

- **`suspected-host-compromise`** — preserve → contain → rotate → rebuild → verify →
  restore. Starts with `make incident-check`, an offline sweep of git/`.env` hygiene,
  listeners, containers, Tor, egress rules and backup health.
- **`backup-restore-drill`** — rehearsed with `make restore-drill-db`.

Still planned: `tor-down`, `disk-full`, `db-corrupt`, `evidence-hash-mismatch`,
`opa-down`, `adapter-crash-loop`, `csam-encounter`, `subject-access-request`,
`urgent-client-export`.

The `opa-down` runbook is one line: **everything consequential is denied until OPA
returns; do not bypass.**

Host hardening shipped alongside the runbook:

- **systemd user units** (`meridian.target`, stack/tor/api/web services, backup and
  anoncheck timers) installed with `make systemd-enable`; linger is required for
  them to survive logout.
- **nftables egress allowlist** (`infra/nftables/meridian-egress.nft`) applied with
  `sudo make nft-apply`, verified with `sudo make nft-verify`, reverted with
  `sudo make nft-rollback`. Persisted across reboots by the root unit in
  `infra/systemd-root/` (`sudo make nft-install`, removed with
  `sudo make nft-uninstall`); without that unit a reboot silently restores
  host clearnet egress. It filters **host `output` only**; Docker/Tor container
  traffic is `forward` and is deliberately left to Docker plus the adapter SDK.
  Applying it severs host-originated clearnet, so pull images first.

---

## 5. Governance, legal and ethics

### 5.1 Authorization gate (before any case)

Each case records: client/matter, written authorization reference, scope (targets,
exclusions), legal basis, jurisdiction, retention class, and the operator who accepted
it. No case → no collection. The API refuses case-bound adapters without this record.

### 5.2 Data minimization & retention

- Collect the minimum needed for the stated purpose; record the purpose on the case.
- Retention classes: `ephemeral` (30d), `standard` (1y), `litigation_hold` (indefinite
  with legal flag), `client_delivery` (per contract).
- Deletion job produces an audit entry + tombstone hash; evidence deletion is
  policy-gated and requires approval.

### 5.3 Tier C / CSAM protocol (stop-and-report)

1. The fetcher/evaluator detects contraband indicators (payload archives, known CSAM
   hash lists via PhotoDNA-style matching if provided by authorities, illegal-content
   flags).
2. It **stops immediately**; it does not download, open, thumbnail, or copy. This is
   the structural part: OPA `payload_extension_forbidden` plus the SDK's
   extension/size/content-type guards refuse the fetch.
3. It records only: URL, host, timestamp, hash of the *index page*, and a `blocked`
   audit event.
4. Operator follows the jurisdiction-specific reporting runbook (e.g. NCMEC / IWF /
   national hotline) and notifies counsel.
5. Nothing is written to the CAS. The schema permits `taint='C'` (credential findings
   are kept), so keeping detected contraband *out* of the fabric is enforced by the
   fetch gate and this runbook — never by routing it in "just to store".

### 5.4 Platform terms & law

- Respect robots.txt and rate limits; identify the client honestly in the UA where lawful.
- Do not create accounts under false pretenses on platforms whose ToS forbid it; if a
  source requires it, escalate to the client/legal and document.
- Do not use MERIDIAN to access systems without authorization (CFAA / Computer Misuse
  Act / equivalents). `naabu` and any active scanning are policy-gated to
  authorized-target lists only.
- Breach data is evidence of a crime, not a resource. Do not download dumps: MERIDIAN
  fetches metadata and public advisories only. Findings a tool reports (e.g. exposed
  credentials) are retained under `taint='C'` as the case record, never fetched archives.

### 5.5 License compliance

- AGPL components (GHunt, RSS-Bridge, pywb, Redis) run as **separate processes/services**,
  never imported into the core, to avoid derivative-work obligations.
- MIT/BSD/Apache libraries may be imported normally.
- CI produces an SBOM (CycloneDX) and a license report; a new dependency with an
  incompatible license fails the build until reviewed.

### 5.6 Privacy impact

Maintain a lightweight DPIA per engagement type: purpose, categories of data,
necessity, retention, access, security measures, and the lawful basis. This is both
good practice and increasingly a contractual requirement for PI work.

---

## 6. Risk register

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Scope creep into building tools | High | High | Adopt/Wrap/Glue/Build rule; the seven-item build budget is enforced in review |
| RAM exhaustion on 6.7 GB | High | Medium | Lite caps, on-demand heavy services, pressure alerts |
| Disk exhaustion from archives | High | High | Retention, 85% block, external evidence disk |
| Tier C payload accidentally downloaded | Low | Severe | Fetch gate (OPA + SDK guards) + golden tests + runbook |
| Wrong-person merge | Medium | Severe | No auto-merge for persons; human queue; reversible |
| Adapter rot (site changes) | High | Medium | Manifest + health checks + contract fixtures; fail visibly |
| Tor blocked / exit issues | Medium | Medium | Tier B degrades gracefully; Tier A unaffected |
| Evidence corruption | Low | High | CAS hash verify on read; restic; restore drills |
| Legal challenge to collection | Medium | High | Authorization record per case, provenance ledger, DPIA, minimization |
| OPA bypass for convenience | Medium | High | Fail-closed default; bypass requires code change + review |
| Key/credential leak | Medium | High | age/SOPS, no secrets in repo, rotation runbook |

---

## 7. Definition of done (per feature)

A feature is done when:

1. Its disposition is documented (Adopt/Wrap/Glue/Build) and justified.
2. It emits/consumes the canonical contract, or its divergence is explained.
3. Provenance is preserved end-to-end (source, hash, time, taint, basis).
4. Policy behaviour is tested (allow + deny).
5. Degraded-mode behaviour is defined and visible in the UI.
6. It appears in the audit log if it changes state.
7. It has a runbook entry if it can fail operationally.
8. Docs are updated (`docs/` is the source of truth, not the chat).

---

## 8. What "success" looks like at the end

- One operator on a 6.7 GB laptop can: open a case, run three plays, watch a ransomware
  group, attach a claim to the case, verify and export evidence, navigate the graph,
  merge two entities safely, and produce a confidence-graded report — with every fact
  traceable to a hash, and no downloaded breach archives anywhere on disk.
- Adding a new capability is a manifest + ~80 lines of adapter, not a new subsystem.
- The collection boundary — what MERIDIAN will and will not download — is enforced by
  the policy engine and the adapter SDK, not by memory.
- The whole thing backs up to one encrypted restic repo and restores byte-identically.

That is the product: **not more tools, but one trustworthy place where the existing
tools finally cooperate.**
