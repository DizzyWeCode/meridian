# 07 — Design System

The canonical design system for the MERIDIAN console: tokens, component contracts,
shell/IA, state patterns, and — most importantly — the **UI/UX workflows** the console
exists to support. It is written so a web redesign can be executed without losing the
hard safety and provenance rules that make this product defensible.

- **Spec sibling:** [`03-ui-spec.md`](./03-ui-spec.md) defines *what each page does*.
  This document defines *the system those pages are built from* and *how an operator
  moves through them*. Where they overlap, 03 wins on page-level detail; this document
  wins on token/component/workflow detail.
- **Source of truth for tokens:** `apps/web/app/globals.css` (`@theme` block).
- **Source of truth for IA:** `apps/web/components/shell/nav.ts`.
- **Source of truth for components:** `apps/web/components/ui/*`.

---

## 0. How to use this document in a redesign

1. **Read §10 (Invariants) first.** These are the rules that must survive any visual
   redesign. If a proposed redesign breaks one, it is not a redesign — it is a
   product-safety regression.
2. **Restyle, don't re-model.** Tokens (§3) and components (§5) may change appearance;
   their *contracts* (what they display, what they never display, how they signal
   state) are load-bearing.
3. **Workflows (§8) are the acceptance criteria.** A redesign is correct when an
   operator can still run each workflow in the same number of steps, with the same
   provenance/taint/confirmation affordances at the same decision points.

---

## 1. Product context (one paragraph)

MERIDIAN is an investigative casework console: operators open cases, ingest
observations (adapter output or manual entry), attach evidence metadata, push
policy-gated actions to an approvals queue, and produce an audit trail. Data carries a
**taint grade** (A public / B sensitive metadata / C breach content) and a
**confidence** score, and every rendered fact must be traceable back to its source
observation. The UI is a dark, dense, keyboard-first *instrument* — not a marketing
surface.

---

## 2. Design principles

Restated from `docs/03 §0` — these govern every component decision:

| # | Principle | What it means in the code |
|---|-----------|---------------------------|
| 1 | **Density over decoration** | 13–14px base, 32–36px rows, tabular numerals, monospace identifiers. No hero sections, no gradients-for-fun. |
| 2 | **Provenance is one click away** | Every row/chip/fact can open its source observation (`ProvenancePopover`). No orphan data. |
| 3 | **Taint is visible** | `TaintBadge` on every artifact; C-tainted rows get a red left rail (`taintRowClass`). |
| 4 | **Keyboard-first** | ⌘K palette, `g` chords, `/` focus search, `?` shortcut sheet, Esc closes overlays. |
| 5 | **Dark by default** | Near-black canvas; amber = action, cyan = link; red/amber/green reserved for severity/status. |
| 6 | **No modal sprawl** | SideSheet + split panes for inspection; true modals only for destructive confirmation. |
| 7 | **Every empty state teaches** | `EmptyState` always has a `body` explaining what would appear here and how to make it appear. |

---

## 3. Design tokens

All tokens live in `apps/web/app/globals.css` under Tailwind v4 `@theme`. Class names
below are the literal Tailwind utilities in use (`bg-surface`, `text-ink-3`, …).

### 3.1 Color — surfaces & lines

| Token | Hex | Usage |
|-------|-----|-------|
| `canvas` | `#0b0d10` | Page background. Never a card. |
| `surface` | `#111419` | Cards, table shells, sheet bodies. |
| `surface-2` | `#171b22` | Hover rows, nested chips, secondary buttons. |
| `surface-3` | `#1e232c` | Active/nested surfaces, unknown-status pills. |
| `line` | `#242a35` | Default borders, dividers, table grid. |
| `line-strong` | `#303848` | Emphasized borders, input borders on hover/focus-adjacent. |

### 3.2 Color — ink (text ramp)

| Token | Hex | Usage |
|-------|-----|-------|
| `ink` / `ink-1` | `#e6e9ef` | Primary text, headings, values. |
| `ink-2` | `#cbd2de` | Secondary text, table body. |
| `ink-3` | `#aab2c0` | Descriptions, subtitles (= `ink-dim`). |
| `ink-4` / `muted` | `#7d8595` | Labels, meta, placeholders, disabled. |

