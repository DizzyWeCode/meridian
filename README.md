# MERIDIAN

**A local-first, integration-first investigative OSINT workstation for a solo PI / small team.**

MERIDIAN is not a scraper collection and not a from-scratch reimplementation of twenty
tools. It is an **integration fabric**: one case-centric console, one canonical entity
model, one provenance ledger, one policy gate — wrapped around the best free tools that
already exist. We write code only for the seams that no upstream project provides.

> Design rule: **if a mature tool already does it, we adopt or wrap it. We build only
> the contract, the canonical model, the provenance/taint ledger, the policy gate, the
> orchestrator, the search router, and the UI shell.** That is the whole from-scratch
> budget, and it is deliberately small.

---

## 1. The thesis in one picture

```
                        ┌──────────────────────────────────────────────┐
                        │              MERIDIAN CONSOLE                │
                        │   Next.js · ARTEX-pattern UI · ⌘K · dense    │
                        │   Dashboard · Cases · Entity · Graph · DLS   │
                        │   Evidence · Quarantine · Approvals · Report │
                        └───────────────▲──────────────────────────────┘
                                        │ REST + SSE
                        ┌───────────────┴──────────────────────────────┐
                        │              MERIDIAN CORE (FastAPI)         │
                        │  cases · entities · ER · bitemporal edges    │
                        │  provenance ledger · search router · jobs    │
                        └───┬───────────┬───────────┬───────────┬──────┘
                            │           │           │           │
                    ┌───────▼──┐ ┌──────▼─────┐ ┌───▼─────┐ ┌───▼────────┐
                    │ ADAPTER  │ │  POLICY    │ │ EVIDENCE│ │  ORCHESTR. │
                    │   SDK    │ │  (OPA)     │ │  STORE  │ │  (plays)   │
                    └────┬─────┘ └────────────┘ │ sha256  │ └────┬───────┘
                         │                     │ CAS+bag │      │
        ┌────────────────┼──────────────┐      └─────────┘      │
        │                │              │                        │
   ┌────▼────┐     ┌─────▼─────┐  ┌─────▼──────┐          ┌──────▼──────┐
   │ Python  │     │  CLI      │  │  SERVICE   │          │  Postgres   │
   │ libs &  │     │ wrappers  │  │ adapters   │          │  Meili      │
   │ APIs    │     │ (rg, exif,│  │ (SpiderFoot│          │  OPA binary │
   │         │     │  yt-dlp…) │  │  ArchiveBox│          │  Tor SOCKS  │
   └─────────┘     └───────────┘  │  changedet)│          └─────────────┘
                                  └────────────┘
```

Everything on the bottom row is **somebody else's software**. MERIDIAN's job is to make
them speak one language, remember where every fact came from, and refuse to do the
things that are illegal or unwise.

---

## 2. What "integration-first" actually means here

Every capability is classified with one of five dispositions. This vocabulary is used
throughout the docs and in code review.

| Disposition | Meaning | Examples |
|---|---|---|
| **Adopt** | Run the upstream project as-is, unmodified. | Postgres, Meilisearch, OPA, Tor, ArchiveBox, changedetection.io, SpiderFoot, Datasette, restic, Miniflux, ntfy |
| **Wrap** | Thin subprocess adapter around a CLI; parse its JSON/CSV/NDJSON. | ripgrep, exiftool, sherlock, maigret, holehe, subfinder, httpx, yt-dlp, gallery-dl, pandoc, tesseract, binwalk |
| **Glue** | Thin HTTP client around a public API; normalize the response. | ransomware.live, ransomlook, ransomwatch (git), crt.sh, urlscan, HIBP, Hudson Rock, blockchair |
| **Fork** | Patch upstream only when a real bug blocks us; keep diffs tiny and upstreamable. | rarely used; forbidden as a habit |
| **Build** | Write it ourselves because no upstream exists or because it *is* the product. | Tool contract/registry, canonical schema + normalizer, provenance/taint ledger, entity resolution policy, OPA bundle, orchestrator, search router, UI shell |

**Build budget (hard limit).** Seven artifacts, listed above. If a proposed feature is
not one of those seven, the first question in design review is "which existing tool are
we wrapping?" A feature that cannot answer that question does not get built.

See `docs/02-tool-inventory.md` for the full inventory with licenses and exact seams.

---

## 3. Hardware reality (this machine)

| Resource | Value | Consequence |
|---|---|---|
| RAM | 6.7 GB total (~3.3 GB available) | **Lite profile is mandatory.** No Elastic, no Neo4j, no Temporal, no OpenSearch by default. |
| Disk | 42 GB free of 468 GB | Evidence + archives + Docker images are the budget. Enforce retention & prune. |
| CPU | 12 cores | Plenty for subprocess adapters and local LLM (small model). |
| Installed | Docker 29.6, Node 24.14, Python 3.13, Postgres 18.6, Redis 8.0.5, Tor 0.4.9, git 2.53 | Great starting point. |
| Missing | Go | Don't require it. Prebuilt static binaries only (OPA, subfinder, httpx ship them). |

**Profiles**

