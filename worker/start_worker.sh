#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
CONFIG_DIR="$HOME/.config/agent_eva"
TOKEN_FILE="$CONFIG_DIR/shared_token"
WORKSPACE="$HOME/Agent_Eva_Projects"
mkdir -p "$WORKSPACE"

if [[ ! -f "$TOKEN_FILE" ]]; then
  echo "Missing token file: $TOKEN_FILE"
  echo "Create/copy the same shared token generated on the HP server into this file, then chmod 600 it."
  exit 1
fi

if [[ ! -d .venv ]]; then
  ./setup.sh
fi

export AGENT_EVA_SERVER_URL="${AGENT_EVA_SERVER_URL:-http://127.0.0.1:8765}"
export AGENT_EVA_SHARED_TOKEN="$(<"$TOKEN_FILE")"
export AGENT_EVA_WORKER_ID="${AGENT_EVA_WORKER_ID:-hp-local}"
export AGENT_EVA_WORKER_NAME="${AGENT_EVA_WORKER_NAME:-HP Ubuntu Local Worker}"
export AGENT_EVA_WORKSPACE_ROOTS="${AGENT_EVA_WORKSPACE_ROOTS:-$WORKSPACE}"

echo "Starting Agent_Eva worker: $AGENT_EVA_WORKER_ID"
exec .venv/bin/python -m agent_eva_worker
