#!/usr/bin/env bash
set -euo pipefail

# Usage:
#   backup_db.sh backup          [output.sql.gz[.enc]]   # DB dump + uploads archive
#   backup_db.sh restore         <input.sql.gz[.enc]>    # restore DB
#   backup_db.sh restore-uploads <input.tar.gz[.enc]>    # restore uploaded files
#
# Two modes (BACKUP_MODE=auto|docker|direct, default auto):
#   - Direct: uses local pg_dump/psql with PGHOST, PGPORT, PGUSER, PGPASSWORD, PGDATABASE,
#     and UPLOADS_DIR (default ./backend/uploads) for uploaded files.
#   - Docker: if pg_dump/psql is not installed, runs pg_dump/psql and tar inside the
#     compose services (`db` and `api`). COMPOSE_FILE / COMPOSE select the compose file.
#
# Optional env:
#   BACKUP_DIR            output directory (default: current directory)
#   BACKUP_KEEP_DAYS      delete backups older than N days (default: 0 = keep all)
#   BACKUP_PASSPHRASE     when set, files are encrypted with openssl AES-256-CBC (PBKDF2)
#                         and saved with a .enc suffix; restore needs the same passphrase
#   BACKUP_INCLUDE_UPLOADS  1 (default) to archive the uploads directory with the backup
#   UPLOADS_DIR           uploads path in direct mode (default: <repo>/backend/uploads)
#
# Example cron (daily at 02:30), with a copy off the server afterwards:
#   30 2 * * * cd /opt/school-erp && BACKUP_DIR=/var/backups/school-erp BACKUP_KEEP_DAYS=14 \
#     BACKUP_PASSPHRASE="$(cat /etc/school-erp-backup.key)" ./scripts/backup_db.sh backup \
#     >> /var/log/school-erp-backup.log 2>&1
#   45 2 * * * rclone copy /var/backups/school-erp remote:school-erp-backups >> /var/log/school-erp-backup.log 2>&1

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

PGHOST="${PGHOST:-localhost}"
PGPORT="${PGPORT:-5433}"
PGUSER="${PGUSER:-school_erp}"
PGPASSWORD="${PGPASSWORD:-school_erp}"
PGDATABASE="${PGDATABASE:-school_erp}"
BACKUP_DIR="${BACKUP_DIR:-.}"
BACKUP_KEEP_DAYS="${BACKUP_KEEP_DAYS:-0}"
BACKUP_MODE="${BACKUP_MODE:-auto}"
UPLOADS_DIR="${UPLOADS_DIR:-$ROOT_DIR/backend/uploads}"
BACKUP_PASSPHRASE="${BACKUP_PASSPHRASE:-}"
INCLUDE_UPLOADS="${BACKUP_INCLUDE_UPLOADS:-1}"

export PGPASSWORD

mkdir -p "$BACKUP_DIR"

use_docker=0
if [ "$BACKUP_MODE" = "docker" ]; then
  use_docker=1
elif [ "$BACKUP_MODE" = "auto" ]; then
  if ! command -v pg_dump >/dev/null 2>&1 || ! command -v psql >/dev/null 2>&1; then
    use_docker=1
  fi
elif [ "$BACKUP_MODE" != "direct" ]; then
  echo "Invalid BACKUP_MODE: $BACKUP_MODE (use auto, docker or direct)" >&2
  exit 1
fi

if [ "$use_docker" = "1" ]; then
  COMPOSE_FILE="${COMPOSE_FILE:-}"
  if [ -z "$COMPOSE_FILE" ]; then
    PROD_FILE="$ROOT_DIR/docker-compose.prod.yml"
    if [ -f "$PROD_FILE" ] && docker compose -f "$PROD_FILE" ps --status running --services 2>/dev/null | grep -qx db; then
      COMPOSE_FILE="$PROD_FILE"
    else
      COMPOSE_FILE="$ROOT_DIR/docker-compose.yml"
    fi
  fi
  COMPOSE="${COMPOSE:-docker compose -f $COMPOSE_FILE}"
fi

mode_label() {
  if [ "$use_docker" = "1" ]; then echo docker; else echo direct; fi
}

require_openssl() {
  if ! command -v openssl >/dev/null 2>&1; then
    echo "BACKUP_PASSPHRASE is set but openssl is not installed" >&2
    exit 1
  fi
}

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

uploads_available() {
  if [ "$use_docker" = "1" ]; then
    $COMPOSE ps --status running --services 2>/dev/null | grep -qx api
  else
    [ -d "$UPLOADS_DIR" ]
  fi
}

dump_uploads() {
  if [ "$use_docker" = "1" ]; then
    $COMPOSE exec -T api tar -czf - -C /app/uploads .
  else
    tar -czf - -C "$UPLOADS_DIR" .
  fi
}

