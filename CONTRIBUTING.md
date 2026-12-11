# Contributing to MERIDIAN

MERIDIAN is a small, opinionated codebase. Contributions are welcome when they make
the fabric more correct or more usable without widening its trust boundary. Read
[`docs/01-architecture.md`](docs/01-architecture.md) and
[`docs/05-anonymity.md`](docs/05-anonymity.md) before changing anything that touches
egress, taint, or storage.

---

## 1. Setup

Requirements: Python 3.13, Docker with Compose v2, `make`, and (for policy work) the
OPA binary. Node.js is only needed once the Phase 3 console lands.

```bash
git clone <repo> && cd meridian
cp .env.example .env          # set POSTGRES_PASSWORD and MERIDIAN_SECRET
chmod 600 .env
make up                       # Postgres, Redis, Meilisearch
make migrate                  # apply sql/001, 002, 004
make seed                     # workspace + demo case
make tools-check              # see which optional CLIs are installed
```

The API runs natively for development:

```bash
python3 -m uvicorn packages.api.app:app --host 127.0.0.1 --port 8080
```

Tor is needed for any live adapter demo:

```bash
make tor-up
make anon-check
```

---

## 2. The rules that are not negotiable

These are invariants, not preferences. A change that weakens one will be rejected
even if it makes a test pass.

1. **All network I/O goes through `Context`.** Adapters never call `urllib`,
   `requests`, `httpx`, or a raw socket directly. `Context.request()` applies the
   egress guard, Tor routing, redirect re-validation, size limits, and logging
   redaction.
2. **No clearnet fallback.** `EGRESS_MODE=tor` is the default. Do not add an
   automatic direct path, a "retry without proxy", or a clearnet convenience flag.
   `MERIDIAN_ALLOW_CLEARNET=1` is an explicit operator decision, not a code path.
3. **The taint vocabulary is closed.** Only `A`, `B`, and `C` are storable, and
   all three are retained — credential findings are kept, not dropped. The three
   layers (`STORABLE_TAINTS` in `packages/core/vocab.py`, the SQL `CHECK`s, and
   `storable_taints` in `policy/meridian.rego`) change together or not at all.
   An adapter must raise if it emits above its `taint_max` ceiling. Never relax a
   `CHECK`, an OPA rule, or `Context.emit()` in isolation.
4. **The payload gate holds.** Metadata only: never *request* `.zip`, `.7z`,
   `.rar`, `.tar`, `.gz`, `.sql`, `.dump`, or any file that is the content of a
   breach. File-tree *names* may be recorded; contents are stored only when a
   tool reports them as a finding, under taint `C`.
5. **No secrets in the repository.** Never commit `.env`, tokens, cookies, API keys,
   real case data, victim PII, or unredacted evidence. `.env`, `data/`, `.coverage`,
   and `__pycache__` are git-ignored; do not force-add them.
6. **No live network in tests.** Replay recorded fixtures. The test environment does
   not install `respx`, `pytest-recording`, or `vcr`, so fixtures are loaded and
   fake runners/resolvers are injected directly.
7. **Stay in scope.** Change only what the task needs. Do not reformat unrelated
   files, rename public helpers, or "clean up" code you did not touch.

---

## 3. Test gates

Run these before every commit:

```bash
make test                  # unittest suite + adapter self-test + static anon audit + Rego
python3 -m pytest -q       # same Python tests under pytest
make test-integration      # Postgres-backed fabric tests (make up && make migrate first)
make anon-check-config     # offline anonymity configuration audit
make opa-test              # policy assertions
make db-check              # prove taint=C is stored and unknown taints are rejected
```

`make test` is the default gate. Integration tests skip only when Postgres is
unreachable; on a working development machine they run. The suite currently reports
**238 tests** and **24 Rego assertions**.

When you add behavior, add a test at the lowest layer that can prove it:

- pure normalization or vocabulary logic → `tests/test_core*.py`
- schema, policy, retention, or anonymity invariants → `tests/test_boundaries.py`
- database writes, dedup, and provenance → `tests/test_fabric_integration.py`
- HTTP routes, request/response shape, route ordering → `tests/test_api.py`
- adapter envelopes and failure modes → `tests/test_adapters_contract.py`
- backup, systemd, nftables, and runbook contracts → `tests/test_ops.py`

---

## 4. Adding an adapter

An adapter is a thin, testable seam. Keep it boring.

