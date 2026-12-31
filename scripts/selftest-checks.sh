#!/usr/bin/env bash
# Ticket 037: prove that `make lint`, `make lint-backend`, `make test-frontend(-one)` and
# `make test-backend` can actually go red (tabloto's tsc checked nothing for 20 stages).
# Works on a throw-away copy of the tree (tracked + untracked, not ignored); never touches the
# checkout. Every planted error carries a unique SELFTEST_SENTINEL_* and every step asserts the
# exit code, the sentinel and the runner's own count, so a red for another reason (a crash, a
# file that was never collected) fails the self-test instead of passing it.
set -uo pipefail

ROOT="$(git rev-parse --show-toplevel)"
COPY="$(mktemp -d "${TMPDIR:-/tmp}/sharelo-selftest.XXXXXX")"
trap 'rm -rf "$COPY"' EXIT

(cd "$ROOT" && git ls-files -z --cached --others --exclude-standard |
  xargs -0 cp --parents -t "$COPY" --) || { echo "selftest: copying the tree failed"; exit 1; }
ln -s "$ROOT/frontend/node_modules" "$COPY/frontend/node_modules"

# Its own test database names: the run guard must not see an outer run's databases.
export TEST_DATABASE_NAME=test_selftest
unset COVERAGE VITEST_ARGS PYTEST_ARGS
# CI runners make vitest colour its summary; matches must see plain text.
export NO_COLOR=1

OUT=""
STEP=""

fail() {
  echo "selftest: $STEP FAILED — $1"
  echo "----- output of the command -----"
  echo "$OUT"
  exit 1
}

# run <expect: 0 | nonzero> <command...>, in the copy; the output lands in $OUT
run() {
  local expect=$1 rc
  shift
  OUT="$(cd "$COPY" && "$@" 2>&1)"
  rc=$?
  # shellcheck disable=SC2001  # a regex over escape codes; ${var//} has no character classes
  OUT="$(sed 's/\x1b\[[0-9;]*[A-Za-z]//g' <<<"$OUT")"
  if [ "$expect" = 0 ] && [ "$rc" -ne 0 ]; then fail "expected exit 0, got $rc from: $*"; fi
  if [ "$expect" = nonzero ] && [ "$rc" -eq 0 ]; then fail "expected a non-zero exit from: $*"; fi
}

has() { grep -qF -- "$1" <<<"$OUT" || fail "output lacks: $1"; }
lacks() { if grep -qF -- "$1" <<<"$OUT"; then fail "output unexpectedly contains: $1"; fi; }
has_re() { grep -qE -- "$1" <<<"$OUT" || fail "output lacks /$1/"; }
ok() { echo "selftest: $STEP ok"; }

# ---- step 0: the clean copy is green for the same commands -----------------------------
STEP="0 clean copy"
run 0 make --no-print-directory lint-backend
has "All checks passed!"
lacks "SELFTEST_SENTINEL"
run 0 make --no-print-directory lint
lacks "error TS"
lacks "SELFTEST_SENTINEL"
run 0 make --no-print-directory test-frontend-one T=src/lib/budgets.test.ts
has_re "Tests +[1-9][0-9]* passed \([1-9][0-9]*\)"
run 0 make --no-print-directory test-backend PYTEST_ARGS=tests/test_db.py
has_re "[1-9][0-9]* passed"
lacks " failed"
run 0 bash -c "cd backend && python3 -m pytest -p no:cacheprovider tests/test_requirements.py"
has_re "[1-9][0-9]* passed"
lacks " failed"
ok

# ---- step 1: a type error makes `make lint` fail -----------------------------------------
STEP="1 tsc (make lint)"
echo 'export const SELFTEST_SENTINEL_TSC: number = "x";' >"$COPY/frontend/src/selftest_planted.ts"
run nonzero make --no-print-directory lint
has "selftest_planted.ts"
has "error TS2322"
rm "$COPY/frontend/src/selftest_planted.ts"
ok

# ---- step 2: a failing vitest makes test-frontend-one and test-frontend fail ---------------
STEP="2 vitest (make test-frontend-one, make test-frontend)"
cat >"$COPY/frontend/src/selftest_planted.test.ts" <<'EOF'
it("planted", () => expect(1, "SELFTEST_SENTINEL_VITEST").toBe(2));
EOF
run nonzero make --no-print-directory test-frontend-one T=src/selftest_planted.test.ts
has "SELFTEST_SENTINEL_VITEST"
has_re "Tests +1 failed"
run nonzero make --no-print-directory test-frontend
has "SELFTEST_SENTINEL_VITEST"
has_re "Tests +1 failed"
rm "$COPY/frontend/src/selftest_planted.test.ts"
ok

# ---- step 3: a filter that matches nothing is not a pass ---------------------------------
STEP="3 vitest 0 tests (make test-frontend-one G=)"
run nonzero make --no-print-directory test-frontend-one T=src/lib/budgets.test.ts G=SELFTEST_NO_SUCH_TITLE
has "vitest ran 0 tests"
ok

# ---- step 4: a failing pytest makes test-backend fail ------------------------------------
STEP="4 pytest (make test-backend)"
cat >"$COPY/backend/tests/test_selftest_planted.py" <<'EOF'
def test_planted():
    assert "SELFTEST_SENTINEL_PYTEST" == ""
EOF
run nonzero make --no-print-directory test-backend PYTEST_ARGS=tests/test_selftest_planted.py
has "FAILED tests/test_selftest_planted.py::test_planted"
has "SELFTEST_SENTINEL_PYTEST"
has_re "(^|[^0-9])1 failed"
rm "$COPY/backend/tests/test_selftest_planted.py"
ok

# ---- step 4b: a test that takes too long fails the guard (089) -----------------------------
STEP="4b slow tests (make test-times-backend)"
cat >"$COPY/backend/tests/test_selftest_planted.py" <<'EOF'
import time


def test_selftest_sentinel_sleeps():
    time.sleep(1.2)
EOF
run 0 make --no-print-directory test-backend TIMES=1 PYTEST_ARGS=tests/test_selftest_planted.py
run 0 make --no-print-directory test-times-backend
has "1 tests"
sed -i 's/^LIMIT = 30.0$/LIMIT = 1.0/' "$COPY/scripts/test_times.py"
run nonzero make --no-print-directory test-times-backend
has "test_selftest_planted.py::test_selftest_sentinel_sleeps took 1."
cp "$ROOT/scripts/test_times.py" "$COPY/scripts/test_times.py"
rm "$COPY/backend/tests/test_selftest_planted.py"
ok

# ---- step 5: an unused import makes lint-backend fail ------------------------------------
STEP="5 ruff (make lint-backend)"
echo 'import os as SELFTEST_SENTINEL_RUFF' >"$COPY/backend/selftest_planted.py"
run nonzero make --no-print-directory lint-backend
has "F401"
has "SELFTEST_SENTINEL_RUFF"
rm "$COPY/backend/selftest_planted.py"
ok

# ---- step 6: a range specifier makes the requirements test fail --------------------------
STEP="6 requirements pin (tests/test_requirements.py)"
echo 'selftest-sentinel-pkg>=1.0' >>"$COPY/backend/requirements-dev.txt"
run nonzero bash -c "cd backend && python3 -m pytest -p no:cacheprovider tests/test_requirements.py"
has "selftest-sentinel-pkg"
has_re "(^|[^0-9])1 failed"
cp "$ROOT/backend/requirements-dev.txt" "$COPY/backend/requirements-dev.txt"
ok

echo "selftest: all checks can fail"
