#!/bin/sh
set -eu

if [ "$#" -ne 1 ]; then
    echo "Usage: $0 backup_file.sql" >&2
    exit 1
fi

CONTAINER="${POSTGRES_CONTAINER:-jr_project_module_2-db-1}"
DATABASE="${POSTGRES_DB:-images_db}"
USER="${POSTGRES_USER:-postgres}"

docker exec -i "$CONTAINER" psql -U "$USER" "$DATABASE" < "$1"
