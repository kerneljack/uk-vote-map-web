#!/usr/bin/env bash
# Run every test: Python (data pipeline, page rules, vendored library hashes, nginx file),
# JavaScript unit tests, and the real-browser tests (headless Chromium, no extra packages).
# Run from anywhere: ./scripts/test-all.sh        Exit code 0 only if all three suites pass.
#
# Python: uses the project's .venv if ./scripts/setup.sh made one, else python3. pytest is NOT needed:
# if it is installed it is used, otherwise the same tests run with Python's built-in unittest.
# Browser tests need Node 22+ and a Chromium/Chrome (set CHROME_BIN=/path/to/chrome if it is not found).
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT" || exit 2
PY="python3"
[ -x "$ROOT/.venv/bin/python" ] && PY="$ROOT/.venv/bin/python"
failed=0

echo "=== Python tests ==="
if PYTHONPATH="$ROOT/src" "$PY" -c "import pytest" >/dev/null 2>&1; then
  PYTHONPATH="$ROOT/src" "$PY" -m pytest -q tests || failed=1
else
  echo "(pytest is not installed: using Python's built-in unittest, which runs the same tests)"
  PYTHONPATH="$ROOT/src" "$PY" -m unittest discover -s tests || failed=1
fi

echo
echo "=== JavaScript unit tests (node --test) ==="
node --test --test-reporter=dot "site/js/*.test.mjs" tests/e2e/find-chrome.test.mjs || failed=1

echo
echo "=== Browser tests (headless Chromium) ==="
node --test --test-reporter=dot tests/e2e/page.test.mjs tests/e2e/screenshots.test.mjs || failed=1

echo
if [ "$failed" -eq 0 ]; then echo "ALL TESTS PASSED"; else echo "SOME TESTS FAILED"; fi
exit "$failed"
