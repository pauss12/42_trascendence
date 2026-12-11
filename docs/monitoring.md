# Monitoring Module (Prometheus + Grafana)

> Module: **IV.7 DevOps - Major: Monitoring system with Prometheus and Grafana** (2 pts).
> This document explains what was built, how each piece works, how to run and verify it, and how to demo it.

---

## 1. The problem it solves

While the application is running we want to answer questions such as:

- Is the backend alive?
- Is the database alive?
- How many requests per second are we receiving?
- How many of them fail (5xx errors)?
- How long do responses take?
- Does someone get notified when something goes down?

Reading logs by hand does not answer these questions. We need **numbers over time** (metrics) and **graphs**. That is monitoring.

---

## 2. The three pieces

| Piece | Analogy | What it actually does |
|---|---|---|
| **Exporter** | The bedside monitor showing a patient's pulse and blood pressure | A program that publishes numbers at a `/metrics` URL |
| **Prometheus** | The nurse who checks every 15 s, writes the values down and raises the alarm if something is wrong | Reads every `/metrics` endpoint, stores the values with a timestamp and evaluates alert rules |
| **Grafana** | The big screen in the control room | Queries Prometheus and draws dashboards |

Full flow:

```
 Django (backend) ----- /metrics -----\
                                       \
 PostgreSQL <-- postgres-exporter ------+---> Prometheus ---> Grafana ---> browser
                   /metrics             |     (scrapes every 15s,  (dashboards,
                                        |      keeps 7 days,        login required)
                                        |      evaluates alerts)
```

Key idea: **Prometheus fetches the data** (pull model). Services do not push anything; they only expose their numbers at `/metrics` and Prometheus comes to read them.

---

## 3. What a metric looks like

`/metrics` is only reachable inside the Docker network (Nginx never proxies it). To read it from the terminal:

```bash
docker compose exec prometheus wget -qO- http://backend:8000/metrics | head -n 20
```

It shows plain text like this:

```
django_http_requests_total_by_method_total{method="GET"} 152.0
django_http_responses_total_by_status_total{status="200"} 140.0
django_http_responses_total_by_status_total{status="404"} 12.0
```

Each line is:

```
metric_name{label="value"}  number
```

- **Name**: what is measured (total requests by method).
- **Labels**: split the data (by method GET/POST, by status 200/404...).
- **Number**: the current value.

Prometheus stores that number every 15 s, producing a **time series** (timestamp + value, again and again). That is what gets plotted.

Metric types used:

- **Counter**: only goes up (total requests). What matters is *how fast it grows per second*.
- **Gauge**: goes up and down (open connections, `up` = 1 or 0).
- **Histogram**: distributes values into buckets (`_bucket`) so percentiles (e.g. latency p95) can be computed.

---

## 4. Implementation, step by step

### Files involved

| File | Purpose |
|---|---|
| `backend/config/settings.py` | Enables `django_prometheus` and its Before/After middleware |
| `backend/config/urls.py` | Exposes `GET /metrics` |
| `infra/prometheus/prometheus.yml` | What Prometheus scrapes (targets) and how often |
| `infra/prometheus/alert.rules.yml` | Alert rules: `BackendDown`, `DatabaseDown`, `RedisDown`, `HighHttp5xxRate`, `HighLatencyP95`, `PostgresTooManyConnections` |
| `infra/grafana/provisioning/datasources/prometheus.yml` | Creates the Prometheus datasource in Grafana |
| `infra/grafana/provisioning/dashboards/dashboards.yml` | Tells Grafana where the dashboard JSON files are |
| `infra/grafana/dashboards/overview.json` | Dashboard (home page): backend, database and Redis status, firing alerts, requests per second, links to the others |
| `infra/grafana/dashboards/system-health.json` | Dashboard: availability, traffic, status codes, latency |
| `infra/grafana/dashboards/postgresql.json` | Dashboard: database size, connections, transactions, cache, rows, locks |
| `infra/grafana/dashboards/backend-runtime.json` | Dashboard: Django process memory, CPU, file descriptors, GC, migrations |
| `infra/grafana/dashboards/monitoring-stack.json` | Dashboard: scrape targets, active alerts, Prometheus storage |
| `infra/grafana/dashboards/battleship-telemetry.json` | Dashboard: game activity (matches, players, spectators, shots) |
| `backend/apps/game/metrics.py` | Game metrics read from PostgreSQL on every scrape |
| `backend/apps/game/apps.py` | Registers the game metrics when Django starts |
| `backend/apps/realtime/metrics.py` | Open WebSockets by role (player / spectator) |
| `compose.yml` | `postgres-exporter`, `redis-exporter`, `prometheus` and `grafana` services |
| `.env.example` | `ALLOWED_HOSTS`, `GRAFANA_ADMIN_USER`, `GRAFANA_ADMIN_PASSWORD` |