### 3.3 Color — semantics (strict lanes)

Three lanes, never mixed:

1. **Action / attention:** `amber` `#f5a524` (+ `amber-dim` `#b87c15`) — primary
   buttons, active nav, active tab, selection. Amber means *"you can do something
   here."*
2. **Link / navigation:** `cyan` `#22d3ee` (+ `cyan-dim` `#0e9fbb`) — hyperlinks,
   entity chips, case references, focus ring. Cyan means *"this goes somewhere."*
3. **Status / severity only:** `green` `#22c55e`, `red` `#ef4444`, plus:
   - Severity: `sev-critical` `#ef4444`, `sev-high` `#f5a524`, `sev-medium` `#eab308`,
     `sev-low` `#22c55e`
   - Lifecycle: `ok` `#22c55e`, `warn` `#eab308`, `bad` `#ef4444`

   Red/amber/green **never** decorate; they only report machine state.

### 3.4 Color — taint grades (from `docs/01`)

| Grade | Token | Hex | Meaning | Badge treatment |
|-------|-------|-----|---------|-----------------|
| A | `taint-a` | `#22d3ee` | public aggregate | cyan outline chip |
| B | `taint-b` | `#f5a524` | isolated sensitive metadata | amber outline chip |
| C | `taint-c` | `#ef4444` | **breach content** (credentials / PII dumps) | red outline + word + shield icon + red row rail |

C is the only grade that changes row-level chrome (`taintRowClass` → `border-l-2
border-taint-c`). See §6.2.

### 3.5 Typography

| Role | Stack | Notes |
|------|-------|-------|
| UI sans | `ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, Roboto, Helvetica Neue, sans-serif` | **System stacks only — no remote fonts** (renders with networking disabled). |
| Mono | `ui-monospace, SFMono-Regular, SF Mono, Menlo, Consolas, Liberation Mono, monospace` | Identifiers, hashes, URIs, case codes, counts, API paths. |

Scale (13–14px base per spec):

| Utility | Size / line-height | Usage |
|---------|--------------------|-------|
| `text-base` | 14px / 1.5rem | Body default. |
| `text-sm` | 13px / 1.25rem | Table cells, secondary UI (most common). |
| `text-xs` | 12px / 1rem | Meta, badges, helper text. |
| Page `h1` | 20px semibold, `text-ink-1` | Every routed page header. |
| Page subtitle | 13px `text-ink-3` | One line, usually naming the API endpoint in `<code>`. |

Rules:
- `.tnum`, `.font-mono`, and `table` get `font-variant-numeric: tabular-nums` — numeric
  columns must align.
- Monospace is a **semantic signal**: if it's mono, it's an identifier or machine value.

### 3.6 Spacing, density, elevation, motion

- **Spacing scale:** Tailwind default (4px unit). Page rhythm: `space-y-5` between
  page sections, `space-y-3` between cards, `gap-2/2.5/3` inside components.
- **Radius:** `rounded-md` (6px) for cards/inputs/buttons; `rounded` (4px) for chips/
  pills; `rounded-full` for dots. No large friendly radii — this is an instrument.
- **Rows:** dense tables target 32–36px; list rows `px-4 py-3`.
- **Depth:** borders, not shadows. Cards are `border border-line bg-surface`. The only
  shadow-ish affordance is the overlay `.scrim` (`rgba(4,6,9,0.78)`) behind
  SideSheet/palette.
- **Motion:** `transition-colors` only, and everything collapses under
  `prefers-reduced-motion: reduce` (0.01ms durations). No parallax, no spring physics.
- **Scrollbars:** thin, `line-strong` on transparent — sized for dense tables.
- **Selection:** amber at 40% (`color-mix`).
- **Focus:** `:focus-visible` → 2px cyan outline, 2px offset, 2px radius. Never remove.

### 3.7 What tokens must NOT become

