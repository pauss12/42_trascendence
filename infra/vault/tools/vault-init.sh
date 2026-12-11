#!/bin/sh
set -eu

export VAULT_ADDR="https://vault:8200"
export VAULT_CACERT="/vault/tls/ca.crt"

INIT_FILE="/secrets/vault/init.json"
OPERATOR_ROLE_ID_FILE="/secrets/vault/operator-role-id"
OPERATOR_SECRET_ID_FILE="/secrets/vault/operator-secret-id"
AGENT_AUTH_DIR="/vault/agent-auth"

while [ ! -s "$VAULT_CACERT" ]; do
    echo "vault-init: waiting for Vault CA certificate..."
    sleep 1
done

until vault status >/dev/null 2>&1 || [ "$?" -eq 2 ]; do
    echo "vault-init: waiting for Vault listener..."
    sleep 1
done

if ! vault operator init -status >/dev/null 2>&1; then
    echo "vault-init: initializing Vault..."
    mkdir -p /secrets/vault
    chmod 700 /secrets /secrets/vault
    vault operator init -key-shares=1 -key-threshold=1 -format=json > "$INIT_FILE"
    chmod 600 "$INIT_FILE"
fi

if [ ! -s "$INIT_FILE" ]; then
    echo "vault-init: error: $INIT_FILE is missing; cannot unseal Vault." >&2
    exit 1
fi

UNSEAL_KEY=$(jq -r '.unseal_keys_b64[0]' "$INIT_FILE")
SEALED=$(vault status -format=json 2>/dev/null | jq -r '.sealed')
if [ "$SEALED" = "true" ]; then
    echo "vault-init: unsealing Vault..."
    vault operator unseal "$UNSEAL_KEY" >/dev/null
fi

strip_root_token() {
    tmp_init=$(mktemp)
    jq 'del(.root_token)' "$INIT_FILE" > "$tmp_init"
    mv "$tmp_init" "$INIT_FILE"
    chmod 600 "$INIT_FILE"
}

ROOT_TOKEN=$(jq -r '.root_token // empty' "$INIT_FILE")
if [ -n "$ROOT_TOKEN" ] && ! VAULT_TOKEN="$ROOT_TOKEN" vault token lookup >/dev/null 2>&1; then
    strip_root_token
    ROOT_TOKEN=""
fi

if [ -n "$ROOT_TOKEN" ]; then
    echo "vault-init: bootstrapping secrets engine, audit log, policies, and AppRole..."
    export VAULT_TOKEN="$ROOT_TOKEN"

    vault secrets list -format=json | jq -e '.["secret/"]' >/dev/null 2>&1 \
        || vault secrets enable -path=secret kv-v2 >/dev/null

    vault audit list -format=json | jq -e '.["file/"]' >/dev/null 2>&1 \
        || vault audit enable file file_path=/vault/logs/audit.log >/dev/null

    for policy_file in /vault/policies/*.hcl; do
        policy_name=$(basename "$policy_file" .hcl)
        vault policy write "$policy_name" "$policy_file" >/dev/null
    done

    vault auth list -format=json | jq -e '.["approle/"]' >/dev/null 2>&1 \
        || vault auth enable approle >/dev/null

    vault write auth/approle/role/vault-agent \
        token_policies="vault-agent" \
        token_ttl=1h \
        token_max_ttl=4h \
        secret_id_ttl=0 \
        secret_id_num_uses=0 >/dev/null

    mkdir -p "$AGENT_AUTH_DIR"
    chmod 700 "$AGENT_AUTH_DIR"
    vault read -field=role_id auth/approle/role/vault-agent/role-id > "$AGENT_AUTH_DIR/role_id"
    vault write -f -field=secret_id auth/approle/role/vault-agent/secret-id > "$AGENT_AUTH_DIR/secret_id"
    chmod 600 "$AGENT_AUTH_DIR/role_id" "$AGENT_AUTH_DIR/secret_id"

    vault write auth/approle/role/operator \
        token_policies="operator" \
        token_ttl=15m \
        token_max_ttl=1h \
        secret_id_ttl=0 \
        secret_id_num_uses=0 >/dev/null
    vault read -field=role_id auth/approle/role/operator/role-id > "$OPERATOR_ROLE_ID_FILE"
    vault write -f -field=secret_id auth/approle/role/operator/secret-id > "$OPERATOR_SECRET_ID_FILE"
    chmod 600 "$OPERATOR_ROLE_ID_FILE" "$OPERATOR_SECRET_ID_FILE"

    vault kv get secret/backend >/dev/null 2>&1 || vault kv put secret/backend \
        django_secret_key="$(openssl rand -hex 32)" \
        google_client_secret="" \
        email_host_password="" >/dev/null

    vault kv get secret/postgres >/dev/null 2>&1 || vault kv put secret/postgres \
        password="$(openssl rand -hex 32)" >/dev/null

    vault kv get secret/nginx >/dev/null 2>&1 || vault kv put secret/nginx \
        prometheus_user="admin" \
        prometheus_password="$(openssl rand -hex 16)" >/dev/null

    vault kv get secret/grafana >/dev/null 2>&1 || vault kv put secret/grafana \
        admin_user="admin" \
        admin_password="$(openssl rand -hex 16)" >/dev/null

    vault kv get secret/elk/elastic >/dev/null 2>&1 || vault kv put secret/elk/elastic \
        password="$(openssl rand -hex 16)" >/dev/null

    vault kv get secret/elk/logstash >/dev/null 2>&1 || vault kv put secret/elk/logstash \
        password="$(openssl rand -hex 16)" >/dev/null

    vault kv get secret/elk/kibana_system >/dev/null 2>&1 || vault kv put secret/elk/kibana_system \
        password="$(openssl rand -hex 16)" >/dev/null

    strip_root_token
    vault token revoke -self >/dev/null
    echo "vault-init: bootstrap complete and root token revoked."
else
    echo "vault-init: Vault already initialized and unsealed."
fi
