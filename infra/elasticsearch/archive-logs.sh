#!/usr/bin/env bash

set -euo pipefail

ES="http://localhost:9200"
AUTH="elastic:${ELASTIC_PASSWORD}"
REPO="battleship_logs_archive"
POLICY="battleship-logs-daily"

log() { echo "archive-logs: $*" >&2; }

log "taking a snapshot of battleship-logs-*..."

## Queremos ejecutar la creacion de la snapshot
answer=$(curl -s -u "$AUTH" -X POST "$ES/_slm/policy/$POLICY/_execute")

## De esa peticion, solamente nos quedamos con el 
## principio 'battleship-logs-2026.11.23'
name=$(echo "$answer" | sed -n 's/.*"snapshot_name":"\([^"]*\)".*/\1/p')

## En el caso que el nombre no exista
if [ -z "$name" ]; then
    log "FAILED to start the snapshot: $answer"
    exit 1
fi

log "snapshot $name started"

## Durante los siguientes 2 minutos (repetir 60 veces como max)
state=""
for _ in $(seq 1 60); do
    state=$(curl -s -u "$AUTH" "$ES/_snapshot/$REPO/$name" \
        | sed -n 's/.*"state":"\([A-Z_]*\)".*/\1/p' | head -n 1)
    case "$state" in
        SUCCESS) break ;;
        FAILED | PARTIAL | INCOMPATIBLE)
            log "FAILED: snapshot state $state"
            exit 1
            ;;
    esac
    sleep 2
done
if [ "$state" != "SUCCESS" ]; then
    log "FAILED: snapshot not finished after 2 minutes (state: ${state:-unknown})"
    exit 1
fi

log "snapshot $name SUCCESS, packing the archive..."
tar -czf - -C /usr/share/elasticsearch snapshots