### Step 1 - Django publishes its metrics

**Library**: `django-prometheus`. It automatically counts requests, response status codes and timings.

`backend/config/settings.py`:

```python
INSTALLED_APPS = [
    ...
    "django_prometheus",
    ...
]

MIDDLEWARE = [
    "django_prometheus.middleware.PrometheusBeforeMiddleware",  # FIRST
    ...                                                         # the rest
    "django_prometheus.middleware.PrometheusAfterMiddleware",   # LAST
]
```

Why one at the start and one at the end? A *middleware* is a layer every request goes through. The first one **starts a timer** when the request comes in; the last one **stops it and records** the status code and duration. This way the whole request is measured.

```python
ALLOWED_HOSTS = os.environ.get("ALLOWED_HOSTS", "localhost,127.0.0.1,backend").split(",")
```

Prometheus calls Django using the container name: `http://backend:8000/metrics`. For security, Django rejects (HTTP 400) any host name not listed in `ALLOWED_HOSTS`, so `backend` must be included.

`backend/config/urls.py`:

```python
path("", include("django_prometheus.urls")),
```

This creates `GET /metrics`.

> Security: `/metrics` is internal only. Nginx must **never** proxy it to the outside.

### Step 2 - PostgreSQL publishes its metrics (postgres-exporter)

PostgreSQL has no `/metrics` URL. A "translator" container, **`postgres-exporter`**, connects to the database, reads its internal statistics and publishes them at `http://postgres-exporter:9187/metrics`.

`compose.yml`:

```yaml
postgres-exporter:
  image: quay.io/prometheuscommunity/postgres-exporter:v0.17.1
  environment:
    DATA_SOURCE_URI: "db:5432/${POSTGRES_DB}?sslmode=disable"
    DATA_SOURCE_USER: ${POSTGRES_USER}
    DATA_SOURCE_PASS: ${POSTGRES_PASSWORD}
```

- `DATA_SOURCE_URI` is the database address; `DATA_SOURCE_USER` / `DATA_SOURCE_PASS` are the credentials, taken from `.env`. They are kept separate (not embedded as `user:pass@host` in a URL) so secret scanners such as GitGuardian do not flag them as hardcoded passwords.
- `sslmode=disable` is allowed: this is an **internal** container-to-container connection (the subject only requires HTTPS for external connections).

Key metrics:
- `pg_up`: 1 if it can connect to PostgreSQL, 0 otherwise.
- `pg_stat_database_numbackends`: open connections.

### Step 3 - Prometheus collects and stores

`infra/prometheus/prometheus.yml`:

```yaml
global:
  scrape_interval: 15s       # how often each /metrics is read
  evaluation_interval: 15s   # how often alert rules are checked

rule_files:
  - /etc/prometheus/alert.rules.yml

scrape_configs:
  - job_name: prometheus          # monitors itself
    static_configs:
      - targets: ["localhost:9090"]

  - job_name: django-backend      # our Django backend
    metrics_path: /metrics
    static_configs:
      - targets: ["backend:8000"]

  - job_name: postgres            # the PostgreSQL translator
    static_configs:
      - targets: ["postgres-exporter:9187"]
```

- Each `job_name` block is a **target** Prometheus visits.
- Names like `backend` or `postgres-exporter` resolve because Docker Compose creates an internal network where each service is reachable by its name.
- For every target, Prometheus automatically creates an `up` metric (1 = scraped successfully, 0 = failed). This is how we detect that something is down.

`compose.yml`:

```yaml
prometheus:
  image: prom/prometheus:v3.4.1
  command:
    - "--config.file=/etc/prometheus/prometheus.yml"
    - "--storage.tsdb.path=/prometheus"
    - "--storage.tsdb.retention.time=7d"    # deletes data older than 7 days
    - "--web.external-url=https://localhost:8443/prometheus/"
    - "--web.route-prefix=/"
  volumes:
    - ./infra/prometheus:/etc/prometheus:ro  # our config, read-only
    - prometheus_data:/prometheus            # where data is stored
  # no ports: reached through Nginx
```

- `volumes` mounts a folder from the host into the container. `:ro` means read-only.
- `prometheus_data` is a **named volume**: data survives container restarts (and named volumes are required by the 42 rootless Docker setup).
- No `ports`: the browser reaches Prometheus only through Nginx, at `https://<host>:8443/prometheus/`, after a login (Prometheus has none of its own, so Nginx asks for `PROMETHEUS_USER` / `PROMETHEUS_PASSWORD` from `.env`). See [nginx.md](nginx.md).
- `--web.external-url` makes the Prometheus pages link to `/prometheus/...`; `--web.route-prefix=/` keeps it serving at `/` inside Docker, so Grafana still uses `http://prometheus:9090`. Nginx removes the `/prometheus` prefix before forwarding.

### Step 4 - Alert rules

`infra/prometheus/alert.rules.yml`. Each alert is a **condition** Prometheus checks every 15 s.

```yaml
- alert: BackendDown
  expr: up{job="django-backend"} == 0
  for: 30s
```

Read it as: *"if the backend cannot be scraped for 30 seconds, fire the BackendDown alert"*.

- `expr`: the condition, written in PromQL.
- `for`: how long it must stay true before firing. Avoids false alarms from a one-second glitch. While waiting, the alert is **pending**; afterwards it becomes **firing**.

| Alert | Condition | Meaning |
|---|---|---|
| `BackendDown` | `up{job="django-backend"} == 0` for 30s | Django is not responding |
| `DatabaseDown` | `pg_up == 0 or absent(pg_up)` for 30s | PostgreSQL or its exporter is not responding |
| `RedisDown` | `redis_up == 0 or absent(redis_up)` for 30s | Redis (cache + WebSocket channel layer) or its exporter is not responding |
| `HighHttp5xxRate` | 5xx / total > 0.05 for 2m | More than 5% of responses are server errors |
| `HighLatencyP95` | p95 latency > 1s for 5m | The slowest 5% of requests are too slow |
| `PostgresTooManyConnections` | connections / `max_connections` > 0.8 for 2m | The database is close to refusing new connections |

The error-rate rule broken down:

```
sum(rate(django_http_responses_total_by_status_total{status=~"5.."}[2m]))   <- 5xx responses per second
  /
sum(rate(django_http_responses_total_by_status_total[2m]))                  <- all responses per second
  > 0.05                                                                    <- more than 5%
```

- `{status=~"5.."}`: `=~` means "matches this regex"; `5..` = 500, 502, 503...
- `rate(...[2m])`: average per-second increase over the last 2 minutes. Always used with counters.
- `sum(...)`: adds all series (all status codes, all views) into a single number.

Firing alerts are visible at `https://localhost:8443/prometheus/alerts` and in the "Firing alerts" dashboard panel. No Alertmanager is used: the subject asks for alerting rules, which Prometheus evaluates on its own.

### Step 5 - Grafana

`compose.yml`:

```yaml
grafana:
  image: grafana/grafana:11.6.0
  environment:
    GF_SECURITY_ADMIN_USER: ${GRAFANA_ADMIN_USER:?...}
    GF_SECURITY_ADMIN_PASSWORD: ${GRAFANA_ADMIN_PASSWORD:?...}
    GF_AUTH_ANONYMOUS_ENABLED: "false"
    GF_USERS_ALLOW_SIGN_UP: "false"
    GF_SECURITY_COOKIE_SECURE: "true"
    GF_SERVER_ROOT_URL: "https://%(domain)s:8443/grafana/"
    GF_SERVER_SERVE_FROM_SUB_PATH: "true"
```

