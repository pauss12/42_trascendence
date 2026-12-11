#!/usr/bin/env bash
# One-shot setup for Elasticsearch (ELK module, see docs/elk_logging.md).
# Runs after Elasticsearch is healthy, then exits. Safe to run many times:
# every request is a PUT that creates or updates.
#
#  1. Users: logstash_internal (least privilege) and kibana_system password.
#  2. Archiving: snapshot repository + SLM policy (daily snapshot of the logs).
#  3. Retention: ILM policy (delete indices older than 7 days, only after
#     they have been archived) + index template that applies it.

set -euo pipefail

ES="http://elasticsearch:9200"
AUTH="elastic:${ELASTIC_PASSWORD}"
SNAPSHOT_DIR="/usr/share/elasticsearch/snapshots"

# The es_snapshots volume is created by Docker owned by root. Elasticsearch
# runs as uid 1000 (group 0) and must be able to write snapshots in it.
# es-init runs as root (see compose.yml), so it fixes the ownership.
if [ "$(id -u)" = "0" ]; then
    chown 1000:0 "$SNAPSHOT_DIR"
    chmod 775 "$SNAPSHOT_DIR"
fi

echo "es-init: waiting for Elasticsearch..."
until curl -s -u "$AUTH" "$ES/_cluster/health" | grep -qE '"status":"(green|yellow)"'; do
    sleep 3
done

# es_put <path> <json body>
es_put() {
    local code
    code=$(curl -s -o /tmp/es-init.out -w '%{http_code}' -u "$AUTH" \
        -X PUT "$ES$1" -H 'Content-Type: application/json' -d "$2")
    if [ "$code" -ge 300 ]; then
        echo "es-init: FAILED PUT $1 (HTTP $code)" >&2
        cat /tmp/es-init.out >&2
        exit 1
    fi
    echo "es-init: OK PUT $1"
}

# --- 1. Users ---------------------------------------------------------------

# Role for Logstash: may only create and write battleship-logs-* indices.
es_put "/_security/role/logstash_writer" '{
  "cluster": ["monitor"],
  "indices": [{
    "names": ["battleship-logs-*"],
    "privileges": ["create_index", "create", "write"]
  }]
}'

# User Logstash logs in with (password from .env).
es_put "/_security/user/logstash_internal" "{
  \"password\": \"${LOGSTASH_PASSWORD}\",
  \"roles\": [\"logstash_writer\"],
  \"full_name\": \"Logstash writer (battleship)\"
}"

# Built-in user Kibana uses to talk to Elasticsearch (password from .env).
es_put "/_security/user/kibana_system/_password" "{
  \"password\": \"${KIBANA_SYSTEM_PASSWORD}\"
}"

# --- 2. Archiving -----------------------------------------------------------

# Snapshot repository: a folder (es_snapshots volume) where snapshots live.
es_put "/_snapshot/battleship_logs_archive" "{
  \"type\": \"fs\",
  \"settings\": { \"location\": \"${SNAPSHOT_DIR}\" }
}"

# SLM: snapshot every battleship-logs-* index every night at 01:30
# (restored copies, battleship-logs-restored-*, are not archived again).
# Snapshots are kept 30 days (at least 1, at most 60).
es_put "/_slm/policy/battleship-logs-daily" '{
  "schedule": "0 30 1 * * ?",
  "name": "<battleship-logs-{now/d}>",
  "repository": "battleship_logs_archive",
  "config": {
    "indices": ["battleship-logs-*", "-battleship-logs-restored-*"],
    "ignore_unavailable": true,
    "include_global_state": false
  },
  "retention": { "expire_after": "30d", "min_count": 1, "max_count": 60 }
}'

# --- 3. Retention -----------------------------------------------------------

# ILM: an index older than 7 days is deleted, but only after the SLM policy
# has archived it (wait_for_snapshot). Old logs are never lost unarchived.
es_put "/_ilm/policy/battleship-logs-retention" '{
  "policy": {
    "phases": {
      "hot": { "actions": {} },
      "delete": {
        "min_age": "7d",
        "actions": {
          "wait_for_snapshot": { "policy": "battleship-logs-daily" },
          "delete": {}
        }
      }
    }
  }
}'

# Every new battleship-logs-* index gets the ILM policy. 0 replicas: there is
# only one node, so replicas could never be allocated (health stays green).
es_put "/_index_template/battleship-logs" '{
  "index_patterns": ["battleship-logs-*"],
  "priority": 200,
  "template": {
    "settings": {
      "index.lifecycle.name": "battleship-logs-retention",
      "index.number_of_replicas": 0
    }
  }
}'

# Indices created before the template existed get the same settings.
es_put "/battleship-logs-*/_settings?allow_no_indices=true&expand_wildcards=open" '{
  "index.lifecycle.name": "battleship-logs-retention",
  "index.number_of_replicas": 0
}'

# ILM checks indices every 10 minutes by default; 1 minute makes the
# retention demo (docs/elk_logging.md, step 4) quick to see.
es_put "/_cluster/settings" '{
  "persistent": { "indices.lifecycle.poll_interval": "1m" }
}'

echo "es-init: done"
