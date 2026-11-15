#!/usr/bin/env bash
# Start a local Label Studio server for Module 2 (HITL correction).
# On first run, generates module2/.env with a random admin password and API token.
set -euo pipefail

MODULE2_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(dirname "$MODULE2_DIR")"
LS_BIN="$REPO_ROOT/.venv-labelstudio/bin/label-studio"
ENV_FILE="$MODULE2_DIR/.env"

if [[ ! -x "$LS_BIN" ]]; then
  echo "Label Studio not found. Install it first:"
  echo "  uv venv .venv-labelstudio --python 3.12"
  echo "  VIRTUAL_ENV=.venv-labelstudio uv pip install label-studio label-studio-sdk"
  exit 1
fi

if [[ ! -f "$ENV_FILE" ]]; then
  cat > "$ENV_FILE" <<CREDS
LS_URL=http://localhost:8080
LS_USERNAME=admin@fyp.local
LS_PASSWORD=$(openssl rand -hex 12)
LS_API_TOKEN=$(openssl rand -hex 20)
CREDS
  echo "Created $ENV_FILE with new admin credentials."
fi
set -a; source "$ENV_FILE"; set +a

# Allow Label Studio to serve images straight from this repo (no copying/uploading)
export LABEL_STUDIO_LOCAL_FILES_SERVING_ENABLED=true
export LABEL_STUDIO_LOCAL_FILES_DOCUMENT_ROOT="$REPO_ROOT"

# Skip the 3-day-inactivity / 8-day-max auto logout (server is localhost-only);
# the login cookie still expires after Django's default 2 weeks
export INACTIVITY_SESSION_TIMEOUT_ENABLED=0

echo "Label Studio → $LS_URL   (login: $LS_USERNAME, password in module2/.env)"
exec "$LS_BIN" start \
  --data-dir "$MODULE2_DIR/labelstudio_data" \
  --internal-host 127.0.0.1 \
  --port 8080 \
  --username "$LS_USERNAME" \
  --password "$LS_PASSWORD" \
  --user-token "$LS_API_TOKEN" \
  --enable-legacy-api-token \
  --no-browser