1. **Pick the disposition.** Adopt, wrap, glue, fork, or build. If an upstream tool
   already does the job, wrap it; do not reimplement it. Record the license in the
   registry.
2. **Write the module** under `packages/adapters/<name>.py` with a `MANIFEST`
   declaring `name`, `phase`, `tier`, `taint_max`, `kind`, `license`, `source`, and
   `disposition`.
3. **Use the SDK.** Take a `Context`, call `ctx.request()` for network access, and
   return `ObservationEnvelope` objects through `ctx.emit()`. Local CLI adapters use
   `run_cli` and `require_binaries`; a missing binary must raise `BlockedError`.
4. **Hash deterministically.** Set `source_hash=stable_hash(payload)`. The hash
   excludes `collected_at`, so re-running the same input deduplicates on
   `(adapter, source_hash)`.
5. **Add fixtures.** Put recorded responses under `tests/fixtures/<adapter>/` or
   `tests/fixtures/cli/`. Redact secrets, tokens, victim PII, and query strings.
6. **Add contract tests.** Cover: valid envelope, taint ceiling, malformed input,
   blocked binary, timeout, and idempotent re-ingest where applicable. Inject fake
   runners/resolvers; never call the network.
7. **Register it.** Add an entry to `packages/adapters/registry.yaml` with an honest
   `status` (`ready`, `planned`, or `blocked`) and a `requires` list for binaries.
8. **Add a demo target.** `make demo-adapter-<name>` should print a few normalized
   observations and accept `--json`. Network demos must state that `make tor-up` is
   required.
9. **Document the seam.** If the adapter has legal or adoption boundaries, add a note
   near the registry entry and, if needed, a design note under `docs/`.

Adapter review checklist:

- [ ] No direct network library import.
- [ ] `taint_max` enforced and tested.
- [ ] Payload extensions refused.
- [ ] `source_hash` stable across repeated runs.
- [ ] Missing binary → structured blocked result, exit `3`.
- [ ] Fixtures contain no real personal data or credentials.
- [ ] Registry, Makefile demo, and tests updated together.

---

## 5. Commit style

Use one commit per adapter or small, coherent group. Messages are imperative, start
with a verb, and describe the seam rather than the file:

```text
Add ransomwatch and ransomlook HTTP adapters
Add exiftool and ripgrep local CLI adapters
Add subfinder and httpx Tor-routed discovery adapters
Extend adapter SDK with blocked, CLI, and persistence helpers
Mark Phase 2 adapters ready and wire demo targets
```

Avoid `fix stuff`, `updates`, `wip`, and mixed commits that touch unrelated areas. If
a change needs a migration, include the SQL and the test in the same commit. Never
commit generated artifacts, local databases, or coverage files.

---

## 6. Code style

- Standard library first. Add a dependency only when the alternative is materially
  worse, and say why in the commit or design note.
- Type hints on public functions. Docstrings explain *why* a boundary exists, not
  what the next line does.
- Fail closed. Prefer a structured error over a silent fallback.
- Keep modules importable as both `packages.<module>` and top-level adapter modules;
  the persistence helper already handles the `sys.path` seam.
- Log metadata and decisions, never payloads, query strings, credentials, or PII.
- Do not add a UI framework, ORM, or queue until the phase plan calls for it.

---

## 7. Security and legal

- Report vulnerabilities privately per [`SECURITY.md`](SECURITY.md). Do not open a
  public issue with exploit details.
- If you encounter CSAM or clearly illegal content, stop. Do not download, copy, or
  inspect it. Record only that the URL existed and follow the governance section of
  [`docs/04-delivery-plan.md`](docs/04-delivery-plan.md).
- Contributions must be compatible with the project license. The license is not yet
  chosen; do not add third-party code with an incompatible license until it is.

---

## 8. Documentation

Documentation is part of the product. If behavior changes, update the owning
document:

| Change | Update |
|---|---|
| Architecture, contracts, data model | `docs/01-architecture.md` |
| Tool adoption, license, seam | `docs/02-tool-inventory.md` and `registry.yaml` |
| Screens, interaction, accessibility | `docs/03-ui-spec.md` |
| Phases, acceptance, operations | `docs/04-delivery-plan.md` |
| Egress, anonymity guarantees | `docs/05-anonymity.md` |
| Incident procedure | `docs/runbooks/` |
| User-visible changes | `CHANGELOG.md` |

Start at [`docs/00-index.md`](docs/00-index.md) for the full map.
