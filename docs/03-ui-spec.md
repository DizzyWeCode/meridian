# 03 — Console Specification

The console is where the fabric becomes usable. It borrows ARTEX's information
architecture and interaction patterns (which are proven and dense), and replaces its
offensive-pentest domain with investigative casework. We do **not** copy ARTEX code
wholesale; we reuse its *design decisions*. Stack: Next.js (App Router) + TypeScript +
Tailwind + TanStack Query + Zustand + `cmdk` + Cytoscape.js + Recharts.

---

## 0. Design principles

1. **Density over decoration.** This is an instrument, not a landing page. 13–14 px base,
   compact row heights (32–36 px), tabular numerals, monospace for identifiers.
2. **Provenance is always one click away.** Every fact chip, row, and graph node can open
   its source observation. No orphan data on screen.
3. **Taint is visible.** A/B/C badges on every artifact; C-tainted rows are marked
   distinctly so breach content is never mistaken for metadata.
4. **Keyboard-first.** Global ⌘K; `g d` dashboard, `g c` cases, `g l` graph, `g w` DLS
   watch, `g e` evidence, `g a` approvals, `?` shortcut sheet.
5. **Dark by default, light optional.** Near-black `#0b0d10` canvas, one accent
   (amber `#f5a524` for action, cyan `#22d3ee` for links), semantic red/amber/green
   reserved for severity/status only.
6. **No modal sprawl.** Prefer split panes and side sheets; destructive actions are the
   only true modals.
7. **Every empty state teaches.** "No claims yet — run `dls_watch`" with the button.

Layout shell (mirrors ARTEX sidebar + content):

```
┌────────────┬──────────────────────────────────────────────────────────────┐
│  SIDEBAR   │  TOPBAR: case switcher · global search ⌘K · egress status ·   │
│            │          notifications · profile                             │
│  Dashboard ├──────────────────────────────────────────────────────────────┤
│  Cases     │                                                              │
│  Graph     │                                                              │
│  DLS Watch │                     ROUTED CONTENT                          │
│  Evidence  │                                                              │
│  Search    │                                                              │
│  Approvals │                                                              │
│  Tools     │                                                              │
│  Runs      │                                                              │
│  Reports   │                                                              │
│  Audit     │                                                              │
│  Settings  │                                                              │
└────────────┴──────────────────────────────────────────────────────────────┘
```

Sidebar shows live counters as small badges: Approvals (pending), Runs (active),
DLS (new since last visit).

---

## 1. Dashboard

Purpose: in 5 seconds, answer "what needs me now?"

```
┌ KPI ──────────┬ KPI ──────────┬ KPI ──────────┬ KPI ──────────┬ KPI ──────────┐
│ Active cases  │ New claims 24h│ Monitored grps│ Pending approv│ Evidence GB   │
│      4        │      17  ▲    │      38       │      2  ●     │     3.4       │
└───────────────┴───────────────┴───────────────┴───────────────┴───────────────┘
┌ Threat pulse (7d sparkline, claims/day, stacked by group) ──────┬ Alerts ─────┐
│                                                                 │ ● Acme in   │
│                                                                 │   lockbit3  │
│                                                                 │ ● New mirror│
├─────────────────────────────────────────────────────────────────┴─────────────┤
│ Recent activity (runs, merges, approvals, exports)              │ My tasks    │
│ 10:14 dls_watch completed · 41 obs · 3 new claims              │ □ Review ER │
│ 09:02 entity merge approved · person:J Smith                  │ □ Approve   │
└────────────────────────────────────────────────────────────────┴─────────────┘
```

- KPI cards: number, delta vs previous period, click-through to filtered view.
- Threat pulse: Recharts area/stacked bar; hover shows counts; click opens DLS Watch
  filtered to that day.
- Alerts: newest 5, with taint badge and "why" line; acknowledge inline.
- Activity: from `audit_log`; filterable.
- Degraded-mode banner appears here first if Tor/OPA/Meili is down.

---

## 2. Cases

Two modes toggled in the header: **Table** and **Board**.

**Table** columns: code · title · status · classification · entities · open tasks ·
last activity · owner. Dense, sortable, saved views.

