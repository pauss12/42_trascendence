# WAF (ModSecurity + OWASP CRS) and HashiCorp Vault

This document describes the cybersecurity architecture of the project: a hardened **ModSecurity v3 + OWASP CRS v4** Web Application Firewall in front of all HTTP/WebSocket traffic, paired with **HashiCorp Vault** for encrypted, isolated secrets management.

---

## 1. Architecture Overview

```text
Browser ──HTTPS:8443──> nginx + ModSecurity v3 + OWASP CRS v4 (SecRuleEngine On)
                           ├── /              -> React SPA static files
                           ├── /api/, /ws/    -> backend (Daphne)
                           ├── /grafana/      -> Grafana
                           ├── /kibana        -> Kibana
                           └── /prometheus/   -> Prometheus (Basic Auth)

               ┌─────────── network "secrets" (internal: true) ───────────┐
               │ vault (server mode, Raft storage, TLS, sealed at boot)   │
               │   ^ init / unseal / bootstrap: vault-init (one-shot)     │
               │   ^ AppRole login:             vault-agent (templates)   │
               └──────────────────────────────────────────────────────────┘
                                         │
                                         ▼  tmpfs volumes (RAM only, mounted :ro)
   secrets_backend  -> backend   (/run/secrets/django_secret_key, postgres_password)
   secrets_db       -> db, postgres-exporter (/run/secrets/postgres_password)
   secrets_nginx    -> nginx     (/run/secrets/prometheus_user, prometheus_password)
   secrets_grafana  -> grafana   (/run/secrets/admin_user, admin_password)
   secrets_elk      -> elasticsearch, es-init, logstash, kibana, kibana-init
```

---

## 2. Hardened WAF (ModSecurity v3 + OWASP CRS v4)

### Base Image and Unprivileged Execution

- Nginx uses `owasp/modsecurity-crs:4.25-nginx-alpine-202611190211-lts` in [infra/nginx/Dockerfile](../infra/nginx/Dockerfile), running unprivileged as `nginx` (UID `101`).
- Startup scripts ([gen-cert.sh](../infra/nginx/tools/gen-cert.sh), [create-prometheus-login.sh](../infra/nginx/tools/create-prometheus-login.sh)) run without `root` or `chown`.

### ModSecurity & CRS Configuration

- **Engine ([modsecurity-override.conf](../infra/nginx/modsecurity/modsecurity-override.conf)):**
  - `SecRuleEngine On` (blocking mode).
  - `SecRequestBodyAccess On` with `SecRequestBodyLimit 1048576` (1 MB), `SecRequestBodyNoFilesLimit 65536` (64 KB), and `SecRequestBodyLimitAction Reject`.
  - `SecResponseBodyAccess Off`.
  - `SecAuditEngine RelevantOnly` with `SecAuditLogFormat JSON` written to `/dev/stdout`.
- **OWASP CRS v4 ([crs-setup-override.conf](../infra/nginx/modsecurity/crs-setup-override.conf)):**
  - `tx.blocking_paranoia_level=2` and `tx.detection_paranoia_level=3`.
  - Anomaly thresholds: inbound `5`, outbound `4`.
  - `tx.allowed_methods`: `GET HEAD POST OPTIONS`.
  - `tx.allowed_request_content_type`: `application/json`, `application/x-www-form-urlencoded`.
  - `tx.allowed_http_versions`: `HTTP/1.1 HTTP/2 HTTP/2.0`.
  - `tx.restricted_extensions`: CRS defaults plus `.env/`, `.git/`, `.py/`.
