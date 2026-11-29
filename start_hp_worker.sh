#!/usr/bin/env bash
set -euo pipefail
exec "$(dirname "$0")/agent_eva.sh" hp-worker
