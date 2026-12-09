#!/usr/bin/env bash
# Start Label Studio (Module 2) and the web app together: one FastAPI process serves the API and the built
# React frontend on http://localhost:8000. Ctrl+C stops both.
#
# The frontend is built first if it is missing or older than its sources (needs pnpm).
# For frontend development use two terminals instead:
#   .venv/bin/uvicorn backend.main:app --reload --port 8000     and     pnpm -C frontend dev   (http://localhost:5173)
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
UVICORN_BIN="$REPO_ROOT/.venv/bin/uvicorn"   # must be the .venv one: retraining reuses its Python
DIST_INDEX="$REPO_ROOT/frontend/dist/index.html"
LS_LOG="$REPO_ROOT/module2/labelstudio_data/labelstudio.log"

if [[ ! -x "$UVICORN_BIN" ]]; then
  echo "uvicorn not found in .venv — install the root requirements first:"
  echo "  uv pip install --python .venv/bin/python -r requirements.txt"
  exit 1
fi

# ── Frontend build (only when stale) ──────────────────────────────────────────
stale=0
if [[ ! -f "$DIST_INDEX" ]]; then
  stale=1
elif [[ -n "$(find "$REPO_ROOT/frontend/src" "$REPO_ROOT/frontend/index.html" "$REPO_ROOT/frontend/package.json" \
                    "$REPO_ROOT/frontend/vite.config.ts" -newer "$DIST_INDEX" -print -quit 2>/dev/null)" ]]; then
  stale=1
fi
if [[ "$stale" == 1 ]]; then
  if ! command -v pnpm >/dev/null 2>&1; then
    echo "The frontend needs building but pnpm is not installed (https://pnpm.io/installation)."
    exit 1
  fi
  echo "Building the frontend…"
  (cd "$REPO_ROOT/frontend" && pnpm install --frozen-lockfile >/dev/null && pnpm build >/dev/null)
fi

for port in 8080 8000; do
  if lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; then
    echo "Port $port is already in use — is Label Studio or the web app already running?"
    echo "  Find it with: lsof -nP -iTCP:$port -sTCP:LISTEN"
    exit 1
  fi
done

cleanup() {
  echo -e "\nStopping Label Studio and the web app..."
  kill "${LS_PID:-}" "${API_PID:-}" 2>/dev/null || true
  wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM

# ── Label Studio (background, logs to file) ───────────────────────────────────
mkdir -p "$(dirname "$LS_LOG")"
"$REPO_ROOT/module2/start_labelstudio.sh" > "$LS_LOG" 2>&1 &
LS_PID=$!

echo -n "Starting Label Studio"
for _ in $(seq 1 60); do
  if curl -s -o /dev/null -w '%{http_code}' http://localhost:8080/health 2>/dev/null | grep -q 200; then
    echo " ✓"
    break
  fi
  if ! kill -0 "$LS_PID" 2>/dev/null; then
    echo -e "\nLabel Studio failed to start — see $LS_LOG"
    exit 1
  fi
  echo -n "."
  sleep 2
done

# ── Web app (API + built frontend) ────────────────────────────────────────────
cd "$REPO_ROOT"
"$UVICORN_BIN" backend.main:app --port 8000 --log-level warning &
API_PID=$!

echo -n "Starting the web app"
for _ in $(seq 1 30); do
  if curl -s -o /dev/null http://localhost:8000/api/health 2>/dev/null; then
    echo " ✓"
    break
  fi
  if ! kill -0 "$API_PID" 2>/dev/null; then
    echo -e "\nThe web app failed to start."
    exit 1
  fi
  echo -n "."
  sleep 1
done

echo
echo "  Web app       → http://localhost:8000"
echo "  Label Studio  → http://localhost:8080   (login in module2/.env)"
echo "  Label Studio log: $LS_LOG"
echo "  Press Ctrl+C to stop both."
echo

wait "$API_PID"
