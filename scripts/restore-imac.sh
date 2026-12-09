#!/bin/bash
# New installation only. Never overwrites an existing destination database.
set -euo pipefail
export PATH="$HOME/.docker/bin:/usr/local/bin:/opt/homebrew/bin:$PATH"
TASK_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$TASK_ROOT"
[ -f data/imac-transfer.json ] || { echo 'Missing transfer manifest. Extract the full transfer archive first.'; exit 1; }
[ -f .env ] || cp .env.example .env
docker info >/dev/null
docker compose version >/dev/null
RUNNING="$(docker compose ps --status running --services)"
[ -z "$RUNNING" ] || { echo 'This Compose project is already running. Stop it before restoring; do not overwrite an active database.'; exit 1; }
docker compose build api frontend
docker compose run --rm --no-deps -T --volume "$TASK_ROOT/scripts:/migration-tools:ro" \
  --entrypoint python api /migration-tools/imac_migration.py restore
docker compose up -d api frontend
printf '\nRestore verified; services started. Wait for healthy, then open the actual frontend port:\n'
docker compose ps
docker compose port frontend 5173
printf '\nRun bash StockYao.command to check readiness and open the App.\n'
