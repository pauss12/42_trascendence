# Nginx and HTTPS (single entry point)

The subject requires HTTPS for every connection with the browser (website, API, WebSockets). Nginx is the only service the browser talks to: it serves the React app and forwards the rest to the right container, all on one origin, `https://<host>:8443`.

## What goes where

| Path | Goes to | Notes |
|---|---|---|
| `/` | React app | Static build inside the Nginx image. Unknown paths (`/game/12`) return `index.html` so React Router can render them. |
| `/api/` | `backend:8000` | Django REST API. |
| `/ws/` | `backend:8000` | Django Channels WebSockets (`wss://`), with `Upgrade` headers and a 1-hour timeout. |
| `/grafana/` | `grafana:3000` | Grafana serves itself under `/grafana/`. |
| `/kibana` | `kibana:5601` | Kibana serves itself under `/kibana`. |
| `/prometheus/` | `prometheus:9090` | Behind a username and password asked by Nginx (Prometheus has no login). Nginx removes the `/prometheus` prefix. |

Opening `http://<host>:8443` redirects to `https://`.

Nginx is the only container that publishes a port (`8443`). The backend, Grafana, Kibana, Prometheus and Elasticsearch publish none: the browser reaches them only through Nginx, and Elasticsearch is not exposed at all (Kibana is its UI; checks run inside the container with `docker compose exec elasticsearch curl ...`). The backend `/metrics` endpoint is never proxied: only Prometheus reads it, over the internal network.

## Files

| File | What it does |
|---|---|
| [infra/nginx/Dockerfile](../infra/nginx/Dockerfile) | Two stages: builds the React app with Node (`npm ci` + `npm run build`), then copies the result into an Nginx image with `openssl`. |
| [infra/nginx/conf/nginx.conf](../infra/nginx/conf/nginx.conf) | The server on `:8443`: TLS, the http-to-https redirect and the routes above. |
| [infra/nginx/tools/gen-cert.sh](../infra/nginx/tools/gen-cert.sh) | Runs before Nginx starts and creates the self-signed certificate. |
| [infra/nginx/tools/create-prometheus-login.sh](../infra/nginx/tools/create-prometheus-login.sh) | Runs before Nginx starts and writes the Prometheus login (user + hashed password) from `.env`. |
| [compose.yml](../compose.yml) | `nginx` service: build with the extra `frontend` context, port `8443`, `nginx_certs` volume, `HOST_IP`, Prometheus login. |
| [Makefile](../Makefile) | Detects `HOST_IP` and passes it to Compose. `make urls` prints the HTTPS addresses. |
| [backend/config/settings.py](../backend/config/settings.py) | HTTPS settings for Django (see below). |

## How it works

### Fast start

Nginx finds the other containers through Docker's DNS (`resolver 127.0.0.11`) when a request arrives, not when it starts. It starts in seconds even if Grafana or the ELK stack are still booting or stopped. If one of them is down, only its own path returns `502`; the game keeps working.

### Certificate and LAN access

1. `make up` detects the LAN IP of the computer (`ipconfig getifaddr en0` on macOS, `hostname -I` on Linux) and exports it as `HOST_IP`.
2. When the `nginx` container starts, `gen-cert.sh` creates a self-signed certificate valid for `localhost`, `127.0.0.1` and `HOST_IP`.
3. The certificate is stored in the `nginx_certs` volume and reused on the next start. It is only recreated if it is missing, about to expire, or `HOST_IP` changed.
4. Django adds `HOST_IP` to `ALLOWED_HOSTS` and builds `CSRF_TRUSTED_ORIGINS` (`https://localhost:8443`, `https://127.0.0.1:8443`, `https://<HOST_IP>:8443`).

A second computer on the same network opens `https://<HOST_IP>:8443` and can play. If the detected IP is wrong (several network cards, VPN): `make up HOST_IP=192.168.1.42`.

The certificate is self-signed, so each browser shows a warning the first time. Accept it ("Advanced" > "Proceed").

### Django behind Nginx