| | Lite (default, this machine) | Full (≥32 GB RAM, ≥200 GB disk) |
|---|---|---|
| Metadata DB | Postgres 18 (native or container) | same |
| Search | Postgres FTS + optional Meilisearch | OpenSearch |
| Graph | Postgres recursive CTE + Cytoscape | Neo4j |
| Workflow | Postgres-backed queue + APScheduler | Temporal |
| Objects | Filesystem CAS | MinIO / S3 |
| Archiving | ArchiveBox single-container | ArchiveBox + pywb replay |
| LLM | Ollama `qwen2.5:7b-instruct` (optional) | larger model |
| Est. idle RAM | ~1.6–2.2 GB | 12–20 GB |

Lite profile is the target of every acceptance criterion. Full profile is a
configuration change, not a rewrite.

---

## 4. Legal posture (non-negotiable)

MERIDIAN is built for **lawful** investigative work: licensed PI, authorized security
assessment, journalism, research, due diligence. The code enforces the boundary rather
than trusting the operator to remember it.

**Leak-site tiers**

| Tier | Content | Allowed? | Enforcement |
|---|---|---|---|
| **A** | Aggregated public metadata (ransomware.live, ransomlook, ransomwatch) | Yes | normal collection, `taint='A'` |
| **B** | Tor leak-site *metadata only*: group name, victim claim, dates, sector, country, file-tree *names*, wallet addresses, contact handles | Yes, isolated + approval-gated | `taint='B'`, Tor-only egress, approval record |
| **C** | Stolen data payloads, victim PII dumps, credentials, CSAM, anything that is the *content* of a breach | Stored, classified `taint='C'` — credential findings are kept, not dropped | DB `CHECK`, OPA `storable_taints`, SDK `_STORABLE`, payload-fetch gate |

The taint vocabulary is enforced in three independent places, and all three must
agree (see `packages/core/vocab.py`):

1. **Database:** `CHECK (taint IN ('A','B','C'))` on `evidence`, `observation`,
   `tool.taint_max`, and the DLS tables. `make db-check` proves `taint='C'` is
   stored and an unknown taint (`taint='Z'`) is rejected.
2. **Policy:** OPA denies `store_evidence` for any out-of-vocabulary taint
   (`taint_not_storable`); `fetch_url` still refuses payload-shaped URLs
   (`payload_extension_forbidden`).
3. **Adapter SDK:** `ctx.emit()` rejects out-of-vocabulary taints and anything
   above the manifest's `taint_max` ceiling; the Tor fetcher refuses
   content-type / extension / size patterns that indicate a payload.

Storage ≠ collection: Tier C content is not *downloaded*. The fetch gate still
refuses payload archives, so C enters only when a tool reports it (e.g. a
credential finding), and it is retained rather than discarded.

CSAM remains a stop-and-report situation: never fetch it, never copy it, record
*that a URL existed*, stop, and follow the reporting runbook
(`docs/04-delivery-plan.md § Governance`).

### 4.1 Anonymity posture (default ON)

Maximum anonymity is a first-class requirement, so the safe path is the default path:

- **Every adapter fetches through Tor**, including Tier-A clearnet feeds — not just
  `.onion` sources. `EGRESS_MODE=tor` is the default; direct egress fails closed unless
  `MERIDIAN_ALLOW_CLEARNET=1` is set deliberately.
- **DNS resolves at the exit** (`rdns=True`), so local resolvers never see investigated
  hostnames.
- **Per-run Tor circuits**: random SOCKS credentials feed `IsolateSOCKSAuth`, so
  concurrent runs never share a circuit.
- **No fingerprintable client**: generic browser UA, no product/contact string, callers
  cannot override it, and query strings are redacted from logs.
- **Cleartext clearnet HTTP is refused** (onion HTTP is fine — it never leaves Tor).
- **Redirects are re-validated** on every hop; payload extensions and oversize responses
  are refused.
- **Hardened client-only Tor container**: read-only, capability-dropped,
  `no-new-privileges`, SOCKS published on loopback only, safe logging, padding,
  `SocksPolicy reject *`.
- **All local ports bind `127.0.0.1`**; the UI loads no remote fonts, analytics, or CDN
  scripts, and onion links never become direct `<a href>` navigation.

Verify any time with `make anon-check` (live exit + `IsTor: true`) or
`make anon-check-config` (offline). The full threat model — including what anonymity
**cannot** guarantee, such as global traffic correlation and host compromise — is in
`docs/05-anonymity.md`.

---

## 5. What's in this repo right now