| Variable | Purpose |
|---|---|
| `GF_SECURITY_ADMIN_USER` / `_PASSWORD` | Admin credentials from `.env`, never hard-coded. The `:?` syntax makes Docker refuse to start if they are missing, instead of silently falling back to `admin/admin` |
| `GF_AUTH_ANONYMOUS_ENABLED=false` | Nobody gets in without logging in |
| `GF_USERS_ALLOW_SIGN_UP=false` | Nobody can create an account |
| `GF_SERVER_ROOT_URL` + `SERVE_FROM_SUB_PATH` | Grafana lives at `/grafana/` instead of `/`, so Nginx serves it on the same HTTPS origin: `https://<host>:8443/grafana/` |
| `GF_SECURITY_COOKIE_SECURE=true` | The login cookie is only sent over HTTPS |

The first three rows cover the **"Secure access to Grafana"** requirement. Extra hardening in `compose.yml`: `GF_USERS_ALLOW_ORG_CREATE=false`, `GF_SNAPSHOTS_EXTERNAL_ENABLED=false`, `GF_SECURITY_ALLOW_EMBEDDING=false`, `GF_SECURITY_COOKIE_SAMESITE=strict`, `GF_SECURITY_DISABLE_GRAVATAR=true` and no analytics/update calls. Grafana, Prometheus and the backend publish no ports: the browser reaches Grafana and Prometheus only over HTTPS through Nginx, and `/metrics` is never proxied.

`make up` refuses to start if `GRAFANA_ADMIN_PASSWORD` is empty, `admin` or `change_me`.

#### Provisioning: Grafana configures itself

Without provisioning, someone would have to log in, click "Add datasource", type the Prometheus URL, import dashboards... and everything would be lost if the container were deleted. With **provisioning**, Grafana reads files at startup and creates everything automatically. The configuration lives in Git.

`infra/grafana/provisioning/datasources/prometheus.yml`:

```yaml
datasources:
  - name: Prometheus
    uid: prometheus              # fixed id, referenced by the dashboards
    type: prometheus
    access: proxy                # the Grafana server queries Prometheus, not the browser
    url: http://prometheus:9090
    isDefault: true
```

`infra/grafana/provisioning/dashboards/dashboards.yml`:

```yaml
providers:
  - name: battleship
    folder: Battleship                   # folder shown in Grafana
    type: file
    disableDeletion: true
    allowUiUpdates: false                # dashboards are changed in Git, not in the UI
    options:
      path: /etc/grafana/dashboards
```

### Step 6 - Dashboard "System & HTTP Health"

`infra/grafana/dashboards/system-health.json`. A Grafana dashboard is a JSON file with a list of **panels**. Each panel has:

- `type`: `stat` (one big number) or `timeseries` (a graph over time).
- `gridPos`: position and size (the screen is 24 columns wide).
- `targets[].expr`: the PromQL query that fetches the data.

| Panel | Query | Meaning |
|---|---|---|
| Backend up | `up{job="django-backend"}` | Backend UP/DOWN |
| PostgreSQL up | `pg_up` | Database UP/DOWN |
| DB connections | `sum(pg_stat_database_numbackends)` | Open PostgreSQL connections |
| Firing alerts | `count(ALERTS{alertstate="firing"}) or vector(0)` | Number of active alerts (0 if none) |
| Requests per second | `sum by (method) (rate(django_http_requests_total_by_method_total[1m]))` | Requests/s, one line per GET, POST... |
| Responses by status class | `rate(...{status=~"2.."})`, `"4.."`, `"5.."` | Successful / client errors / server errors |
| Latency p95 | `histogram_quantile(0.95, ...)` | 95% of requests are faster than this value |
| Slowest views (p95) | `topk(5, ...)` | The 5 slowest views (endpoints) |

PromQL concepts used:

- **`sum by (method)`**: sums, but keeps the `method` label separate, giving one line per method.
- **`or vector(0)`**: returns 0 instead of "No data" when there is nothing yet (e.g. no 5xx errors so far).
- **95th percentile (p95)**: sort all response times; p95 is the value below which 95% of them fall. Used instead of the average because the average hides slow requests.
- **`topk(5, ...)`**: keep the 5 highest values.

### Step 6a - Home page