- No new hues for decoration. If you need a new color, it must map to an existing
  semantic lane (action / link / status / taint) and be documented here.
- No light theme in the default build (`color-scheme: dark`). "Light optional" in
  principle 5 is a future token-swap exercise, not a second hardcoded palette.

---

## 4. Shell & information architecture

### 4.1 Layout

```
┌────────────┬──────────────────────────────────────────────────────────────┐
│  SIDEBAR   │  TOPBAR: case switcher · ⌘K search · egress/health ·         │
│  (248px)   │          notifications · profile                             │
│            ├──────────────────────────────────────────────────────────────┤
│  groups +  │                                                              │
│  live      │                     ROUTED CONTENT                           │
│  badges    │                                                              │
└────────────┴──────────────────────────────────────────────────────────────┘
```

- `AppShell` composes `Sidebar` + `Topbar` + `Keyboard` + `CommandPalette` +
  `ShortcutSheet` around the route.
- Responsive: sidebar collapses to an overlay drawer on narrow viewports; the topbar
  and content are fluid.

### 4.2 Navigation groups (fixed — `nav.ts`)

Exactly 12 entries in this order (spec §0; do not add/remove/reorder in a redesign):

| Group | Entry | Route | `g` chord | Phase |
|-------|-------|-------|-----------|-------|
| **Investigation** | Dashboard | `/` | `g d` | — |
| | Cases | `/cases` | `g c` | — |
| | Search | `/search` | `g s` | — |
| | Graph | `/graph` | `g l` | P4 (placeholder) |
| | Evidence | `/evidence` | `g e` | — |
| **Monitoring & Ops** | DLS Watch | `/dls` | `g w` | P5 (placeholder) |
| | Approvals | `/approvals` | `g a` | — |
| | Runs | `/runs` | `g r` | P6 (placeholder) |
| | Tools | `/tools` | `g t` | — |
| **Governance** | Reports | `/reports` | — | P7 (placeholder) |
| | Audit | `/audit` | `g u` | — |
| | Settings | `/settings` | — | — |

- Sidebar **live badges**: Approvals (pending count), Runs (active), DLS (new since
  last visit). Badges are informational, never clickable decoration.
- Entries with `phase` render as honest placeholders via `EmptyState` with the
  `phase` prop — **never** fake data or skeleton dashboards.

### 4.3 Topbar

- **Case switcher** — global "current case" context; drives case-scoped pages.
- **⌘K search affordance** — opens the command palette.
- **Egress/health indicator** — strictly green/amber/red operational health. This is
  one of the few places status colors appear globally.
- **Notifications** + **profile**.

### 4.4 Page anatomy (every routed page)

1. `<header>` — `h1` 20px semibold + one-line 13px description (often naming the
   endpoint, e.g. `/v1/approvals` in cyan mono).
2. `FilterBar` (if the page lists things).
3. Content region: loading → error → empty → data, in that order (§7).
4. Detail/edit flows open in a `SideSheet`, not a route change, unless the detail is
   a first-class page (case workbench, entity 360).

---

## 5. Component inventory (contracts)

Location: `apps/web/components/ui/*`. These are the build-once primitives; a redesign
may restyle them but must preserve each contract.

### 5.1 Data display

#### `DataTable<T>`
```ts
columns: Column<T>[]   // { key, header, cell, sortValue?, defaultHidden?, align?, width?, label? }
rows, rowKey
rowClassName?  // ← used by taintRowClass for C-taint rails
onRowClick?, selectedKey?
empty?         // ReactNode rendered when rows.length === 0
caption?       // required for screen readers
```
- Client-side sort (nulls last), column show/hide menu, sticky header.
- `sortValue` should return raw values (numbers sort numerically).
- **Contract:** no row renders without a `rowKey`; the `empty` slot must be an
  `EmptyState`, never a bare "No data".

#### `StatusPill({ value })`
- Maps lifecycle words → tone: intake/active/review/closed/approved/pending/denied/
  open/done/failed. Unknown values fall back to neutral (`surface-3`).
