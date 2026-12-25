#!/usr/bin/env bash
set -euo pipefail

# Production deploy helper:
#   1. checks the env file
#   2. takes a database backup
#   3. builds images and restarts the stack (migrations run before the API starts)
#   4. waits until the services are healthy
#
# Usage (from anywhere):
#   ./scripts/deploy.sh
# Optional env vars:
#   ENV_FILE    env file path (default: .env)
#   BACKUP_DIR  backup directory (default: ./backups)
#   COMPOSE     compose command (default: docker compose -f docker-compose.prod.yml)
#   SKIP_BACKUP set to 1 to skip the backup (e.g. first installation)

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

ENV_FILE="${ENV_FILE:-.env}"
BACKUP_DIR="${BACKUP_DIR:-./backups}"
COMPOSE="${COMPOSE:-docker compose -f docker-compose.prod.yml}"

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
    STAMP="$(date +%Y%m%d_%H%M%S)"
    OUT="$BACKUP_DIR/school_erp_${STAMP}.sql.gz"
    echo "Backing up database -> $OUT"
    $COMPOSE exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists' | gzip > "$OUT"
    gzip -t "$OUT"
    echo "Backup done: $OUT"
  else
    echo "No running database container; skipping pre-deploy backup"
  fi
fi

echo "Building images..."
$COMPOSE build

echo "Starting stack..."
$COMPOSE up -d --remove-orphans

echo "Waiting for services to become healthy..."
healthy=0
for _ in $(seq 1 60); do
  states="$($COMPOSE ps --format json || true)"
  if echo "$states" | grep -q '"Health":"unhealthy"'; then
    break
  fi
  if ! echo "$states" | grep -q '"Health":"starting"' && echo "$states" | grep -q '"Health":"healthy"'; then
    healthy=1
    break
  fi
  sleep 2
done

$COMPOSE ps

if [ "$healthy" != "1" ]; then
  echo "Deploy check failed: services are not healthy. Inspect logs with: $COMPOSE logs api web" >&2
  exit 1
fi

echo "Deploy OK."
echo "Health: curl -fsS http://127.0.0.1:${WEB_PORT:-80}/api/v1/health/live"
echo "Rollback: git checkout <previous-tag> && ./scripts/deploy.sh"
