# MERIDIAN — lite profile operations
#
# Everything here is designed for one machine, one operator, no Kubernetes.
# `make help` lists targets. `make up` brings the substrate online; the API and
# web app intentionally run natively for a fast dev loop.
#
# Override any variable on the command line, e.g.:
#   make opa-test OPA_BIN=/usr/local/bin/opa
#   make psql POSTGRES_DB=meridian_dev

SHELL := /bin/bash
.SHELLFLAGS := -eu -o pipefail -c
.DEFAULT_GOAL := help
.ONESHELL:

COMPOSE_FILE := infra/docker-compose.lite.yml
ENV_FILE     ?= .env

# Load .env if present without clobbering caller-provided env.
ifneq (,$(wildcard $(ENV_FILE)))
include $(ENV_FILE)
export
endif

POSTGRES_HOST     ?= 127.0.0.1
POSTGRES_PORT     ?= 5433
POSTGRES_DB       ?= meridian
POSTGRES_USER     ?= meridian
POSTGRES_PASSWORD ?= change-me-db-password

OPA_BIN      ?= opa
OPA_POLICY   ?= ./policy
CAS_DIR      ?= ./data/cas
BACKUP_DIR   ?= ./data/backups
PYTHON       ?= $(if $(wildcard .venv/bin/python),$(abspath .venv/bin/python),python3)

COMPOSE := docker compose -f $(COMPOSE_FILE) --env-file $(ENV_FILE)
PSQL    := docker compose -f $(COMPOSE_FILE) --env-file $(ENV_FILE) exec -T postgres \
             psql -v ON_ERROR_STOP=1 -U $(POSTGRES_USER) -d $(POSTGRES_DB)

# Resolve OPA: prefer $OPA_BIN, then a repo-local copy, then a dev path.
define find_opa
if command -v $(OPA_BIN) >/dev/null 2>&1; then \
	echo "$(OPA_BIN)"; \
elif [ -x ./bin/opa ]; then \
	echo "./bin/opa"; \
elif [ -x /tmp/opencode/opa ]; then \
	echo "/tmp/opencode/opa"; \
else \
	echo ""; \
fi
endef

