#!/bin/bash
# Export only to local disk. Does not stop services or upload anything.
set -euo pipefail
export PATH="$HOME/.docker/bin:/usr/local/bin:/opt/homebrew/bin:$PATH"
TASK_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$TASK_ROOT"
TRANSFER_DIR="${1:-$TASK_ROOT/data/backups/imac-transfer}"
mkdir -p "$TRANSFER_DIR"
TRANSFER_DIR="$(cd "$TRANSFER_DIR" && pwd)"
docker info >/dev/null
docker compose version >/dev/null
ARGS=()
if [ -n "${2:-}" ]; then ARGS=(--name "$2"); fi
docker compose run --rm --no-deps -T \
  --volume "$TASK_ROOT:/migration-source:ro" \
  --volume "$TRANSFER_DIR:/migration-output" \
  --entrypoint python api /migration-source/scripts/imac_migration.py \
  export /migration-source /migration-output "${ARGS[@]}"
printf '\nTransfer files are in: %s\nCopy the .tar.gz and .sha256 to your other iMac. The archive includes .env and personal research; keep it private.\n' "$TRANSFER_DIR"