```
meridian/
├── README.md                      ← you are here
├── Makefile                       ← lifecycle + backup + systemd + egress + incident
├── .env.example
├── .gitignore                     ← secrets, data, volumes, backups never committed
├── docs/
│   ├── 01-architecture.md         ← fabric, contracts, data model, ER, provenance
│   ├── 02-tool-inventory.md       ← every tool, license, disposition, seam
│   ├── 03-ui-spec.md              ← screen-by-screen ARTEX-style console
│   ├── 04-delivery-plan.md        ← phases, acceptance criteria, testing, ops, governance
│   ├── 05-anonymity.md            ← threat model, enforced guarantees, residual risk
│   ├── 06-spiderfoot-ng-lessons.md ← adopt/refuse decisions for the SpiderFoot service
│   └── runbooks/
│       └── suspected-host-compromise.md  ← preserve → contain → rotate → rebuild → restore
├── infra/
│   ├── docker-compose.lite.yml    ← Postgres, Redis, Meilisearch, hardened Tor
│   ├── tor.Dockerfile             ← client-only Tor image
│   ├── torrc.hardened             ← circuit isolation, safe logging, loopback-only SOCKS
│   ├── systemd/                   ← target, stack/tor/api/web, backup + anoncheck timers
│   ├── systemd-root/              ← boot-time egress allowlist (root unit)
│   └── nftables/
│       └── meridian-egress.nft    ← host egress allowlist (output hook)
├── scripts/
│   ├── anon_check.py              ← anonymity audit (config + live Tor exit check)
│   ├── backup.sh / backup_init.sh / backup_check.sh   ← restic, encrypted at rest
│   ├── restore_drill.sh / restore_live.sh             ← rehearsal + guarded live restore
│   ├── install_systemd.sh         ← render + install user units
│   ├── install_egress_unit.sh     ← install boot-time root egress unit
│   ├── nft_apply.sh / nft_verify.sh / nft_rollback.sh ← root-only egress ops
│   └── incident_check.sh          ← fast offline post-incident sweep
├── sql/
│   ├── 001_core.sql               ← canonical schema + taint constraints
│   └── 002_dls.sql                ← leak-site metadata schema
├── policy/
│   ├── meridian.rego              ← decision engine, the legal boundary in code
│   └── meridian_test.rego         ← tests that prove the boundary holds
├── packages/
│   └── adapters/
│       ├── base.py                ← adapter protocol, manifest, egress-governed ctx
│       └── ransomware_live.py     ← a real, working Tier-A adapter
├── plays/
│   └── dls_watch.yaml             ← declarative scheduled workflow
└── tests/
    ├── test_boundaries.py         ← boundary + schema + adapter tests
    └── test_ops.py                ← backup, restore, systemd, nft, runbook tests
```

This is a **skeleton with teeth**: the schema, policy tests, adapter contract and one
adapter actually run. It is not a mock. The docs are the plan; this code is the first
honest slice of it.

---

## 6. Quickstart (lite profile)

```bash
cd meridian
cp .env.example .env            # set POSTGRES_PASSWORD, MERIDIAN_SECRET
make up                         # postgres + redis + meili, memory-capped
make migrate                    # apply sql/001..002 (idempotent)
make seed                       # create workspace + first case
make db-check                   # prove taint=C is stored, unknown taints rejected
make opa-test                   # prove the legal boundary holds
make tor-up                     # build + start hardened Tor (egress default)
make anon-check                 # verify the Tor exit + anonymity config
make api                        # FastAPI on :8080   (Phase 3)
make web                        # Next.js on :3000   (Phase 3)
```

Host ports default to **5433 (Postgres), 6380 (Redis), 7701 (Meilisearch)**
so they never collide with a desktop install of those services. Override with
`POSTGRES_PORT`, `REDIS_PORT`, `MEILI_PORT` in `.env`. On first boot the
`postgres` container also runs `sql/001..003` via `/docker-entrypoint-initdb.d`;
`make migrate` then re-applies them harmlessly.

First end-to-end proof of life (Phase 5, once the orchestrator lands):

```bash
make run PLAY=dls_watch           # pulls Tier-A feeds, normalizes, indexes
curl -s localhost:8080/api/dls/claims?since=24h | jq '.items[:3]'
```

Until then, the reference adapter and the schema are the proof of life:

```bash
make demo-adapter                 # live Tier-A fetch via Tor, 5 claims, no writes
make test                         # 80 tests + 23 Rego tests + static anon audit
```

Operations, once you have real data to protect:

```bash
make backup-init                  # create restic password (0600) + repo
make backup                       # encrypted nightly snapshot (DB + .env + CAS)
make backup-check                 # verify repo opens and data is intact
make restore-drill-db             # rehearse a full restore into a scratch DB
make systemd-enable               # install units + backup/anoncheck timers
sudo make nft-install             # persist egress allowlist across reboots
make incident-check               # fast sweep after anything suspicious
```

See `docs/04-delivery-plan.md` §4 and `docs/runbooks/` for the operating model.
The backup password lives at `~/.config/meridian/restic-password` and must never
sit beside the repository — losing it loses every snapshot.

---

## 7. Reading order

1. `docs/01-architecture.md` — how the fabric fits together and the contracts that make it true.
2. `docs/02-tool-inventory.md` — the actual tools and how each one plugs in.
3. `docs/03-ui-spec.md` — the console, screen by screen.
4. `docs/04-delivery-plan.md` — the phased plan, tests, ops, and legal gates.
5. `docs/05-anonymity.md` — threat model, enforced guarantees, and residual risk.
6. `docs/06-spiderfoot-ng-lessons.md` — what to adopt from SpiderFoot, what to refuse, and how the adapter is bounded.
