#!/bin/sh
# Restore a backup made by backup.sh (see docs/backups.md). Runs inside the
# db-backup container, called by `make restore` with the backend stopped.
#  1. Checks the backup file can be read.
#  2. Saves the current database first (battleship-pre-restore-*.dump), so a
#     restore can be undone by restoring that file.
#  3. Replaces the whole database in one transaction: if anything fails,
#     nothing changes.
#  4. Prints how many users and matches the restored database has.
# Usage: restore.sh [file name in /backups]   (default: the newest backup)

set -eu

DIR=/backups
export PGHOST="${POSTGRES_HOST:-db}" PGPORT="${POSTGRES_PORT:-5432}"
export PGUSER="$POSTGRES_USER" PGPASSWORD="$(cat /run/secrets/postgres_password)" PGDATABASE="$POSTGRES_DB"

log() { echo "restore: $*" >&2; }
fail() { log "FAILED: $*"; exit 1; }

if [ -n "${1:-}" ]; then
    file="$DIR/$(basename "$1")"
else
    # Newest regular backup (a pre-restore copy only when named explicitly).
    file=$(ls -1t "$DIR"/battleship-*.dump 2>/dev/null | grep -v pre-restore | head -n 1 || true)
fi
[ -n "$file" ] && [ -f "$file" ] || fail "no backup found (make one with: make backup)"
pg_restore --list "$file" > /dev/null || fail "$(basename "$file") is not a valid backup"

log "saving the current database first..."
sh /scripts/backup.sh pre-restore

log "restoring $(basename "$file")..."
# Empty the schema and load the backup in ONE transaction: the database ends
# up exactly as in the backup (also tables created after it are gone), or,
# if any statement fails, exactly as before.
sql=/tmp/restore.sql
trap 'rm -f "$sql"' EXIT
pg_restore --no-owner --no-privileges --file="$sql" "$file" || fail "cannot read the backup"
{
    # Without this, PostgreSQL prints one NOTICE per dropped table.
    echo "SET client_min_messages = warning;"
    echo "DROP SCHEMA public CASCADE; CREATE SCHEMA public;"
    cat "$sql"
} | psql --quiet --single-transaction -v ON_ERROR_STOP=1 > /dev/null \
    || fail "nothing was changed"

users=$(psql -tAc "SELECT count(*) FROM accounts_user")
matches=$(psql -tAc "SELECT count(*) FROM game_match")
log "done: $users users, $matches matches"
