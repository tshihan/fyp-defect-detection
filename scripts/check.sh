#!/usr/bin/env bash
# Every quality gate in one command: backend lint + tests, generated API types, frontend types + lint.
set -euo pipefail
cd "$(dirname "$0")/.."

echo "== ruff";                  .venv/bin/ruff check backend
echo "== pytest";                .venv/bin/python -m pytest backend -q
echo "== API types up to date";  scripts/gen_api.sh --check
echo "== tsc";                   pnpm -C frontend exec tsc -b
echo "== oxlint";                pnpm -C frontend lint
echo "All checks passed."