- **Contract:** the word is always rendered (`titleCase(value)`); color is redundant
  reinforcement. `null` → renders `—`.

#### `SeverityDot({ severity, compact? })`
- Dot + word for critical/high/medium/low/info. `compact` truncates the word for
  tight tables where the column header carries the label.
- **Contract:** dot alone is never the signal. Missing → `—`.

#### `ConfidenceBar({ value, showLexicon? })`
- Numeric 0–1 → ratio → lexicon word: ≥0.85 confirmed, ≥0.65 probable, ≥0.4 possible,
  ≥0.2 unconfirmed, else lead (`confidenceLexicon` / `confidenceRatio`).
- **Contract:** renders the word (and optionally the number); a bar without a
  text/lexicon label is non-compliant. `null` → honest "no confidence" state, not 0.

#### `EntityChip({ kind, value, role?, confidence? })`
- Monospace deep link to Entity 360 (`entityHref` — segment-wise URL encoding for
  values containing `/`).
- **Contract:** always shows the `kind` in uppercase + the value as a cyan link.
  Never renders an external URL.

#### `TaintBadge({ taint, showWord? })` + `taintRowClass(taint)`
- A/B/C chip with per-grade background tint and a `title` tooltip spelling out the
  grade's meaning. Unknown/missing grade → neutral chip (`surface-3`).
- `taintRowClass('C')` adds the red left rail on list/table rows.
- **Contract:** C must carry red **and** the shield/word treatment — see §6.2.

#### `ProvenancePopover({ observation, triggerLabel? })`
- Opens the source record: source URI, hashes, timestamps, legal basis, adapter,
  "open evidence" affordance.
- **Contract:** available on every observation-bearing row/chip. A UI that shows a
  fact without a provenance affordance violates principle 2.

#### `CopyButton({ value, label? })`
- Clipboard copy with honest failure (insecure context → no fake "Copied!").
- Used for identifiers, hashes, URIs, onion/clearnet URLs.

#### `ExternalLink({ url, mode? })`
- **Never navigates.** Renders the destination + copy + "open in Tor Browser"
  guidance. `mode: 'full' | 'host'`.
- **Contract:** the console must not call `window.open` or emit `<a href>` to
  external/onion destinations. This is an anonymity control (§6.3).

### 5.2 Layout & overlays

#### `SideSheet({ open, onClose?, onOpenChange?, title, description?, children, footer?, width? })`
- Right-side slide-over for create/edit/inspect flows (new case, add observation,
  register evidence, custody trail, observation comparison).
- Handles its own Esc/focus behavior; releases focus on close.
- **Contract:** sheets are for *inspection and entry*, not destructive confirmation.
  Max one sheet open at a time (store-enforced via `lib/store.ts`).

#### `FilterBar({ query?, selects?, chips?, children? })`
- Free-text query + selects + removable applied-filter chips.
- **Contract:** every control maps 1:1 onto an API query param; the page owns the
  state. Chips show what's applied and how to remove it.

#### `EmptyState({ title, body, phase?, action?, hint?, tone? })`
- `title` = what's missing; `body` = why/how to fix (teaches, per principle 7);
  `phase` = renders the honest phase badge for future routes; `action` = the primary
  next step; `hint` = keyboard tip.
- **Contract:** every empty/error/placeholder path renders an `EmptyState` with a
  real `body`. No fake data, no bare "Nothing here."

### 5.3 Shell components

- **`CommandPalette`** (cmdk): navigation + case switching + live entity/text search.
  Groups: destinations, cases, search results, actions. Empty state explains what to
  type.
- **`ShortcutSheet`**: the `?` overlay listing all shortcuts. Not focus-trapping.
- **`Keyboard`**: ⌘K toggle, Esc close, `?` sheet, `g`+letter chords (1.5s timeout),
  never hijacks typing in inputs/contenteditable.
- **`Icon` / `IconNav`**: inline SVG only (no icon font, no remote sprite).

### 5.4 Not yet built (spec §12 inventory — plan for them in a redesign)

