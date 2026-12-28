#!/usr/bin/env bash
# Start Label Studio, the API, and Vite with live reload on http://localhost:5173.
# Use --demo to serve the built frontend from FastAPI on http://localhost:8000.
#
# The frontend is built first if it is missing or older than its sources (needs pnpm).
# Ctrl+C stops the services.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
UVICORN_BIN="$REPO_ROOT/.venv/bin/uvicorn"   # must be the .venv one: retraining reuses its Python
DIST_INDEX="$REPO_ROOT/frontend/dist/index.html"
LS_LOG="$REPO_ROOT/data/labelstudio/labelstudio.log"
MODE="${1:---dev}"
if [[ "$MODE" != "--demo" && "$MODE" != "--dev" ]] || [[ $# -gt 1 ]]; then
  echo "Usage: ./start_all.sh [--dev|--demo]"
  exit 1
fi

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
if [[ "$MODE" == "--demo" && "$stale" == 1 ]]; then
  if ! command -v pnpm >/dev/null 2>&1; then
    echo "The frontend needs building but pnpm is not installed (https://pnpm.io/installation)."
    exit 1
  fi
  echo "Building the frontend…"
  (cd "$REPO_ROOT/frontend" && pnpm install --frozen-lockfile >/dev/null && pnpm build >/dev/null)
fi

ports=(8080 8000)
if [[ "$MODE" == "--dev" ]]; then
  if ! command -v pnpm >/dev/null 2>&1 || [[ ! -x "$REPO_ROOT/frontend/node_modules/.bin/vite" ]]; then
    echo "Frontend dependencies are missing. Install pnpm and run: pnpm -C frontend install --frozen-lockfile"
    exit 1
  fi
  ports+=(5173)
fi
for port in "${ports[@]}"; do
  if lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; then
    echo "Port $port is already in use — is Label Studio or the web app already running?"
    echo "  Find it with: lsof -nP -iTCP:$port -sTCP:LISTEN"
    exit 1
  fi
done

cleanup() {
  echo -e "\nStopping Label Studio and the web app..."
  kill "${LS_PID:-}" "${API_PID:-}" "${VITE_PID:-}" 2>/dev/null || true
  wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM

# ── Label Studio (background, logs to file) ───────────────────────────────────
mkdir -p "$(dirname "$LS_LOG")"
"$REPO_ROOT/scripts/start_labelstudio.sh" > "$LS_LOG" 2>&1 &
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
uvicorn_args=(backend.main:app --port 8000 --log-level warning)
if [[ "$MODE" == "--dev" ]]; then
  uvicorn_args+=(--reload --reload-dir backend)
fi
"$UVICORN_BIN" "${uvicorn_args[@]}" &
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

if [[ "$MODE" == "--dev" ]]; then
  # Rebuild Vite's generated dependency cache on startup to avoid stale chunks.
  (cd "$REPO_ROOT/frontend" && exec pnpm exec vite --strictPort --force) &
  VITE_PID=$!
  echo "  Development app → http://localhost:5173 (frontend and backend auto-reload)"
else
  echo "  Web app       → http://localhost:8000"
fi
echo "  Label Studio  → http://localhost:8080   (login in data/.env)"
echo "  Label Studio log: $LS_LOG"
echo "  Press Ctrl+C to stop both."
echo

wait "$API_PID"
