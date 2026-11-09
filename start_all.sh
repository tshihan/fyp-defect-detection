#!/usr/bin/env bash
# Start Label Studio (Module 2) and the Streamlit UI (Module 1) together.
# Ctrl+C stops both.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
STREAMLIT_BIN="$REPO_ROOT/.venv/bin/streamlit"
LS_LOG="$REPO_ROOT/module2/labelstudio_data/labelstudio.log"

if [[ ! -x "$STREAMLIT_BIN" ]]; then
  echo "Streamlit not found in .venv — install the root requirements first."
  exit 1
fi

for port in 8080 8501; do
  if lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; then
    echo "Port $port is already in use — is Label Studio or Streamlit already running?"
    echo "  Find it with: lsof -nP -iTCP:$port -sTCP:LISTEN"
    exit 1
  fi
done

cleanup() {
  echo -e "\nStopping Label Studio and Streamlit..."
  kill "${LS_PID:-}" "${ST_PID:-}" 2>/dev/null || true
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

# ── Streamlit (foreground output) ─────────────────────────────────────────────
cd "$REPO_ROOT"
"$STREAMLIT_BIN" run app.py --server.headless true --server.port 8501 &
ST_PID=$!

sleep 3
echo
echo "  Streamlit UI  → http://localhost:8501"
echo "  Label Studio  → http://localhost:8080   (login in module2/.env)"
echo "  Label Studio log: $LS_LOG"
echo "  Press Ctrl+C to stop both."
echo

wait "$ST_PID"
