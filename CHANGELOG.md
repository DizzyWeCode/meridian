# Changelog

All notable changes to MERIDIAN are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
MERIDIAN is not yet tagged. The version numbers below are documentary checkpoints
aligned with the phase plan in [`docs/04-delivery-plan.md`](docs/04-delivery-plan.md);
the commit range is the authoritative record. The project intends to adopt
[Semantic Versioning](https://semver.org/spec/v2.0.0.html) once the console ships.

## [Unreleased]

### Added

- **Phase 4 Graph & Entity Resolution (`packages/core/er.py`, `packages/fabric/graph.py`,
  `packages/api/routes/{graph,entities}.py`, `apps/web/app/(console)/graph/page.tsx`):**
  - Pure L3 ER scoring (`er.py`) with explainable reasons and mandatory human
    approval for `person` merges.
  - L2 `graph.py` + `/v1/graph/{subgraph,neighbors,path,centrality,views}` and
    `/v1/er/candidates`, `/v1/entities/{merge,split}` with bitemporal `as_of`
    filtering, `networkx` shortest path + observation provenance chain, and
    reversible merge/split writing `before_keys`/`after_keys` to `audit_log`.
  - OPA Rego rules (`policy/meridian.rego`, 39/39 tests + `tests/test_policy.py`)
    enforcing person-merge approval/reversibility, `as_of` temporal non-leakage,
    and Tier-C `graph_export` fail-closed guards.
  - Cytoscape.js `GraphCanvas` (`/graph` filter rail, `as_of` slider, shift-click
    shortest path, double-click neighbor expand, PNG/GEXF/CSV export) and
    `ERQueuePanel` merge/split UI.

- **Phase 3 Console Shell (`apps/web/`):** Next.js 16 App Router operator console
  with grouped 12-item sidebar (*Investigation*, *Monitoring & Ops*, *Governance*),
  active-case Topbar switcher, `⌘K` command palette, `?` shortcut sheet,
  `no-slop-ui` dark instrument theme, and all Phase 3 routes (`/`, `/login`,
  `/cases`, `/cases/[id]`, `/entities/[kind]/[...value]`, `/evidence`,
  `/search`, `/approvals`, `/audit`, `/tools`, `/settings`, plus honest
  `EmptyState`s on `/graph`, `/dls`, `/runs`, `/reports`).
- **Phase 3 Auth, Evidence & Console API (`packages/api/auth.py`, `packages/api/app.py`,
  `packages/fabric/queries.py`, `scripts/set_password.py`):** PBKDF2-SHA256
  password hashing, HMAC-signed `meridian_session` cookies, `MERIDIAN_REQUIRE_AUTH=1`
  gating (preserving dev-open when unset), `owner`/`analyst` write RBAC
  (`reviewer`/`readonly` 403), workspace scoping, `/v1/auth/*`, `/v1/stats`,
  `/v1/audit`, `/v1/evidence` (metadata + custody only, closed `A|B|C` taint
  validation), `/v1/approvals`, and `tests/test_api_auth.py`.
- **Makefile & Env:** `make api`, `make web`, `.venv` auto-detection in `PYTHON`,
  and `MERIDIAN_SESSION_SECRET` / `MERIDIAN_REQUIRE_AUTH` documented in `.env.example`.

- **HTTP acceptance suite** (`tests/test_api.py`, 6 tests): health, double-ingest
  idempotence, full provenance on `GET /v1/entities/{kind}/{value}/observations`,
  Postgres-only search fallback, the `/v1/tools` registry, and route-order
  coverage. These close the last Phase 1 acceptance items that were previously
  proven only at the DB layer. Skipped automatically when Postgres is
  unreachable, so a bare checkout still runs `make test`.
- **Governance docs:** `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`,
  and this `CHANGELOG.md`.

### Fixed

- **Entity route shadowing** (`packages/api/app.py`): the
  `/v1/entities/{kind}/{value:path}` catch-all was registered before the
  `/observations` and `/neighbors` suffix routes. Because `{value:path}`
  matches slashes, it swallowed them and those endpoints always returned 404
  from the single-entity handler. The catch-all is now registered last, with a
  NOTE explaining why, and pinned by
  `test_entity_catch_all_and_neighbors_resolve`.

### Changed

- **Tier C is now storable.** Credential and breach findings are kept instead of
  being dropped at every layer. The taint vocabulary is closed at `A|B|C` and all
  three are retained; enforcement moved from "refuse C" to "refuse anything
  outside the vocabulary":
  - `packages/core/vocab.py` — `STORABLE_TAINTS = ("A","B","C")`.
  - `packages/core/models.py`, `packages/adapters/base.py` — generic
    not-storable message; `_STORABLE`; an adapter capped below `C` still raises
    `TaintViolation` on a C observation. `Context` now requires `EGRESS_MODE=tor`
    for any `taint_max` of `B` or `C`.
  - `sql/001_core.sql`, `sql/002_dls.sql` — every `taint` CHECK widened to
    `IN ('A','B','C')`; new `sql/005_tier_c_storable.sql` re-applies them on
    existing databases (001 uses `CREATE TABLE IF NOT EXISTS`, so a widened
    CHECK never invalidates rows).
  - `policy/meridian.rego` — `storable_taints := {"A","B","C"}`; the deny reason
    `tier_c_never_stored` became `taint_not_storable` and fires only for
    out-of-vocabulary taints.
  - Fetch-side controls are unchanged: `payload_extension_forbidden` and the
    SDK's extension/size/content-type guards still refuse payload archives, so
    "never *download* a dump" still holds. CSAM handling is reframed as
    stop-and-report (`docs/04-delivery-plan.md` § 5.3), with the fetch gate and
    runbook as the structural controls.
  - `make db-check` now proves `taint='C'` is stored and `taint='Z'` is rejected.
  - Known gap, unchanged by this entry: OPA `tier_b_export_requires_approval`
    gates export only for `taint == "B"`, so exporting a `C` record is not
    approval-gated.

### Planned

- **Phase 3 — Console shell.** Next.js App Router console against the existing
  FastAPI `/v1` surface: sidebar information architecture, ⌘K palette, dashboard
  KPIs, cases table/board, Case Workbench tabs, global search, session-cookie auth
  with workspace and role scoping. Acceptance criteria are in
  [`docs/04-delivery-plan.md` § Phase 3](docs/04-delivery-plan.md#phase-3--console-shell-3-weeks).
- **Phase 4 — Graph and entity resolution UI.** Neighbour/path API, Cytoscape
  canvas, ER candidate queue, reversible merges, bitemporal `as_of` view.
- **Phase 5 — DLS Watch and Tor isolation.** Tier-B leak-site metadata adapters,
  approval-gated fetching, watch rules, egress-status UI.

No code for these phases exists in the tree yet. This entry is a plan, not a
release note.

## [0.2.0] — 2026-12-11 — Phase 2: adapter fleet

Committed in `80dc2bc..4c0a56d`. The fabric now speaks to the real world through
nine production adapters with offline contract coverage.

### Added

- **Adapter SDK extensions** (`packages/adapters/base.py`): `BlockedError`,
  `stable_hash`, `require_binaries`, `CliResult`/`run_cli`, `proxy_env`,
  `require_tor`, `persist_envelopes`, and a richer `run_adapter` supporting
  adapter-specific argparse options and exit codes `0`/`2`/`3`.
- **HTTP adapters:** `ransomwatch` (community scraper JSON) and `ransomlook`
  (recent claims API), both Tier A, metadata only, Tor-routed through `Context`.
- **Local CLI adapters:** `exiftool` (evidence metadata) and `ripgrep` (raw search
  over the CAS), both no-network and blocked cleanly when the binary is absent.
- **Network discovery adapters:** `subfinder` (passive subdomains) and `httpx`
  (authorized HTTP fingerprinting), both Tor-routed and guarded per target.
- **Identity adapters:** `sherlock` (username enumeration) and `holehe` (email
  registration checks), both Tor-routed through `Context`.
- **`archivebox`** on-demand capture adapter with an explicit `requires` entry.
- **Offline contract suite** (`tests/test_adapters_contract.py`, 43 tests) driving
  every adapter from recorded fixtures under `tests/fixtures/` with injected fake
  runners and resolvers. No live network.
- **Idempotency proof** (`tests/test_fabric_integration.py`): the recorded
  `ransomwatch` batch is ingested twice against Postgres; the second pass is fully
  deduplicated on `(adapter, source_hash)` with identical observation IDs.
- **`make demo-adapter-<name>`** targets for every Phase 2 adapter, plus a shared
  SDK self-test target.

### Changed

- All nine Phase 2 registry entries are now `status: ready`; `archivebox` declares
  `requires: [archivebox]`.
- `make migrate` applies `sql/001`, `002`, and `004` idempotently.
- Test suite grew from 185 to 229 tests. `pytest` reports `229 passed`;
  `make test` runs the unittest suite, the adapter self-test, the static anonymity
  audit, and 23 Rego assertions.

### Documentation

- Added [`docs/06-spiderfoot-ng-lessons.md`](docs/06-spiderfoot-ng-lessons.md) and
  reconciled the SpiderFoot registry entry with its adoption boundaries.
- Marked Phase 2 acceptance criteria complete in the delivery plan with evidence.

### Security

- Every network adapter requires `EGRESS_MODE=tor` via `ctx.require_tor()`; there is
  no clearnet fallback.
- `httpx_probe` re-runs the egress guard on every supplied URL as defence in depth.
- Missing CLI binaries produce a structured `blocked` result and exit `3`; they do
  not crash or fall back to a direct network path.
- Payload-extension and taint gates are unchanged and covered by the contract suite.

## [0.1.0] — 2026-12-10 — Phase 1: core spine

Committed in `f4ac9a1`, `cb6449b`, `278227f`.

### Added

- **`packages/core`:** observation envelope and validation, canonical vocabulary,
  entity keys, normalizers for domain/email/phone/username, extraction helpers.
- **`packages/fabric`:** connection and migration helpers, idempotent writer with
  `(adapter, source_hash)` deduplication, provenance queries, entity indexer, and a
  search router with Postgres FTS fallback when Meilisearch is unavailable.
- **FastAPI read/write API** (`packages/api/app.py`): health, cases, observations,
  entities and neighbours, search, and tool inventory. Reads stay open on loopback;
  mutations require the internal bearer token when configured.
- **JSON CLI** (`packages/cli/meridian.py`): `ingest` and entity/case inspection
  commands for scripted operation without the console.

### Fixed

- Tor volume ownership is hardened across container restarts (`a16d6ae`).
- The host egress allowlist persists across reboots (`cf09f62`).
- The incident check no longer false-fails when the nft ruleset is unreadable
  (`4e35f05`).

## [0.0.1] — 2026-12-09 — Skeleton and operating model

Initial commit `5668893`.

### Added

- Monorepo layout for `packages/`, `sql/`, `policy/`, `plays/`, `infra/`, `scripts/`,
  and `tests/`.
- Lite-profile `docker-compose` for Postgres, Redis, Meilisearch, and a hardened,
  client-only Tor SOCKS container with circuit isolation and loopback-only ports.
- Canonical PostgreSQL schema with database-level Tier C rejection
  (`sql/001_core.sql`, `sql/002_dls.sql`, `sql/003_seed.sql`).
- OPA policy bundle and tests encoding the legal boundary (`policy/`).
- Anonymity audit, encrypted restic backup/restore drills, systemd user units,
  root-owned nftables egress allowlist, and an incident-check script.
- Host-compromise runbook and the initial operator README.

### Security

- `EGRESS_MODE=tor` is the default; direct egress fails closed unless
  `MERIDIAN_ALLOW_CLEARNET=1` is set deliberately.
- DNS resolves at the Tor exit, per-run circuits use isolated SOCKS credentials,
  and cleartext clearnet HTTP is refused.
- `.env`, `data/`, coverage output, and Python caches are ignored by git.