restore_uploads() {
  if [ "$use_docker" = "1" ]; then
    $COMPOSE exec -T api sh -c 'mkdir -p /app/uploads && tar -xzf - -C /app/uploads'
  else
    mkdir -p "$UPLOADS_DIR"
    tar -xzf - -C "$UPLOADS_DIR"
  fi
}

# Write $1 (plain file) to $2, encrypting with BACKUP_PASSPHRASE when set.
store_file() {
  local src="$1" dest="$2"
  if [ -n "$BACKUP_PASSPHRASE" ]; then
    require_openssl
    openssl enc -aes-256-cbc -pbkdf2 -salt -pass env:BACKUP_PASSPHRASE -in "$src" -out "$dest"
  else
    mv "$src" "$dest"
  fi
}

# Decrypt $1 (or copy it when plain) to $2.
load_file() {
  local src="$1" dest="$2"
  case "$src" in
    *.enc)
      require_openssl
      openssl enc -d -aes-256-cbc -pbkdf2 -pass env:BACKUP_PASSPHRASE -in "$src" -out "$dest"
      ;;
    *) cp "$src" "$dest" ;;
  esac
}

enc_suffix() {
  if [ -n "$BACKUP_PASSPHRASE" ]; then echo ".enc"; fi
}

prune_old() {
  if [ "$BACKUP_KEEP_DAYS" -gt 0 ]; then
    find "$BACKUP_DIR" -maxdepth 1 -type f \( \
      -name 'school_erp_*.sql.gz' -o -name 'school_erp_*.sql.gz.enc' -o \
      -name 'uploads_*.tar.gz' -o -name 'uploads_*.tar.gz.enc' \) \
      -mtime "+${BACKUP_KEEP_DAYS}" -print -delete
  fi
}

case "${1:-backup}" in
  backup)
    STAMP="$(date +%Y%m%d_%H%M%S)"
    OUT="${2:-${BACKUP_DIR%/}/school_erp_${STAMP}.sql.gz}"
    suf="$(enc_suffix)"
    case "$OUT" in
      *.enc) suf="" ;;
    esac
    DB_OUT="${OUT}${suf}"
    TMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/school_erp_backup.XXXXXX")"
    trap 'rm -rf "$TMP_DIR"' EXIT

    echo "Backing up database to ${DB_OUT} (mode: $(mode_label))"
    dump | gzip > "$TMP_DIR/db.sql.gz"
    gzip -t "$TMP_DIR/db.sql.gz"
    store_file "$TMP_DIR/db.sql.gz" "$DB_OUT"
    echo "Done: ${DB_OUT}"

    if [ "$INCLUDE_UPLOADS" = "1" ]; then
      if uploads_available; then
        UP_OUT="${BACKUP_DIR%/}/uploads_${STAMP}.tar.gz${suf}"
        echo "Backing up uploaded files to ${UP_OUT} (mode: $(mode_label))"
        dump_uploads > "$TMP_DIR/uploads.tar.gz"
        tar -tzf "$TMP_DIR/uploads.tar.gz" >/dev/null
        store_file "$TMP_DIR/uploads.tar.gz" "$UP_OUT"
        echo "Done: ${UP_OUT}"
      else
        echo "Uploads source is not available (api container/dir missing); skipped uploads backup" >&2
      fi
    fi

    prune_old
    echo "Backup complete. Keep a copy off the server (e.g. rclone/scp) and test a restore regularly."
    ;;
  restore)
    IN="${2:?input file required}"
    TMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/school_erp_restore.XXXXXX")"
    trap 'rm -rf "$TMP_DIR"' EXIT
    echo "Restoring database from ${IN} (mode: $(mode_label))"
    load_file "$IN" "$TMP_DIR/db.sql.gz"
    gzip -t "$TMP_DIR/db.sql.gz"
    gunzip -c "$TMP_DIR/db.sql.gz" | restore
    echo "Done"
    ;;
  restore-uploads)
    IN="${2:?input file required}"
    TMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/school_erp_restore.XXXXXX")"
    trap 'rm -rf "$TMP_DIR"' EXIT
    echo "Restoring uploaded files from ${IN} (mode: $(mode_label))"
    load_file "$IN" "$TMP_DIR/uploads.tar.gz"
    tar -tzf "$TMP_DIR/uploads.tar.gz" >/dev/null
    restore_uploads < "$TMP_DIR/uploads.tar.gz"
    echo "Done"
    ;;
  *)
    echo "Usage: $0 {backup [file]|restore <file>|restore-uploads <file>}" >&2
    exit 1
    ;;
esac
