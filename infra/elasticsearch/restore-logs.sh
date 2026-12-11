#!/usr/bin/env bash
# Restore a log archive made by `make archive-logs` (ELK module, see
# docs/elk_logging.md). Runs inside the elasticsearch container, called by
# `make restore-logs`; the .tar.gz arrives on stdin.
#  1. Unpacks it into a separate folder (the live archive is not touched).
#  2. Registers that folder as a read-only snapshot repository.
#  3. Restores its latest snapshot as battleship-logs-restored-* indices
#     (new names: never overwrites live logs; no retention policy).

set -euo pipefail

ES="http://localhost:9200"
AUTH="elastic:${ELASTIC_PASSWORD}"
RESTORE_DIR="/usr/share/elasticsearch/restore"
REPO="battleship_logs_restore"

log() { echo "restore-logs: $*" >&2; }
fail() { log "FAILED: $*"; exit 1; }

# es_call <method> <path> [json body]: prints the HTTP code, body in /tmp.
es_call() {
    curl -s -o /tmp/restore-logs.out -w '%{http_code}' -u "$AUTH" \
        -X "$1" "$ES$2" -H 'Content-Type: application/json' ${3:+-d "$3"}
}

log "unpacking the archive..."
rm -rf "$RESTORE_DIR"
mkdir -p "$RESTORE_DIR"
tar -xzf - -C "$RESTORE_DIR"
[ -f "$RESTORE_DIR/snapshots/index.latest" ] \
    || fail "this is not an archive made by make archive-logs"

log "registering the archive as read-only repository $REPO..."
code=$(es_call PUT "/_snapshot/$REPO" "{
  \"type\": \"fs\",
  \"settings\": { \"location\": \"$RESTORE_DIR/snapshots\", \"readonly\": true }
}")
[ "$code" -lt 300 ] || fail "$(cat /tmp/restore-logs.out)"

code=$(es_call GET "/_snapshot/$REPO/_all?sort=start_time&order=desc&size=1")
[ "$code" -lt 300 ] || fail "$(cat /tmp/restore-logs.out)"
name=$(sed -n 's/.*"snapshot":"\([^"]*\)".*/\1/p' /tmp/restore-logs.out | head -n 1)
[ -n "$name" ] || fail "no snapshot found in the archive"
log "latest snapshot in the archive: $name"

# A previous restore left battleship-logs-restored-* indices: remove them
# one by one (Elasticsearch refuses wildcard deletes).
for index in $(curl -s -u "$AUTH" "$ES/_cat/indices/battleship-logs-restored-*?h=index"); do
    es_call DELETE "/$index" > /dev/null
    log "removed previous restore $index"
done

log "restoring..."
code=$(es_call POST "/_snapshot/$REPO/$name/_restore?wait_for_completion=true" '{
  "indices": "battleship-logs-*,-battleship-logs-restored-*",
  "rename_pattern": "battleship-logs-(.+)",
  "rename_replacement": "battleship-logs-restored-$1",
  "include_global_state": false,
  "ignore_index_settings": ["index.lifecycle.name"],
  "index_settings": { "index.number_of_replicas": 0 }
}')
[ "$code" -lt 300 ] || fail "$(cat /tmp/restore-logs.out)"

es_call DELETE "/_snapshot/$REPO" > /dev/null

log "restored indices:"
curl -s -u "$AUTH" "$ES/_cat/indices/battleship-logs-restored-*?v&h=index,docs.count,store.size&s=index" >&2
