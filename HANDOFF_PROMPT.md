# MERIDIAN — Full-Plan Orchestration Prompt

> **How to use this file.** Paste this entire document into a more capable AI as its
> opening instruction. It is self-contained: it defines the product, the repo, the
> non-negotiable rules, the full remaining plan, and an explicit allocation of every
> task to a named agent. The receiving AI acts as the **Orchestrator** and spawns the
> listed agents. Nothing here requires prior conversation context.

---

## 0. Step one: establish ground truth (do this before any work)

Do not trust the state described in this document — verify it. Run:

```bash
cd /home/zeno/Downloads/schoolos-rebuild/meridian
git status --short          # is the tree clean?
git log --oneline -8        # where are we?
ls apps/ 2>/dev/null        # does the console exist yet?
ls packages/api packages/fabric packages/core
node -v && npm -v
```

Then read, in this order:

1. `docs/04-delivery-plan.md` — the execution document. **Sections 2 (phases and
   acceptance criteria) and 7 (definition of done) are authoritative.**
2. `docs/03-ui-spec.md` — the console's source of truth (IA, pages, §12 component
   inventory, §13 accessibility/safety). Never invent UI that isn't specified here.
3. `docs/02-architecture.md`, `docs/01-context.md` — layering and legal boundary.
4. `Makefile` — the real command surface.
5. `packages/api/app.py` — existing HTTP routes and dependency patterns.

**Report back a short state summary** (what phases are closed, what is half-built,
what files are dirty) before spawning any agent. If the working tree is dirty,
identify whose work it is and do not overwrite it.

> **Known in-flight work:** at the time this document was written, two background
> agents may have been mid-flight on Phase 3 — one owning `packages/api/`,
> `packages/fabric/`, `tests/`, `scripts/`, the other owning `apps/web/`. Check
> `git status` first. If their partial work exists, review it against the Phase 3
> contract in §4.3 below and either finish it or discard it — but do not start a
> third writer over the same files.

---

## 1. What MERIDIAN is

MERIDIAN is a **single-machine investigation platform** for a private investigator /
incident-response practitioner working on a 6.7 GB laptop. It wraps existing OSINT and
forensics tools behind one governed fabric so that every fact an operator sees is
traceable to a hash, a source, a timestamp, a taint level, and a lawful basis.

The product thesis, verbatim from `docs/04-delivery-plan.md` §8:

> **Not more tools, but one trustworthy place where the existing tools finally
> cooperate.**

### 1.1 The three things that must never regress

1. **The collection boundary.** MERIDIAN stores Tier A/B/C *metadata and findings*. It
   **never downloads breach archives or contraband payloads.** This is enforced
   structurally by OPA (`policy/meridian.rego`) plus the adapter SDK's
   extension/size/content-type guards — never by memory or convention.
2. **Anonymity by default.** Every adapter exits through Tor unless
   `MERIDIAN_ALLOW_CLEARNET=1` is explicitly set. `direct` fails closed.
3. **Provenance end-to-end.** Every observation carries source, hash, time, taint,
   basis. Anything displayed in the UI opens a provenance popover.

### 1.2 Layering (strict, top may call down, never up)

```
L3  packages/core      domain: models, vocab, normalizers, ER scoring, provenance
                       — NO I/O, no network, no DB
L2  packages/fabric    registry, orchestrator, egress governor, policy client,
                       evidence CAS, search router, indexer
L1  packages/adapters  one dir per tool: manifest + impl + fixtures
L0  packages/api       FastAPI HTTP surface
UI  apps/web           Next.js console
```

**Adopt / Wrap / Glue / Build:** every capability gets a disposition. The build budget
is seven items. Anything new must be justified in review before code is written.

---

## 2. Repo orientation

```
meridian/
├── apps/web/                  Next.js console (Phase 3 onward — may not exist yet)
├── packages/
│   ├── core/                  L3 domain, no I/O
│   ├── fabric/                L2: registry, orchestrator, egress, policy, CAS, search
│   ├── api/                   FastAPI service (app.py, deps, routes, schemas)
│   └── adapters/              base.py + registry.yaml + one dir per adapter
├── sql/                       migrations, applied in order (001…005+)
├── policy/                    meridian.rego + opa tests
├── plays/                     YAML workflow definitions
├── infra/                     docker-compose.lite.yml, systemd, nftables
├── scripts/                   anon_check.py, set_password.py, backup helpers
├── tests/                     unit, contract, integration, fixtures
├── docs/                      01–04 + runbooks/ — SOURCE OF TRUTH, not the chat
└── Makefile                   the command surface
```

> **Note:** `docs/04-delivery-plan.md` §1 draws the API at `apps/api/`. The real
> location today is **`packages/api/`**. Do not "fix" this by moving the API; update
> the doc instead if it matters.