`SplitPane`, `GraphCanvas` (Cytoscape), `EvidencePreview` (sandboxed per-mime
renderers), `RunTimeline`, `MarkdownEditor` (`/` entity/evidence insert), saved
views/CSV export on `DataTable`. Their contracts are specified in `03 §12`.

---

## 6. Display conventions (the "make it make sense" rules)

### 6.1 Missing data is `—`, always

Optional API fields (`lib/types.ts` marks them `?`) render an em dash `—` — in
tables, metadata grids, pills, severity, confidence. Never `null`, never `N/A`,
never `undefined`, never a hidden row. An operator must be able to distinguish
*"the system has no value"* from *"the value failed to load"* (the latter is an
error state, §7.2).

Formatters live in `lib/format.ts` and are the only place display formatting happens:

| Helper | Use |
|--------|-----|
| `fmtDate` | Absolute timestamps (mono, tabular). |
| `fmtRelative` | "3h ago" in dense contexts; pair with `fmtDate` in `title`. |
| `fmtBytes` | Sizes. |
| `fmtConfidence` / `confidenceRatio` | 0–1 → percent/ratio + lexicon (§5.1). |
| `shortHash` | Full hashes → 12-char head, with `CopyButton` for the full value. |
| `titleCase` | Status/enum words. |

### 6.2 Taint grammar

- Every artifact (observation row, evidence row, entity appearance) shows a
  `TaintBadge` when taint is known.
- **C = breach content.** Red badge + shield icon + word + red left rail on the row.
  A C-tainted item must never be visually confusable with metadata (B) or public
  data (A). This is a safety invariant, not a style choice.
- If taint is unknown, show the neutral chip — **never** silently default to A.

### 6.3 Link grammar

| Link type | Rendering | Rule |
|-----------|-----------|------|
| Internal route (case, entity, tab) | cyan `<Link>` with `hover:underline` | normal navigation |
| Identifier/hash/URI | mono text + `CopyButton` | copy, don't navigate |
| Clearnet / onion URL | `ExternalLink` — copy + "open in Tor Browser" | **never** `window.open`, never `<a href>` out |
| API path in prose | `<code className="font-mono text-cyan">` | documentation, not a link |

Reason: the console never causes the operator's machine to fetch a hostile or
clearnet destination — that is a de-anonymisation vector (`docs/05`).

### 6.4 Confidence grammar

Always: bar **+** lexicon word (+ number where space allows). Never a bare colored
bar. The lexicon (confirmed/probable/possible/unconfirmed/lead) is shared vocabulary
across search, case observations, and entity 360 — do not invent synonyms.

### 6.5 Mono vs sans

Mono = identifiers (case codes, hashes, IDs, URIs, endpoints, counts in tables).
Sans = human language (titles, descriptions, reasons). Mixing them arbitrarily
breaks scannability.

---

## 7. State patterns

Every data region follows this exact cascade. Implement in this order:

### 7.1 Loading
A bordered `surface` box with centered `text-sm` status copy —
`"Loading approval queue…"`, `"Searching…"`. No skeleton shimmer (motion + fake
structure). Keep the page header and filters visible so layout doesn't jump.

### 7.2 Error
`EmptyState` with `title` naming the failure, `body` naming the endpoint
(`"GET /v1/approvals returned an error."`), and an `action` **Retry** button calling
`query.refetch()`. Errors are honest and actionable — no "Something went wrong."

### 7.3 Empty (genuinely no data)
`EmptyState` whose `body` teaches what belongs here and how to create it:
- `"Policy-gated actions (Tier-B Tor fetches, PII exports, …) appear here when paused
  for review."`
- `"Register SHA-256 metadata for artifacts stored in the evidence vault. File bytes
  are never uploaded through the browser."`
- `hint` may add a keyboard tip (`"Press / to focus… or ⌘K…"`).

### 7.4 Filtered-to-zero
Distinct from empty: `"No cases match"` + a way to clear filters. Never imply the
data doesn't exist when a filter is hiding it.

### 7.5 Phase placeholder
Routes not yet built (Graph P4, DLS P5, Runs P6, Reports P7) render `EmptyState`
with `phase="Phase N"` — honest, no mock graphs or fake charts.

