#!/usr/bin/env bash
# ==============================================================================
# NAS Annotation Automation - Central Database Restore Script
# Restores a compressed PostgreSQL dump and verifies data integrity.
# ==============================================================================
set -euo pipefail

if [ "$#" -ne 1 ]; then
    echo "Usage: $0 <path_to_backup.sql.gz>" >&2
    exit 1
fi

BACKUP_FILE="$1"
DB_NAME="${POSTGRES_DB:-nas_annotation}"
DB_USER="${POSTGRES_USER:-nas_user}"
DB_HOST="${POSTGRES_HOST:-localhost}"
DB_PORT="${POSTGRES_PORT:-5432}"

if [ ! -f "$BACKUP_FILE" ]; then
    echo "ERROR: Backup file '$BACKUP_FILE' does not exist." >&2
    exit 1
fi

echo "=========================================================="
echo "WARNING: Restoring will overwrite existing data in '${DB_NAME}'"
echo "Target: ${DB_HOST}:${DB_PORT} / ${DB_NAME}"
echo "Source: ${BACKUP_FILE}"
echo "=========================================================="

if [ "${NON_INTERACTIVE:-0}" != "1" ]; then
    read -r -p "Are you sure you want to proceed with restore? [y/N] " confirmation
    if [[ ! "$confirmation" =~ ^[Yy]$ ]]; then
        echo "Restore cancelled by user."
        exit 0
    fi
fi

echo "[$(date -u)] Decompressing and restoring backup into '${DB_NAME}'..."
gunzip -c "$BACKUP_FILE" | PGPASSWORD="${POSTGRES_PASSWORD:-}" psql -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d "$DB_NAME" --quiet

echo "[$(date -u)] Verifying database consistency..."
PGPASSWORD="${POSTGRES_PASSWORD:-}" psql -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d "$DB_NAME" -c "
    SELECT 
        (SELECT count(*) FROM users) AS users_count,
        (SELECT count(*) FROM datasets) AS datasets_count,
        (SELECT count(*) FROM assignments) AS assignments_count,
        (SELECT count(*) FROM active_image_reservations) AS active_reservations_count;
"

echo "[$(date -u)] Database restore and verification completed successfully."