- `SECURE_PROXY_SSL_HEADER`: Nginx sends `X-Forwarded-Proto: https`, so Django knows the original request was HTTPS.
- `SESSION_COOKIE_SECURE` and `CSRF_COOKIE_SECURE`: the session and CSRF cookies are only sent over HTTPS. The session cookie is also `HttpOnly` and `SameSite=Lax`.
- Nginx forwards the original `Host` header (with `:8443`), so Django's and Grafana's Origin checks match the address in the browser.

### Prometheus login

Prometheus has no users of its own, so Nginx protects `/prometheus/` with HTTP basic auth:

1. `PROMETHEUS_USER` and `PROMETHEUS_PASSWORD` are set in `.env` (`make up` rejects an empty, `admin` or `change_me` password).
2. On every start, `create-prometheus-login.sh` writes the user and a hash of the password (`openssl passwd -apr1`) to `/etc/nginx/prometheus.htpasswd`, readable only by Nginx. The plain password is never written to disk.
3. Prometheus runs with `--web.external-url=https://localhost:8443/prometheus/` so its pages link to `/prometheus/...`, and `--web.route-prefix=/` so it keeps answering at `/` inside Docker (Grafana still uses `http://prometheus:9090`).

### Frontend changes

The React app is built into the image, so after changing the frontend run `make up` again (or `docker compose up -d --build nginx`). The Vite dev server (port `5173`) is no longer part of the stack.

## How to verify

1. `make up`, then `make urls`: the game URL is `https://localhost:8443`. `make lan` shows the address for another computer.
2. Open `https://localhost:8443`, accept the certificate warning: the sign-in page loads, the padlock shows the connection is encrypted.
3. Open `http://localhost:8443`: the browser is redirected to `https://`.
4. Open `https://localhost:8443/api/health/`: JSON answer from Django.
5. Sign in and play a remote match: in DevTools > Network, the WebSocket is `wss://localhost:8443/ws/matches/<id>/` and stays open.
6. From a second computer on the same network, open `https://<HOST_IP>:8443` and join the room.
7. Open `https://localhost:8443/grafana/` and `https://localhost:8443/kibana/`: both login pages load.
8. Open `https://localhost:8443/prometheus/targets`: the browser asks for a username and password. With `PROMETHEUS_USER` / `PROMETHEUS_PASSWORD` the targets page loads, all **UP**. Cancel the prompt instead: `401 Authorization Required`.
9. Check the certificate names:

   ```bash
   docker compose exec nginx openssl x509 -in /etc/nginx/certs/server.crt -noout -ext subjectAltName
   ```

10. Check that only Nginx publishes a port: `make ps` shows `0.0.0.0:8443->8443/tcp` for `nginx` and no ports for the other services. `http://localhost:3000`, `:5601`, `:9090`, `:9200` and `:8000` do not answer.

## Troubleshooting

| Symptom | What to check |
|---|---|
| `502 Bad Gateway` on `/api/` | The backend is down or still starting: `make logs s=backend`. |
| `502` on `/grafana/`, `/kibana` or `/prometheus/` | That service is down or still starting (Kibana takes about a minute): `make ps`. |
| `make up` stops: `Missing or weak PROMETHEUS_PASSWORD` | Add `PROMETHEUS_USER` and a strong `PROMETHEUS_PASSWORD` to `.env` (`openssl rand -hex 16`). |
| Prometheus keeps asking for the password | Wrong user or password, or `.env` changed without `make up`: the login file is rewritten when the `nginx` container starts. |
| `403 CSRF verification failed` from another computer | `HOST_IP` was not detected or is wrong: check `make lan`, then `make up HOST_IP=<ip>`. |
| `400 Bad Request` from another computer | Same cause: the IP is not in `ALLOWED_HOSTS`. |
| The browser rejects the certificate from another computer | The certificate was created without that IP. Restart with the right `HOST_IP`; `gen-cert.sh` creates a new one. |
| Frontend changes do not show up | Rebuild the image: `docker compose up -d --build nginx`. |
