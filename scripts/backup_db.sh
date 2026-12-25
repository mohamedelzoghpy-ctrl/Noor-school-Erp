#!/usr/bin/env bash
set -euo pipefail

# Usage:
#   backup_db.sh backup  [output.sql.gz]
#   backup_db.sh restore <input.sql.gz>
#
# Two modes:
#   - Direct: uses local pg_dump/psql with PGHOST, PGPORT, PGUSER, PGPASSWORD, PGDATABASE.
#   - Docker: if pg_dump/psql is not installed, runs pg_dump/psql inside the `db` service
#     using COMPOSE (default: docker-compose.prod.yml if present, else docker-compose.yml).
#
# Optional: BACKUP_DIR (default: current directory), BACKUP_KEEP_DAYS (default: 0 = keep all).
# Example cron (daily at 02:30):
#   30 2 * * * cd /opt/school-erp && BACKUP_DIR=/var/backups/school-erp BACKUP_KEEP_DAYS=14 ./scripts/backup_db.sh backup >> /var/log/school-erp-backup.log 2>&1

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

PGHOST="${PGHOST:-localhost}"
PGPORT="${PGPORT:-5433}"
PGUSER="${PGUSER:-school_erp}"
PGPASSWORD="${PGPASSWORD:-school_erp}"
PGDATABASE="${PGDATABASE:-school_erp}"
BACKUP_DIR="${BACKUP_DIR:-.}"
BACKUP_KEEP_DAYS="${BACKUP_KEEP_DAYS:-0}"

export PGPASSWORD

mkdir -p "$BACKUP_DIR"

use_docker=0
if ! command -v pg_dump >/dev/null 2>&1 || ! command -v psql >/dev/null 2>&1; then
  use_docker=1
  COMPOSE_FILE="${COMPOSE_FILE:-}"
  if [ -z "$COMPOSE_FILE" ]; then
    if [ -f "$ROOT_DIR/docker-compose.prod.yml" ] && docker compose -f "$ROOT_DIR/docker-compose.prod.yml" ps --status running --services 2>/dev/null | grep -qx db; then
      COMPOSE_FILE="$ROOT_DIR/docker-compose.prod.yml"
    else
      COMPOSE_FILE="$ROOT_DIR/docker-compose.yml"
    fi
  fi
  COMPOSE="${COMPOSE:-docker compose -f $COMPOSE_FILE}"
fi

dump() {
  if [ "$use_docker" = "1" ]; then
    $COMPOSE exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists'
  else
    pg_dump -h "$PGHOST" -p "$PGPORT" -U "$PGUSER" -d "$PGDATABASE" --clean --if-exists
  fi
}

restore() {
  if [ "$use_docker" = "1" ]; then
    $COMPOSE exec -T db sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
  else
    psql -h "$PGHOST" -p "$PGPORT" -U "$PGUSER" -d "$PGDATABASE" -v ON_ERROR_STOP=1
  fi
}

case "${1:-backup}" in
  backup)
    OUT="${2:-${BACKUP_DIR%/}/school_erp_$(date +%Y%m%d_%H%M%S).sql.gz}"
    tmp="${OUT}.tmp"
    trap 'rm -f "$tmp"' EXIT
    echo "Backing up to ${OUT} (mode: $([ "$use_docker" = "1" ] && echo docker || echo direct))"
    dump | gzip > "$tmp"
    gzip -t "$tmp"
    mv "$tmp" "$OUT"

    if [ "$BACKUP_KEEP_DAYS" -gt 0 ]; then
      find "$BACKUP_DIR" -maxdepth 1 -name 'school_erp_*.sql.gz' -type f \
        -mtime "+${BACKUP_KEEP_DAYS}" -print -delete
    fi
    echo "Done: ${OUT}"
    ;;
  restore)
    IN="${2:?input file required}"
    gzip -t "$IN"
    echo "Restoring ${IN} (mode: $([ "$use_docker" = "1" ] && echo docker || echo direct))"
    gunzip -c "$IN" | restore
    echo "Done"
    ;;
  *)
    echo "Usage: $0 {backup|restore} [file]" >&2
    exit 1
    ;;
esac
