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
# Extra pytest / vitest arguments (037, e.g. one file); empty = the full run, unchanged.
PYTEST_ARGS ?=
VITEST_ARGS ?=
# CI sets --no-deps (037): every transitive package must be pinned, `pip check` then proves it.
PIP_FLAGS ?=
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

# PART=1/2: only this part of the backend tests (089, backend/tests/parts.py); empty = all.
PART ?=
PART_ARG = $(if $(PART),--part=$(PART))
# TIMES=1 (CI): JUnit reports, which `make test-times-*` reads after the tests.
ifeq ($(TIMES),1)
TIMES_PASS1 = --junitxml=times-parallel.xml
TIMES_PASS2 = --junitxml=times-serial.xml
TIMES_VITEST = --reporter=default --reporter=github-actions --reporter=junit --outputFile.junit=times.xml
endif

# `$(call timed,<name>,<commands>)`: one shell; the exit code of <commands> is kept.
timed = start=$$(date +%s); trap 'echo "make $(1): $$(( $$(date +%s) - start )) s"' EXIT; $(2)

.PHONY: install install-backend install-frontend test test-all test-changed test-backend \
	test-frontend test-frontend-one test-times-backend test-times-frontend test-docs lint lint-backend lint-frontend selftest \
	frontend-build cron-smoke landing-shots schema e2e e2e-one e2e-prepare build-frontend icons

install: install-backend install-frontend

install-backend:
	$(PYTHON) -m pip install -q $(PIP_FLAGS) -r backend/requirements-dev.txt
	$(if $(PIP_FLAGS),$(PYTHON) -m pip check)

# npm ci only, never npm install: package-lock.json is the frontend's pin (037).
install-frontend:
	cd frontend && npm ci --silent

# lint + pytest + vitest at the same time; output is grouped per target.
test:
	@$(call timed,test,$(MAKE) --no-print-directory -j3 --output-sync=target lint test-backend test-frontend)

test-all:
	@$(call timed,test-all,$(MAKE) --no-print-directory test && $(MAKE) --no-print-directory e2e)

# Pass 1: every test not marked `serial`, one database per xdist worker (test_sharelo_gw<N>).
# worksteal: a worker that is done takes tests from another; without it three waited up to 130 s.
# Pass 2: the `serial` tests alone; exit 5 = none collected, which is fine.
test-backend:
	@$(call timed,test-backend,\
	  ($(BACKEND) $(PYTHON) -m pytest -n auto --dist worksteal -m "not serial" $(PYTEST_DB) $(PART_ARG) $(COV_PASS1) $(TIMES_PASS1) $(PYTEST_ARGS)) && \
	  { ($(BACKEND) $(PYTHON) -m pytest -m serial $(PYTEST_DB) $(PART_ARG) $(COV_PASS2) $(TIMES_PASS2) $(PYTEST_ARGS)); rc=$$?; [ $$rc -eq 0 ] || [ $$rc -eq 5 ]; } \
	  $(COV_REPORT))

test-frontend:
	@$(call timed,test-frontend,$(FRONTEND) $(VITEST) -- $(TIMES_VITEST) $(VITEST_ARGS))

# After a run with TIMES=1: total and slowest tests; fails when one test took over 30 s (089).
test-times-backend:
	$(PYTHON) scripts/test_times.py backend/times-parallel.xml backend/times-serial.xml

test-times-frontend:
	$(PYTHON) scripts/test_times.py frontend/times.xml

# One vitest file (T=src/lib/money.test.ts), optionally one title grep (G="formats"); exits 1
# when nothing ran, which plain `vitest run <file> -t <no match>` does not (037).
test-frontend-one:
	@test -n "$(T)" || { echo 'usage: make test-frontend-one T=<file> [G=<title grep>]'; exit 2; }
	@$(call timed,test-frontend-one,$(FRONTEND) node scripts/vitest-one.mjs "$(T)" $(if $(G),-t "$(G)"))

# What CI runs on a docs-only pull request (037): only the tests that open docs.
test-docs:
	@$(call timed,test-docs,$(BACKEND) $(PYTHON) -m pytest -m reads_docs $(PYTEST_DB))

# Proves lint, test-backend and test-frontend can go red (037): plants one error per check in a
# throw-away copy of the tree; never touches this checkout.
selftest:
	@$(call timed,selftest,scripts/selftest-checks.sh)

# Ticket 047: the real cron image with the server compose pair stays up and backs up (CI only;
# the script refuses without CI=true because it creates /var/backups/sharelo on the host).
cron-smoke:
	scripts/cron-smoke.sh

# The production build of the SPA (tsc + vite build), without copying it anywhere.
# The second command: what an offline start needs is precached together (073, ADR 030). The third: the
# landing page is small and does not load the app (085).
frontend-build:
	cd frontend && npm run build && node scripts/check-shell.mjs && node scripts/check-landing.mjs

# Quick loop: only tests whose code changed (pytest-testmon; the first run is a full serial run
# that builds .testmondata) + vitest --changed against git. Exit 5 = nothing affected.
test-changed:
	@$(call timed,test-changed,\
	  { ($(BACKEND) $(PYTHON) -m pytest --testmon -q $(PYTEST_DB)); rc=$$?; [ $$rc -eq 0 ] || [ $$rc -eq 5 ]; } && \
	  ($(FRONTEND) npm run test:changed))

lint: lint-backend lint-frontend

lint-backend:
	$(BACKEND) $(PYTHON) -m ruff check . ../scripts
	$(BACKEND) $(PYTHON) -m ruff format --check . ../scripts
	$(BACKEND) shellcheck -x ../deploy/*.sh ../scripts/*.sh

lint-frontend:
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
e2e e2e-one e2e-prepare landing-shots: export E2E = 1
e2e e2e-one e2e-prepare landing-shots: export DATABASE_URL = postgres://sharelo:sharelo@localhost:5432/sharelo_e2e
e2e e2e-one e2e-prepare landing-shots: export E2E_MAIL_DIR = $(CURDIR)/frontend/.e2e-mail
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

# The pictures of the landing page (085), taken from the demo of the current build. Look at them, then
# commit frontend/public/landing/.
landing-shots:
	@$(call timed,landing-shots,(cd frontend && npm run build) && $(MAKE) --no-print-directory e2e-prepare && \
	  cd frontend && LANDING_SHOTS=1 npx playwright test --no-deps --project=pictures)

# The production image does this in its multi-stage build; this is the same sequence for a bare checkout.
# Django serves backend/frontend_dist (settings.FRONTEND_DIST) at the site root.
build-frontend:
	cd frontend && npm ci && npm run build
	rm -rf backend/frontend_dist && cp -r frontend/dist backend/frontend_dist
	$(BACKEND) $(PYTHON) manage.py collectstatic --noinput
