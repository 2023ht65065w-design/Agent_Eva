#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
CONFIG_DIR="$HOME/.config/agent_eva"
TOKEN_FILE="$CONFIG_DIR/shared_token"
WORKSPACE="$HOME/Agent_Eva_Projects"

usage() {
  cat <<'EOF'
Agent_Eva command center

Usage: ./agent_eva.sh <command>

Commands:
  setup          Install/update server and worker Python environments
  init           Create the shared token (only if it does not exist)
  server         Start the HP control server (LAN accessible)
  hp-worker      Start the HP local worker
  build          Build server/worker wheels and compile Python sources
  test           Run server and worker test suites
  health         Check the local server health endpoint
  token          Print the shared token for QR/pairing use (keep private)
  help           Show this help

Run server and hp-worker in separate terminal windows.
EOF
}

case "${1:-help}" in
  setup)
    (cd "$ROOT/server" && ./setup.sh)
    (cd "$ROOT/worker" && ./setup.sh)
    echo "Agent_Eva setup completed. Next run: ./agent_eva.sh init"
    ;;
  init)
    mkdir -p "$CONFIG_DIR" "$WORKSPACE"
    chmod 700 "$CONFIG_DIR"
    if [[ ! -s "$TOKEN_FILE" ]]; then
      command -v openssl >/dev/null || { echo "Install openssl first." >&2; exit 1; }
      openssl rand -hex 32 > "$TOKEN_FILE"
      chmod 600 "$TOKEN_FILE"
      echo "A new shared token was created at $TOKEN_FILE"
    else
      chmod 600 "$TOKEN_FILE"
      echo "Existing shared token retained: $TOKEN_FILE"
    fi
    ;;
  server)
    [[ -s "$TOKEN_FILE" ]] || { echo "Run ./agent_eva.sh init first." >&2; exit 1; }
    export AGENT_EVA_SHARED_TOKEN="$(<"$TOKEN_FILE")"
    export AGENT_EVA_HOST="${AGENT_EVA_HOST:-0.0.0.0}"
    export AGENT_EVA_PORT="${AGENT_EVA_PORT:-8765}"
    DEFAULT_DB="$HOME/.local/share/agent_eva/agent_eva.db"
    LEGACY_DB="$ROOT/server/agent_eva.db"
    if [[ -z "${AGENT_EVA_DB_PATH:-}" && ! -e "$DEFAULT_DB" && -f "$LEGACY_DB" ]]; then
      mkdir -p "$(dirname "$DEFAULT_DB")"
      cp -p "$LEGACY_DB" "$DEFAULT_DB"
      echo "Migrated the existing M0/M1 database to $DEFAULT_DB"
    fi
    export AGENT_EVA_DB_PATH="${AGENT_EVA_DB_PATH:-$DEFAULT_DB}"
    mkdir -p "$(dirname "$AGENT_EVA_DB_PATH")"
    exec "$ROOT/server/run.sh"
    ;;
  hp-worker)
    [[ -s "$TOKEN_FILE" ]] || { echo "Run ./agent_eva.sh init first." >&2; exit 1; }
    mkdir -p "$WORKSPACE"
    export AGENT_EVA_SERVER_URL="${AGENT_EVA_SERVER_URL:-http://127.0.0.1:8765}"
    export AGENT_EVA_SHARED_TOKEN="$(<"$TOKEN_FILE")"
    export AGENT_EVA_WORKER_ID="${AGENT_EVA_WORKER_ID:-hp-local}"
    export AGENT_EVA_WORKER_NAME="${AGENT_EVA_WORKER_NAME:-HP Ubuntu Local Worker}"
    export AGENT_EVA_WORKSPACE_ROOTS="${AGENT_EVA_WORKSPACE_ROOTS:-$WORKSPACE}"
    exec "$ROOT/worker/run.sh"
    ;;
  build)
    "$ROOT/build.sh"
    ;;
  test)
    "$ROOT/run_tests.sh"
    ;;
  health)
    "$ROOT/check_health.sh"
    ;;
  token)
    [[ -s "$TOKEN_FILE" ]] || { echo "No token found. Run ./agent_eva.sh init first." >&2; exit 1; }
    cat "$TOKEN_FILE"
    echo
    ;;
  help|-h|--help) usage ;;
  *) usage >&2; exit 2 ;;
esac