- **Narrow Exclusions ([REQUEST-900-EXCLUSION-RULES-BEFORE-CRS.conf](../infra/nginx/modsecurity/REQUEST-900-EXCLUSION-RULES-BEFORE-CRS.conf)):**
  - Rule `1010` excludes only `ARGS:password` and `ARGS:json.password` on `^/api/(?:auth/(?:login|register|2fa/disable)|account/delete)/$`, allowing special characters in user passwords while keeping all other fields (`username`, `email`) and routes fully protected.
  - Rule `1011` allows `PUT`, `PATCH`, and `DELETE` only on `^/(?:grafana|kibana)/` so dashboard edits work while `/api/` keeps the strict `GET HEAD POST OPTIONS` list.
  - Rule `1013` excludes only `ARGS:json.queries.array_N.expr` and `ARGS:json.queries.array_N.legendFormat` (`N` from 0 to 5) on `/grafana/api/ds/query`. Grafana sends each panel's PromQL query and legend template there, and the CRS scores them as injection: `sum(`, `rate(`, `{job="x"}` and `or vector(0)` match SQL, PHP and shell rules (`942xxx`, `932240`, `933161`), and legends such as `{{mode}}` match template injection (`941380`). The total passed the inbound threshold (5), rule `949110` answered 403, and the dashboard panels showed "No data". Every other field of that request and every other route keep the full rule set. The targets are listed one by one because ModSecurity v3 does not accept a regex inside `ctl`. If a panel gets more than 6 queries, add the next index. The rule is copied into the image, so after changing it run `docker compose up -d --build nginx`.
  - Rule `1014` exempts `REQUEST_COOKIES:sid` from rules `942420` and `942440` only when the value matches `^Fe26\.2\*\*[A-Za-z0-9_*-]{40,2000}$`, the format of Kibana's sealed session cookie. That value is full of `*`, `-` and `_`, which the CRS read as a SQL comment sequence with too many special characters; the score passed the threshold, rule `949110` answered 403 and Kibana became unusable right after login. A `sid` cookie with any other content is still checked by every rule, and so are all other cookies, including the game's `sessionid`. Kibana itself validates the seal, so a forged cookie is rejected there.
  - Rule `1015` removes rules `932236` and `942220` from the request arguments (`ARGS`) on `/kibana/internal/bsearch` and `/kibana/internal/search/...`, the routes Kibana uses to fill every panel. `932236` (Unix command without arguments) matched panel titles such as `Top endpoints` and `fetch documents`, and `942220` (SQL integer overflow) matched `highlight.fragment_size: 2147483647`, the maximum integer Kibana sends to Elasticsearch. Both are plain Kibana queries, not attacks. All other rules still inspect the whole body, and both rules stay active on every other route.

### Nginx Hardening ([nginx.conf](../infra/nginx/conf/nginx.conf))