**Board**: columns by status (Intake, Active, Review, Closed). Drag = status change,
audited.

**New case** sheet: code (auto), title, client/matter ref, classification, legal basis,
retention class, initial scope note. Creates the case + a starter play suggestion
(e.g. "domain investigation", "person profile", "DLS exposure check").

### Case Workbench (`/cases/{id}`)

Tabs, all deep-linkable:

| Tab | Contents |
|---|---|
| **Overview** | Summary (Markdown), key entities, risk, timeline mini, open tasks, linked plays, evidence counts by taint. |
| **Entities** | Table of entities with role, confidence, source count; add/merge actions. |
| **Timeline** | Unified chronological view: observations + edges + evidence + notes + claims. Filters by type/taint/confidence. |
| **Evidence** | Evidence list, hash verify, preview, export (BagIt), custody trail. |
| **Graph** | Embedded Cytoscape canvas scoped to case, with "open full graph". |
| **Tasks** | Simple kanban/list; each task can link an entity or evidence. |
| **Notes** | Markdown editor bound to the Obsidian vault folder for the case. |
| **Plays** | Available plays, run history, "run now" with param form. |
| **Report** | Draft builder (see §10). |

Header shows: case code/title, status pill, classification pill, ⌘K-scoped search,
"Add" menu (entity, note, evidence, task), overflow (settings, close case, export).

---

## 3. Entity 360 (`/entities/{id}`)

```
┌ Identity ──────────────────────────────────────────────┬ Risk / Confidence ──┐
│ ● Person  John A. Smith            [confirmed 0.96]    │ Risk: medium         │
│   aliases: J. Smith, johnny                            │ Sources: 7           │
│   keys: person:john a smith · email:jsmith@… · phone:… │ First seen: 2026-01  │
└────────────────────────────────────────────────────────┴──────────────────────┘
┌ Tabs: Overview · Relationships · Observations · Evidence · Appearances · Notes ┐
│ Overview: identifiers table, derived attributes, narrative summary             │
│ Relationships: grouped edge list (owns, employed_by, mentioned_in) with conf.  │
│ mini-graph of 1-hop neighbours (Cytoscape)                                     │
│ Observations: every row that touched this entity, with source + hash           │
│ Evidence: linked artifacts                                                      │
│ Appearances: which cases reference it                                           │
└─────────────────────────────────────────────────────────────────────────────────┘
```

Actions: merge into… (opens candidate search; requires approval), split, add note,
add to case, export entity dossier.

**Merge flow:** side-by-side comparison of both entities' keys, sources, and edges;
confirm shows exactly which keys/edges move. Writes `entity_merge`; reversible.

---

## 4. Link Graph (`/graph`)

Full-screen canvas, left filter rail, right inspector.

- **Canvas:** Cytoscape.js + fcose layout. Node shape by type, color by risk, size by
  degree. Edge style by predicate group (ownership solid, communication dashed,
  financial dotted). Taint shown as a ring on nodes containing B-only data.
- **Filters:** case, entity type, predicate, min confidence, as-of date (bitemporal
  slider), hide isolates.
- **Interactions:** click node → inspector; shift-click second node → shortest path
  highlight (networkx server call); box-select → bulk add to case / export subgraph;
  double-click → expand neighbours.
- **Inspector:** entity summary, top edges, "why connected" list of observations.
- **Save view** → `saved_view`, shareable within workspace.
- **Export:** PNG/SVG, GEXF (for Gephi), CSV edge list.

Performance: server returns ≤2,000 nodes per request with pagination by degree; the
canvas virtualizes. This is why Postgres CTEs suffice in lite profile.

---

## 5. DLS Watch (`/dls`)

The "data leak sites" surface, split into three views.

### 5.1 Pulse

- Monitored groups grid (cards): logo/initial, name, aliases, status (active/dormant/
  seized/rebranded), last post date, victim count 30d, mirrors count.
- Filter: status, sector, country, has-wallet, new-since.
- Click card → Group detail.

### 5.2 Claims

Dense table, the workhorse:

| Date | Group | Victim | Sector | Country | Status | Files (names) | Mirrors | Source |
|---|---|---|---|---|---|---|---|---|