`infra/grafana/dashboards/overview.json` ("Battleship Overview") is set as Grafana's home page with `GF_DASHBOARDS_DEFAULT_HOME_DASHBOARD_PATH`, so users land on it right after login instead of the Grafana welcome screen. It shows Backend / Database status, firing alerts and requests per second, plus a list of every dashboard tagged `battleship`. `GF_NEWS_NEWS_FEED_ENABLED=false` hides the Grafana blog feed.

### Step 6b - Additional dashboards

All dashboards live in the `Battleship` folder in Grafana and only use metrics that already exist (no extra containers).

**PostgreSQL** (`postgresql.json`, source: postgres-exporter)

| Panel | Query | Meaning |
|---|---|---|
| PostgreSQL up | `pg_up` | Database UP/DOWN |
| Uptime | `time() - pg_postmaster_start_time_seconds` | Time since PostgreSQL started |
| Database size | `sum(pg_database_size_bytes{...})` | Disk space used |
| Cache hit ratio | `blks_hit / (blks_hit + blks_read)` | Share of reads served from memory (healthy > 99%) |
| Connections | `pg_stat_database_numbackends` | Open connections per database |
| Transactions per second | `rate(pg_stat_database_xact_commit[1m])`, `xact_rollback` | Committed vs rolled back transactions |
| Rows per second | `rate(pg_stat_database_tup_*[1m])` | Rows fetched / inserted / updated / deleted |
| Locks and deadlocks | `pg_locks_count`, `increase(pg_stat_database_deadlocks[5m])` | Locks by mode (relevant for `select_for_update()`) and deadlocks |

`{datname!~"template.*|postgres"}` excludes PostgreSQL's internal databases so only the application database is counted.

**Backend Runtime** (`backend-runtime.json`, source: django-prometheus process metrics)

| Panel | Query | Meaning |
|---|---|---|
| Uptime | `time() - process_start_time_seconds` | Resets to zero after a restart or crash |
| Memory (RSS) | `process_resident_memory_bytes` | Physical memory used by Django |
| Unapplied migrations | `django_migrations_unapplied_total` | Should always be 0 |
| Python version | `python_info` | Interpreter inside the container |
| Memory over time | `process_resident_memory_bytes`, `process_virtual_memory_bytes` | Detects memory leaks |
| CPU usage | `rate(process_cpu_seconds_total[1m])` | 1 = one full CPU core |
| Open file descriptors | `process_open_fds` | A steady climb can mean a connection leak |
| Garbage collections | `rate(python_gc_collections_total[1m])` | Python GC activity by generation |

**Monitoring Stack** (`monitoring-stack.json`, source: Prometheus itself)

| Panel | Query | Meaning |
|---|---|---|
| Scrape targets | `up` | One UP/DOWN tile per target |
| Active alerts | `ALERTS` (table) | Pending/firing alerts; empty = all fine |
| Stored time series | `prometheus_tsdb_head_series` | Series kept in memory |
| Rule evaluation failures | `prometheus_rule_evaluation_failures_total` | Broken alert rules; should be 0 |
| Metrics retention | `prometheus_tsdb_retention_limit_seconds` | Shows the 7-day retention |
| Scrape duration | `scrape_duration_seconds` | How long each target takes to answer |
| Samples per scrape | `scrape_samples_scraped` | Metric values read per target |

### Step 6c - Game metrics and dashboard "Battleship Live Telemetry"

The dashboards above watch the infrastructure. This one watches the **game itself**: how many matches are being played, who is connected and how much people are shooting.

**Where the numbers come from**

| Metric | Type | Source | Meaning |
|---|---|---|---|
| `battleship_matches{mode, status}` | Gauge | PostgreSQL | Matches in each status right now. `mode` is `ai` or `remote` |
| `battleship_matches_created_total{mode}` | Counter | PostgreSQL | Every match ever created |
| `battleship_matches_finished_total{mode, reason}` | Counter | PostgreSQL | Finished matches, `reason` is `VICTORY` or `TIMEOUT` |
| `battleship_shots_total{shooter, result}` | Counter | PostgreSQL | Every shot, `shooter` is `player` or `ai`, `result` is `MISS`, `HIT` or `SUNK` |
| `battleship_websocket_connections{role}` | Gauge | Backend memory | Open match WebSockets, `role` is `player` or `spectator` |

