#!/bin/bash
# Mac/Linux entry point. Run with bash; no host Python/Git required.
set -euo pipefail
export PATH="$HOME/.docker/bin:/usr/local/bin:/opt/homebrew/bin:$PATH"
TOOLS="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if [ -z "${STOCKYAO_TOOLS_READY:-}" ]; then
  TOOL_COPY="$(mktemp -d)"
  trap 'rm -rf "$TOOL_COPY"' EXIT
  cp "$TOOLS/stockyao.sh" "$TOOLS/transfer.py" "$TOOLS/Dockerfile" "$TOOL_COPY/"
  STOCKYAO_TOOLS_READY=1 STOCKYAO_ORIGINAL_TOOLS="$TOOLS" bash "$TOOL_COPY/stockyao.sh" "$@"
  exit
fi
IMAGE=stockyao-transfer:0.60
ACTION="${1:-help}"
if [ "$ACTION" = help ]; then
  echo 'Export: bash migration/stockyao.sh export full|code|data [output-folder] [source-project]'
  echo 'Install/update: bash migration/stockyao.sh install|update package.tar.gz destination-folder'
  echo 'Replace data: bash migration/stockyao.sh import-data package.tar.gz existing-project --replace-data'
  echo 'Resume: bash migration/stockyao.sh resume - existing-project [--replace-data]'
  echo 'Rollback data: bash migration/stockyao.sh rollback-data data/backups/.../previous-data existing-project --replace-data'
  exit 0
fi
docker info >/dev/null || { echo 'Start Docker Desktop and wait for Engine running.'; exit 1; }
docker compose version >/dev/null
docker build -t "$IMAGE" "$TOOLS"
if [ "$ACTION" = export ]; then
  KIND="${2:?Choose full, code or data}"
  case "$KIND" in full|code|data) ;; *) echo 'Unknown package kind'; exit 1;; esac
  SOURCE="${4:-$STOCKYAO_ORIGINAL_TOOLS/..}"; SOURCE="$(cd "$SOURCE" && pwd)"
  OUTPUT="${3:-$STOCKYAO_ORIGINAL_TOOLS/packages}"; mkdir -p "$OUTPUT"; OUTPUT="$(cd "$OUTPUT" && pwd)"
  cd "$SOURCE"
  if [ "$KIND" = code ]; then
    docker run --rm --volume "$SOURCE:/project" --volume "$OUTPUT:/output" "$IMAGE" export code /project /output
  else
    # Compose supplies the actual named database volume, rather than the stale host file.
    docker compose run --rm --no-deps -T --volume "$SOURCE:/project" --volume "$OUTPUT:/output" --volume "$TOOLS:/transfer-tools:ro" --entrypoint python api -u /transfer-tools/transfer.py export "$KIND" /project /output
  fi
  printf '\nPackages: %s\n' "$OUTPUT"
  exit 0
fi
case "$ACTION" in install|update|import-data|resume|rollback-data) ;; *) echo 'Unknown action; use help'; exit 1;; esac
ARCHIVE="${2:?Archive required}"; DEST="${3:?Destination installation folder required}"
if { [ "$ACTION" = import-data ] || [ "$ACTION" = rollback-data ]; } && [ "${4:-}" != --replace-data ]; then echo 'Data import REPLACES all saved target research/settings/data. Backups are retained. Add --replace-data to proceed.'; exit 1; fi
mkdir -p "$DEST"; DEST="$(cd "$DEST" && pwd)"
if [ "$ACTION" != resume ] && [ "$ACTION" != rollback-data ]; then
  [ -f "$ARCHIVE" ] || { echo 'Archive not found'; exit 1; }
  INPUT="$(cd "$(dirname "$ARCHIVE")" && pwd)"; FILE="$(basename "$ARCHIVE")"
  docker run --rm --volume "$INPUT:/input:ro" --volume "$DEST:/destination" "$IMAGE" apply "/input/$FILE" /destination "$ACTION"
fi
cd "$DEST"
if [ "$ACTION" = rollback-data ]; then
  docker compose stop
  docker compose run --rm --no-deps -T --volume "$DEST:/project" --volume "$TOOLS:/transfer-tools:ro" --entrypoint python api -u /transfer-tools/transfer.py rollback /project "$ARCHIVE"
elif [ "$ACTION" != import-data ]; then docker compose build api frontend; fi
if [ "$ACTION" = install ]; then
  docker compose run --rm --no-deps -T --volume "$TOOLS:/transfer-tools:ro" --entrypoint python api -u /transfer-tools/transfer.py check-empty
fi
if [ -f data/migration-pending.json ]; then
  docker compose stop
  ARGS=(); if [ "${4:-}" = --replace-data ]; then ARGS=(--replace-data); fi
  # A failure leaves services stopped and prints the retained staging/backup location.
  docker compose run --rm --no-deps -T --volume "$DEST:/project" --volume "$TOOLS:/transfer-tools:ro" --entrypoint python api -u /transfer-tools/transfer.py restore /project "${ARGS[@]}"
fi
docker compose up -d api frontend
docker compose ps
PORT="$(docker compose port frontend 5173)"
printf '\nStarted. Open http://%s/ (use this actual port).\n' "$PORT"
