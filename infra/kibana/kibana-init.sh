#!/usr/bin/env bash
# One-shot setup for Kibana (ELK module, see docs/elk_logging.md).
# Runs after Kibana is healthy, then exits. Safe to run many times.
#  1. Creates the "Battleship logs" data view (battleship-logs-*).
#  2. Sets the dark theme as the default.
#  3. Imports every saved object file in /kibana-objects/*.ndjson
#     (dashboards exported from the Kibana UI), overwriting old versions.

set -euo pipefail

KIBANA="http://kibana:5601/kibana"
AUTH="elastic:${ELASTIC_PASSWORD}"

echo "kibana-init: waiting for Kibana..."
until curl -s -u "$AUTH" "$KIBANA/api/status" | grep -q '"level":"available"'; do
    sleep 5
done

# kb_call <method> <path> <curl args...>
kb_call() {
    local method="$1" path="$2" code
    shift 2
    code=$(curl -s -o /tmp/kibana-init.out -w '%{http_code}' -u "$AUTH" \
        -X "$method" "$KIBANA$path" -H 'kbn-xsrf: true' "$@")
    if [ "$code" -ge 300 ]; then
        echo "kibana-init: FAILED $method $path (HTTP $code)" >&2
        cat /tmp/kibana-init.out >&2
        exit 1
    fi
    echo "kibana-init: OK $method $path"
}

# Data view: tells Kibana which indices to read and which field is the time.
kb_call POST "/api/data_views/data_view" -H 'Content-Type: application/json' -d '{
  "override": true,
  "data_view": {
    "id": "battleship-logs",
    "name": "Battleship logs",
    "title": "battleship-logs-*",
    "timeFieldName": "@timestamp"
  }
}'

# Dark theme by default (Advanced settings > theme:darkMode). Each user can
# still pick another theme in their profile. Applied on the next page reload.
kb_call POST "/api/kibana/settings" -H 'Content-Type: application/json' -d '{
  "changes": { "theme:darkMode": true }
}'

# Saved objects (dashboards, visualizations, searches) exported from the UI.
shopt -s nullglob
for file in /kibana-objects/*.ndjson; do
    kb_call POST "/api/saved_objects/_import?overwrite=true" --form "file=@${file}"
    # The import API answers 200 even when some objects fail: check the body.
    if ! grep -q '"success":true' /tmp/kibana-init.out; then
        echo "kibana-init: FAILED import of $(basename "$file")" >&2
        cat /tmp/kibana-init.out >&2
        exit 1
    fi
done

echo "kibana-init: done"
