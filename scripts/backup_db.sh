#!/usr/bin/env bash
set -euo pipefail

# Usage:
#   backup_db.sh backup  [output.sql.gz]
#   backup_db.sh restore <input.sql.gz>
#
# Uses env vars: PGHOST, PGPORT, PGUSER, PGPASSWORD, PGDATABASE (or defaults).

PGHOST="${PGHOST:-localhost}"
PGPORT="${PGPORT:-5433}"
PGUSER="${PGUSER:-school_erp}"
PGPASSWORD="${PGPASSWORD:-school_erp}"
PGDATABASE="${PGDATABASE:-school_erp}"

export PGPASSWORD

case "${1:-backup}" in
  backup)
    OUT="${2:-school_erp_$(date +%Y%m%d_%H%M%S).sql.gz}"
    echo "Backing up ${PGDATABASE} -> ${OUT}"
    pg_dump -h "$PGHOST" -p "$PGPORT" -U "$PGUSER" -d "$PGDATABASE" --clean --if-exists | gzip > "$OUT"
    echo "Done: ${OUT}"
    ;;
  restore)
    IN="${2:?input file required}"
    echo "Restoring ${IN} -> ${PGDATABASE}"
    gunzip -c "$IN" | psql -h "$PGHOST" -p "$PGPORT" -U "$PGUSER" -d "$PGDATABASE"
    echo "Done"
    ;;
  *)
    echo "Usage: $0 {backup|restore} [file]" >&2
    exit 1
    ;;
esac