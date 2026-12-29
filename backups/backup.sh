#!/bin/sh
set -eu

CONTAINER="${POSTGRES_CONTAINER:-jr_project_module_2-db-1}"
DATABASE="${POSTGRES_DB:-images_db}"
USER="${POSTGRES_USER:-postgres}"
STAMP="$(date +%Y-%m-%d_%H%M%S)"
DESTINATION="${BACKUP_DIR:-$(dirname "$0")}/backup_${STAMP}.sql"

docker exec "$CONTAINER" pg_dump -U "$USER" "$DATABASE" > "$DESTINATION"
echo "Backup saved to $DESTINATION"
