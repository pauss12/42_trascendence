#!/bin/sh
set -eu

TLS_DIR="/vault/tls"
CA_KEY="$TLS_DIR/ca.key"
CA_CRT="$TLS_DIR/ca.crt"
SRV_KEY="$TLS_DIR/vault.key"
SRV_CSR="$TLS_DIR/vault.csr"
SRV_CRT="$TLS_DIR/vault.crt"
EXT_CFG="$TLS_DIR/ext.cnf"

mkdir -p "$TLS_DIR"

if [ -s "$CA_CRT" ] && [ -s "$SRV_CRT" ] && [ -s "$SRV_KEY" ] \
    && openssl x509 -in "$SRV_CRT" -noout -checkend 86400 >/dev/null 2>&1; then
    echo "gen-vault-tls: reusing existing Vault TLS certificates."
else
    echo "gen-vault-tls: generating internal CA and Vault TLS certificate..."
    openssl req -x509 -nodes -newkey rsa:2048 -days 3650 \
        -subj "/CN=transcendence-vault-ca" \
        -keyout "$CA_KEY" -out "$CA_CRT" 2>/dev/null
    chmod 600 "$CA_KEY"
    chmod 644 "$CA_CRT"

    printf 'subjectAltName=DNS:vault,DNS:localhost,IP:127.0.0.1\n' > "$EXT_CFG"
    openssl req -nodes -newkey rsa:2048 \
        -subj "/CN=vault" \
        -keyout "$SRV_KEY" -out "$SRV_CSR" 2>/dev/null
    openssl x509 -req -in "$SRV_CSR" -CA "$CA_CRT" -CAkey "$CA_KEY" -CAcreateserial \
        -out "$SRV_CRT" -days 365 -extfile "$EXT_CFG" 2>/dev/null
    rm -f "$SRV_CSR" "$EXT_CFG" "$TLS_DIR/ca.srl"
    chmod 600 "$SRV_KEY"
    chmod 644 "$SRV_CRT"
fi

if [ "$#" -gt 0 ]; then
    exec "$@"
fi