- Filters: date range, group, sector, country, status (`listed`, `countdown`,
  `published`, `removed`, `denied`), taint (A/B/C), watch-rule match.
- Row expand: full metadata, file-tree **names only** (never contents), wallets,
  contact handles, mirrors, first/last seen, source hashes, "attach to case".
- Bulk: tag, add to case, export CSV, create alert rule from selection.
- **No download buttons for victim files.** The UI does not expose a payload path at all.

### 5.3 Group detail (`/dls/groups/{slug}`)

Header: name, aliases, status, first/last seen, onion mirrors (copy + open-in-Tor
[approval-gated]), contact handles, wallet list (with explorer links), affiliate notes.
Below: claims timeline, victim sector/country breakdown charts, related groups
(rebrands/splits), and "watch this group" toggle.

### Watch rules

Create a rule: predicate over claims (e.g. `country=GB AND sector IN (legal, finance)`)
→ channel (in-app, ntfy, email) + severity. Rules are data, evaluated by the
`evaluate_watch_rules` op after every DLS run. Alert appears in Dashboard + Alerts.

---

## 6. Search (`/search`)

One input, mode chips: **Entity · Full-text · Raw · SQL**.

- **Entity:** instant fuzzy results with type badges and "open".
- **Full-text:** Meili results grouped by entity/observation/evidence; snippet with
  highlight; taint badge.
- **Raw:** regex over CAS via ripgrep; shows file, line, context; "open in vault".
- **SQL:** embedded Datasette iframe (or DuckDB query box) over a read-only view of the
  case DB. Query history saved locally. **Never** a custom query builder.

Every result card: type · title · snippet · source · taint · confidence · "why".

---

## 7. Evidence Vault (`/evidence`)

- Table: hash (short, copy full), filename/origin, mime, size, taint, case, acquired,
  custody count, verified ✓/✗.
- Preview pane: image/PDF/text/HTML sandboxed; video/audio with transcript; unknown
  types show hex + exiftool output.
- Actions: verify hash (recompute), export (BagIt, policy-gated), link to entity,
  add to report, request deletion (retention).
- **Custody drawer:** append-only timeline of acquisition → transfers → exports, each
  with actor, time, hash.
- Integrity failure is loud: red banner, file quarantined, audit entry, alert.

---

## 8. Approvals (`/approvals`)

Queue of actions the policy engine paused. Each card:

```
┌ Tier-B fetch · run 8f2a · step "mirror_sweep" ────────────────────────────┐
│ Target: http://lockbit…onion/                      egress: tor (isolated) │
│ Purpose: enumerate victim claim metadata                                  │
│ Policy: allow_if approval AND taint_max=B AND via_tor                     │
│ Risk:    B · metadata only · no payload fetch                             │
│ Expires: 2026-12-09T12:00Z                                                │
│ [ Approve ]  [ Deny ]  [ Approve with note ]                              │
└───────────────────────────────────────────────────────────────────────────┘
```

- Approve/deny requires a reason; recorded with actor + timestamp in `approval` and `audit_log`.
- Categories that always route here: Tier-B Tor fetch, PII export, external share,
  paid API call over budget, entity merge of a person, deletion.
- Bulk approve is intentionally absent for Tier B and merges.

---

## 9. Tools, Runs, Audit

**Tools (`/tools`):** registry table — name, kind, version (installed vs manifest),
health, last run, success rate, rate limit, enabled toggle, "view manifest". Missing
binaries show install hint. This is the operational truth of the integration fabric.

**Runs (`/runs`):** list + detail. Detail shows the DAG of steps, per-step status,
duration, input params, output observation counts, logs (redacted), retry button.
Live via SSE.

**Audit (`/audit`):** append-only, hash-chained. Filter by actor/action/resource/time.
Hash chain verification button. Export CSV for client/legal.

---

## 10. Reports (`/reports`)

Template-driven, Bazzell-derived structure:

1. **Cover** — case, client, classification, author, date, hash of evidence manifest.
2. **Executive summary** — 1 page, confidence lexicon used explicitly.
3. **Scope & authority** — legal basis, authorization reference, limitations.
4. **Methodology** — tools used (pulled from `tool` registry + run history), data sources,
   time window. Auto-generated from provenance, not typed by hand.
