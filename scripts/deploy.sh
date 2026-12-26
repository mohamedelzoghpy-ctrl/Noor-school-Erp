#!/usr/bin/env bash
set -euo pipefail

# Production deploy helper:
#   1. checks the env file
#   2. takes a database + uploads backup (encrypted when BACKUP_PASSPHRASE is set)
#   3. builds images and restarts the stack (migrations run before the API starts)
#   4. waits until every required service is healthy and /api/v1/health is 200
#
# Usage (from anywhere):
#   ./scripts/deploy.sh
# Optional env vars:
#   ENV_FILE          env file path (default: .env)
#   BACKUP_DIR        backup directory (default: ./backups)
#   COMPOSE           compose command (default: docker compose -f docker-compose.prod.yml)
#   SKIP_BACKUP       set to 1 to skip the backup (e.g. first installation)
#   REQUIRED_SERVICES services that must all become healthy (default: db redis api worker web)
#   HEALTH_TIMEOUT    seconds to wait for health (default: 120)

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

ENV_FILE="${ENV_FILE:-.env}"
BACKUP_DIR="${BACKUP_DIR:-./backups}"
COMPOSE="${COMPOSE:-docker compose -f docker-compose.prod.yml}"
REQUIRED_SERVICES="${REQUIRED_SERVICES:-db redis api worker web}"
HEALTH_TIMEOUT="${HEALTH_TIMEOUT:-120}"

if [ ! -f "$ENV_FILE" ]; then
  echo "Missing env file: $ENV_FILE (copy .env.example to .env and set production values)" >&2
  exit 1
fi
if ! grep -qE '^ENVIRONMENT=(production|prod)' "$ENV_FILE"; then
  echo "ENVIRONMENT in $ENV_FILE must be production for the production stack" >&2
  exit 1
fi

export ENV_FILE

if [ "${SKIP_BACKUP:-0}" != "1" ]; then
  if $COMPOSE ps --status running --services 2>/dev/null | grep -qx db; then
    mkdir -p "$BACKUP_DIR"
    echo "Backing up database and uploads -> $BACKUP_DIR"
    if ! BACKUP_MODE=docker COMPOSE_FILE="$ROOT_DIR/docker-compose.prod.yml" BACKUP_DIR="$BACKUP_DIR" \
        "$ROOT_DIR/scripts/backup_db.sh" backup; then
      echo "Pre-deploy backup failed; aborting deploy" >&2
      exit 1
    fi
  else
    echo "No running database container; skipping pre-deploy backup"
  fi
fi

echo "Building images..."
$COMPOSE build

echo "Starting stack..."
$COMPOSE up -d --remove-orphans

# Returns one of: ok | waiting | failed for a single service.
service_state() {
  local svc="$1" cid state health
  cid="$($COMPOSE ps -q "$svc" 2>/dev/null | head -n 1 || true)"
  if [ -z "$cid" ]; then
    echo "waiting"
    return
  fi
  state="$(docker inspect -f '{{.State.Status}}' "$cid" 2>/dev/null || echo unknown)"
  health="$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{end}}' "$cid" 2>/dev/null || true)"
  if [ "$state" = "exited" ] || [ "$state" = "dead" ] || [ "$health" = "unhealthy" ]; then
    echo "failed"
  elif [ "$state" = "running" ] && { [ -z "$health" ] || [ "$health" = "healthy" ]; }; then
    echo "ok"
  else
    echo "waiting"
  fi
}

echo "Waiting for services to become healthy: $REQUIRED_SERVICES"
healthy=0
waited=0
while [ "$waited" -lt "$HEALTH_TIMEOUT" ]; do
  all_ok=1
  any_failed=0
  for svc in $REQUIRED_SERVICES; do
    case "$(service_state "$svc")" in
      ok) ;;
      failed) any_failed=1; all_ok=0 ;;
      *) all_ok=0 ;;
    esac
  done
  if [ "$any_failed" = "1" ]; then
    break
  fi
  if [ "$all_ok" = "1" ]; then
    healthy=1
    break
  fi
  sleep 2
  waited=$((waited + 2))
done

$COMPOSE ps

if [ "$healthy" = "1" ]; then
  # Readiness must report 200 from inside the API container (503 means degraded).
  if ! $COMPOSE exec -T api python -c "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://localhost:8000/api/v1/health').status == 200 else 1)" >/dev/null 2>&1; then
    echo "Readiness check failed: /api/v1/health did not return 200" >&2
    healthy=0
  fi
fi

if [ "$healthy" != "1" ]; then
  echo "Deploy check failed: not all required services are healthy ($REQUIRED_SERVICES)." >&2
  echo "Inspect logs with: $COMPOSE logs api web worker" >&2
  exit 1
fi

echo "Deploy OK."
echo "Health: curl -fsS http://127.0.0.1:${WEB_PORT:-80}/api/v1/health"
echo "Rollback: git checkout <previous-tag> && ./scripts/deploy.sh"
