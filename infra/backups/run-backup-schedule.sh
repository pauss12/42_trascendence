#!/bin/sh
# Entrypoint of the db-backup container: one backup at start, then one every
# BACKUP_INTERVAL_SECONDS (default 86400 = every day). A failed backup is
# logged and retried at the next turn; the container keeps running.

set -u

INTERVAL="${BACKUP_INTERVAL_SECONDS:-86400}"
echo "backup: automatic backups every ${INTERVAL}s, keeping ${BACKUP_KEEP:-7}" >&2

while true; do
    sh /scripts/backup.sh || echo "backup: FAILED, next try in ${INTERVAL}s" >&2
    sleep "$INTERVAL"
done