### 7.6 Degraded backend
Dashboard and search degrade per-widget: one dead endpoint must not blank the page.
Each region independently runs the cascade above.

---

## 8. UI/UX workflows

These are the end-to-end journeys the system must support. Each lists the path, the
key affordances, and the invariants checked at each step. **A redesign is validated
by re-running these.**

### 8.1 Open a case (intake)

```
⌘K or `g c` → Cases → [New case] SideSheet → fill → Create → land on workbench
```

1. **Entry points:** sidebar `Cases`, chord `g c`, palette "Cases", or the dashboard's
   case list.
2. **Cases page:** `FilterBar` (search + status: intake/active/review/closed) +
   table/board toggle. Table columns carry `StatusPill`, dates, counts.
3. **New case** opens a `SideSheet` (not a modal — it's creation, not destruction):
   - `code` (mono, e.g. `CASE-2026-001`), `title`
   - `classification` (default `confidential`)
   - **legal basis** (default `legitimate_interest`) + `authReference` — this is a
     compliance field, so it sits in primary position, not advanced settings
   - `clientRef`, `jurisdiction`, `scopeNote`
4. On create → navigate to `/cases/{code}`.
5. **Invariant:** legal basis and authorization reference are required context for
   casework; a redesign must not bury them.

### 8.2 Work on a case (the workbench)

```
`g c` → pick case → /cases/{id} → 8 tabs → inspect/add → provenance always adjacent
```

- **Tabs (fixed order):** Overview · Entities · Observations · Evidence · Tasks ·
  Notes · Plays · Report. Tab state lives in the URL (`?tab=`) so it's linkable and
  survives refresh.
- **Overview:** case metadata grid (status `StatusPill`, legal basis, classification,
  jurisdiction, dates) — every missing field is `—`.
- **Entities:** `EntityChip` grid → Entity 360; empty → `"No entities linked to this
  case yet"`.
- **Observations:** `DataTable` with columns observed_at / adapter / **taint** /
  **confidence** / source / **provenance** / sha256.
  - **Split inspection:** selecting a row opens the inspector (`SideSheet`) with the
    full observation + `ProvenancePopover` — this is the core "no orphan data"
    loop. Row tint via `taintRowClass`.
  - **Add observation** → `AddObservationSheet` (§8.3).
- **Evidence:** evidence table (name/taint/size/verified/sha256) + register (§8.4).
- **Tasks / Notes / Plays / Report:** workflow surfaces; Report is the eventual
  output of everything above.
- **Invariants:** taint + confidence columns never hidden by default; provenance is
  one click from every observation; detail opens in sheets/split panes, not new
  modals.

### 8.3 Ingest an observation (manual)

```
Case → Observations → [Add] → AddObservationSheet → fill → client-side sha256 → Save
```

The sheet fields, in order, mirror how the fabric grades data:

1. **Payload** — JSON body of the observation (the actual fact).
2. **Taint radio** — `A · Verified (confirmed source)` / `B · Unverified (plausible,
   unconfirmed)` / `C · breach content`. The radio labels *teach the grading
   vocabulary* inline; a redesign must keep the grade definitions visible at the
   decision point.
3. **Legal basis** — required for the audit trail.
4. **Source URI** — where it came from (rendered later via provenance).
5. **Case binding** — which case it belongs to (pre-filled from workbench context).
6. **Hash** — computed client-side (sha256) so integrity is established at entry.

**Invariants:** taint and legal basis are asked *at capture time*, not patched on
later; C-grade selection must be visually unmistakable; the sheet is a `SideSheet`
with an explicit Cancel — no auto-dismiss on outside-click for dirty forms.

### 8.4 Register evidence

```
`g e` → Evidence → [Register metadata] SideSheet → SHA-256 + taint + origin → Save
       → row → [Custody trail] SideSheet
```

- **Metadata only** — the form has *no file-upload control*: `"File bytes are never
  uploaded through the browser."` This sentence belongs in the empty state and the
  sheet description; a redesign must not "helpfully" add an upload widget.
- Fields: `sha256`, `sizeBytes`, `taint` (A/B/C), `mime`, `originalName`,
  `originUri`, `caseId`, `note`.
- The table shows `shortHash(sha256)` + `CopyButton`; row click opens the **custody
  trail** SideSheet (who registered what, when, hash verification).
- **Invariants:** hash-first registration; custody trail reachable in one click;
  taint badge on every evidence row.

### 8.5 Review approvals (human gate)

```
`g a` → Approvals (defaults to Pending) → read reason → approve/deny → decision recorded
```

1. Page opens filtered to `pending` — the queue is the default view.
2. Each approval card shows: action type (mono, cyan), title, `StatusPill`, and a
   4-up metadata grid (Resource · Run/Step · Case · Expires) — every missing field
   `—`, case is a link back to the workbench.
3. **Reason** is always shown when present; once decided, the card permanently shows
   *decided by / at / note* (append-only, no hidden history).
4. The empty state enumerates what lands here: *"Policy-gated actions (Tier-B Tor
   fetches, PII exports, person entity merges, and deletions)."*
