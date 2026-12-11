FROM hashicorp/vault:1.19.0

RUN apk add --no-cache openssl jq \
    && mkdir -p /vault/data /vault/tls /vault/logs \
    && chown -R vault:vault /vault/data /vault/tls /vault/logs

COPY config/vault.hcl /vault/config/vault.hcl
COPY config/agent.hcl /vault/config/agent.hcl
COPY policies/ /vault/policies/
COPY templates/ /vault/templates/
COPY --chmod=755 tools/gen-vault-tls.sh /usr/local/bin/gen-vault-tls.sh
COPY --chmod=755 tools/vault-init.sh /usr/local/bin/vault-init.sh