### 2.1 Environment

| Thing | Value |
|---|---|
| Platform | Linux, single machine, ~6.7 GB RAM |
| Node | v24.14.0 / npm 11.9.0 (registry reachable; first request can exceed 25 s) |
| Python | 3.x with pytest; suite is currently **238 tests** |
| Postgres | `localhost:5433` (docker) |
| Redis | `localhost:6380` |
| Meilisearch | `localhost:7701` |
| Tor | `localhost:9052` |
| OPA | binary — see `Makefile`; a copy may exist at `/tmp/opencode/opa` |
| API | `127.0.0.1:8080`, uvicorn, 1 worker, loopback-open by default |
| Web | `localhost:3000` (once Phase 3 lands) |

Bring the stack up with `infra/docker-compose.lite.yml` and a local `.env`
(copy `.env.example`).

### 2.2 Commands that matter

| Command | Proves |
|---|---|
| `make up` / `make down` | stack lifecycle |
| `make migrate` | SQL migrations apply in order |
| `make db-check` | schema invariants hold (incl. taint `A\|B\|C` closed vocabulary) |
| `make opa-test` | policy tests pass (**24/24**) |
| `make test` | **the gate**: adapter SDK selftest + all Python tests + `anon_check.py --no-net` + `opa test` |
| `make anon-check` | networked anonymity audit (live Tor, `IsTor: true`) — manual |
| `make backup` / `backup-check` / `restore-drill-db` | 3-2-1 backup integrity |

**`make test` must exit 0 before any commit.** There are no exceptions.

### 2.3 Conventions

- **Docs are the source of truth, not the chat.** Every feature updates `docs/`.
- **Descriptive, multi-line commits.** No `wip`, no `fix stuff`.
- **No live network in tests.** Fixtures are mandatory (`respx` /
  `pytest-recording`). Live smoke tests run only behind `make smoke`.
- **No invented data in the UI.** If a page has no data, render an honest
  `EmptyState`. Never fabricate rows to make a screen look finished.
- **Fail closed.** OPA unreachable ⇒ everything consequential is denied.

---

## 3. Non-negotiable invariants (apply to every agent, every wave)

1. **No agent commits.** Only the Orchestrator commits, and only after gates pass.
2. **One file, one owner.** If two agents need the same file, the Orchestrator does
   that edit. Shared/owned-by-Orchestrator files: `Makefile`, `docs/**`,
   `CHANGELOG.md`, `CONTRIBUTING.md`, `README.md`, `.env.example`,
   `tests/test_api.py` (after Wave 1).
3. **Never weaken a test to make it pass.** If a gate fails, fix the code or escalate
   to the Orchestrator. Deleting an assertion is a reportable offense.
4. **Never bypass OPA, the taint ceiling, or the Tor default** to make a feature work.
   If you think you need to, stop and report instead.
5. **Never download a breach archive or a payload file.** Metadata only.
6. **Never render fabricated data.** Empty means empty.
7. **Respect the layer boundary.** `packages/core` does no I/O. Nothing in `L3` imports
   from `L2`/`L1`/`L0`. The API never contains business logic beyond orchestration.
8. **No business logic in the browser** beyond formatting and presentation.
9. **Every state-changing operation writes an `audit_log` row.**
10. **Stop and report on ambiguity.** Guessing is more expensive than asking.

---

## 4. The plan

Phases 0–2 are **closed** (see §10 for evidence). Work resumes at Phase 3.
Acceptance criteria below are copied from `docs/04-delivery-plan.md` §2 — that file
remains authoritative if anything diverges.

### 4.1 Phase 0 — Ground truth ✅ CLOSED

Substrate up, legal boundary executable. `make test` exits 0 from clean checkout;
idle stack RSS ≤ 1.2 GB; `taint='C'` accepted / `taint='Z'` rejected; OPA allows
Tier-C `store_evidence` and denies payload `fetch_url`.

### 4.2 Phase 1 — Core spine ✅ CLOSED

An observation enters, becomes an entity, and can be found. Dedup on
`(adapter, source_hash)`; normalizers unify `JSmith@Acme.Example` ↔
`jsmith@acme.example`; `GET /v1/entities/{kind}/{value}/observations` returns all 12
provenance fields; search degrades to PG FTS when Meilisearch is down.

### 4.3 Phase 2 — Adapter SDK + first ten adapters ✅ CLOSED

`ransomware_live`, `ransomwatch`, `ransomlook` (Tier A) → `exiftool`, `ripgrep`,
`subfinder`, `httpx`, `sherlock`, `holehe`, `archivebox`. Contract tests are
fixture-driven with no live network. Taint ceiling enforced by `Context.emit`.
Kill switch blocks within 1 s. Missing binary ⇒ `blocked` step, not a crash.