5. **Invariants:** pending-first default; decision provenance is immutable; no
   bulk-approve affordance (each is a human sign-off).

### 8.6 Verify in audit

```
`g u` → Audit → FilterBar (actor/action/date) → find entry → copy/export
```

- Append-only log; empty → `"No audit entries match"` (filtered-zero pattern, §7.4).
- **Invariant:** every state-changing workflow above (8.1–8.5) must leave an entry
  here. If a redesign adds a mutation without an audit event, it is incomplete.

### 8.7 Search across everything

```
`/` or `g s` or ⌘K → type (≥2 chars) → All / Entity / Full-text → results → Entity 360 or case
```

- Search page: auto-focused input, `/` refocuses from anywhere, mode toggle
  (All/Entity/Full-text), backend indicator in mono.
- Results split: **Entities** (grid of `EntityChip` + `ConfidenceBar` + score) and
  **Observations** (list with adapter tag, title, `TaintBadge`, `ConfidenceBar`,
  `ProvenancePopover`, date, legal basis, case link).
- Cascade: <2 chars teaches (`"Type at least 2 characters"`), loading, error, zero
  results quotes the query and suggests broadening.
- **Invariant:** observation results carry taint + provenance identically to the
  case workbench — one grammar everywhere.

### 8.8 Entity 360

```
EntityChip click → /entities/{kind}/{value} → overview + relationships + observations + case appearances
```

- Sections each have their own `EmptyState` (`"No relationships recorded"`,
  `"No observations for this entity"`, `"No case appearances"`).
- Supports observation comparison in a SideSheet.
- **Invariant:** entity values containing `/` are encoded segment-wise
  (`entityHref`); provenance available on every observation listed.

### 8.9 Launch a tool / monitor a run

```
`g t` → Tools → pick tool → configure → run → `g r` → Runs (Phase 6 placeholder)
```

- Tools page is live; Runs is an honest Phase 6 placeholder until the play runner
  ships. The workflow connects once Runs lands: tool invocation → run timeline →
  approvals if policy-gated → audit.
- **Invariant:** no fake run history while Runs is a placeholder.

### 8.10 Global navigation (always available)

| Gesture | Result |
|---------|--------|
| `⌘K` / `Ctrl-K` | Palette: navigate, switch case, live search |
| `g` + letter | Chord route (§4.2), 1.5s window |
| `/` | Focus page search (search page; future: list filters) |
| `?` | Shortcut sheet |
| `Esc` | Close topmost overlay (palette → sheet → chord cancel) |
| `Tab` / arrows | Full keyboard reach; focus visible (cyan ring) |

Typing in inputs never triggers chords. Overlays never trap focus without escape.

---

## 9. Accessibility & safety rules

Drawn from `docs/03 §13`; each is testable:

1. **Color is never the only signal.** Severity = dot + word; taint = badge + grade
   letter (+ shield/word for C); status = pill + word; confidence = bar + lexicon.