- `server_tokens off;` hides the Nginx version.
- TLS 1.2 and TLS 1.3 only, modern AEAD cipher suite, `ssl_session_tickets off;`.
- Security headers (`Strict-Transport-Security`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`) are set at the `server` block level (`always`) so `/api/`, `/ws/`, `/grafana/`, `/kibana`, and `/prometheus/` all inherit them; `location /` also sets `Content-Security-Policy` (restricting `connect-src` to `'self'` and `frame-ancestors 'none'`).
- Rate limiting: `5r/m` (`burst=5`) on `/api/auth/login/` and `/api/auth/register/`, `20r/s` (`burst=40`) on `/api/`, and `limit_conn` of `10` concurrent connections per IP on `/ws/`, returning `429`.
- Dotfile denial (`location ~ /\. { deny all; }`) and JSON `403`/`429` error responses on `/api/`.

---

## 3. HashiCorp Vault Secrets Management

### Server, Bootstrap, and Delivery

- **Server ([vault.hcl](../infra/vault/config/vault.hcl)):** Runs in server mode as `user: vault` with Raft integrated storage (`/vault/data`), TLS 1.2+ listener on `0.0.0.0:8200`, `ui = false`, `cap_drop: [ALL]`, `read_only: true`, and attached only to the internal `secrets` network (no published ports).
- **TLS ([gen-vault-tls.sh](../infra/vault/tools/gen-vault-tls.sh)):** Generates an internal CA and `vault` certificate (`SAN=DNS:vault`) on first start.
- **Bootstrap ([vault-init.sh](../infra/vault/tools/vault-init.sh)):** Idempotent one-shot container that initializes Vault (`-key-shares=1 -key-threshold=1`), saves `secrets/vault/init.json` (`chmod 600`, gitignored), unseals on every start, enables `kv-v2` (`secret/`) and file audit logging (`/vault/logs/audit.log`), loads least-privilege policies ([infra/vault/policies/](../infra/vault/policies/)), configures `AppRole` for `vault-agent` and `operator` (`secrets/vault/operator-role-id` and `operator-secret-id`, `chmod 600`), seeds random secrets via `openssl rand -hex`, and strips + revokes the root token once bootstrap succeeds.
- **Delivery ([agent.hcl](../infra/vault/config/agent.hcl) & [templates/](../infra/vault/templates/)):** `vault-agent` authenticates via AppRole and renders each secret (re-checking static KV secrets every `15s`) into isolated per-consumer `tmpfs` volumes mounted read-only at `/run/secrets/`.
- **Consumer integration:**
  - `db`, `db-backup`, `postgres-exporter`, `grafana`: native `*_FILE` environment variables or reading `/run/secrets/postgres_password`.
  - `backend`: `read_secret()` and `read_optional_secret()` in [backend/config/settings.py](../backend/config/settings.py) (fails closed for required secrets outside `settings_test`; optional `google_client_secret` returns `""` when unset).
  - `nginx`: [create-prometheus-login.sh](../infra/nginx/tools/create-prometheus-login.sh) reads `/run/secrets/prometheus_*`.
  - `elasticsearch`, `es-init`, `logstash`, `kibana`, `kibana-init`: [with-secrets.sh](../infra/vault/tools/with-secrets.sh) exports secrets into process memory right before `exec`.

### First-Time Migration on Existing Installations

If you already ran the stack before Vault (or the `operator` AppRole) was introduced, existing `pg_data`, `es_data`, `grafana_data`, and `nginx_certs` volumes still hold old `.env` passwords or `root` ownership, and previously bootstrapped Vault setups lack `operator-role-id` / `operator-secret-id`. Reset your local `.env` and volumes once:

```bash
cp .env.example .env
make fclean && make up
```

*(Note: `make fclean` deletes existing database, dashboard, and log data.)*

### Configuring Optional Google Sign-In & Email

- **Google Sign-In:** Set `GOOGLE_CLIENT_ID` in `.env`, run `make up`, then run `make google-secret`.
- **Confirmation Emails (GDPR):** Set `EMAIL_HOST_USER` in `.env`, run `make up`, then run `make email-secret` to store `email_host_password`.

Both commands prompt securely, write to `secret/backend` in Vault, wait for `vault-agent` to render `/run/secrets/`, and restart `backend`. They persist in `vault_data` across restarts (only `make fclean` clears them).

### Operator Commands (`Makefile`)

- `make vault-status`: Check Vault initialization and seal status.
- `make vault-unseal`: Manually unseal Vault with key prompt.
- `make secret s=grafana|prometheus|elastic`: Print credentials for a human operator.
- `make vault-rotate s=grafana`: Rotate `admin_password` in Vault, wait for `vault-agent` to re-render, and update Grafana via `grafana cli admin reset-admin-password`.
- `make google-secret`: Store `google_client_secret` in Vault and restart `backend`.
- `make email-secret`: Store `email_host_password` in Vault and restart `backend`.
- `make vault-audit`: Tail the Vault audit log.
- `make waf-test`: Run the WAF and Nginx hardening test suite.

---

## 4. Documented Trade-Offs

1. **Unseal key on host (`secrets/vault/init.json`):** Because there is no cloud KMS for auto-unseal in local/42 Docker environments, the unseal key is stored in a gitignored `chmod 600` file on the host so `make up` can unseal automatically. Anyone with root access to the host can read this file; for stricter operation, remove the file and use `make vault-unseal` manually on each restart. Back up `secrets/vault/init.json` together with the `vault_data` volume.
2. **`disable_mlock = true`:** Rootless Docker on 42 workstations does not grant `CAP_IPC_LOCK`, so Vault cannot lock memory pages against swapping. This is required for `cap_drop: [ALL]` in rootless mode.
3. **Single `vault-agent` container:** One `vault-agent` holds the union of read-only policies and renders into 5 separate `tmpfs` volumes, avoiding 5–6 extra sidecar containers in a RAM-constrained environment (alongside ELK). Container-level isolation is enforced by mounting only each service's own `tmpfs` volume.
4. **Shared `secrets_elk` volume:** All five ELK containers (`elasticsearch`, `es-init`, `logstash`, `kibana`, `kibana-init`) share `secrets_elk`, meaning `logstash` and `kibana` can technically read `elastic_password`. Splitting `secrets_elk` per service would close this if stricter isolation is needed.
5. **`with-secrets.sh` for ELK:** Elasticsearch, Logstash, and Kibana read passwords from environment variables rather than `*_FILE` paths. Wrapping their entrypoints keeps passwords out of `.env`, `compose.yml`, and `docker inspect` (`Config.Env`), though they still exist in the container's runtime process environment.
6. **Host reboot behavior:** Because `vault` starts sealed (`restart: unless-stopped`) and `vault-init` is a one-shot container, a host reboot leaves Vault sealed and the `tmpfs` secret volumes empty until `make up` (or `make vault-unseal`) is run.
7. **Non-expiring AppRole `secret_id`s (`vault-agent` and `operator`):** `secret_id_ttl=0` and `secret_id_num_uses=0` allow `vault-agent` and `make vault-rotate` to authenticate across container restarts without needing the revoked root token. If bootstrap is retried after a partial failure, an earlier `operator` `secret_id` remains valid as well.
8. **Grafana password rotation CLI:** `make vault-rotate s=grafana` calls `grafana cli admin reset-admin-password` inside the Grafana container, which briefly places the new password in that process's command-line arguments.

---

## 5. Verification

Run these checks against the running stack:

```bash
# 1. WAF & Nginx hardening suite (normal traffic + attack blocking)
make waf-test

# 2. Confirm no secrets in .env, compose.yml, or container Env
grep -iE "password|secret" .env compose.yml
docker inspect 42-ft_trascendence-backend-1 --format '{{range .Config.Env}}{{println .}}{{end}}' | grep -iE 'pass|secret' || echo "Clean"

# 3. Verify Vault status and per-consumer volume isolation
make vault-status
docker compose exec backend ls /run/secrets
docker compose exec backend cat /run/secrets/grafana_admin_password 2>&1 || true

# 4. Verify encrypted Raft storage on disk
docker compose exec vault ls -la /vault/data/raft

# 5. Secret rotation and audit log
make vault-audit
```