- The first four are **counted in the database on every scrape** (`apps/game/metrics.py`, a custom Prometheus *collector*). The database is the single source of truth, so the numbers are right even after a backend restart. Two small `COUNT` queries every 15 s.
- WebSocket connections only exist inside the backend process (they close when it restarts), so they are a normal in-memory `Gauge` (`apps/realtime/metrics.py`): `+1` when a socket joins a match, `-1` when it leaves.
- If the database is down, the collector returns no game metrics instead of failing: `/metrics` keeps working and `DatabaseDown` reports the problem.
- Every label combination is always exported (with `0`), so the panels never show "No data".

**Panels** (`battleship-telemetry.json`)

| Panel | Query | Meaning |
|---|---|---|
| Live remote matches | `battleship_matches{mode="remote",status="IN_PROGRESS"}` | PvP matches being played (what spectators can watch) |
| Waiting rooms | `battleship_matches{mode="remote",status="WAITING_FOR_OPPONENT"}` | Rooms waiting for a second player |
| Unfinished AI matches | `battleship_matches{mode="ai",status=~"PLACING_SHIPS\|IN_PROGRESS"}` | AI matches not finished yet |
| Players / Spectators connected | `battleship_websocket_connections{role=...}` | People with a match page open |
| Shots / min | `sum(rate(battleship_shots_total[5m])) * 60` | Real activity right now |
| Matches by status | `sum by (mode, status) (battleship_matches{status!="FINISHED"})` | Stacked over time |
| Shots per minute | `sum by (shooter) (rate(battleship_shots_total[5m])) * 60` | Players vs AI |
| Hit ratio | `HIT+SUNK` shots / all shots, by shooter | How well players and the AI aim |
| WebSocket connections | `sum by (role) (battleship_websocket_connections)` | Players vs spectators over time |
| Matches started / finished per hour | `increase(..._total[1h])` | New matches by mode, finished by reason |

> A match has no "last activity" time, so a match someone abandons stays `IN_PROGRESS` forever. That is why the panel says **Unfinished** AI matches, and **Shots / min** is the measure of real activity.

### Step 7 - Environment variables

Added to `.env.example` (copy them into your `.env`):

```
ALLOWED_HOSTS=localhost,127.0.0.1,backend
GRAFANA_ADMIN_USER=admin
GRAFANA_ADMIN_PASSWORD=change_me
```

`.env` is not committed (it contains secrets); `.env.example` is, as a template. This is a mandatory subject requirement.

---

## 5. Running and verifying

```bash
# 1. Add the three variables from Step 7 to .env

# 2. Sync uv.lock, build and start everything
make up
```

`django-prometheus` is declared in `backend/pyproject.toml`; `make up` runs `uv lock` before building, so `uv.lock` is always up to date.

Checks, in order:

| # | Open | Expected result |
|---|---|---|
| 1 | `docker compose exec prometheus wget -qO- http://backend:8000/metrics \| head` | Lots of text with `django_...` lines |
| 2 | https://localhost:8443/prometheus/targets | Login (`PROMETHEUS_USER` / `PROMETHEUS_PASSWORD`), then 4 targets (`prometheus`, `django-backend`, `postgres`, `redis`), all **UP** |
| 3 | https://localhost:8443/prometheus/alerts | The 6 alerts, green (inactive) |
| 4 | https://localhost:8443/grafana/ | Login screen |
| 5 | Dashboards > Battleship | 6 dashboards: the Overview home page plus System & HTTP Health, PostgreSQL, Backend Runtime, Monitoring Stack and Battleship Live Telemetry, all with data |
| 6 | Battleship Live Telemetry, while playing | Play a solo match: Shots / min goes up. Open a remote match in two windows and watch it from a third: Live remote matches = 1, Players connected = 2, Spectators connected = 1 |

If something fails: `make logs s=backend` (or `s=prometheus`, `s=grafana`, `s=postgres-exporter`, `s=redis-exporter`).

| Symptom | Likely cause |
|---|---|
| Backend fails with `No module named 'django_prometheus'` | Image not rebuilt: run `make up` (not `docker compose up` without `--build`) |
| `django-backend` target DOWN with HTTP 400 | `backend` missing from `ALLOWED_HOSTS` |
| Grafana refuses to start: `set GRAFANA_ADMIN_USER in .env` | Grafana variables missing from `.env` |
| `postgres` target DOWN | Wrong PostgreSQL credentials in `.env` |

