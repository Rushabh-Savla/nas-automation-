#!/usr/bin/env bash
# ==============================================================================
# NAS Annotation Automation - Central Database Backup Script
# Creates a timestamped, compressed PostgreSQL backup and manages retention.
# ==============================================================================
set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-/opt/nas_annotation_automation/backups}"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-14}"
DB_NAME="${POSTGRES_DB:-nas_annotation}"
DB_USER="${POSTGRES_USER:-nas_user}"
DB_HOST="${POSTGRES_HOST:-localhost}"
DB_PORT="${POSTGRES_PORT:-5432}"

mkdir -p "$BACKUP_DIR"

TIMESTAMP=$(date -u +"%Y%m%d_%H%M%SZ")
BACKUP_FILE="${BACKUP_DIR}/nas_annotation_${TIMESTAMP}.sql.gz"

echo "[$(date -u)] Starting backup of database '${DB_NAME}' on ${DB_HOST}:${DB_PORT}..."

# Execute pg_dump and pipe to gzip
PGPASSWORD="${POSTGRES_PASSWORD:-}" pg_dump -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d "$DB_NAME" \
    --format=plain --no-owner --no-privileges | gzip -9 > "$BACKUP_FILE"

# Verify backup size
BACKUP_SIZE=$(stat -c%s "$BACKUP_FILE" 2>/dev/null || stat -f%z "$BACKUP_FILE" 2>/dev/null || echo 0)
if [ "$BACKUP_SIZE" -lt 100 ]; then
    echo "[$(date -u)] ERROR: Backup file '${BACKUP_FILE}' is abnormally small (${BACKUP_SIZE} bytes). Aborting." >&2
    exit 1
fi

echo "[$(date -u)] Backup created successfully: ${BACKUP_FILE} (${BACKUP_SIZE} bytes)"

# Retention: remove backups older than RETENTION_DAYS
echo "[$(date -u)] Pruning backups older than ${RETENTION_DAYS} days..."
find "$BACKUP_DIR" -type f -name "nas_annotation_*.sql.gz" -mtime +"$RETENTION_DAYS" -exec rm -f {} \;

echo "[$(date -u)] Backup procedure completed."
