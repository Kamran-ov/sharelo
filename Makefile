# Targets run directly against DATABASE_URL, or through compose with USE_DOCKER=1.
# DATABASE_URL and SECRET_KEY below are test values for local/CI runs; never used in production.
# Every target finishes on its own (no watch modes) and prints its wall-clock time; see docs/testing.md.
SHELL := /bin/bash
PYTHON ?= python3
# invoked as `python -m` so the interpreter that holds the installed packages is the one used
export DATABASE_URL ?= postgres://sharelo:sharelo@localhost:5432/sharelo
export SECRET_KEY ?= test-only-not-a-secret
# Fresh test databases every run, locally and in CI. Not --reuse-db: a worker whose last test
# was transaction=True leaves its database flushed (seeded categories gone), and the next run
# fails; measured, keeping them saved nothing (38 s fresh vs 41 s reused, 034 REPORT).
PYTEST_DB ?= --create-db
# Playwright workers: half the cores, at least 1 (frontend/playwright.config.ts reads the same var).
export E2E_WORKERS ?= $(shell $(PYTHON) -c "import os; print(max(1, (os.cpu_count() or 2) // 2))")

ifeq ($(USE_DOCKER),1)
BACKEND = docker compose run --rm backend
FRONTEND = docker compose run --rm frontend
else
BACKEND = cd backend &&
FRONTEND = cd frontend &&
endif

ifeq ($(COVERAGE),1)
COV_PASS1 = --cov=. --cov-report=
COV_PASS2 = --cov=. --cov-append --cov-report=
COV_REPORT = && $(BACKEND) $(PYTHON) -m coverage report --skip-covered --sort=cover
VITEST = npm run test:coverage
else
VITEST = npm test
endif

# `$(call timed,<name>,<commands>)`: one shell; the exit code of <commands> is kept.
timed = start=$$(date +%s); trap 'echo "make $(1): $$(( $$(date +%s) - start )) s"' EXIT; $(2)

.PHONY: install test test-all test-changed test-backend test-frontend lint schema e2e e2e-one e2e-prepare build-frontend icons

install:
	$(PYTHON) -m pip install -q -r backend/requirements-dev.txt
	cd frontend && npm ci --silent

# lint + pytest + vitest at the same time; output is grouped per target.
test:
	@$(call timed,test,$(MAKE) --no-print-directory -j3 --output-sync=target lint test-backend test-frontend)

test-all:
	@$(call timed,test-all,$(MAKE) --no-print-directory test && $(MAKE) --no-print-directory e2e)

# Pass 1: every test not marked `serial`, one database per xdist worker (test_sharelo_gw<N>).
# Pass 2: the `serial` tests alone; exit 5 = none collected, which is fine.
test-backend:
	@$(call timed,test-backend,\
	  ($(BACKEND) $(PYTHON) -m pytest -n auto -m "not serial" $(PYTEST_DB) $(COV_PASS1)) && \
	  { ($(BACKEND) $(PYTHON) -m pytest -m serial $(PYTEST_DB) $(COV_PASS2)); rc=$$?; [ $$rc -eq 0 ] || [ $$rc -eq 5 ]; } \
	  $(COV_REPORT))

test-frontend:
	@$(call timed,test-frontend,$(FRONTEND) $(VITEST))

# Quick loop: only tests whose code changed (pytest-testmon; the first run is a full serial run
# that builds .testmondata) + vitest --changed against git. Exit 5 = nothing affected.
test-changed:
	@$(call timed,test-changed,\
	  { ($(BACKEND) $(PYTHON) -m pytest --testmon -q $(PYTEST_DB)); rc=$$?; [ $$rc -eq 0 ] || [ $$rc -eq 5 ]; } && \
	  ($(FRONTEND) npm run test:changed))

lint:
	$(BACKEND) $(PYTHON) -m ruff check .
	$(BACKEND) $(PYTHON) -m ruff format --check .
	$(BACKEND) shellcheck -x ../deploy/*.sh
	$(FRONTEND) npm run lint

schema:
	$(BACKEND) $(PYTHON) manage.py spectacular --format openapi-json --file ../frontend/src/api/schema.json --validate --fail-on-warn

# Brand assets (icons, favicon, offline.css, fonts, brand-stamp.json) from docs/design/.
# Run after EVERY edit of docs/design/tokens.css or logo-mark.svg; output is committed.
icons:
	cd frontend && node scripts/brand-assets.mjs

# Browser tests, local only (not in CI): Playwright starts and stops the servers itself
# (frontend/playwright.config.ts), one backend + one vite preview per worker. Worker N has its
# own database sharelo_w<N>_e2e, cloned from the migrated sharelo_e2e by `e2e_prepare --workers`
# BEFORE Playwright starts (its servers start at the same time, so none of them may prepare).
# The settings refuse any database whose name does not end in _e2e.
e2e e2e-one e2e-prepare: export E2E = 1
e2e e2e-one e2e-prepare: export DATABASE_URL = postgres://sharelo:sharelo@localhost:5432/sharelo_e2e
e2e e2e-one e2e-prepare: export E2E_MAIL_DIR = $(CURDIR)/frontend/.e2e-mail
e2e-prepare:
	cd backend && $(PYTHON) manage.py e2e_prepare --workers $(E2E_WORKERS)

e2e:
	@$(call timed,e2e,(cd frontend && npm run build) && $(MAKE) --no-print-directory e2e-prepare && cd frontend && npx playwright test)

# One spec file (T=expenses.spec.ts) or a title grep (T="settle"); builds only if dist is missing.
e2e-one:
	@test -n "$(T)" || { echo 'usage: make e2e-one T=<file.spec.ts | title grep>'; exit 2; }
	@$(call timed,e2e-one,\
	  { [ -d frontend/dist ] || (cd frontend && npm run build); } && $(MAKE) --no-print-directory e2e-prepare && \
	  cd frontend && case "$(T)" in (*.spec.ts) npx playwright test --no-deps "$(T)";; (*) npx playwright test --no-deps --grep "$(T)";; esac)

# The production image does this in its multi-stage build; this is the same sequence for a bare checkout.
# Django serves backend/frontend_dist (settings.FRONTEND_DIST) at the site root.
build-frontend:
	cd frontend && npm ci && npm run build
	rm -rf backend/frontend_dist && cp -r frontend/dist backend/frontend_dist
	$(BACKEND) $(PYTHON) manage.py collectstatic --noinput
