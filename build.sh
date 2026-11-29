#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

for component in server worker; do
  PYTHON="$ROOT/$component/.venv/bin/python"

  if [[ ! -x "$PYTHON" ]]; then
    echo "ERROR: Python environment not found for $component"
    echo "Expected: $PYTHON"
    exit 1
  fi

  echo "Building $component wheel..."
  mkdir -p "$ROOT/dist/$component"

  "$PYTHON" -m pip wheel \
    --no-deps \
    --wheel-dir "$ROOT/dist/$component" \
    "$ROOT/$component"
done

echo "Build completed successfully."
