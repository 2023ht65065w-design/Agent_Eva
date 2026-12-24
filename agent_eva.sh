#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
CONFIG_DIR="$HOME/.config/agent_eva"
TOKEN_FILE="$CONFIG_DIR/shared_token"
WORKSPACE="$HOME/Agent_Eva_Projects"
OLLAMA_URL="${AGENT_EVA_OLLAMA_URL:-http://127.0.0.1:11434}"
OLLAMA_LOG_DIR="$HOME/.local/state/agent_eva"
OLLAMA_LOG="$OLLAMA_LOG_DIR/ollama.log"
OLLAMA_PID=""

usage() {
  cat <<'HELP'
Agent_Eva command center

Usage: ./agent_eva.sh <command>

Commands:
  setup             Install/update server and worker Python environments
  init              Create the shared token (only if it does not exist)
  server            Start Ollama (if needed) and the Agent_Eva control server
  hp-worker         Start the HP local worker
  alienware-worker  Start the Alienware worker against the local Alienware server
  build             Build server/worker wheels and compile Python sources
  test              Run server and worker test suites
  health            Check the local server health endpoint
  token             Print the shared token for QR/pairing use (keep private)
  help              Show this help

Run server and worker in separate terminal windows. On Alienware, `server`
starts the sole Ollama runtime automatically if its local API is not already reachable.
On Alienware, use `alienware-worker`; it does not start a second Ollama runtime.
HELP
}

ollama_api_ready() {
  command -v curl >/dev/null 2>&1 || return 1
  curl --silent --show-error --max-time 2 "$OLLAMA_URL/api/tags" >/dev/null 2>&1
}

start_ollama_if_needed() {
  if ollama_api_ready; then
    echo "Ollama is already reachable at $OLLAMA_URL"
    return
  fi
  command -v ollama >/dev/null 2>&1 || {
    echo "Ollama is not reachable and the 'ollama' command is not installed." >&2
    echo "Install Ollama on the Alienware control-plane machine, then rerun ./agent_eva.sh server." >&2
    exit 1
  }
  mkdir -p "$OLLAMA_LOG_DIR"
  echo "Starting local Ollama runtime..."
  ollama serve >>"$OLLAMA_LOG" 2>&1 &
  OLLAMA_PID=$!
  for _ in $(seq 1 30); do
    if ollama_api_ready; then
      echo "Ollama is ready at $OLLAMA_URL (log: $OLLAMA_LOG)"
      return
    fi
    if ! kill -0 "$OLLAMA_PID" 2>/dev/null; then
      echo "Ollama exited during startup. Check: $OLLAMA_LOG" >&2
      exit 1
    fi
    sleep 1
  done
  echo "Ollama did not become ready within 30 seconds. Check: $OLLAMA_LOG" >&2
  exit 1
}

stop_script_started_ollama() {
  if [[ -n "$OLLAMA_PID" ]] && kill -0 "$OLLAMA_PID" 2>/dev/null; then
    echo "Stopping Ollama started by this Agent_Eva session..."
    kill "$OLLAMA_PID" 2>/dev/null || true
    wait "$OLLAMA_PID" 2>/dev/null || true
  fi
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
    export AGENT_EVA_OLLAMA_URL="$OLLAMA_URL"
    export AGENT_EVA_MODEL="${AGENT_EVA_MODEL:-qwen3-coder:30b}"
    start_ollama_if_needed
    if command -v ollama >/dev/null 2>&1 && ! ollama list 2>/dev/null | awk 'NR>1 {print $1}' | grep -Fxq "$AGENT_EVA_MODEL"; then
      echo "Model '$AGENT_EVA_MODEL' is not listed locally. If required, pull it with: ollama pull '$AGENT_EVA_MODEL'"
    fi
    DEFAULT_DB="$HOME/.local/share/agent_eva/agent_eva.db"
    LEGACY_DB="$ROOT/server/agent_eva.db"
    if [[ -z "${AGENT_EVA_DB_PATH:-}" && ! -e "$DEFAULT_DB" && -f "$LEGACY_DB" ]]; then
      mkdir -p "$(dirname "$DEFAULT_DB")"
      cp -p "$LEGACY_DB" "$DEFAULT_DB"
      echo "Migrated the existing M0/M1 database to $DEFAULT_DB"
    fi
    export AGENT_EVA_DB_PATH="${AGENT_EVA_DB_PATH:-$DEFAULT_DB}"
    mkdir -p "$(dirname "$AGENT_EVA_DB_PATH")"
    trap stop_script_started_ollama EXIT INT TERM
    echo "Starting Agent_Eva server on ${AGENT_EVA_HOST}:${AGENT_EVA_PORT}"
    echo "Ollama: $AGENT_EVA_OLLAMA_URL | Model: $AGENT_EVA_MODEL"
    "$ROOT/server/run.sh"
    ;;
  hp-worker)
    [[ -s "$TOKEN_FILE" ]] || { echo "Copy the Alienware shared token to $TOKEN_FILE first (chmod 600)." >&2; exit 1; }
    mkdir -p "$WORKSPACE"
    if [[ -z "${AGENT_EVA_SERVER_URL:-}" ]]; then
      read -r -p "Enter Alienware server LAN IP or hostname: " ALIENWARE_SERVER
      [[ -n "$ALIENWARE_SERVER" ]] || { echo "Alienware server address is required." >&2; exit 1; }
      export AGENT_EVA_SERVER_URL="http://${ALIENWARE_SERVER}:8765"
    fi
    export AGENT_EVA_SHARED_TOKEN="$(<"$TOKEN_FILE")"
    export AGENT_EVA_WORKER_ID="${AGENT_EVA_WORKER_ID:-hp-local}"
    export AGENT_EVA_WORKER_NAME="${AGENT_EVA_WORKER_NAME:-HP Ubuntu Local Worker}"
    export AGENT_EVA_WORKSPACE_ROOTS="${AGENT_EVA_WORKSPACE_ROOTS:-$WORKSPACE}"
    exec "$ROOT/worker/run.sh"
    ;;
  alienware-worker)
    [[ -s "$TOKEN_FILE" ]] || { echo "Run ./agent_eva.sh init first." >&2; exit 1; }
    export AGENT_EVA_SERVER_URL="${AGENT_EVA_SERVER_URL:-http://127.0.0.1:8765}"
    export AGENT_EVA_SHARED_TOKEN="$(<"$TOKEN_FILE")"
    export AGENT_EVA_WORKER_ID="${AGENT_EVA_WORKER_ID:-alienware-local}"
    export AGENT_EVA_WORKER_NAME="${AGENT_EVA_WORKER_NAME:-Alienware Ubuntu Development Worker}"
    export AGENT_EVA_WORKSPACE_ROOTS="${AGENT_EVA_WORKSPACE_ROOTS:-$WORKSPACE}"
    exec "$ROOT/worker/start_worker.sh"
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