---

## 6. Evaluation demo

1. Open Grafana: it asks for a login (secured access).
2. Open the dashboard and walk through the panels.
3. Browse the app a few times: the request graphs move.
4. `docker compose stop backend`: "Backend up" turns DOWN; after ~30 s `BackendDown` becomes **firing** (in `/alerts` and in the "Firing alerts" panel).
5. `docker compose start backend` (or `make restart s=backend`): everything goes back to green.
6. Open **Battleship Live Telemetry** and play: shots per minute, live matches, players and spectators move in real time.

---

## 7. Subject checklist (IV.7)

| Requirement | Where |
|---|---|
| Set up Prometheus to collect metrics | `infra/prometheus/prometheus.yml` |
| Configure exporters and integrations | `django-prometheus` (backend), `postgres-exporter`, `redis-exporter`, custom game metrics collector |
| Create custom Grafana dashboards | `system-health.json`, `postgresql.json`, `backend-runtime.json`, `monitoring-stack.json`, `battleship-telemetry.json` (game metrics) |
| Set up alerting rules | `infra/prometheus/alert.rules.yml` |
| Secure access to Grafana | Credentials from `.env` (weak `admin` password rejected by `make up`), no anonymous access, no sign-up, no org creation, hardened cookies/embedding, HTTPS only through Nginx, no published ports. Prometheus is behind an Nginx login too |

---

## 8. FAQ

- **What is an exporter?** A program that publishes metrics at `/metrics` so Prometheus can read them.
- **Does Prometheus receive data or fetch it?** It fetches it (pull model), every 15 s.
- **Why a Before and an After middleware?** One starts a timer when the request comes in; the other stops it and records status and duration when the response goes out.
- **What does `rate()` do?** Computes how fast a counter increases per second over a time window.
- **Why p95 instead of the average?** The average hides slow requests; p95 shows the experience of the slowest 5%.
- **What does `for: 30s` do in an alert?** Avoids false alarms: the condition must hold for 30 s before firing.
- **How is Grafana secured?** Mandatory login with a password from `.env`, no anonymous access, no sign-up, and reachable only over HTTPS through Nginx.
- **And Prometheus?** It has no login of its own, so Nginx asks for a username and password (`PROMETHEUS_USER` / `PROMETHEUS_PASSWORD`) before showing it, also over HTTPS.
- **Why provisioning?** Reproducible configuration stored in Git: delete the container and everything comes back identical.
- **How long are metrics kept?** 7 days (`--storage.tsdb.retention.time=7d`).

---

## 9. Status

- [x] Phase 1 - Backend exposes `/metrics`
- [x] Phase 2 - Prometheus + postgres-exporter + alert rules
- [x] Phase 3 - Grafana with provisioned datasource and 4 dashboards (system, PostgreSQL, backend runtime, monitoring stack)
- [x] Phase 4 - Nginx + HTTPS: Grafana at `https://<host>:8443/grafana/`, Prometheus at `https://<host>:8443/prometheus/` behind a login, ports `3000`, `9090` and `8000` removed from `compose.yml`, `/metrics` never proxied (see [nginx.md](nginx.md))
- [x] Phase 5 - Game metrics and dashboard "Battleship Live Telemetry": matches by mode and status, connected players and spectators, shots per minute, hit ratio (see Step 6c)

---

## 10. Glossary

| Term | Meaning |
|---|---|
| Metric | A named number measured over time |
| Time series | List of (timestamp, value) pairs of a metric |
| Label | Key=value pair that splits a metric (`method="GET"`) |
| Scrape | Prometheus reading a `/metrics` endpoint |
| Target | Each address Prometheus scrapes |
| Exporter | Program that publishes metrics for something that cannot do it by itself |
| PromQL | Prometheus query language |
| Provisioning | Configuring Grafana with files instead of clicks |
| Datasource | Where Grafana gets its data from (here, Prometheus) |
| Middleware | Django layer every request passes through |
| Named volume | Docker storage that survives container restarts |
