#!/usr/bin/env bash
# Regenerate frontend/src/api/schema.d.ts from the FastAPI OpenAPI schema (no server needed).
#   scripts/gen_api.sh          write the file
#   scripts/gen_api.sh --check  fail if the committed file is out of date
set -euo pipefail
cd "$(dirname "$0")/.."

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
.venv/bin/python -c "import json; from backend.main import app; print(json.dumps(app.openapi(), indent=2))" > "$TMP/openapi.json"
OUT="$PWD/frontend/src/api/schema.d.ts"
mkdir -p "$(dirname "$OUT")"

if [[ "${1:-}" == "--check" ]]; then
  pnpm -C frontend exec openapi-typescript "$TMP/openapi.json" -o "$TMP/schema.d.ts" > /dev/null
  if ! diff -q "$TMP/schema.d.ts" "$OUT" > /dev/null; then
    echo "frontend/src/api/schema.d.ts is out of date. Run: pnpm -C frontend gen:api"
    exit 1
  fi
else
  pnpm -C frontend exec openapi-typescript "$TMP/openapi.json" -o "$OUT"
fi