### 4.4 Phase 3 — Console shell 🔜 NEXT (Wave 1)

**Goal:** the operator can run a case without touching the CLI.

**Deliverables**
- Next.js App Router shell: sidebar IA, ⌘K command palette, theme, component
  inventory per `docs/03-ui-spec.md` §12.
- Dashboard KPIs + activity from **real** data (`/v1/stats`, `/v1/audit`).
- Cases table/board + Case Workbench (Overview, Entities, Observations, Evidence,
  Tasks, Notes).
- Global search (entity + fulltext).
- Auth: session cookie, roles, workspace scoping.

**Acceptance**
- [ ] Create case → add entity → attach evidence → search it, all in the UI.
- [ ] Every displayed fact opens its provenance popover.
- [ ] Taint badges render A/B/C correctly; C rows carry distinct breach-content
      styling, never mistaken for metadata.
- [ ] Lighthouse a11y ≥ 90; full keyboard walkthrough passes.
- [ ] No business logic in the browser beyond formatting.

**Fixed API contract for Wave 1** (both halves must agree — do not renegotiate):

| Item | Decision |
|---|---|
| Proxying | Next.js rewrites `/backend/:path*` → `http://127.0.0.1:8080/:path*` (avoids CORS, keeps the session cookie same-origin) |
| Session cookie | `meridian_session` = HMAC-signed `<user_id>.<expiry>.<sig>` |
| Passwords | PBKDF2-SHA256, stored as `pbkdf2_sha256$iter$salt$hash` |
| Secret | `MERIDIAN_SESSION_SECRET` (from `.env`, never committed) |
| Enforcement | gated by `MERIDIAN_REQUIRE_AUTH=1` — unset ⇒ dev-open, as today |
| Roles | `owner`, `analyst`, `reviewer`, `readonly`; **writes require owner/analyst** |
| Scoping | the session user's `workspace_id` scopes every query |
| Endpoints | `/v1/auth/login`, `/v1/auth/me`, `/v1/auth/logout`, `/v1/stats`, `/v1/audit`, `/v1/evidence` (list/get/**post**), `/v1/approvals`, plus `require_write` dependency |
| Seeding | `scripts/set_password.py` sets a password on an existing `app_user` |
| Tests | new `tests/test_api_auth.py` + extensions to `tests/test_api.py` |
| Uploads | **none this phase** — `POST /v1/evidence` registers metadata + custody only |

**Explicitly deferred to Phase 4:** Cytoscape graph. The Graph, DLS, Runs and
Reports pages render honest `EmptyState`s — **no invented data.**

**Seed data available:** workspace `demo`, case `MRD-2026-0001`
(`sql/003_seed.sql`). `app_user` rows exist but have no password until
`scripts/set_password.py` runs.

### 4.5 Phase 4 — Graph & entity resolution UI (2 weeks)

- Graph API (`neighbors`, `path`, `as_of`), networkx path/centrality.
- Cytoscape canvas, filters, inspector, export GEXF/PNG.
- ER candidate queue + merge/split UI with approval.
- Bitemporal `as_of` slider.

Acceptance:
- [ ] 2,000-node subgraph renders < 2 s on this machine.
- [ ] Shortest path between two entities returns the observation chain.
- [ ] Merge is reversible and appears in audit with before/after keys.
- [ ] `as_of` date changes the visible edge set correctly.

### 4.6 Phase 5 — DLS Watch + Tor isolation (2 weeks)

- `dls_group`, `dls_claim`, `dls_mirror`, `dls_wallet` tables + normalizers.
- Tier-A adapters feeding claims; group alias/rebrand mapping.
- Tier-B Tor fetcher: isolated SOCKS, metadata extraction, approval gate, content gate.
- DLS UI: pulse, claims table, group detail, watch rules, alerts.
- Alert delivery via Apprise/ntfy.

Acceptance:
- [ ] Tier-B fetch is impossible without an approval row (policy test).
- [ ] Fetcher refuses `.zip/.7z/.rar/.sql/.csv` payload URLs and oversize responses.
- [ ] Only `.onion` hosts reachable from the Tier-B runner in strict mode.
- [ ] **Every adapter**, Tier A included, exits through Tor by default; `direct` fails
      closed unless `MERIDIAN_ALLOW_CLEARNET=1` (unit test + `make anon-check`).
- [ ] DNS resolves at the exit (`rdns=True`); local resolver sees no hostnames.
- [ ] Each run uses fresh SOCKS credentials → distinct circuit (`IsolateSOCKSAuth`).
- [ ] Cleartext `http://` refused; payload extensions still denied.
- [ ] A watch rule fires within one run of a matching claim.
- [ ] File-tree **names** stored; contents never requested.
- [ ] Kill Tor → **all** adapters fail closed (no clearnet fallback), UI shows egress
      status, run records the failure rather than retrying direct.

### 4.7 Phase 6 — Plays, runs, approvals (2 weeks)

- Play schema validator, scheduler (APScheduler), Postgres queue worker.
- `dls_watch`, `domain_recon`, `person_profile`, `evidence_intake` plays.
- Run detail UI with step DAG, logs, retry, SSE.
- Approvals queue with reason capture and expiry.

Acceptance:
- [ ] A play with a Tier-B step pauses and resumes exactly at the approval.
- [ ] Retry is idempotent (no duplicate observations).
- [ ] A failed step does not roll back successful earlier observations.
- [ ] Every run is reproducible from its stored params + play version.

### 4.8 Phase 7 — Reporting, search router, exports (2 weeks)

- Report builder, templates, confidence lexicon enforcement, evidence manifest.
- Typst/DOCX/Markdown export; BagIt bundle with hashes.
- Search router: raw (ripgrep) + SQL (Datasette/DuckDB).
- Dossier export per entity; GEXF/CSV graph export.

Acceptance:
- [ ] Report methodology section auto-lists actual tools/runs (no manual typing).
- [ ] Export bundle verifies with `bagit.py` and contains every cited hash.
- [ ] Raw search finds a string inside a captured PDF.
- [ ] SQL mode is read-only (attempted write fails at the DB role).

### 4.9 Phase 8 — Hardening, ops, governance (2 weeks, ongoing)

- Backups (restic, 3-2-1), restore drill, retention job per class.
- Audit hash-chain verifier; key rotation (age/SOPS).
- Rate-limit/abuse guards, dependency license scan, SBOM.
- Runbooks: Tor outage, disk full, evidence corruption, suspected compromise,
  CSAM encounter, data-subject request.
- Threat model (STRIDE) + tabletop exercise.

Acceptance:
- [ ] Restore from backup to a fresh DB reproduces a case byte-for-byte.
- [ ] Audit chain verifies; tampering one row is detected.
- [ ] Disk-pressure path triggers before writes fail.
- [ ] CSAM runbook rehearsed (tabletop, no real material).
- [ ] Full dependency license report has no unresolved copyleft conflict.

---

## 5. Agent roster — task allocation

### 5.0 Rules of engagement for every agent

- **Mission, ownership, and acceptance are fixed below.** Do not expand scope.
- **Report at the end** with: what you built, files touched (exact list), gates run
  with exit codes, acceptance boxes you believe are now met, and anything you could
  not do and why.
- **Never commit. Never run `git checkout`/`reset`/`clean` on files you don't own.**
- **Gate before reporting:** the agent-specific gate in your brief must pass.
- If you hit a blocker that another agent's output would resolve, **report the
  dependency** rather than reaching into their files.

---

### WAVE 1 — Phase 3 (parallel: 2 agents + Orchestrator)

#### `A-API` — Backend, auth and evidence API

| | |
|---|---|
| **Mission** | Deliver the Phase 3 server surface: auth, stats, audit, evidence registration, approvals read — with tests. |
| **Owns** | `packages/api/**`, `packages/fabric/**`, `sql/**`, `scripts/set_password.py`, `tests/test_api_auth.py`, new `tests/test_api_*.py` |
| **Must not touch** | `apps/web/**`, `Makefile`, `docs/**`, `CHANGELOG.md` |
| **Gate** | `make test` exits 0 **and** the new auth/evidence tests pass |

**Tasks**
1. Read `packages/api/app.py` and mirror its existing dependency patterns
   (`require_internal`, `get_conn`, `_workspace_id`). Do not introduce a second style.
2. Implement `MERIDIAN_SESSION_SECRET` loading and the HMAC session cookie
   (`<user_id>.<expiry>.<sig>`) exactly as specified in §4.4.
3. Implement PBKDF2-SHA256 password hashing/verification in the
   `pbkdf2_sha256$iter$salt$hash` format.
4. Routes: `/v1/auth/login`, `/v1/auth/me`, `/v1/auth/logout`.
5. `require_write` dependency: rejects `reviewer`/`readonly` with 403; writes require
   `owner`/`analyst`.
6. Route `MERIDIAN_REQUIRE_AUTH=1` enforcement; **unset must preserve today's
   dev-open behaviour** so the existing suite stays green.
7. `GET /v1/stats` and `GET /v1/audit` — real counts from
   `packages/fabric/queries.py`; audit paged, workspace-scoped.
8. `GET/POST /v1/evidence` — **metadata + custody only, no file upload**. `POST`
   writes an `audit_log` row and a custody record. Enforce the closed
   `A|B|C` taint vocabulary (reject anything else with 422).
9. `GET /v1/approvals` — list, workspace-scoped, honest about empty.
10. `scripts/set_password.py` — sets/updates a password on an `app_user` id.
11. Tests in `tests/test_api_auth.py`: login success/failure, cookie round-trip,
    role denial for `reviewer`/`readonly`, workspace isolation (user in workspace X
    cannot read workspace Y), auth-off parity with today's behaviour, taint rejection.
12. Every new state-changing route asserts an `audit_log` row was written.

**Definition of done for `A-API`:** all §4.4 acceptance items that are server-side are
met, `make test` exits 0, and the report lists exact files changed.

---

#### `B-WEB` — Next.js console

| | |
|---|---|
| **Mission** | Build the Phase 3 console: shell, IA, theme, ⌘K, and the pages that have real data — plus honest empty states everywhere else. |
| **Owns** | `apps/web/**` — **nothing outside it** |
| **Must not touch** | `packages/**`, `sql/**`, `tests/**`, `scripts/**`, `Makefile`, `docs/**` |
| **Gate** | `npm run typecheck && npm run build` both exit 0 |

**Tasks**
1. Scaffold `apps/web` by hand (no interactive CLI): App Router + TypeScript +
   Tailwind + TanStack Query + Zustand + cmdk + Recharts. Pin versions in
   `package.json`. Commit nothing — the Orchestrator commits.
2. Configure the rewrite `/backend/:path*` → `http://127.0.0.1:8080/:path*`.
3. Typed API client (`lib/api.ts`) covering exactly the §4.4 endpoints. No other
   endpoints — if you need one, report the dependency on `A-API`.
4. Shell: sidebar IA, topbar, theme (light/dark), ⌘K command palette, keyboard
   navigation, focus rings. Follow `docs/03-ui-spec.md` §12 component inventory.
5. Pages:
   - **Dashboard** — KPIs + activity from `/v1/stats` and `/v1/audit`.
   - **Cases** — table/board from the existing cases query.
   - **Case Workbench** — Overview, Entities, Observations, Evidence, Tasks, Notes.
   - **Entity 360** — entity detail with provenance popover on every fact.
   - **Evidence** — list + register-metadata form (no upload control).
   - **Search** — entity + fulltext, keyboard-first.
   - **Approvals** — queue from `/v1/approvals`.
   - **Audit** — paged audit log.
   - **Tools, Settings** — real tool health where available; honest config view.
   - **Graph, DLS, Runs, Reports** — **`EmptyState` only.** No charts, no fake rows.
     Cytoscape is Phase 4.
6. Taint badges for A/B/C with distinct breach-content styling for C — C must never
   be visually mistakable for ordinary metadata.
7. Provenance popover component, used by every displayed fact.
8. Accessibility: semantic landmarks, labelled controls, visible focus, ≥ 4.5:1
   contrast, full keyboard operability. Target Lighthouse a11y ≥ 90.
9. Zero business logic in the browser beyond formatting.

**Definition of done for `B-WEB`:** `npm run typecheck` and `npm run build` exit 0,
every §4.4 UI acceptance item is either met or explicitly reported as blocked on
`A-API`, and no page renders fabricated data.

---

#### `ORCH` — Orchestrator (the receiving AI itself)

| | |
|---|---|
| **Mission** | Own everything the agents don't, integrate, gate, document, commit. |
| **Owns** | `Makefile`, `docs/**`, `README.md`, `CHANGELOG.md`, `CONTRIBUTING.md`, `.env.example`, `tests/test_api.py`, all git operations |
| **Must not touch** | agent-owned files — delegate those instead |

**Tasks (Wave 1)**
1. Run step 0 (§0) and report ground truth.
2. Spawn `A-API` and `B-WEB` **in parallel** with the briefs above.
3. Add Makefile targets `api` (uvicorn on `:8080`) and `web` (`next dev` on `:3000`),
   wired into the existing target style. README quickstart must mention them.
4. Update `.env.example` with `MERIDIAN_SESSION_SECRET` and `MERIDIAN_REQUIRE_AUTH`
   (documented, commented, no real secret).
5. Reconcile the two reports against the §4.4 contract. Fix mismatches in the files
   **you** own; hand agent-file fixes back to the owning agent.
6. Run the full gate: `make test` **and** `pytest` **and** `npm run typecheck`
   **and** `npm run build`. All must exit 0.
7. Manual smoke: create case → add entity → attach evidence metadata → search finds it.
8. Update `CHANGELOG.md`, `CONTRIBUTING.md`, `docs/04-delivery-plan.md` (tick Phase 3
   acceptance boxes with concrete evidence notes, in the style already used for
   Phases 0–2), and `docs/03-ui-spec.md` if the UI diverged.
9. Commit with a descriptive multi-line message.

---

### WAVE 2 — Phase 4 (parallel: 3 agents + Orchestrator)

#### `G-API` — Graph & ER backend
- **Owns:** `packages/api/routes/graph*`, `packages/api/routes/entities*`,
  `packages/fabric/graph*`, `packages/core/er*`, `sql/**`, `tests/test_graph*.py`,
  `tests/test_er*.py`
- **Must not touch:** `apps/web/**`, `Makefile`, `docs/**`
- **Tasks:** `GET` neighbors / shortest-path / `as_of` snapshot endpoints; networkx
  centrality; ER candidate scoring queue; merge + split endpoints that are
  **reversible** and write before/after keys to `audit_log`; bitemporal `as_of`
  filtering; workspace scoping on all of it.
- **Acceptance:** path returns the observation chain; merge reversible + audited;
  `as_of` changes the visible edge set; 2,000-node subgraph query < 2 s.
- **Gate:** `make test` exits 0.

#### `G-WEB` — Graph canvas & merge UI
- **Owns:** `apps/web/**` only
- **Must not touch:** `packages/**`, `sql/**`, `tests/**`, `Makefile`, `docs/**`
- **Tasks:** Cytoscape canvas with filters and inspector; GEXF/PNG export; ER
  candidate queue with approve/reject and reason capture; merge/split UI with a
  confirmation step showing before/after keys; bitemporal `as_of` slider; keep
  keyboard access and provenance popovers working.
- **Acceptance:** 2,000-node subgraph renders < 2 s; merge shows reversibility;
  `as_of` slider visibly changes edges.
- **Gate:** `npm run typecheck && npm run build` exit 0.

#### `ER-SAFE` — Merge safety & policy
- **Owns:** `policy/**`, `tests/test_policy*.py`, `docs/02-architecture.md` (merge
  section only)
- **Must not touch:** `apps/web/**`, `packages/api/**`
- **Tasks:** policy tests proving person merges are **never** automatic; approval
  required above a confidence threshold; reversibility enforced at policy level;
  `as_of` cannot leak future state; OPA fail-closed on graph export of Tier-C rows.
- **Gate:** `make opa-test` exits 0 (24/24 or better) **and** `make test` exits 0.

---

### WAVE 3 — Phase 5 (parallel: 3 agents + Orchestrator)

#### `TOR` — Egress, Tor isolation & anonymity
- **Owns:** `packages/fabric/egress.py`, `packages/adapters/base.py`,
  `infra/**`, `scripts/anon_check.py`, `tests/test_egress*.py`,
  `tests/test_tor*.py`
- **Must not touch:** `apps/web/**`, `docs/**` (report doc changes instead)
- **Tasks:** every adapter defaults to Tor; `direct` fails closed unless
  `MERIDIAN_ALLOW_CLEARNET=1`; `IsolateSOCKSAuth` per run; remote DNS at the exit;
  cleartext `http://` refused; payload extensions still denied; kill-Tor ⇒ all
  adapters fail closed with **no clearnet fallback** and the run records the failure.
- **Acceptance:** all Phase 5 egress boxes; `make anon-check` passes live;
  `make anon_check.py --no-net` passes offline.
- **Gate:** `make test` exits 0 **and** `make anon-check` exits 0.

#### `DLS` — DLS schema, adapters & fetcher
- **Owns:** `sql/**`, `packages/adapters/ransom*`, `packages/fabric/`,
  `tests/test_dls*.py`
- **Must not touch:** `apps/web/**`, `infra/**`, `policy/**`
- **Tasks:** `dls_group`, `dls_claim`, `dls_mirror`, `dls_wallet` tables +
  normalizers; group alias/rebrand mapping; Tier-A claim ingestion; Tier-B Tor
  fetcher that is **impossible without an approval row**; refuses
  `.zip/.7z/.rar/.sql/.csv` and oversize responses; stores file-tree **names**
  only, never contents; watch rules that fire within one run of a matching claim.
- **Acceptance:** all Phase 5 schema/fetcher boxes.
- **Gate:** `make test` exits 0.

#### `DLS-WEB` — DLS UI & alerts
- **Owns:** `apps/web/**` only
- **Must not touch:** `packages/**`, `sql/**`, `tests/**`
- **Tasks:** DLS pulse, claims table, group detail, watch-rule editor, alert list;
  egress status indicator (Tor up/down) surfaced honestly; Apprise/ntfy delivery
  settings; provenance popovers on every claim fact.
- **Gate:** `npm run typecheck && npm run build` exit 0.

---

### WAVE 4 — Phase 6 (parallel: 2 agents + Orchestrator)

#### `PLAYS` — Play engine, scheduler, queue
- **Owns:** `packages/fabric/orchestrator.py`, `packages/fabric/scheduler*`,
  `plays/**`, `sql/**`, `tests/test_play*.py`, `tests/test_run*.py`
- **Must not touch:** `apps/web/**`, `Makefile`, `docs/**`
- **Tasks:** play schema validator; APScheduler + Postgres queue worker; the four
  plays (`dls_watch`, `domain_recon`, `person_profile`, `evidence_intake`);
  pause/resume exactly at a Tier-B approval; idempotent retry (no duplicate
  observations); failed step does **not** roll back earlier successful observations;
  every run reproducible from stored params + play version; SSE step events.
- **Gate:** `make test` exits 0.

#### `APPROVE` — Approvals & run UI
- **Owns:** `apps/web/**` only
- **Must not touch:** `packages/**`, `sql/**`, `tests/**`
- **Tasks:** approvals queue with reason capture and expiry; run detail page with
  step DAG, live logs, retry affordance, SSE wiring; approve/deny actions that
  resume the paused play; audit trail view per run.
- **Gate:** `npm run typecheck && npm run build` exit 0.

---

### WAVE 5 — Phase 7 (parallel: 3 agents + Orchestrator)

#### `REPORT` — Report builder & exports
- **Owns:** `packages/fabric/report*`, `packages/core/provenance.py` (read-only
  unless a gap is proven), `templates/**`, `tests/test_report*.py`
- **Must not touch:** `apps/web/**`, `Makefile`
- **Tasks:** report builder with templates; **confidence lexicon enforcement** (a
  claim may not be stated more strongly than its evidence supports); methodology
  section auto-lists actual tools and runs — no manual typing; Typst/DOCX/Markdown
  export; BagIt bundle with hashes; per-entity dossier export; GEXF/CSV graph export.
- **Acceptance:** bundle verifies with `bagit.py`; every cited hash present;
  methodology auto-lists real runs.
- **Gate:** `make test` exits 0.

#### `SEARCH` — Search router & raw/SQL modes
- **Owns:** `packages/fabric/search.py`, `packages/fabric/indexer.py`,
  `tests/test_search*.py`
- **Must not touch:** `apps/web/**`, `sql/**`
- **Tasks:** router across pg / meili / ripgrep / duckdb; raw mode finds a string
  **inside a captured PDF**; SQL mode is **read-only** — an attempted write fails at
  the DB role (not at a Python check); degraded-mode behaviour defined and visible.
- **Gate:** `make test` exits 0.

#### `EXPORT-WEB` — Reporting UI
- **Owns:** `apps/web/**` only
- **Tasks:** report builder page, export download flows, dossier view, confidence
  badges driven by the lexicon (presentation only — no confidence computation in the
  browser), export history with hashes displayed.
- **Gate:** `npm run typecheck && npm run build` exit 0.

---

### WAVE 6 — Phase 8 (parallel: 3 agents + Orchestrator)

#### `OPS` — Backup, restore & retention
- **Owns:** `scripts/backup*`, `scripts/restore*`, `infra/systemd*`,
  `Makefile` (backup targets), `tests/test_backup*.py`
- **Must not touch:** `apps/web/**`, `packages/**`
- **Tasks:** restic 3-2-1; `make backup`, `backup-check`, `restore-drill`,
  `restore-drill-db`; restore into a fresh DB reproduces a case **byte-for-byte
  (hashes match)**; retention job per class (`ephemeral` 30d, `standard` 1y,
  `litigation_hold`, `client_delivery`); disk-pressure path triggers **before**
  writes fail (alert 85%, block archive jobs 85%, hard-stop non-essential 95%).
- **Gate:** `make restore-drill-db` exits 0 and row/hash comparison matches.

#### `HARDEN` — Audit chain, abuse guards, SBOM
- **Owns:** `packages/fabric/audit*`, `packages/api` rate-limit middleware,
  `scripts/verify_audit_chain.py`, `tests/test_audit*.py`, `tests/test_ratelimit*.py`
- **Must not touch:** `apps/web/**`, `docs/**`
- **Tasks:** audit hash-chain verifier — **tampering one row is detected**; rate
  limiting / abuse guards on auth and write routes; dependency license scan
  (AGPL components stay as separate processes, never imported into core); SBOM
  (CycloneDX) generation; no unresolved copyleft conflict.
- **Gate:** `make test` exits 0 and the verifier detects an injected tamper in test.

#### `GOV` — Runbooks, threat model & governance docs
- **Owns:** `docs/**` **only** (runbooks, threat model, DPIA template, governance)
- **Must not touch:** any code file
- **Tasks:** runbooks for `tor-down`, `disk-full`, `db-corrupt`,
  `evidence-hash-mismatch`, `opa-down`, `adapter-crash-loop`, `csam-encounter`,
  `subject-access-request`, `urgent-client-export`; STRIDE threat model; tabletop
  exercise record for the CSAM runbook (**no real material**); DPIA template per
  engagement type; key-rotation runbook (age/SOPS).
- **Gate:** `make test` still exits 0 (docs-only change must not break links/checks).

---

### 5.1 Optional specialist agents (spawn on demand, not part of a wave)

| ID | When to spawn | Owns |
|---|---|---|
| `QA-E2E` | any wave's UI acceptance needs proof | `tests/e2e/**`, Playwright config |
| `A11Y` | Phase 3/4/5 UI review | runs Lighthouse/axe, **reports only**, edits nothing |
| `DOCS-RECON` | docs drift from code | `docs/**`, reports mismatches |
| `PERF` | Phase 4/7 perf boxes | `tests/perf/**`, k6/locust scripts |

---

## 6. Agent brief template

When spawning, always include: mission, **owns**, **must not touch**, task list,
acceptance criteria, gate command, the invariants from §3, the relevant §4 contract
table, and the line *"report files touched, gates with exit codes, and anything you
could not do and why."*

Never spawn an agent without an explicit file-ownership boundary. Overlapping
ownership is the primary failure mode of multi-agent execution.

---

## 7. Integration protocol

```
spawn wave agents in parallel
        │
        ▼
each agent runs its own gate, reports
        │
        ▼
Orchestrator reconciles reports against §4 acceptance
        │
        ├─ mismatch in an agent-owned file ──► hand back to that agent
        ├─ mismatch in an Orchestrator-owned file ──► Orchestrator fixes
        └─ missing dependency across agents ──► Orchestrator implements the seam
        │
        ▼
Orchestrator runs the FULL gate:
    make test && pytest && npm run typecheck && npm run build   (all exit 0)
        │
        ▼
manual smoke against a real case (never a mock)
        │
        ▼
update docs/CHANGELOG/CONTRIBUTING, tick acceptance boxes with evidence
        │
        ▼
commit (descriptive, multi-line) ──► next wave
```

**A wave is not done when its agents are done. It is done when the full gate passes,
the manual smoke passes, and the docs record the evidence.**

---

## 8. Commit conventions

- Descriptive subject line, body explaining *why*.
- One logical change per commit.
- Never commit `.env`, secrets, `tools/`, or recorded fixtures that contain live
  personal data.
- Tick acceptance boxes in `docs/04-delivery-plan.md` **with the concrete evidence**
  (test name, command output, measured number) — the existing entries for Phases 0–2
  show the required style.

---

## 9. Definition of done (per feature) — from `docs/04-delivery-plan.md` §7

A feature is done when:

1. Its disposition (Adopt/Wrap/Glue/Build) is documented and justified.
2. It emits/consumes the canonical contract, or its divergence is explained.
3. Provenance is preserved end-to-end (source, hash, time, taint, basis).
4. Policy behaviour is tested — **both allow and deny**.
5. Degraded-mode behaviour is defined and visible in the UI.
6. It appears in the audit log if it changes state.
7. It has a runbook entry if it can fail operationally.
8. Docs are updated (`docs/` is the source of truth, not the chat).

---

## 10. Known state at time of writing

- **Branch:** `master`. Head: `221d21c` — *Add changelog, contributing, code of
  conduct, and security policy*.
- **Closed:** Phase 0 (`0e65930`, `4475073`), Phase 1 (`4475073`), Phase 2
  (`49862fc`, `2d18cba`).
- **Green:** `make test` exits 0 — adapter SDK selftest, **238** Python tests,
  `anon_check.py --no-net`, `opa test` **24/24**.
- **Not yet present:** `apps/web/`, `make api`, `make web`.
- **Undefined so far:** `MERIDIAN_SESSION_SECRET`, `MERIDIAN_REQUIRE_AUTH`.
  `MERIDIAN_INTERNAL_TOKEN` is unset (API is loopback-open).
- **Seed:** workspace `demo`, case `MRD-2026-0001` (`sql/003_seed.sql`);
  `app_user` rows exist with **no password** until `scripts/set_password.py` runs.
- **Recurring risk:** the npm registry's first request can exceed 25 s — retry
  before concluding it is unreachable.

---

## 11. Success at the end of the plan

> One operator on a 6.7 GB laptop can: open a case, run three plays, watch a
> ransomware group, attach a claim to the case, verify and export evidence, navigate
> the graph, merge two entities safely, and produce a confidence-graded report — with
> every fact traceable to a hash, and **no downloaded breach archives anywhere on
> disk.**

Work wave by wave. Do not start Wave N+1 until Wave N has passed its full gate.
Report honestly — a blocked acceptance box is a success, a faked one is a failure.