.PHONY: help
help: ## Show this help
	@echo "MERIDIAN — lite profile"
	@echo
	@grep -hE '^[a-zA-Z0-9_.-]+:.*?## ' $(MAKEFILE_LIST) \
		| sort \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-22s\033[0m %s\n", $$1, $$2}'
	@echo
	@echo "Profiles: tor   -> make tor-up    |    archive -> make archivebox-up"
	@echo "Anonymity: make tor-up && make anon-check"

# ---------------------------------------------------------------------------
# Lifecycle
# ---------------------------------------------------------------------------

.PHONY: check-env
check-env: ## Verify .env exists and docker compose is available
	@test -f $(ENV_FILE) || { echo "missing $(ENV_FILE); run: cp .env.example .env"; exit 1; }
	@docker compose version >/dev/null 2>&1 || { echo "docker compose v2 plugin required"; exit 1; }

.PHONY: up
up: check-env ## Start Postgres, Redis and Meilisearch
	$(COMPOSE) up -d postgres redis meilisearch
	@echo "waiting for postgres health..."
	@for i in $$(seq 1 40); do \
		state=$$($(COMPOSE) ps --format json postgres 2>/dev/null | grep -o '"Health":"[a-z]*"' | cut -d'"' -f4 || true); \
		[ "$$state" = "healthy" ] && break; \
		sleep 1; \
	done
	@$(COMPOSE) ps

.PHONY: down
down: ## Stop all services (volumes are kept)
	$(COMPOSE) down

.PHONY: down-v
down-v: ## Stop all services and DELETE volumes (destroys the database)
	@echo "This deletes pgdata/meilidata/tordata. Ctrl-C within 5s to abort."
	@sleep 5
	$(COMPOSE) down -v

.PHONY: logs
logs: ## Tail logs from all services
	$(COMPOSE) logs -f --tail=100

.PHONY: logs-db
logs-db: ## Tail Postgres logs only
	$(COMPOSE) logs -f --tail=100 postgres

.PHONY: ps
ps: ## Show service state and memory use
	$(COMPOSE) ps
	@docker stats --no-stream --format \
		'table {{.Name}}\t{{.MemUsage}}\t{{.CPUPerc}}' \
		$$($(COMPOSE) ps -q 2>/dev/null) 2>/dev/null || true

.PHONY: tor-up
tor-up: check-env ## Build and start the hardened Tor SOCKS proxy
	$(COMPOSE) --profile tor up -d --build tor
	@echo "hardened Tor SOCKS on 127.0.0.1:9052 (client-only, circuit-isolated)"
	@echo "run 'make anon-check' to verify the exit"

.PHONY: tor-down
tor-down: ## Stop the Tor proxy
	$(COMPOSE) --profile tor stop tor

.PHONY: anon-check
anon-check: ## Audit the anonymity configuration and Tor exit (needs tor-up)
	$(PYTHON) scripts/anon_check.py

.PHONY: anon-check-config
anon-check-config: ## Anonymity audit without network (static config only)
	$(PYTHON) scripts/anon_check.py --no-net

.PHONY: archivebox-up
archivebox-up: check-env ## Start archival capture (heavy; run on demand)
	$(COMPOSE) --profile archive up -d archivebox

.PHONY: archivebox-down
archivebox-down: ## Stop archival capture
	$(COMPOSE) --profile archive stop archivebox

# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------

.PHONY: psql
psql: ## Open an interactive psql shell
	$(COMPOSE) exec postgres psql -U $(POSTGRES_USER) -d $(POSTGRES_DB)

.PHONY: migrate
migrate: ## Apply sql/001..005 (idempotent)
	@for f in sql/001_core.sql sql/002_dls.sql sql/004_fabric.sql sql/005_tier_c_storable.sql; do \
		echo "applying $$f"; \
		$(PSQL) < "$$f" >/dev/null; \
	done
	@echo "schema up to date"

.PHONY: seed
seed: ## Load the deterministic demo seed
	$(PSQL) < sql/003_seed.sql >/dev/null
	@echo "seed loaded (workspace 'demo', case MRD-2026-0001)"

.PHONY: reset-db
reset-db: ## DESTRUCTIVE: drop and recreate the database, then migrate+seed
	@test "$${FORCE:-}" = "1" || { echo "refusing: run 'make reset-db FORCE=1'"; exit 1; }
	$(COMPOSE) exec -T postgres psql -U $(POSTGRES_USER) -d postgres \
		-c "DROP DATABASE IF EXISTS $(POSTGRES_DB) WITH (FORCE);" \
		-c "CREATE DATABASE $(POSTGRES_DB) OWNER $(POSTGRES_USER);"
	$(MAKE) migrate
	$(MAKE) seed

.PHONY: db-check
db-check: ## Assert taint=C is stored and unknown taints are rejected
	@out=$$($(PSQL) < sql/999_negative_test.sql 2>&1 || true); \
	if echo "$$out" | grep -q 'taint=C accepted' && \
	   echo "$$out" | grep -q 'taint=Z rejected'; then \
		echo "OK: taint=C stored by CHECK constraint, unknown taint rejected"; \
	else \
		echo "FAIL: taint guard did not behave as expected"; echo "$$out"; exit 1; \
	fi

# ---------------------------------------------------------------------------
# Policy
# ---------------------------------------------------------------------------

.PHONY: opa-test
opa-test: ## Run Rego unit tests
	@bin=$$( $(call find_opa) ); \
	if [ -z "$$bin" ]; then \
		echo "OPA not found. Install: https://www.openpolicyagent.org/docs/latest/#running-opa"; \
		echo "or download a static binary into ./bin/opa"; exit 1; \
	fi; \
	echo "using $$bin"; \
	"$$bin" test $(OPA_POLICY) -v

.PHONY: policy-eval
policy-eval: ## Evaluate the policy against an input file (INPUT=path.json)
	@test -n "$${INPUT:-}" || { echo "usage: make policy-eval INPUT=request.json"; exit 1; }
	@bin=$$( $(call find_opa) ); \
	[ -n "$$bin" ] || { echo "OPA not found"; exit 1; }; \
	"$$bin" eval -i "$$INPUT" -d $(OPA_POLICY) 'data.meridian.authz' --format pretty

.PHONY: policy-fmt
policy-fmt: ## Format Rego files
	@bin=$$( $(call find_opa) ); \
	[ -n "$$bin" ] || { echo "OPA not found"; exit 1; }; \
	"$$bin" fmt -w $(OPA_POLICY)

# ---------------------------------------------------------------------------
# Tools & adapters
# ---------------------------------------------------------------------------

.PHONY: tools-check
tools-check: ## Report which optional external tools are installed
	@printf '%-14s %s\n' TOOL STATUS
	@for t in exiftool rg subfinder httpx sherlock holehe archivebox tor opa jq; do \
		if command -v $$t >/dev/null 2>&1; then \
			printf '%-14s %s\n' "$$t" "$$($$t --version 2>&1 | head -n1 || echo present)"; \
		else \
			printf '%-14s %s\n' "$$t" "missing"; \
		fi; \
	done

.PHONY: demo-adapter
demo-adapter: ## Run the reference Tier-A adapter through Tor (needs tor-up)
	cd packages/adapters && $(PYTHON) ransomware_live.py --limit 5

.PHONY: demo-adapter-json
demo-adapter-json: ## Print reference adapter envelopes as JSON (needs tor-up)
	cd packages/adapters && $(PYTHON) ransomware_live.py --limit 2 --json

# Phase 2 adapters. Each demo prints the first few normalised observations;
# append `--json` to see the full envelopes. Network adapters need `make tor-up`.
.PHONY: demo-adapter-ransomwatch demo-adapter-ransomlook
demo-adapter-ransomwatch: ## Demo: ransomwatch community claims (needs tor-up)
	cd packages/adapters && $(PYTHON) ransomwatch.py --limit 5

demo-adapter-ransomlook: ## Demo: ransomlook recent claims (needs tor-up)
	cd packages/adapters && $(PYTHON) ransomlook.py --limit 5

.PHONY: demo-adapter-exiftool demo-adapter-ripgrep
demo-adapter-exiftool: ## Demo: exiftool metadata (FILE=path/to/evidence)
	@test -n "$${FILE:-}" || { echo "usage: make demo-adapter-exiftool FILE=path"; exit 1; }
	cd packages/adapters && $(PYTHON) exiftool.py "$${FILE}"

demo-adapter-ripgrep: ## Demo: ripgrep search (PATTERN=foo TARGETS=path ...)
	@test -n "$${PATTERN:-}" -a -n "$${TARGETS:-}" || { echo "usage: make demo-adapter-ripgrep PATTERN=foo TARGETS=path"; exit 1; }
	cd packages/adapters && $(PYTHON) ripgrep.py "$${PATTERN}" $${TARGETS}

.PHONY: demo-adapter-subfinder demo-adapter-httpx
demo-adapter-subfinder: ## Demo: subfinder enumeration (DOMAIN=example.org; needs tor-up)
	@test -n "$${DOMAIN:-}" || { echo "usage: make demo-adapter-subfinder DOMAIN=example.org"; exit 1; }
	cd packages/adapters && $(PYTHON) subfinder.py "$${DOMAIN}"

demo-adapter-httpx: ## Demo: httpx probe (URLS="https://a https://b"; needs tor-up)
	@test -n "$${URLS:-}" || { echo "usage: make demo-adapter-httpx URLS='https://example.org'"; exit 1; }
	cd packages/adapters && $(PYTHON) httpx_probe.py $${URLS}

.PHONY: demo-adapter-sherlock demo-adapter-holehe demo-adapter-archivebox
demo-adapter-sherlock: ## Demo: sherlock username lookup (USERNAME=alice; needs tor-up)
	@test -n "$${USERNAME:-}" || { echo "usage: make demo-adapter-sherlock USERNAME=alice"; exit 1; }
	cd packages/adapters && $(PYTHON) sherlock.py "$${USERNAME}"

demo-adapter-holehe: ## Demo: holehe email checks (EMAIL=user@example.org; needs tor-up)
	@test -n "$${EMAIL:-}" || { echo "usage: make demo-adapter-holehe EMAIL=user@example.org"; exit 1; }
	cd packages/adapters && $(PYTHON) holehe.py "$${EMAIL}"

demo-adapter-archivebox: ## Demo: archivebox index capture (URLS optional; needs archivebox-up)
	cd packages/adapters && $(PYTHON) archivebox.py $${URLS:-}

.PHONY: adapter-selftest
adapter-selftest: ## Run the adapter SDK self-test
	cd packages/adapters && $(PYTHON) base.py

.PHONY: test
test: adapter-selftest ## Run the Python boundary tests and static anonymity audit
	$(PYTHON) -m unittest discover -s tests -v
	$(PYTHON) scripts/anon_check.py --no-net
	@if command -v $$( $(call find_opa) ) >/dev/null 2>&1 || [ -n "$$( $(call find_opa) )" ]; then \
		$(MAKE) opa-test; \
	else \
		echo "skipping OPA tests (binary not found)"; \
	fi

.PHONY: test-integration
test-integration: ## Run fabric tests against a live database (make up && make migrate first)
	$(PYTHON) -m unittest tests.test_fabric_integration -v

# ---------------------------------------------------------------------------
# Backup / restore (restic; encrypted at rest)
# ---------------------------------------------------------------------------
#
# Repo:     $MERIDIAN_RESTIC_REPO   (default ~/meridian-backups/restic)
# Password: $RESTIC_PASSWORD_FILE   (default ~/.config/meridian/restic-password)
#
# The password must NOT live beside the repo; keep a copy in a password manager
# and an offline escrow. Losing it means losing every snapshot.

.PHONY: backup-init
backup-init: ## Create the restic password (0600) and initialise the repository
	scripts/backup_init.sh

.PHONY: backup
backup: ## Encrypted backup: DB dump + .env + CAS + exports (restic)
	scripts/backup.sh

.PHONY: backup-fast
backup-fast: ## Encrypted backup without retention/prune (useful before risky work)
	scripts/backup.sh --no-prune

.PHONY: backup-check
backup-check: ## Verify the repository opens and sampled data is intact
	scripts/backup_check.sh

.PHONY: restore-drill
restore-drill: ## Rehearse a restore of the latest snapshot (--with-db for scratch DB)
	scripts/restore_drill.sh

.PHONY: restore-drill-db
restore-drill-db: ## Restore the latest snapshot into a scratch database and compare
	scripts/restore_drill.sh --with-db

.PHONY: restore
restore: ## Restore a restic snapshot id (SNAPSHOT=latest) into the live system
	@test -n "$${SNAPSHOT:-}" || { echo "usage: make restore SNAPSHOT=<id|latest>"; exit 1; }
	@echo "This overwrites the live DB/.env from snapshot $${SNAPSHOT}. Ctrl-C within 5s to abort."
	@sleep 5
	scripts/restore_live.sh "$${SNAPSHOT}"

# ---------------------------------------------------------------------------
# systemd (user units)
# ---------------------------------------------------------------------------

.PHONY: systemd-install
systemd-install: ## Install systemd user units with this checkout's paths
	scripts/install_systemd.sh

.PHONY: systemd-enable
systemd-enable: ## Install units and enable the target + timers
	scripts/install_systemd.sh --enable

.PHONY: systemd-uninstall
systemd-uninstall: ## Remove systemd user units (data and backups untouched)
	scripts/install_systemd.sh --uninstall

.PHONY: systemd-status
systemd-status: ## Show MERIDIAN unit + timer state
	@systemctl --user status meridian.target --no-pager || true
	@echo
	@systemctl --user list-timers 'meridian-*' --no-pager || true

# ---------------------------------------------------------------------------
# Host egress allowlist (nftables; root)
# ---------------------------------------------------------------------------
#
# These sever host-originated clearnet egress; Docker/Tor traffic is FORWARD and
# unaffected. Pull images BEFORE applying. See docs/05-anonymity.md §2.9.

.PHONY: nft-apply
nft-apply: ## Apply the host egress allowlist (sudo)
	sudo scripts/nft_apply.sh

.PHONY: nft-verify
nft-verify: ## Verify the allowlist blocks direct egress and Tor works (sudo)
	sudo scripts/nft_verify.sh

.PHONY: nft-rollback
nft-rollback: ## Remove the host egress allowlist and restore networking (sudo)
	sudo scripts/nft_rollback.sh

.PHONY: nft-install
nft-install: ## Persist the allowlist across reboots via a root systemd unit (sudo)
	sudo scripts/install_egress_unit.sh

.PHONY: nft-uninstall
nft-uninstall: ## Remove the boot-time egress unit and restore networking (sudo)
	sudo scripts/install_egress_unit.sh --uninstall

# ---------------------------------------------------------------------------
# Incident response
# ---------------------------------------------------------------------------

.PHONY: incident-check
incident-check: ## Fast post-incident audit: anon + backups + egress + state
	scripts/incident_check.sh

# ---------------------------------------------------------------------------
# Housekeeping
# ---------------------------------------------------------------------------

.PHONY: compose-config
compose-config: ## Validate the compose file
	$(COMPOSE) config >/dev/null && echo "compose file OK"

.PHONY: api
api: ## Run the FastAPI backend locally on 127.0.0.1:8080
	$(PYTHON) -m uvicorn packages.api.app:app --host 127.0.0.1 --port 8080

.PHONY: web
web: ## Run the Next.js console locally on http://localhost:3000
	cd apps/web && npm run dev

.PHONY: clean
clean: ## Remove Python caches and generated data (keeps backups)
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
	find . -type f -name '*.pyc' -delete
	@echo "cleaned"
