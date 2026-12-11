#!/usr/bin/env bash

set -euo pipefail

echo "Waiting for PostgreSQL at ${POSTGRES_HOST}:${POSTGRES_PORT} and applying migrations..."

max_attempts=10
attempt=1

until python manage.py migrate --noinput; do
    if [ "$attempt" -ge "$max_attempts" ]; then
        echo "Error: Could not connect to PostgreSQL and apply migrations after ${max_attempts} attempts." >&2
        exit 1
    fi
    echo "Attempt ${attempt}/${max_attempts}: PostgreSQL not ready yet. Retrying in 1s..."
    attempt=$((attempt + 1))
    sleep 1
done

echo "Migrations applied successfully. Starting backend server..."
exec "$@"