5. **Findings** — each finding: claim, confidence band, evidence refs, narrative,
   contradictions.
6. **Entity sheets** — per-person/org face sheets (identifiers, relationships, sources).
7. **Timeline** — filtered significant events.
8. **Appendices** — evidence manifest (hashes), full source list, glossary.

Builder UI: left outline, center Markdown editor with `/` insert (entity, evidence,
finding, timeline), right live preview. Export: Typst→PDF, DOCX (`python-docx`),
Markdown, and a BagIt bundle with the manifest. Report drafts are versioned; finalizing
locks them and records a hash.

**Confidence lexicon is enforced**: the editor offers only `confirmed / probable /
possible / unconfirmed / lead`, and inserting an unsupported claim without an evidence
reference triggers a warning.

---

## 11. Settings

Workspace (name, timezone, retention defaults), users & roles, API tokens for adapters,
integrations (API keys for optional services, stored via SOPS/age), retention classes,
notification channels, backup status, profile (lite/full), and a danger zone (export
everything, purge workspace).

**Egress panel.** Anonymity is the default, so the panel leads with state rather than a
casual toggle:

| Control | Default | Behaviour |
|---|---|---|
| Tor egress status | on | Live indicator: `Tor exit <ip>` + last successful circuit. Red banner if Tor is down; adapters fail closed. |
| `EGRESS_MODE` | `tor` | Switching to `direct` requires typing `LOSE ANONYMITY` and shows a persistent amber banner for the rest of the session. |
| Strict onion-only | off | `MERIDIAN_TOR_STRICT=1`; clearnet hosts are refused. |
| Cleartext HTTP | off | `MERIDIAN_ALLOW_HTTP=1`; shows the malicious-exit warning inline. |
| Global rate limit | `2 rps` | Token bucket; per-adapter overrides listed beneath. |
| User-Agent | browser default | Read-only display. No product/contact string, and the field is not editable in the UI. |

Mirror of `make anon-check`: a "Run anonymity audit" button calls the same checks and
renders PASS/FAIL/WARN rows (torrc, loopback ports, `.env` perms, remote DNS, live
`IsTor`), with a link to `docs/05-anonymity.md`.

---

## 12. Component inventory (build once, reuse everywhere)

- `DataTable` — virtualized, column controls, saved views, CSV export.
- `EntityChip` — type icon, name, confidence dot, taint ring, click → entity.
- `ProvenancePopover` — source URI, hash, timestamps, legal basis, "open evidence".
- `TaintBadge`, `ConfidenceBar`, `StatusPill`, `SeverityDot`.
- `SplitPane`, `SideSheet`, `CommandPalette`, `FilterBar`, `EmptyState`.
- `GraphCanvas` — Cytoscape wrapper with the interaction contract above.
- `EvidencePreview` — sandboxed renderers per mime.
- `RunTimeline` — step DAG + live status.
- `MarkdownEditor` — with `/` entity/evidence insert.

These map almost 1:1 onto ARTEX's existing UI primitives (table, badge, graph, evidence
viewer, approval sheet), which is exactly why ARTEX is the right reference.

---

## 13. Accessibility & safety in UI

- Full keyboard navigation; focus never trapped without escape.
- Color is never the only signal (icons + text for severity/taint).
- Evidence preview in a sandboxed iframe with `sandbox` + CSP; never inline active content.
- Tor links are not `<a href>` (browsers can't); they are copy + "open in isolated
  browser" button that routes through the approved fetcher.
- **External links open only in Tor Browser**, never the system browser: clearnet links
  render as copy + "open in Tor Browser" with the destination shown; the console never
  window.open()s anything itself.
- **No remote fonts, analytics, telemetry, CDN scripts, or third-party embeds.** All
  assets self-hosted; the console must render correctly with networking disabled.
- **No live third-party previews** (link unfurls, favicon fetches, oEmbed). Rendering a
  hostile page is a de-anonymisation vector, so it happens only in the constrained fetcher
  or Tor Browser.
- Every destructive action requires typed confirmation of the case code.
