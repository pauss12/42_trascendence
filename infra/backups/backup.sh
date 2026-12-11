#!/bin/sh
# Make one backup of the PostgreSQL database (Health check, status page and
# backups module, see docs/backups.md). Runs inside the db-backup container,
# every day by run-backup-schedule.sh and on demand by `make backup`.
#  1. pg_dump in custom format (compressed, restorable with pg_restore).
#  2. Checks the file can be read back (pg_restore --list) before keeping it.
#  3. Keeps only the newest BACKUP_KEEP backups (default 7).
# Usage: backup.sh [label]   e.g. "pre-restore" -> battleship-pre-restore-<date>.dump

set -eu

DIR=/backups
KEEP="${BACKUP_KEEP:-7}"
LABEL="${1:-}"

# Connection for pg_dump, from the same .env as the db container.
export PGHOST="${POSTGRES_HOST:-db}" PGPORT="${POSTGRES_PORT:-5432}"
export PGUSER="$POSTGRES_USER" PGPASSWORD="$(cat /run/secrets/postgres_password)" PGDATABASE="$POSTGRES_DB"

log() { echo "backup: $*" >&2; }

name="battleship-${LABEL:+$LABEL-}$(date -u +%Y%m%d-%H%M%S).dump"
part="$DIR/.$name.part"
trap 'rm -f "$part"' EXIT

# Written as .part first: a backup cut in half never looks like a good one.
pg_dump --format=custom --no-owner --no-privileges --file="$part"
pg_restore --list "$part" > /dev/null || { log "FAILED: the dump cannot be read"; exit 1; }
mv "$part" "$DIR/$name"
log "saved $name ($(du -h "$DIR/$name" | cut -f1))"

# Rotation: newest first, delete from number KEEP+1 on.
# Skip during pre-restore so the backup being restored is not deleted before pg_restore reads it.
if [ "$LABEL" != "pre-restore" ]; then
    ls -1t "$DIR"/battleship-*.dump | tail -n +"$((KEEP + 1))" | while read -r old; do
        rm -f "$old"
        log "removed old backup $(basename "$old")"
    done
fi