2. **Full keyboard navigation**, visible `:focus-visible` cyan ring, no focus traps.
   SideSheet/palette release focus on close.
3. **Tables have `caption`s**; icon-only controls have `aria-label`s; decorative SVGs
   are `aria-hidden`.
4. **Evidence preview** (when built) = sandboxed iframe (`sandbox` + CSP); never
   inline active content.
5. **External/onion links are copy + "open in Tor Browser"** — never `<a href>`,
   never `window.open`, never favicon/link-unfurl/oEmbed fetches (de-anonymisation
   vector).
6. **No remote fonts, analytics, telemetry, CDN scripts, third-party embeds.** The
   console must render with networking disabled. (System font stacks; inline SVG.)
7. **Destructive actions require typed confirmation of the case code** — the only
   true modals in the product. *Note: not yet implemented in `apps/web`; it is a
   spec-mandated gate any redesign must include before shipping destructive flows.*
8. **No payload paths in the UI.** `evidence_path` is deliberately absent from
   `lib/types.ts`; file locations are server-side only.
9. **Reduced motion** honored globally.

---

## 10. Redesign invariants (checklist)

Print this. A redesign that violates any item is rejected:

- [ ] **Provenance one click away** from every fact, row, chip, and (future) graph node.
- [ ] **Taint A/B/C visible on every artifact**; C = red + shield + word + row rail,
      never confusable with A/B; unknown taint never defaults to A.
- [ ] **Color never the only signal** (severity/status/taint/confidence all carry text).
- [ ] **`—` for missing data**; distinct loading / error / empty / filtered-zero /
      phase-placeholder states, each teaching.
- [ ] **No modal sprawl** — SideSheet/split panes for entry & inspection; typed
      case-code confirmation for destructive actions only.
- [ ] **External links are copy + "open in Tor Browser"**; the console never
      navigates or fetches external destinations itself.
- [ ] **No remote assets** — fonts, icons, scripts, analytics all local/inline;
      renders with networking off.
- [ ] **Keyboard model intact** — ⌘K, `g` chords for the 12 fixed nav entries, `/`,
      `?`, Esc; chords never hijack typing.
- [ ] **12-entry IA unchanged** (order, groups, phase labels, live badges).
- [ ] **Taint & legal basis captured at ingest**, not retrofitted.
- [ ] **Evidence is metadata-only** — no browser file upload, custody trail in one click.
- [ ] **Every mutation lands in Audit**; approval decisions are append-only.
- [ ] **Density preserved** — 13–14px base, 32–36px rows, tabular numerals, mono
      identifiers, borders-not-shadows, reduced-motion honored.
- [ ] **Honest placeholders** for P4–P7 routes — no mock data, ever.

---

## 11. File map (where to change what)

| Concern | File |
|---------|------|
| Tokens (color/type/motion/focus) | `apps/web/app/globals.css` |
| Nav IA + chords | `apps/web/components/shell/nav.ts` |
| Shell composition | `apps/web/components/shell/AppShell.tsx` |
| Sidebar / Topbar | `apps/web/components/shell/Sidebar.tsx`, `Topbar.tsx` |
| Keyboard, palette, shortcuts | `apps/web/components/shell/Keyboard.tsx`, `CommandPalette.tsx`, `ShortcutSheet.tsx` |
| Primitives | `apps/web/components/ui/*` |
| Formatters (the only display formatting) | `apps/web/lib/format.ts` |
| UI overlay state (sheets, palette, chord) | `apps/web/lib/store.ts` |
| API shapes (optional fields → `—`) | `apps/web/lib/types.ts` |
| Data hooks (TanStack Query) | `apps/web/lib/queries.ts` |
| Pages / workflows | `apps/web/app/(console)/**` |
| Manual ingest sheet | `apps/web/components/obs/AddObservationSheet.tsx` |
| Page-level spec | `docs/03-ui-spec.md` |
| Taint grades | `docs/01-architecture.md` |
| Anonymity rules | `docs/05-anonymity.md` |
