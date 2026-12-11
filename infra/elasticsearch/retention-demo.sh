#!/usr/bin/env bash
# Retention demo (ELK module, see docs/elk_logging.md, step 4).
# Runs inside the elasticsearch container, called by `make demo-retention`.
# Creates battleship-logs-demo-old, an index that "was created 8 days ago"
# (index.lifecycle.origination_date), with one log in it. The index template
# gives it the 7-day retention policy, so ILM moves it to the delete phase
# within a minute and then waits for a snapshot before deleting it.

set -euo pipefail

ES="http://localhost:9200"
AUTH="elastic:${ELASTIC_PASSWORD}"
INDEX="battleship-logs-demo-old"

log() { echo "demo-retention: $*" >&2; }

eight_days_ago_ms=$(( ($(date +%s) - 8 * 86400) * 1000 ))
eight_days_ago_iso=$(date -u -d "@$(( eight_days_ago_ms / 1000 ))" +%Y-%m-%dT%H:%M:%SZ)

# Start clean if the demo was run before.
curl -s -o /dev/null -u "$AUTH" -X DELETE "$ES/$INDEX"

code=$(curl -s -o /tmp/demo.out -w '%{http_code}' -u "$AUTH" -X PUT "$ES/$INDEX" \
    -H 'Content-Type: application/json' \
    -d "{\"settings\": {\"index.lifecycle.origination_date\": $eight_days_ago_ms}}")
if [ "$code" -ge 300 ]; then
    log "FAILED: $(cat /tmp/demo.out)"
    exit 1
fi

curl -s -o /dev/null -u "$AUTH" -X POST "$ES/$INDEX/_doc?refresh=true" \
    -H 'Content-Type: application/json' \
    -d "{\"@timestamp\": \"$eight_days_ago_iso\", \"level\": \"INFO\", \"logger\": \"retention.demo\", \"message\": \"Retention demo: this index is 8 days old\"}"

log "created $INDEX, 8 days old ($eight_days_ago_iso), with 1 log"
log "within 1 minute ILM moves it to the delete phase and waits for a snapshot"
log "watch it in Kibana: Stack Management > Index Management > $INDEX"
