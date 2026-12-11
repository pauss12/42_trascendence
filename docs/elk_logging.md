# Log Management Module (ELK)

> Module: **IV.7 DevOps - Major: Infrastructure for log management using ELK (Elasticsearch, Logstash, Kibana)** (2 pts).
> This document explains what was built, how each piece works, how to run and verify it, and how to demo it.

---

## Quick start

From the `battleship-game/` folder:

```bash
cp .env.example .env        # only if you do not have a .env yet
openssl rand -hex 16        # run it 3 times, one value for each ELK password in .env:
                            #   ELASTIC_PASSWORD, LOGSTASH_PASSWORD, KIBANA_SYSTEM_PASSWORD
make up                     # starts everything (Kibana needs 1-2 minutes)
make urls                   # lists every URL, including Kibana and Elasticsearch
```

Open Kibana at https://localhost:8443/kibana/ and log in with user `elastic` and your `ELASTIC_PASSWORD`. Then go to **Analytics > Discover** to see the logs. Step-by-step setup with screenshots: [3. Build it step by step](#3-build-it-step-by-step).

### Prerequisites

The project runs on **Linux** (42 cluster machines: rootless Docker, no `sudo`).

| Requirement | How to check it |
|---|---|
| **Docker Engine + Docker Compose v2** running as your user (rootless, no `sudo`) | `docker info` answers without errors and `docker compose version` prints `v2.x` |
| **About 1.5 GB of free RAM** for ELK (Elasticsearch 512 MB heap, Logstash 256 MB, Kibana 512 MB, plus overhead). With less, Elasticsearch is killed and exits with code `137` | `free -h`, column `available` |
| **About 2 GB of free disk** for the images the first time, plus space for the logs | `df -h ~` (rootless Docker stores images under your home: `~/.local/share/docker`) |
| **`openssl`** to generate passwords (installed by default on Linux) | `openssl version` |
| A **`.env`** file in the root of `battleship-game/` (copy it from `.env.example`). It holds your passwords and is **never committed** (it is in `.gitignore`) | `ls -a` shows `.env` |

Nothing needs `sudo`: Elasticsearch is configured to work without changing kernel settings (`node.store.allow_mmap: "false"`, see [Step 1](#step-1---set-up-elasticsearch)).

---

## Key concepts (explained simply)

New to ELK? Read this first. The rest of the document goes into the technical details.

### Why ELK if we already have `make logs`?

`make logs` is like **looking out of the window**: you only see what is happening **now**, in **one** container, and everything is lost when the container is recreated.

ELK is like **security cameras that record everything, plus a search engine**:

- Logs are **kept** even if containers restart.
- Logs from every service are **in one place**.
- You can **search**: *"all 500 errors from yesterday on `/api/matches`"*.
- You can **draw charts**: *"errors per hour"*.

### Prometheus/Grafana vs ELK

Both watch the application, but they look at different things:

| | Prometheus + Grafana | ELK |
|---|---|---|
| Stores | **Numbers** | **Text** |
| Example | "12 errors in the last minute" | "Error on `/api/fire`: `KeyError 'ship_id'` at line 42, user 7" |
| Answers | How many? How fast? Is it alive? | What exactly happened? |
| Analogy | The car's dashboard | The airplane's black box |

They work together: Grafana tells you **something is wrong**, ELK tells you **what happened**.

### The three containers

```
 Django --> Logstash --> Elasticsearch <-- Kibana <-- you
           (postman)     (archive)         (reading room)
```

- **Logstash** is the postman: receives the logs from Django, sorts them and delivers them.
- **Elasticsearch** is the archive: stores the logs and finds them very fast.
- **Kibana** is the reading room: the website where you search and see charts.

Elasticsearch has **no website** because it is the storage room: only shelves, no screens. To read, you go to the reading room (Kibana).

### The Step 1 settings, in plain words

| Setting | In plain words |
|---|---|
| `single-node` | "Work alone". Normally Elasticsearch looks for other servers to form a team; here we tell it not to |
| `allow_mmap: false` | Elasticsearch usually asks the system for a special permission that needs `sudo`. 42 has no `sudo`, so we tell it not to use it. A bit slower, but it starts |
| `-Xms512m -Xmx512m` (heap) | "Use at most 512 MB of memory". Without it, it would take half of the machine RAM |
| `xpack.security` | Turns on users and passwords. Without it, anyone could read the logs |
| `ml.enabled: false` | Turns off a machine learning feature we do not use. Saves RAM |
| `es_data` (volume) | A "disk" managed by Docker where logs are kept. If the container is deleted, the logs stay |

### Technical words

| Word | Analogy |
|---|---|
| **Document** | One index card: a single log |
| **Index** | A drawer of cards: all the logs of one day |
| **Node** | One filing cabinet: one Elasticsearch server |
| **Cluster** | Several filing cabinets working together. We have one |
| **green** | Everything perfect |
| **yellow** | Everything works, but there is no backup copy in another cabinet. Normal with only one cabinet |
| **red** | Some cards are missing. That is a real problem |

The full list is in the [Glossary](#5-glossary).

### How the checks work

- **`curl`** is "a browser without a screen": it requests a page from the terminal and prints the answer.
- **`docker compose exec elasticsearch ...`** means "run this command **inside** the Elasticsearch container". The password is already there, so you do not type it.

What each check proves:

| Check | Proves |
|---|---|
| `make up` without a password fails | It cannot start without a password |
| `make ps` shows `healthy` | Elasticsearch is alive |
| Browser asks for a login / `401` | **Without a password nobody gets in** (security) |
| JSON with `8.17.4` | With the password it works |
| Health `yellow` (or `green`) | It is healthy and ready to store logs |

### Ports and Nginx

A **port** is a door into the computer.

- **While building the ELK stack:** Elasticsearch and Kibana had temporary doors (`127.0.0.1:9200`, `127.0.0.1:5601`) that **only opened from your own computer**, to check them step by step.
- **Now, with Nginx:** Nginx is the **building's doorman**. There is a single entrance (`https://<your-ip>:8443`) and it sends each visitor to the right place: `/kibana` to Kibana, `/grafana` to Grafana... The temporary doors are closed and everything is encrypted (HTTPS). Elasticsearch has no door at all: only Logstash, Kibana and commands run inside its container reach it. See [nginx.md](nginx.md).

---

## 1. The problem it solves

When something goes wrong in production we want to answer questions such as:

- What did the backend log right before the error?
- How many errors happened in the last hour, and in which endpoint?
- What did a given user or match do?

Running `make logs s=backend` only shows the last lines of one container, in plain text, and they disappear when the container is recreated. We need logs that are **centralized, stored, searchable and visualized**. That is log management.

Monitoring (Prometheus) answers *"how many / how fast"* with numbers. Logging (ELK) answers *"what exactly happened"* with the full text of each event.

---

## 2. The three pieces

| Piece | Analogy | What it actually does |
|---|---|---|
| **Logstash** | The mail room: receives every letter, stamps it and sorts it | Receives JSON logs from Django, cleans and enriches them, sends them to Elasticsearch |
| **Elasticsearch** | The archive with an index card for every word | Stores each log as a document and indexes it so any search is instant |
| **Kibana** | The reading room with a search desk | Web UI to search logs and build dashboards |

Each piece runs in **its own container** (official Elastic images), with its own RAM limit. If one fails, the others keep running.

Full flow:

```
 Django (backend) --JSON logs--> Logstash --> Elasticsearch <-- Kibana <-- browser
                    logstash:5000  (collect,    (store,          (search,
                                    transform)   index)           dashboards)
```

---

## 3. Build it step by step

ELK is built in **four steps**. Each step adds one piece, and you check that it works before moving on to the next one. If you start from zero, follow them in order.

| Step | You set up | At the end you can | Status |
|---|---|---|---|
| [Step 1](#step-1---set-up-elasticsearch) | Elasticsearch (container 1) | Open Elasticsearch with a password | Done |
| [Step 2](#step-2---set-up-logstash) | Logstash (container 2) + Django sending logs | See backend logs stored in Elasticsearch | Done |
| [Step 3](#step-3---set-up-kibana) | Kibana (container 3) | Search logs in a web UI with a dashboard | Done |
| [Step 4](#step-4---retention-and-archiving) | Retention (7 days) + archiving (`.tar.gz`) | Old logs are deleted, and archived first | In progress (restore and demo pending) |

---

<a id="step-1---set-up-elasticsearch"></a>

<details>
<summary><b>Step 1 - Set up Elasticsearch</b></summary>

<br>

**Goal:** start the storage where all logs will live, protected by a password.

**Files you touch:**

| File | What you add |
|---|---|
| `compose.yml` | The `elasticsearch` service and the `es_data` volume |
| `.env.example` | The `ELASTIC_PASSWORD` variable (template, committed) |
| `.env` | Your real `ELASTIC_PASSWORD` (never committed) |
| `Makefile` | Weak password check in `check-env`, and Elasticsearch in `make urls` |

<br>

<details>
<summary><b>1.1 Add the service to <code>compose.yml</code></b></summary>

<br>


Add this block under `services:`:

```yaml
  elasticsearch:
    image: elasticsearch:8.17.4
    restart: unless-stopped
    environment:
      discovery.type: single-node
      node.store.allow_mmap: "false"
      ES_JAVA_OPTS: "-Xms512m -Xmx512m"
      xpack.security.enabled: "true"
      ELASTIC_PASSWORD: ${ELASTIC_PASSWORD:?set ELASTIC_PASSWORD in .env}
      xpack.security.http.ssl.enabled: "false"
      xpack.license.self_generated.type: basic
      xpack.ml.enabled: "false"
      cluster.routing.allocation.disk.threshold_enabled: "false"
    volumes:
      - es_data:/usr/share/elasticsearch/data
    healthcheck:
      test: ["CMD-SHELL", "curl -s -u elastic:$${ELASTIC_PASSWORD} http://localhost:9200/_cluster/health | grep -qE '\"status\":\"(green|yellow)\"'"]
      interval: 10s
      timeout: 5s
      retries: 12
      start_period: 30s
    ports:
      - "127.0.0.1:9200:9200"
```

And declare the volume in the `volumes:` section at the end of the file:

```yaml
volumes:
  # ...existing volumes...
  es_data:
```

What each setting does:

| Setting | Why |
|---|---|
| `image: elasticsearch:8.17.4` | Official image from Docker Hub (same content as `docker.elastic.co`). Elastic's own registry timed out on large layers from the 42 network |
| `discovery.type: single-node` | One node, no cluster discovery. Enough for this project |
| `node.store.allow_mmap: "false"` | Elasticsearch normally needs `vm.max_map_count >= 262144`, which requires `sudo`. 42 machines have no `sudo`, so memory-mapped files are disabled instead |
| `ES_JAVA_OPTS: -Xms512m -Xmx512m` | Caps the Java heap at 512MB (default would take half the machine RAM) |
| `xpack.security.enabled: "true"` | Every request needs a user and password (**secure access**) |
| `ELASTIC_PASSWORD` | Password of the `elastic` superuser, from `.env`. Docker refuses to start if it is missing |
| `xpack.security.http.ssl.enabled: "false"` | Traffic is internal (container to container). External HTTPS is handled by Nginx |
| `xpack.ml.enabled: "false"` | Machine Learning is not used; disabling it saves RAM |
| `cluster.routing.allocation.disk.threshold_enabled: "false"` | Keeps accepting logs when the disk is almost full (common on 42 machines) |
| `es_data` named volume | Logs survive restarts. Named volume, not a bind mount, to avoid permission errors in rootless Docker |
| `ports: 127.0.0.1:9200:9200` | **Temporary**, for checking it in the browser while building the stack: only reachable from this machine. **Removed with Nginx**: Logstash and Kibana use the internal Docker network, and checks run inside the container (`docker compose exec elasticsearch curl ...`) |
| No `ulimits:` | Not allowed in 42 rootless Docker |

The `healthcheck` asks Elasticsearch for its cluster health (with the password) every 10 s. The container becomes `healthy` when the answer is `green` or `yellow`. `$${ELASTIC_PASSWORD}` has a double `$` so Docker Compose leaves it for the container to read.

</details>

<details>
<summary><b>1.2 Add the password variable</b></summary>

<br>


In `.env.example` (the template everybody copies), add:

```
# Elasticsearch (ELK) - password of the "elastic" superuser
# can be generated with: openssl rand -hex 16
ELASTIC_PASSWORD=change_me
```

In **your** `.env` (root of `battleship-game/`, same folder as `compose.yml`), add a real password. Generate one:

```bash
openssl rand -hex 16
```

It prints 32 random letters and numbers, for example `a3f9c21b7e4d8f0a6b2c9e1d5f7a3b8c` (yours will be different; do not reuse this one). Add the line with **no spaces and no quotes**:

```
ELASTIC_PASSWORD=a3f9c21b7e4d8f0a6b2c9e1d5f7a3b8c
```

</details>

<details>
<summary><b>1.3 Block weak passwords in the <code>Makefile</code></b></summary>

<br>


`check-env` runs before `make up` and `make build`. Add `ELASTIC_PASSWORD` to the list of checked passwords:

```makefile
	@for var in GRAFANA_ADMIN_PASSWORD ELASTIC_PASSWORD; do \
		pw=$$(grep -E "^$$var=" .env | cut -d= -f2-); \
		if [ -z "$$pw" ] || [ "$$pw" = "admin" ] || [ "$$pw" = "change_me" ]; then \
			printf "$(RED)>> Missing or weak $$var in .env.$(RESET) Generate one with: openssl rand -hex 16\n"; \
			exit 1; \
		fi; \
	done
```

And list it in `make urls` (removed later with Nginx, when the port was closed):

```makefile
	@printf "  $(BOLD)Logs$(RESET)\n"
	@printf "    %-13s $(CYAN)%s$(RESET)\n" "Elasticsearch" "http://localhost:9200"
```

</details>

<details>
<summary><b>1.4 Start it</b></summary>

<br>


Without the password, `make up` refuses to start:

![Make Up with no Elastic password](.img/elk_doc/make_up_no_password.png)

With the password in `.env`:

```bash
make up
```

The first time it downloads the image (about 600 MB). Then Elasticsearch takes 30-60 seconds to be ready.

</details>

<details>
<summary><b>1.5 Check that it works</b></summary>

<br>


**The container is healthy**

```bash
make ps
```

`elasticsearch` must show `Up ... (healthy)`. Its port is `127.0.0.1:9200`: only this machine can reach it.

![Make PS](.img/elk_doc/make_ps.png)

**Not reachable from the browser**

Elasticsearch publishes no port: only Logstash, Kibana and the scripts inside the Docker network reach it. People look at the logs through Kibana, which asks for a login and is served over HTTPS by Nginx ([nginx.md](nginx.md)). The checks below run `curl` inside the container.

**From the terminal**

In the commands that use `$ELASTIC_PASSWORD`, the password is read **inside** the container (single quotes), so it never appears in your terminal history.

**Without a password: access denied**

```bash
docker compose exec elasticsearch curl -s http://localhost:9200
```

Expected: `"status":401` and `missing authentication credentials`.

![Terminal 401 without password](.img/elk_doc/es_terminal_401.png)

**With the password: Elasticsearch answers**

```bash
docker compose exec elasticsearch sh -c 'curl -s -u elastic:$ELASTIC_PASSWORD http://localhost:9200'
```

Expected: JSON with `"cluster_name"` and `"number" : "8.17.4"`.

![Terminal authenticated](.img/elk_doc/es_terminal_ok.png)

**Cluster health**

```bash
docker compose exec elasticsearch sh -c 'curl -s -u elastic:$ELASTIC_PASSWORD "http://localhost:9200/_cluster/health?pretty"'
```

Expected: `"status" : "green"` or `"yellow"`.

![Terminal cluster health](.img/elk_doc/es_terminal_health.png)

`yellow` is normal on a single node: there is no second node to hold replica copies. After [Step 4](#step-4---retention-and-archiving), indices have 0 replicas and the health becomes `green`.

</details>

<details>
<summary><b>1.6 Troubleshooting</b></summary>

<br>


| Symptom | Likely cause |
|---|---|
| `make up` stops: `Missing or weak ELASTIC_PASSWORD` | Add a strong `ELASTIC_PASSWORD` to `.env` |
| `make up` fails with `context deadline exceeded` while pulling | Slow network: run `docker compose pull elasticsearch` again (downloaded layers are kept) |
| `elasticsearch` keeps restarting, logs mention `max virtual memory areas vm.max_map_count` | `node.store.allow_mmap` is not `"false"` |
| `elasticsearch` exits with code 137 | Not enough RAM: check `free -h` and close other apps (browsers with many tabs use a lot) |
| `health: starting` for a long time | Normal during the first minute; check `make logs s=elasticsearch` after 2 minutes |
| `docker compose exec elasticsearch ...` fails | Container not running or not recreated: `make up`, then `make ps` |

</details>

<br>

**Result of Step 1:** Elasticsearch is running, stores data in the `es_data` volume, and nobody can read it without the password. It is still empty: in Step 2 the backend starts sending logs to it.

</details>

---

<a id="step-2---set-up-logstash"></a>

<details>
<summary><b>Step 2 - Set up Logstash</b></summary>

<br>

**Goal:** the backend sends every log to Logstash, which cleans them and stores them in Elasticsearch.

```
 Django --(JSON over UDP, never waits)--> Logstash --(as logstash_internal)--> Elasticsearch
```

**Files you touch:**

| File | What you add |
|---|---|
| `backend/apps/core/log_handlers.py` | New: `AsyncLogstashHandler`, sends logs as JSON without blocking |
| `backend/apps/core/middleware.py` | New: `AccessLogMiddleware`, one log line per HTTP request |
| `backend/config/settings.py` | `LOGGING` config and the middleware |
| `infra/elasticsearch/es-init.sh` | New: one-shot script that creates a least-privilege user for Logstash |
| `infra/logstash/config/logstash.yml` | New: Logstash settings |
| `infra/logstash/pipeline/logstash.conf` | New: the pipeline (input -> filter -> output) |
| `compose.yml` | `es-init` and `logstash` services, `LOGSTASH_HOST` for the backend |
| `.env.example`, `.env` | `LOGSTASH_PASSWORD` |
| `Makefile` | `LOGSTASH_PASSWORD` in the weak password check |

<br>

<details>
<summary><b>2.1 Make Django send its logs without blocking</b></summary>

<br>


Create `backend/apps/core/log_handlers.py` (full file in the repository). The idea:

```
 request thread                         background thread
 logger.info(...) -> build JSON -> queue -> send UDP datagram -> logstash:5000
                     (microseconds)          (fire-and-forget)
```

- The request only puts the log in an in-memory queue and continues.
- A background thread sends it over **UDP**: no connection, no waiting for an answer.
- If Logstash is down, restarting or slow, logs are dropped. **The game never blocks or crashes because of logging.** The backend does not even `depends_on` Logstash.

Each log becomes one JSON object:

```json
{
  "timestamp": "2026-11-21T19:02:11.481+00:00",
  "level": "INFO",
  "logger": "battleship.access",
  "message": "GET /api/health/ 200",
  "module": "middleware", "function": "__call__", "line": 26,
  "service": "backend",
  "method": "GET", "path": "/api/health/", "status_code": 200,
  "duration_ms": 3.41, "user_id": null, "client_ip": "172.18.0.1"
}
```

Errors also include an `exception` field with the full traceback.

> **Why `AsyncLogstashHandler` extends `logging.Handler` and not `QueueHandler`:** since Python 3.12, Django's logging setup (`dictConfig`) builds any `QueueHandler` subclass in a special way: it injects its own queue and listener as arguments. Our handler then received the wrong arguments and Django never shipped any log. A plain `logging.Handler` with its own queue and background thread avoids that.

</details>

<details>
<summary><b>2.2 Log every HTTP request</b></summary>

<br>


Create `backend/apps/core/middleware.py` (full file in the repository). `AccessLogMiddleware` writes one line per request with method, path, status code, duration and user:

| Response | Log level |
|---|---|
| 2xx / 3xx | `INFO` |
| 4xx | `WARNING` |
| 5xx | `ERROR` |

`/metrics` is skipped: Prometheus calls it every 15 s and it would only add noise.

</details>

<details>
<summary><b>2.3 Configure logging in <code>settings.py</code></b></summary>

<br>


Add the middleware to `MIDDLEWARE`, just before `PrometheusAfterMiddleware`:

```python
    "apps.core.middleware.AccessLogMiddleware",
```

And add the `LOGGING` configuration:

```python
# Logging: console + (when LOGSTASH_HOST is set) non-blocking JSON over UDP
# to Logstash. LOGSTASH_HOST is set only in compose.yml, so tests and local
# runs without ELK never try to reach Logstash.
LOGSTASH_HOST = os.environ.get("LOGSTASH_HOST", "")
LOGSTASH_PORT = int(os.environ.get("LOGSTASH_PORT", "5000"))
_LOG_HANDLERS = ["console", "logstash"] if LOGSTASH_HOST else ["console"]

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "simple": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "simple"},
        **(
            {
                "logstash": {
                    "class": "apps.core.log_handlers.AsyncLogstashHandler",
                    "host": LOGSTASH_HOST,
                    "port": LOGSTASH_PORT,
                }
            }
            if LOGSTASH_HOST
            else {}
        ),
    },
    "root": {"handlers": _LOG_HANDLERS, "level": "INFO"},
    "loggers": {
        "django": {"handlers": _LOG_HANDLERS, "level": "INFO", "propagate": False},
        # Dev server access lines (incl. /metrics every 15s): console only.
        # Requests are shipped to ELK by AccessLogMiddleware instead.
        "django.channels.server": {"handlers": ["console"], "level": "INFO", "propagate": False},
    },
}
```

- `console`: the usual output of `make logs s=backend`.
- `logstash`: only enabled when `LOGSTASH_HOST` is set. `compose.yml` sets it for the backend container, so tests and local runs without ELK never try to reach Logstash.
- `django.channels.server`: the dev server writes its own line per request (including `/metrics` every 15 s). It stays on the console only; requests reach ELK through `AccessLogMiddleware`, with more detail and without the noise.

</details>

<details>
<summary><b>2.4 Create a least-privilege user for Logstash (<code>es-init</code>)</b></summary>

<br>


Logstash should not log in as `elastic` (the superuser). Create `infra/elasticsearch/es-init.sh`:

```bash
#!/usr/bin/env bash
# One-shot setup for Elasticsearch (ELK module, see docs/elk_logging.md).
# Runs after Elasticsearch is healthy, then exits. Safe to run many times:
# every request is a PUT that creates or updates.

set -euo pipefail

ES="http://elasticsearch:9200"
AUTH="elastic:${ELASTIC_PASSWORD}"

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

echo "es-init: done"
```

| Creates | Permissions |
|---|---|
| Role `logstash_writer` | Only `create_index`, `create`, `write` on `battleship-logs-*` |
| User `logstash_internal` | Role `logstash_writer`, password `LOGSTASH_PASSWORD` from `.env` |

Every call is a `PUT`, so running the script again is safe (it creates or updates). Make it executable:

```bash
chmod +x infra/elasticsearch/es-init.sh
```

</details>

<details>
<summary><b>2.5 Configure Logstash</b></summary>

<br>


Create `infra/logstash/config/logstash.yml`:

```yaml
# Logstash settings (replaces the image default).
api.http.host: "0.0.0.0"      # API on :9600, used by the healthcheck (internal only)
pipeline.workers: 1           # Low traffic: one worker keeps RAM low
xpack.monitoring.enabled: false
```

Create `infra/logstash/pipeline/logstash.conf`:

```
# Logstash pipeline: input -> filter -> output.
# Django sends one JSON object per log record to logstash:5000.

input {
  # Main path: Django's AsyncLogstashHandler (fire-and-forget, never blocks).
  udp {
    port  => 5000
    codec => json
  }
  # Alternative for clients that prefer TCP: one JSON object per line.
  tcp {
    port  => 5000
    codec => json_lines
  }
}

filter {
  # Use the time the event happened in Django, not the time it arrived.
  if [timestamp] {
    date {
      match        => ["timestamp", "ISO8601"]
      target       => "@timestamp"
      remove_field => ["timestamp"]
    }
  }

  # The codec keeps a raw copy of every event in [event][original]:
  # it would double the stored size, so the whole [event] object is dropped
  # (Django does not send any other [event] field).
  mutate {
    remove_field => ["event"]
  }

  # Typed fields so Kibana can sum, average and filter by range.
  mutate {
    convert => {
      "status_code" => "integer"
      "duration_ms" => "float"
      "line"        => "integer"
    }
  }

  # Tag events to filter quickly in Kibana.
  if [logger] == "battleship.access" {
    mutate { add_tag => ["access"] }
  }
  if [level] in ["ERROR", "CRITICAL"] {
    mutate { add_tag => ["error"] }
  }
}

output {
  elasticsearch {
    hosts    => ["http://elasticsearch:9200"]
    # Least-privilege user created by es-init (can only write battleship-logs-*).
    user     => "logstash_internal"
    password => "${LOGSTASH_PASSWORD}"
    # One index per day: retention deletes whole days (see es-init ILM policy).
    index           => "battleship-logs-%{+YYYY.MM.dd}"
    data_stream     => false
    ilm_enabled     => false
    manage_template => false
  }
}
```

| Stage | What it does |
|---|---|
| `input` | Listens on port `5000`: `udp` with `json` codec (used by Django) and `tcp` with `json_lines` codec |
| `filter` | `remove_field event`: the codec keeps a raw copy of every event in `[event][original]`, which would double the stored size. `date`: uses Django's `timestamp` as `@timestamp` (when it happened, not when it arrived). `mutate convert`: numbers stored as numbers, so Kibana can average and filter by range. Tags: `access` for request logs, `error` for `ERROR`/`CRITICAL` |
| `output` | Writes to Elasticsearch as `logstash_internal`, **one index per day**: `battleship-logs-YYYY.MM.DD`. Deleting old logs then means deleting whole old indices (Step 4) |

</details>

<details>
<summary><b>2.6 Add the containers to <code>compose.yml</code></b></summary>

<br>


Under `services:`, after `elasticsearch`:

```yaml
  # One-shot setup: creates the least-privilege Logstash user/role, then exits.
  # Reuses the Elasticsearch image (already downloaded, has bash + curl).
  es-init:
    image: elasticsearch:8.17.4
    restart: "no"
    entrypoint: ["bash", "/es-init.sh"]
    environment:
      ELASTIC_PASSWORD: ${ELASTIC_PASSWORD:?set ELASTIC_PASSWORD in .env}
      LOGSTASH_PASSWORD: ${LOGSTASH_PASSWORD:?set LOGSTASH_PASSWORD in .env}
    volumes:
      - ./infra/elasticsearch/es-init.sh:/es-init.sh:ro
    depends_on:
      elasticsearch:
        condition: service_healthy

  # Receives JSON logs from Django on :5000 (UDP/TCP), transforms them and
  # writes them to Elasticsearch as the logstash_internal user. 256MB heap.
  logstash:
    image: logstash:8.17.4
    restart: unless-stopped
    environment:
      LS_JAVA_OPTS: "-Xms256m -Xmx256m"
      LOGSTASH_PASSWORD: ${LOGSTASH_PASSWORD:?set LOGSTASH_PASSWORD in .env}
    volumes:
      - ./infra/logstash/config/logstash.yml:/usr/share/logstash/config/logstash.yml:ro
      - ./infra/logstash/pipeline:/usr/share/logstash/pipeline:ro
    healthcheck:
      test: ["CMD-SHELL", "curl -s http://localhost:9600 >/dev/null"]
      interval: 10s
      timeout: 5s
      retries: 12
      start_period: 30s
    depends_on:
      es-init:
        condition: service_completed_successfully
    # No ports: the backend reaches it through the internal Docker network.
```

And in the `backend` service, add:

```yaml
    environment:
      LOGSTASH_HOST: logstash
      LOGSTASH_PORT: "5000"
```

| Setting | Why |
|---|---|
| `es-init` reuses `elasticsearch:8.17.4` | Already downloaded, has `bash` and `curl`: no extra image |
| `restart: "no"` | It runs once and exits |
| `service_completed_successfully` | Logstash only starts after `es-init` created its user |
| `logstash:8.17.4` | Official image from Docker Hub, same version as Elasticsearch |
| `LS_JAVA_OPTS: -Xms256m -Xmx256m` | Caps the Java heap (default would reserve 1 GB) |
| `pipeline.workers: 1` | Low traffic: fewer threads, less RAM |
| No `ports:` | Only the backend (inside Docker) sends logs to it |
| No `docker.sock` | Logs travel over the network; the Docker socket is never mounted (rootless 42 Docker) |

</details>

<details>
<summary><b>2.7 Add the password</b></summary>

<br>


In `.env.example`:

```
# Logstash (ELK) - password of the least-privilege "logstash_internal" user
# can be generated with: openssl rand -hex 16
LOGSTASH_PASSWORD=change_me
```

```bash
make up
```

![Make up without LOGSTASH_PASSWORD](.img/elk_doc/make_up_no_logstash_password.png)

In your `.env`, a real one (generate it with `openssl rand -hex 16`), no spaces and no quotes:

```
LOGSTASH_PASSWORD=<your generated value>
```

In the `Makefile`, add it to the weak password check:

```makefile
	@for var in GRAFANA_ADMIN_PASSWORD ELASTIC_PASSWORD LOGSTASH_PASSWORD; do \
```

</details>

<details>
<summary><b>2.8 Start it</b></summary>

<br>


```bash
make up
```

![Make up with correct logstash password](.img/elk_doc/make_up_correct_logstash_pass.png)

The first time, `make up` downloads the Logstash image by itself (about 800 MB). Then it takes about a minute to finish: it waits for Elasticsearch to be healthy before running `es-init`. The game itself starts right away.

</details>

<details>
<summary><b>2.9 Check that it works</b></summary>

<br>


**The containers are running**

```bash
make ps
```

Expected line for Logstash:

```
battleship-game-logstash-1   logstash:8.17.4   ...   Up 13 minutes (healthy)   5044/tcp, 9600/tcp
```

| Part | Meaning |
|---|---|
| `Up ...` | Running, not restarting |
| `(healthy)` | Its healthcheck passes: Logstash answers and is ready to receive logs |
| `5044/tcp, 9600/tcp` | Ports declared by the image, **not published** outside Docker (no `0.0.0.0:` or `127.0.0.1:` in front). `9600` is its internal API, used by the healthcheck; `5044` is not used |

Port `5000` (where Django sends the logs) is not listed: `make ps` only shows the ports the image declares, and `5000` comes from our pipeline. Logstash listens on it inside the Docker network only.

![Make PS with Logstash](.img/elk_doc/make_ps_with_logstash.png)

**es-init ran once and finished**

`es-init` is not in the `make ps` list: `make ps` only shows running containers, and `es-init` exits as soon as it has created the Logstash user. To see that it finished correctly:

```bash
docker compose ps -a es-init
```

Expected: `Exited (0)`. Exit code `0` means "finished without errors".

![es-init exited](.img/elk_doc/ls_es_init_exited.png)

**es-init created the Logstash user**

```bash
make logs s=es-init
```

Expected: `OK PUT /_security/role/logstash_writer`, `OK PUT /_security/user/logstash_internal` and `es-init: done`. Press `Ctrl+C` to exit.

![es-init logs](.img/elk_doc/ls_es_init.png)

**Generate some logs**

Each request to the backend produces one log. Run this a few times (`-k` accepts the self-signed certificate of Nginx):

```bash
curl -sk https://localhost:8443/api/health/
```

![Generate logs](.img/elk_doc/ls_generate_logs.png)

Expected: `{"status": "ok", "database": true, "redis": true}`. Type the URL exactly as shown: some terminals (zsh) escape a `;` pasted after it, the URL becomes `/api/health/;` and Django answers `404`. That request is logged too, as a `WARNING`.

**The logs arrived in Elasticsearch**

List the log indices:

```bash
docker compose exec elasticsearch sh -c 'curl -s -u elastic:$ELASTIC_PASSWORD "http://localhost:9200/_cat/indices/battleship-logs-*?v"'
```

There must be one `battleship-logs-<today>` index with `docs.count` greater than 0.

![Index of today](.img/elk_doc/ls_browser_indices.png)

See the latest request log:

```bash
docker compose exec elasticsearch sh -c 'curl -s -u elastic:$ELASTIC_PASSWORD "http://localhost:9200/battleship-logs-*/_search?q=tags:access&size=1&sort=@timestamp:desc&pretty"'
```

Expected fields:

```json
"logger" : "battleship.access",
"message" : "GET /api/health/ 200",
"level" : "INFO",
"method" : "GET", "path" : "/api/health/", "status_code" : 200,
"duration_ms" : 14.21, "user_id" : null, "client_ip" : "172.18.0.1",
"tags" : ["access"]
```

`q=tags:access` keeps only request logs (Django also logs startup messages, which have no tag).

![Latest log](.img/elk_doc/ls_browser_last_log.png)

**Logging never blocks the game**

Stop Logstash and call the backend again:

```bash
docker compose stop logstash
```

![Backend works without Logstash](.img/elk_doc/docker_stop_logstash.png)

```bash
curl -sk https://localhost:8443/api/health/
```

![Curl without logstash](.img/elk_doc/curl_with_no_logstash.png)

```bash
docker compose start logstash
```

![Start Logstash](.img/elk_doc/docker_start_logstash.png)

The backend still answers instantly: those logs are simply dropped. They are still visible on the console (`make logs s=backend`), but they will not appear in Elasticsearch.

The same happens for the few seconds while Logstash restarts (`make restart s=logstash`): wait until `make ps` shows it `(healthy)` before generating logs you want to see in Elasticsearch.

</details>

<details>
<summary><b>2.10 Troubleshooting</b></summary>

<br>


| Symptom | Likely cause |
|---|---|
| `make up` stops: `Missing or weak LOGSTASH_PASSWORD` | Add a strong `LOGSTASH_PASSWORD` to `.env` |
| `make up` fails with `context deadline exceeded` while downloading the image | Slow network: run `make up` again (downloaded layers are kept), or `docker compose pull logstash` to retry only the download |
| `es-init` exits with `FAILED PUT` | Read `make logs s=es-init`; usually a wrong `ELASTIC_PASSWORD`. Passwords must not contain `"` or `\` (use `openssl rand -hex 16`) |
| `logstash` logs `401 Unauthorized` | `LOGSTASH_PASSWORD` changed after `es-init` ran: `docker compose up -d es-init` to update the user |
| No `battleship-logs-*` index | Check `make logs s=logstash`, and that the backend was recreated with `LOGSTASH_HOST=logstash` (`make up` does it) |
| `logstash` exits with code 137 | Not enough RAM: check `free -h` |
| `curl` answers `404 Page not found at /api/health/;` | The terminal escaped a `;` into the URL. Type `curl -sk https://localhost:8443/api/health/` on its own |
| Only startup messages in Elasticsearch, no `GET /api/...` logs | Requests were made while Logstash was restarting (UDP logs are dropped). Wait for `(healthy)` and call the backend again |
| Changed `LOGSTASH_PASSWORD` in `.env` | Update the user and Logstash: `docker compose up -d es-init logstash` |

**Finding where the logs get lost**

The path has two hops: `Django --(1)--> Logstash --(2)--> Elasticsearch`. Check them in this order:

1. Does Django write the log? `make logs s=backend` must show lines like `INFO battleship.access GET /api/health/ 200`. If not, the middleware is not running.
2. Does the backend know where Logstash is?

   ```bash
   docker compose exec backend env | grep LOGSTASH_HOST
   ```

   Expected: `LOGSTASH_HOST=logstash`.
3. Does hop (2) work on its own? Send a log by hand, skipping Django:

   ```bash
   docker compose exec backend python -c "import socket,json; socket.socket(socket.AF_INET,socket.SOCK_DGRAM).sendto(json.dumps({'message':'manual test','level':'INFO'}).encode(),('logstash',5000))"
   ```

   Then check that `docs.count` grew:

   ```bash
   docker compose exec elasticsearch sh -c 'curl -s -u elastic:$ELASTIC_PASSWORD "http://localhost:9200/_cat/indices/battleship-logs-*?v"'
   ```
4. What did Logstash receive and send?

   ```bash
   docker compose exec logstash curl -s "localhost:9600/_node/stats/events?pretty"
   ```

   | Result | Meaning |
   |---|---|
   | `"in" : 0` | Nothing reaches Logstash: network or `LOGSTASH_HOST` problem |
   | `"in"` > 0, `"out" : 0` | Logstash cannot write to Elasticsearch: check `make logs s=logstash` for `401`/`403` |
   | `"in"` = `"out"` > 0 | Logstash works: if logs are missing, Django is not sending them (step 1 and 2) |

   The counters restart from 0 every time Logstash restarts.

</details>

<br>

**Result of Step 2:** every backend request and error is stored in Elasticsearch, one index per day, written by a user that can do nothing else. To read them comfortably we need a UI: Step 3.

</details>

---

<a id="step-3---set-up-kibana"></a>

<details>
<summary><b>Step 3 - Set up Kibana</b></summary>

<br>

**Goal:** a web UI with login to search the logs and see a dashboard.

```
 you --(browser, login)--> Kibana --(as kibana_system)--> Elasticsearch
```

**Files you touch:**

| File | What you add |
|---|---|
| `compose.yml` | `kibana` and `kibana-init` services, `KIBANA_SYSTEM_PASSWORD` for `es-init` |
| `infra/elasticsearch/es-init.sh` | Sets the password of the built-in `kibana_system` user |
| `infra/kibana/kibana-init.sh` | New: one-shot script that creates the data view and imports dashboards |
| `infra/kibana/objects/` | New: folder for exported dashboards (`battleship-dashboard.ndjson`) |
| `.env.example`, `.env` | `KIBANA_SYSTEM_PASSWORD` |
| `Makefile` | `KIBANA_SYSTEM_PASSWORD` in the weak password check, Kibana in `make urls` |

**Two users, two jobs:**

| User | Who uses it | Password |
|---|---|---|
| `kibana_system` | Kibana itself, to read and write its own data in Elasticsearch. Built into Elasticsearch, cannot log in to the UI | `KIBANA_SYSTEM_PASSWORD` |
| `elastic` | **You**, to log in to the Kibana web UI | `ELASTIC_PASSWORD` |

<br>

<details>
<summary><b>3.1 Give Kibana its own password (<code>es-init</code>)</b></summary>

<br>

Kibana must not connect to Elasticsearch as `elastic`. Elasticsearch has a built-in user for it, `kibana_system`, without a password by default. Add this at the end of `infra/elasticsearch/es-init.sh`, before `echo "es-init: done"`:

```bash
# Built-in user Kibana uses to talk to Elasticsearch (password from .env).
es_put "/_security/user/kibana_system/_password" "{
  \"password\": \"${KIBANA_SYSTEM_PASSWORD}\"
}"
```

And pass the variable to `es-init` in `compose.yml`:

```yaml
  es-init:
    environment:
      ELASTIC_PASSWORD: ${ELASTIC_PASSWORD:?set ELASTIC_PASSWORD in .env}
      LOGSTASH_PASSWORD: ${LOGSTASH_PASSWORD:?set LOGSTASH_PASSWORD in .env}
      KIBANA_SYSTEM_PASSWORD: ${KIBANA_SYSTEM_PASSWORD:?set KIBANA_SYSTEM_PASSWORD in .env}
```

</details>

<details>
<summary><b>3.2 Add the Kibana service to <code>compose.yml</code></b></summary>

<br>

Under `services:`, after `logstash`:

```yaml
  # Web UI to search the logs and see dashboards. Login required (users of
  # Elasticsearch). Served under /kibana so Nginx can proxy it later.
  kibana:
    image: kibana:8.17.4
    restart: unless-stopped
    environment:
      ELASTICSEARCH_HOSTS: '["http://elasticsearch:9200"]'
      # Built-in service user, password set by es-init (never "elastic").
      ELASTICSEARCH_USERNAME: kibana_system
      ELASTICSEARCH_PASSWORD: ${KIBANA_SYSTEM_PASSWORD:?set KIBANA_SYSTEM_PASSWORD in .env}
      SERVER_BASEPATH: /kibana
      SERVER_REWRITEBASEPATH: "true"
      SERVER_PUBLICBASEURL: https://localhost:8443/kibana
      NODE_OPTIONS: "--max-old-space-size=512"
      TELEMETRY_OPTIN: "false"
      NEWSFEED_ENABLED: "false"
    healthcheck:
      # 200 or 401 = Kibana is up (401: security is on and asks for a login).
      test: ["CMD-SHELL", "curl -s -o /dev/null -w '%{http_code}' http://localhost:5601/kibana/api/status | grep -qE '^(200|401)$$'"]
      interval: 10s
      timeout: 5s
      retries: 30
      start_period: 60s
    depends_on:
      es-init:
        condition: service_completed_successfully
    # No ports: reached through Nginx at https://<host>:8443/kibana
```

| Setting | Why |
|---|---|
| `image: kibana:8.17.4` | Official image from Docker Hub, same version as Elasticsearch (they must match) |
| `ELASTICSEARCH_USERNAME: kibana_system` | Kibana's service user (3.1), never the superuser |
| `SERVER_BASEPATH: /kibana` + `SERVER_REWRITEBASEPATH: "true"` | Kibana lives at `/kibana` instead of `/`, so Nginx serves it at `https://<host>:8443/kibana` without broken links or redirect loops |
| `SERVER_PUBLICBASEURL` | The URL users open: the HTTPS one through Nginx |
| `NODE_OPTIONS: --max-old-space-size=512` | Caps Kibana's memory at 512 MB |
| `TELEMETRY_OPTIN` / `NEWSFEED_ENABLED: "false"` | No usage data sent to Elastic, no news feed |
| `healthcheck` | `200` or `401` from `/kibana/api/status` means Kibana is up (`401`: it asks for a login, security works). While starting it answers `503` |
| `retries: 30`, `start_period: 60s` | Kibana is the slowest piece: 1-2 minutes on the first start |
| No `ports` | Reached only through Nginx over HTTPS (it had a temporary `127.0.0.1:5601` port while building the stack) |

</details>

<details>
<summary><b>3.3 Create the data view automatically (<code>kibana-init</code>)</b></summary>

<br>

A **data view** tells Kibana which indices to read (`battleship-logs-*`) and which field is the time (`@timestamp`). Without it, Kibana shows nothing. Instead of creating it by hand, a one-shot container does it.

Create `infra/kibana/kibana-init.sh`:

```bash
#!/usr/bin/env bash
# One-shot setup for Kibana (ELK module, see docs/elk_logging.md).
# Runs after Kibana is healthy, then exits. Safe to run many times.
#  1. Creates the "Battleship logs" data view (battleship-logs-*).
#  2. Imports every saved object file in /kibana-objects/*.ndjson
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
```

Make it executable and create the folder for dashboards:

```bash
chmod +x infra/kibana/kibana-init.sh
mkdir -p infra/kibana/objects
touch infra/kibana/objects/.gitkeep
```

Add the service to `compose.yml`, after `kibana`:

```yaml
  # One-shot setup: creates the "Battleship logs" data view and imports the
  # dashboards in infra/kibana/objects/, then exits.
  kibana-init:
    image: elasticsearch:8.17.4
    restart: "no"
    entrypoint: ["bash", "/kibana-init.sh"]
    environment:
      ELASTIC_PASSWORD: ${ELASTIC_PASSWORD:?set ELASTIC_PASSWORD in .env}
    volumes:
      - ./infra/kibana/kibana-init.sh:/kibana-init.sh:ro
      - ./infra/kibana/objects:/kibana-objects:ro
    depends_on:
      kibana:
        condition: service_healthy
```

| Detail | Why |
|---|---|
| Reuses `elasticsearch:8.17.4` | Already downloaded, has `bash` and `curl` |
| `depends_on: kibana: service_healthy` | Runs only when Kibana answers |
| Waits for `"level":"available"` | "Healthy" means Kibana answers; "available" means it finished loading its plugins |
| `"override": true` and `overwrite=true` | Running it again updates instead of failing or duplicating |
| `kbn-xsrf: true` header | Kibana's API requires it for every change (protection against cross-site requests) |
| `/kibana-objects/*.ndjson` | Dashboards exported from the UI are imported on every start (3.7) |

</details>

<details>
<summary><b>3.4 Add the password</b></summary>

<br>

In `.env.example`:

```
# Kibana (ELK) - password of the built-in "kibana_system" user, used by
# Kibana to talk to Elasticsearch (set by es-init). You log in to Kibana
# with the "elastic" user and ELASTIC_PASSWORD.
# can be generated with: openssl rand -hex 16
KIBANA_SYSTEM_PASSWORD=change_me
```

In your `.env`, a real one (`openssl rand -hex 16`), no spaces and no quotes:

```
KIBANA_SYSTEM_PASSWORD=<your generated value>
```

In the `Makefile`, add it to the weak password check:

```makefile
	@for var in GRAFANA_ADMIN_PASSWORD ELASTIC_PASSWORD LOGSTASH_PASSWORD KIBANA_SYSTEM_PASSWORD; do \
```

And list Kibana in `make urls`:

```makefile
	@printf "    %-13s $(CYAN)%s$(RESET)\n" "Kibana"        "https://localhost:8443/kibana/"
```

</details>

<details>
<summary><b>3.5 Start it</b></summary>

<br>

```bash
make up
```

The first time it downloads the Kibana image (about 1 GB). Kibana then needs 1-2 minutes to be ready, and `kibana-init` runs right after. `es-init` runs again too, to set the `kibana_system` password.

</details>

<details>
<summary><b>3.6 Check that it works</b></summary>

<br>

**The containers are running**

```bash
make ps
```

`kibana` must show `Up ... (healthy)` with port `127.0.0.1:5601->5601/tcp`.

![Make PS with Kibana](.img/elk_doc/kb_make_ps.png)

**kibana-init created the data view**

```bash
docker compose ps -a kibana-init
make logs s=kibana-init
```

Expected: `Exited (0)`, and in the logs `OK POST /api/data_views/data_view` and `kibana-init: done`.

![kibana-init logs](.img/elk_doc/kb_init_logs.png)

**Login is required**

Open https://localhost:8443/kibana/ (also in `make urls`). Kibana shows its login page: **secure access**.

![Kibana login](.img/elk_doc/kb_login.png)

Log in with user `elastic` and your `ELASTIC_PASSWORD`.

**Search the logs (Discover)**

1. Generate a few logs: `curl -sk https://localhost:8443/api/health/` (several times).
2. In Kibana, open the menu (top left) > **Analytics** > **Discover**.
3. Top left, the data view must be **Battleship logs**.
4. Top right, choose the time range, e.g. **Last 15 minutes**.

Every log appears as a row, newest first, with a bar chart of logs over time. Fields with a **#** icon (`status_code`, `duration_ms`, `line`) are numbers, thanks to `mutate convert` in the Logstash pipeline.

To read the table more easily, hover over `message`, `status_code` and `duration_ms` in the field list on the left and click **+**: each one becomes a column.

Times are shown in the browser's time zone (Elasticsearch stores them in UTC).

![Kibana Discover](.img/elk_doc/kb_discover.png)

With the following field names selected, is easier to check the information:

![Kibana Filter Discover](.img/elk_doc/kb_discover_filtered.png)

**Filter**

In the search bar (KQL), try:

| Search | Shows |
|---|---|
| `tags : "access"` | Only HTTP request logs |
| `status_code >= 400` | Only client and server errors |
| `level : "ERROR"` | Only errors |
| `path : "/api/health/"` | Only one endpoint |

To see something with `status_code >= 400`, call a URL that does not exist and refresh Discover.

Before calling to the non existent URL, we had the following logs dashboard:

![Kibana before petition](.img/elk_doc/kb_filter_not_found_before_curl.png)

```bash
curl -sk https://localhost:8443/api/no-existe/ > /dev/null
```

One request produces **two logs**: `GET /api/no-existe/ 404` (from `AccessLogMiddleware`, with `duration_ms`) and `Not Found: /api/no-existe/` (from Django itself, `django.request`; on a `500` it carries the traceback).

![Kibana filter](.img/elk_doc/kb_filter_after_curl.png)

Click a field name on the left (e.g. `path` or `status_code`) to see its most common values.

**Where does each log come from?**

Every log has a `logger` field: the part of the code that wrote it. Together with `module`, `function` and `line` it points to the exact place in the code.

| `logger` | Written by | Example |
|---|---|---|
| `battleship.access` | Our `AccessLogMiddleware`: one per HTTP request | `GET /api/no-existe/ 404`, with `duration_ms` |
| `django.request` | Django itself, on 4xx/5xx responses | `Not Found: /api/no-existe/` (on a `500`, with the traceback in `exception`) |
| `daphne.server`, `django.utils.autoreload` | The server, when it starts or reloads | `Listening on TCP address 0.0.0.0:8000` |
| `apps.<module>...` | Any code of the team that uses `logging.getLogger(__name__)` | Warnings from the realtime module, for example |

Three ways to see it in Discover:

1. **As a column:** hover over `logger` in the field list and click **+**. Add `module` and `function` too to see the exact file and function.

   | @timestamp | logger | message | status_code |
   |---|---|---|---|
   | 20:33:35.771 | `django.request` | Not Found: /api/no-existe/ | 404 |
   | 20:33:35.769 | `battleship.access` | GET /api/no-existe/ 404 | 404 |

2. **Which types exist:** click the name `logger` (not the **+**). Kibana shows its most common values with a percentage, and a magnifier next to each value to filter only that type.
3. **Chart split by type:** above the chart, change **No breakdown** to **logger**. Each bar is colored by who wrote the logs.

To see **every field of one log**, click the **⤢** arrow at the start of its row.

![Kibana logs by logger](.img/elk_doc/kb_logger_no_filters.png)

</details>

<details>
<summary><b>3.7 Dashboard: create, export, import automatically</b></summary>

<br>

**Battleship - Logs overview** is a Kibana dashboard stored in git as `infra/kibana/objects/battleship-dashboard.ndjson`. `kibana-init` imports it on every start, so it exists on any machine and after `make fclean`, without clicking anything.

![Kibana dashboard](.img/elk_doc/kb_dashboard.png)

**Panels**

| Panel | Type | Query inside the panel | Answers |
|---|---|---|---|
| Requests over time | Bar vertical stacked: `@timestamp` + Top values of `status_code` | `tags : "access"` | How much traffic, and how many errors over time? |
| Errors (4xx/5xx) | Metric: Count of records | `tags : "access" and status_code >= 400` | How many requests failed? |
| Number of Requests | Metric: Count of records | `tags : "access"` | How many requests in total? |
| Top endpoints | Table: Top values of `path.keyword`, Count, Average `duration_ms` | `tags : "access"` | Which routes are used most, and which are slow? |
| Logs by type | Pie: Top values of `logger.keyword` | *(empty: every log)* | Who writes the logs? |

The dashboard's own search bar is **empty** and the time range **Last 24 hours** is stored with it.

The numbers must match: `Number of Requests` = sum of the bars = sum of the `Requests` column, and `Errors` = the `404` + `401` + `5xx` requests.

Response times are not repeated here: Grafana's *System & HTTP Health* already shows them from Prometheus metrics. This dashboard focuses on what only logs give: routes, error types and who wrote each log.

**How it is imported**

```
 infra/kibana/objects/battleship-dashboard.ndjson   (in git)
        |
        |  make up  ->  kibana-init  ->  POST /api/saved_objects/_import?overwrite=true
        v
 Kibana: Analytics > Dashboards > Battleship - Logs overview
```

- The panels are stored **inside** the dashboard (not as separate library objects), so the file holds only two objects: the data view and the dashboard.
- They use the data view id `battleship-logs`, the fixed id `kibana-init` creates, so the file works on every machine.
- `overwrite=true`: on every start, the version in git wins. **Changes made only in the web UI are lost** on the next `make up` unless they are exported.

To import it again by hand (e.g. after editing the file):

```bash
docker compose up kibana-init
```

Expected: `OK POST /api/saved_objects/_import?overwrite=true` and `kibana-init: done`. If Kibana rejects an object, `kibana-init` prints `FAILED import of battleship-dashboard.ndjson` with the reason.

![Kibana Init](.img/elk_doc/kb_kibana_init.png)

**How to change the dashboard**

1. Open the dashboard and click **Edit**.
2. Change or add panels, then **Save**.
3. Export it: menu > **Stack Management** > **Saved objects** > tick **Battleship - Logs overview** > **Export** (keep *Include related objects* on).

![Export the Dashboard](.img/elk_doc/kb_export_dashboard.png)

4. Replace the file in the repository:

   ```bash
   mv ~/Downloads/export.ndjson infra/kibana/objects/battleship-dashboard.ndjson
   ```

5. Commit the file.

**Watch out: two search bars**

| Search bar | Where | Filters |
|---|---|---|
| Dashboard bar | The dashboard view, under the title | **Every panel** at once. Keep it empty |
| Panel bar | Inside a panel, after **Edit visualization** (breadcrumb shows *Edit visualization*) | **Only that panel**. Put `tags : "access"` here |

The Lens editor remembers the last query typed, so a new panel can be created with the query of the previous one. Before exporting, open each panel and check its bar against the table above. A wrong query shows up as numbers that do not match (e.g. `Number of Requests` counting every log, or `Logs by type` showing only `battleship.access`).

</details>

<details>
<summary><b>3.8 Troubleshooting</b></summary>

<br>

| Symptom | Likely cause |
|---|---|
| `make up` stops: `Missing or weak KIBANA_SYSTEM_PASSWORD` | Add a strong `KIBANA_SYSTEM_PASSWORD` to `.env` |
| Browser shows `Kibana server is not ready yet` | Normal for 1-2 minutes after start. Wait and reload |
| `kibana` stays `health: starting` for minutes, logs mention `Unable to retrieve version information` or `security_exception` | Kibana cannot log in as `kibana_system`: `es-init` did not set the password. `make logs s=es-init`, then `docker compose up -d es-init kibana` |
| Changed `KIBANA_SYSTEM_PASSWORD` in `.env` | `docker compose up -d es-init kibana` |
| `kibana-init` exits with `FAILED` | `make logs s=kibana-init`; usually a wrong `ELASTIC_PASSWORD` |
| Discover says "No results match your search criteria" | Time range too short or no logs yet: generate logs with `curl` and choose **Last 1 hour** |
| Discover asks to create a data view | `kibana-init` did not run: `docker compose up kibana-init` |
| `kibana` exits with code 137 | Not enough RAM: check `free -h` (ELK needs about 1.5 GB) |
| Login fails with the right password | You are using `KIBANA_SYSTEM_PASSWORD`: log in with `elastic` and `ELASTIC_PASSWORD` |
| Dashboard not in the list | `kibana-init` did not import it: `docker compose up kibana-init` and read its output |
| Dashboard panels empty | No logs in the last 24 hours: call the backend with `curl` and click **Refresh** |
| `Logs by type` shows only `battleship.access`, or totals do not match | A panel or the dashboard bar has the wrong query (see 3.7, "two search bars"). Fix it, then export again |
| Dashboard changes disappeared after `make up` | They were not exported: `kibana-init` overwrites the dashboard with the file in git (3.7) |

</details>

<br>

**Result of Step 3:** Kibana is up behind a login, the data view and the **Battleship - Logs overview** dashboard are created automatically from git, and every backend log can be searched, filtered and summarized in the browser. Next: retention and archiving (Step 4).

</details>

---

<a id="step-4---retention-and-archiving"></a>

<details>
<summary><b>Step 4 - Retention and archiving</b></summary>

<br>

**Goal:** logs older than 7 days are deleted automatically (**retention**), and they are always copied before being deleted (**archiving**). A copy can also be saved as `.tar.gz` on demand.

```
 Every day     Logstash writes into a new index: battleship-logs-YYYY.MM.DD
 Every night   SLM takes a snapshot (copy) of every battleship-logs-* index   -> archiving
 After 7 days  ILM deletes the index, but only once a snapshot exists         -> retention
 On demand     make archive-logs -> backups/logs/elk-logs-<date>.tar.gz       -> archiving
```

| Piece | What it is | Job |
|---|---|---|
| **Snapshot repository** `battleship_logs_archive` | A folder (Docker volume `es_snapshots`) where Elasticsearch stores snapshots | Where archived logs live |
| **SLM** policy `battleship-logs-daily` | Snapshot Lifecycle Management: scheduled snapshots | Copies the logs every night at 01:30, keeps snapshots 30 days |
| **ILM** policy `battleship-logs-retention` | Index Lifecycle Management: rules by index age | Deletes indices older than 7 days, **after** waiting for a snapshot (`wait_for_snapshot`) |
| **Index template** `battleship-logs` | Settings applied to every new `battleship-logs-*` index | Attaches the ILM policy, 0 replicas (health `green`) |
| **`make archive-logs`** | Makefile command | Takes a snapshot now and saves it as `.tar.gz` outside Docker |

Retention and archiving work together: with `wait_for_snapshot`, an old index is **never deleted without a copy**.

**Files you touch:**

| File | What you add |
|---|---|
| `infra/elasticsearch/es-init.sh` | Repository, SLM policy, ILM policy, index template, settings for existing indices, ILM poll interval |
| `infra/elasticsearch/archive-logs.sh` | New: snapshot now + pack it as `.tar.gz` |
| `infra/elasticsearch/restore-logs.sh` | New: restore a `.tar.gz` as `battleship-logs-restored-*` |
| `infra/elasticsearch/retention-demo.sh` | New: create an 8-day-old index for the retention demo |
| `compose.yml` | `path.repo` and `es_snapshots` volume for Elasticsearch; `es-init` runs as root to prepare that folder |
| `Makefile` | `make archive-logs`, `make restore-logs`, `make demo-retention` |
| `.gitignore` | `backups/` (archives are data, not code) |

<br>

<details>
<summary><b>4.1 Prepare a folder for snapshots (<code>compose.yml</code>)</b></summary>

<br>

Elasticsearch only writes snapshots into folders listed in `path.repo`. Add to the `elasticsearch` service:

```yaml
    environment:
      # Folders allowed for snapshot repositories (step 4): the archive, and
      # a scratch folder where `make restore-logs` unpacks an archive.
      path.repo: /usr/share/elasticsearch/snapshots,/usr/share/elasticsearch/restore
    volumes:
      - es_data:/usr/share/elasticsearch/data
      - es_snapshots:/usr/share/elasticsearch/snapshots
      # Scripts for `make archive-logs`, `make restore-logs`, `make demo-retention`.
      - ./infra/elasticsearch:/es-scripts:ro
```

And to `es-init`:

```yaml
  es-init:
    # Root only to give the es_snapshots folder to the elasticsearch user.
    user: "0:0"
    volumes:
      - ./infra/elasticsearch/es-init.sh:/es-init.sh:ro
      - es_snapshots:/usr/share/elasticsearch/snapshots
```

Declare the volume at the end of the file:

```yaml
volumes:
  es_snapshots:
```

| Detail | Why |
|---|---|
| Separate volume `es_snapshots` | Snapshots are kept apart from the live data (`es_data`) |
| `es-init` as root | Docker creates a new named volume owned by root, but Elasticsearch runs as user `1000`. `es-init` changes the folder owner (`chown 1000:0`) at the start. No `sudo` on the host is needed: this happens inside the container |

</details>

<details>
<summary><b>4.2 Archiving and retention policies (<code>es-init.sh</code>)</b></summary>

<br>

Add these sections to `infra/elasticsearch/es-init.sh`, after the users and before `echo "es-init: done"`. At the top of the script, before waiting for Elasticsearch, `es-init` fixes the folder owner:

```bash
SNAPSHOT_DIR="/usr/share/elasticsearch/snapshots"

if [ "$(id -u)" = "0" ]; then
    chown 1000:0 "$SNAPSHOT_DIR"
    chmod 775 "$SNAPSHOT_DIR"
fi
```

Then:

```bash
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
```

| Setting | Why |
|---|---|
| `"schedule": "0 30 1 * * ?"` | Cron syntax: every day at 01:30 |
| `"name": "<battleship-logs-{now/d}>"` | Snapshot name with the date, e.g. `battleship-logs-2026.11.23-<id>` |
| `"retention": expire_after 30d` | Snapshots older than 30 days are deleted (always at least 1 kept) |
| `"min_age": "7d"` | An index enters the `delete` phase 7 days after its creation |
| `wait_for_snapshot` | Before deleting, ILM waits until `battleship-logs-daily` has taken a snapshot that includes the index |
| `"index.number_of_replicas": 0` | One node cannot hold replicas; with 0 the cluster health is `green` instead of `yellow` |
| `/battleship-logs-*/_settings` | Indices created before this step get the policy too |
| `indices.lifecycle.poll_interval: 1m` | ILM checks every minute instead of every 10, so the demo is quick |

</details>

<details>
<summary><b>4.3 Archive on demand (<code>make archive-logs</code>)</b></summary>

<br>

Create `infra/elasticsearch/archive-logs.sh` (runs inside the `elasticsearch` container):

```bash
#!/usr/bin/env bash

set -euo pipefail

ES="http://localhost:9200"
AUTH="elastic:${ELASTIC_PASSWORD}"
REPO="battleship_logs_archive"
POLICY="battleship-logs-daily"

log() { echo "archive-logs: $*" >&2; }

log "taking a snapshot of battleship-logs-*..."
answer=$(curl -s -u "$AUTH" -X POST "$ES/_slm/policy/$POLICY/_execute")
name=$(echo "$answer" | sed -n 's/.*"snapshot_name":"\([^"]*\)".*/\1/p')
if [ -z "$name" ]; then
    log "FAILED to start the snapshot: $answer"
    exit 1
fi
log "snapshot $name started"

state=""
for _ in $(seq 1 60); do
    state=$(curl -s -u "$AUTH" "$ES/_snapshot/$REPO/$name" \
        | sed -n 's/.*"state":"\([A-Z_]*\)".*/\1/p' | head -n 1)
    case "$state" in
        SUCCESS) break ;;
        FAILED | PARTIAL | INCOMPATIBLE)
            log "FAILED: snapshot state $state"
            exit 1
            ;;
    esac
    sleep 2
done
if [ "$state" != "SUCCESS" ]; then
    log "FAILED: snapshot not finished after 2 minutes (state: ${state:-unknown})"
    exit 1
fi

log "snapshot $name SUCCESS, packing the archive..."
tar -czf - -C /usr/share/elasticsearch snapshots
```

Make it executable:

```bash
chmod +x infra/elasticsearch/archive-logs.sh
```

Add the target to the `Makefile` (and `archive-logs` to `.PHONY`):

```makefile
archive-logs: ## Snapshot the ELK logs now and save them in backups/logs/*.tar.gz
	@mkdir -p backups/logs
	@f=backups/logs/elk-logs-$$(date +%Y%m%d-%H%M%S).tar.gz; \
	if $(COMPOSE) exec -T elasticsearch bash /es-scripts/archive-logs.sh > "$$f"; then \
		printf "$(GREEN)>> Logs archived:$(RESET) %s (%s)\n" "$$f" "$$(du -h "$$f" | cut -f1)"; \
	else \
		rm -f "$$f"; \
		printf "$(RED)>> Archiving failed$(RESET) (is the stack running? make ps)\n"; \
		exit 1; \
	fi
```

And ignore the archives in `.gitignore`:

```
# Log archives (make archive-logs)
backups/
```

| Detail | Why |
|---|---|
| Runs the SLM policy (`_execute`) | The archive is a real snapshot, the same kind ILM waits for |
| Progress on stderr, archive on stdout | `make` redirects stdout straight into the `.tar.gz` file on the host: no bind mount, no permission problems |
| File name with date and time | Every run creates a new archive; nothing is overwritten |
| If it fails, the file is removed | No empty or broken `.tar.gz` left behind |

</details>

<details>
<summary><b>4.4 Start it</b></summary>

<br>

```bash
make up
```

Elasticsearch is recreated with the new volume, and `es-init` runs again with the new policies.

</details>

<details>
<summary><b>4.5 Check the retention</b></summary>

<br>

**es-init created the policies**

```bash
make logs s=es-init
```

Expected, besides the user lines:

```
es-init: OK PUT /_snapshot/battleship_logs_archive
es-init: OK PUT /_slm/policy/battleship-logs-daily
es-init: OK PUT /_ilm/policy/battleship-logs-retention
es-init: OK PUT /_index_template/battleship-logs
es-init: OK PUT /battleship-logs-*/_settings?allow_no_indices=true&expand_wildcards=open
es-init: OK PUT /_cluster/settings
es-init: done
```

**Cluster health is green**

```bash
docker compose exec elasticsearch sh -c 'curl -s -u elastic:$ELASTIC_PASSWORD "http://localhost:9200/_cluster/health?pretty"'
```

Expected: `"status" : "green"` (it was `yellow` before, because of replicas that one node cannot hold).

**Every index has the retention policy**

```bash
docker compose exec elasticsearch sh -c 'curl -s -u elastic:$ELASTIC_PASSWORD "http://localhost:9200/battleship-logs-*/_ilm/explain?pretty"'
```

![ILM explain](.img/elk_doc/rt_ilm_explain.png)

| Field | Meaning |
|---|---|
| `"managed" : true` | ILM controls this index |
| `"policy" : "battleship-logs-retention"` | Our 7-day policy |
| `"age"` | Time since the index was created |
| `"phase" : "hot"` | Current phase: receives logs and is searched |
| `"step" : "complete"` | Nothing pending in this phase |

When `age` reaches `7d`, the phase becomes `delete`: first `wait_for_snapshot`, then the index is deleted.

The same information is in Kibana: menu > **Stack Management** > **Index Lifecycle Policies** > `battleship-logs-retention`.

</details>

<details>
<summary><b>4.6 Check the archiving</b></summary>

<br>

**Archive the logs now**

```bash
make archive-logs
```

Expected:

```
archive-logs: taking a snapshot of battleship-logs-*...
archive-logs: snapshot battleship-logs-2026.11.23-<id> started
archive-logs: snapshot battleship-logs-2026.11.23-<id> SUCCESS, packing the archive...
>> Logs archived: backups/logs/elk-logs-20261123-202308.tar.gz (35K)
```

**The archive exists and contains a snapshot**

```bash
ls -lh backups/logs/
tar -tzf backups/logs/elk-logs-*.tar.gz | head
```

![Archive contents](.img/elk_doc/rt_archive_contents.png)

| Command | Shows |
|---|---|
| `ls -lh backups/logs/` | The archives: size, date and name (`elk-logs-` + date + time) |
| `tar -tzf <file>` | The content of the `.tar.gz` without extracting it (`-t` list, `-z` gzip, `-f` file) |

| File inside the archive | What it is |
|---|---|
| `snapshots/index-0`, `index.latest` | The repository index: which snapshots exist and which is the latest |
| `snapshots/snap-<id>.dat` | The snapshot metadata: when it was taken and which indices it contains |
| `snapshots/indices/<id>/` | One copied log index (internal id, e.g. `battleship-logs-2026.11.23`) |
| `snapshots/indices/<id>/0/` | Shard 0 of that index (our indices have one shard) |
| `snapshots/indices/<id>/0/__<id>` | The log data itself, in Elasticsearch's binary format |

The content is **not readable text**: to read those logs again, the snapshot is restored into Elasticsearch, and they appear again in Kibana.

**Where the archived logs are**

| Place | Path | Purpose |
|---|---|---|
| On your computer | `battleship-game/backups/logs/elk-logs-<date>.tar.gz` | Copy **outside Docker**: survives `make fclean`, can be copied elsewhere. Not in git |
| Inside Docker | Volume `battleship-game_es_snapshots`, mounted at `/usr/share/elasticsearch/snapshots` | The snapshot repository used by SLM and ILM. Deleted by `make fclean` |

To see the volume content:

```bash
docker compose exec elasticsearch ls -la /usr/share/elasticsearch/snapshots
```

To see where Docker keeps the volume (`Mountpoint`):

```bash
docker volume inspect battleship-game_es_snapshots
```

On the 42 Linux machines (rootless Docker) it is under `~/.local/share/docker/volumes/`; on macOS (Docker Desktop) it is inside Docker's virtual machine, not visible in Finder. To open an archive on your computer:

```bash
mkdir -p /tmp/elk-archive
tar -xzf backups/logs/elk-logs-<date>.tar.gz -C /tmp/elk-archive
```

In Kibana: menu > **Stack Management** > **Snapshot and Restore** shows the snapshots, the repository and the `battleship-logs-daily` policy with its next run.

</details>

<details>
<summary><b>4.7 Restore an archive (<code>make restore-logs</code>)</b></summary>

<br>

An archive is only useful if it can be read back. `make restore-logs` takes a `.tar.gz` made by `make archive-logs` and puts its logs back into Elasticsearch, where Kibana shows them again.

```
 make archive-logs                          make restore-logs
 Elasticsearch  --copy-->  .tar.gz  --restore-->  Elasticsearch
 (live logs)              (backups/logs/)         (battleship-logs-restored-*)
 "save"                                           "open"
```

In real life they are not run one after the other: archives are made often (and every night automatically); a restore is only needed when someone asks for logs that retention has already deleted.

**How it works**

```
 backups/logs/elk-logs-<date>.tar.gz
    | 1. sent to the elasticsearch container and unpacked in a separate
    |    folder (/usr/share/elasticsearch/restore): the live archive is not touched
    | 2. that folder is registered as a READ-ONLY repository battleship_logs_restore
    | 3. its latest snapshot is restored WITH A NEW NAME:
    |    battleship-logs-X  ->  battleship-logs-restored-X
    v
 Kibana shows the logs again
```

| Detail | Why |
|---|---|
| New name `battleship-logs-restored-*` | Elasticsearch refuses to restore over an existing index. With a new name the restore works whether the original still exists or not, and never overwrites live logs |
| Read-only repository | The archive cannot be modified by mistake |
| `ignore_index_settings: index.lifecycle.name` | Restored copies have no retention policy: they stay until you delete them |
| `-battleship-logs-restored-*` in the SLM policy | Restored copies are not archived again by the nightly snapshot |
| Previous `battleship-logs-restored-*` are removed first | Running it twice does not fail or duplicate |

Create `infra/elasticsearch/restore-logs.sh`:

```bash
#!/usr/bin/env bash
# Restore a log archive made by `make archive-logs` (ELK module, see
# docs/elk_logging.md).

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
```

Make it executable:

```bash
chmod +x infra/elasticsearch/restore-logs.sh
```

Add the target to the `Makefile` (and `restore-logs` to `.PHONY`):

```makefile
restore-logs: ## Restore an archive as battleship-logs-restored-* (f=<file>, default: latest)
	@f="$(f)"; [ -n "$$f" ] || f=$$(ls -t backups/logs/*.tar.gz 2>/dev/null | head -n 1); \
	if [ -z "$$f" ] || [ ! -f "$$f" ]; then \
		printf "$(RED)>> No archive found.$(RESET) Create one with: make archive-logs\n"; \
		exit 1; \
	fi; \
	printf "$(GREEN)>> Restoring %s...$(RESET)\n" "$$f"; \
	if $(COMPOSE_NOENV) exec -T elasticsearch bash /es-scripts/restore-logs.sh < "$$f"; then \
		printf "$(GREEN)>> Restored.$(RESET) Kibana > Discover > Battleship logs, search: _index : battleship-logs-restored-*\n"; \
	else \
		printf "$(RED)>> Restore failed$(RESET)\n"; \
		exit 1; \
	fi
```

Usage:

```bash
make restore-logs

# If you want to restore one specific log
make restore-logs f=backups/logs/elk-logs-20261123-202308.tar.gz
```

**Test: delete an index and get it back**

This simulates the real case: an index is gone (deleted by retention, or by mistake) and the archive brings it back. The example uses the index of **November 22**; use any day you have. Every phase is checked three ways: terminal, **Index Management** and **Discover**.

The three Kibana screens used below:

| Screen | Where | What it shows |
|---|---|---|
| **Index Management** | Menu > **Stack Management** > **Data** > **Index Management**. Type `battleship-logs` in the table search; click **Reload indices** after each step | Every index with its *Docs count*. Indices can also be deleted here: tick it > **Manage index** > **Delete index** |
| **Discover** | Menu > **Analytics** > **Discover**, data view **Battleship logs**, time range **Last 7 days** | The logs and the bar chart per day |
| **Snapshot and Restore** | Menu > **Stack Management** > **Data** > **Snapshot and Restore** | **Snapshots** tab: the snapshots and the indices inside each one. **Policies** tab: `battleship-logs-daily` and its next run |

**Phase 1 - Before: which logs exist**

Terminal: list the indices and **write down the `docs.count` of the index you will delete** (it must be the same after the restore).

```bash
docker compose exec elasticsearch sh -c 'curl -s -u elastic:$ELASTIC_PASSWORD "http://localhost:9200/_cat/indices/battleship-logs-*?v&h=index,docs.count&s=index"'
```

```
index                       docs.count
battleship-logs-2026.11.21  ...
battleship-logs-2026.11.22  ...   <- write this number down
battleship-logs-2026.11.23  ...
```

Index Management: `battleship-logs-2026.11.22` is listed with the same *Docs count*.

![Before: indices in Index Management](.img/elk_doc/rs_before.png)

Another way of checking those indexes via web, you can go to `Stack Management` > `Index Management` > `Indices`

![Before: indices in Index Management GUI](.img/elk_doc/rs_before_gui.png)

**Phase 2 - Archive (before deleting!)**

This copy is what saves the index.

```bash
make archive-logs
```

Expected: `>> Logs archived: backups/logs/elk-logs-<date>.tar.gz`.

Snapshot and Restore > **Snapshots**: open the newest snapshot; under *Indices*, `battleship-logs-2026.11.22` is listed. The copy includes it, so it is safe to delete.

![The snapshot contains the index](.img/elk_doc/rs_snapshot.png)

**Phase 3 - Delete the index**

```bash
docker compose exec elasticsearch sh -c 'curl -s -u elastic:$ELASTIC_PASSWORD -X DELETE "http://localhost:9200/battleship-logs-2026.11.22"'
```

![Deleting Index Via](.img/elk_doc/rs_deleting_index.png)

Expected: `{"acknowledged":true}`. 

You can also try deleting it in Index Management: tick it > **Manage index** > **Delete index**.

![Deleting Index Via GUI](.img/elk_doc/rs_deleting_index_gui.png)

Check that it is gone:

Via Terminal:

![After deleting: Index Management](.img/elk_doc/rs_deleted.png)

Via GUI:

![After deleting: Index Management GUI](.img/elk_doc/rs_deleted_gui.png)

**Phase 4 - Restore**

```bash
make restore-logs
```

Expected:

```
restore-logs: unpacking the archive...
restore-logs: registering the archive as read-only repository battleship_logs_restore...
restore-logs: latest snapshot in the archive: battleship-logs-2026.11.25-<id>
restore-logs: restoring...
restore-logs: restored indices:
index                               docs.count store.size
battleship-logs-restored-2026.11.22 ...
>> Restored. Kibana > Discover > Battleship logs, search: _index : battleship-logs-restored-*
```

![Try restoring logs](.img/elk_doc/rs_try_restoring_logs.png)

Check that it is back:

- Terminal: `battleship-logs-restored-2026.11.22` has **the same `docs.count`** written down in phase 1.

![After the restore: Index Management](.img/elk_doc/rs_restored.png)

- Index Management (**Reload indices**): `battleship-logs-restored-2026.11.22` is listed with that *Docs count*.

![After the restore GUI ](.img/elk_doc/rs_restored_gui.png)

**Summary**

| Phase | Terminal (`_cat/indices`) | Index Management | Discover |
|---|---|---|---|
| 1. Before | `...2026.11.22` with N docs | Listed with N docs | Bars on November 22, N hits |
| 2. Archive | Same | Same (the snapshot with the index inside in *Snapshot and Restore*) | Same |
| 3. Delete | **Not listed** | **Gone** | **No results**, November 22 empty |
| 4. Restore | **`...restored-2026.11.22` with N docs** | **Listed with N docs** | **The logs and bars are back** |

While restored copies exist, the data view `battleship-logs-*` (and the dashboard) also counts them: if the original still exists, those logs appear twice. When you are done, delete the restored indices in **Index Management** (or run `make restore-logs` again, which replaces them).

</details>

<details>
<summary><b>4.8 Retention demo (<code>make demo-retention</code>)</b></summary>

<br>

**Why**

The retention policy deletes indices **older than 7 days**, and only once they have a snapshot. Real indices are younger than that, so nothing has been deleted yet, and nobody can wait a week during an evaluation. The demo shows the whole retention in about 3 minutes.

**How**

`make demo-retention` creates a test index, `battleship-logs-demo-old`, with one log in it, and tells Elasticsearch to treat it as **created 8 days ago** with the setting `index.lifecycle.origination_date` (the date ILM uses to compute an index's age). Its name matches `battleship-logs-*`, so the index template gives it the 7-day policy automatically.

```
 make demo-retention       -> battleship-logs-demo-old, "8 days old"
        | about 1 minute (ILM checks every minute)
        v
 phase "delete", step "wait-for-snapshot"
        "Old enough to delete... but it has NO copy. Waiting."   <- archiving protects it
        |
 make archive-logs          -> snapshot taken
        | about 1 minute
        v
 INDEX DELETED                                                     <- retention
        (the copy stays in the archive: make restore-logs brings it back)
```

It proves both subject requirements at once: **retention** (old indices are deleted automatically) and **archiving before deletion** (ILM never deletes without a snapshot).

Create `infra/elasticsearch/retention-demo.sh`:

```bash
#!/usr/bin/env bash
# Retention demo (ELK module, see docs/elk_logging.md, step 4).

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
```

Make it executable:

```bash
chmod +x infra/elasticsearch/retention-demo.sh
```

Add the target to the `Makefile` (and `demo-retention` to `.PHONY`):

```makefile
demo-retention: ## Create an 8-day-old log index to watch the 7-day retention delete it
	@$(COMPOSE_NOENV) exec -T elasticsearch bash /es-scripts/retention-demo.sh
```

**Run it**

The age of the demo index can be followed at any moment in:

- the terminal: `docker compose exec elasticsearch sh -c 'curl -s -u elastic:$ELASTIC_PASSWORD "http://localhost:9200/battleship-logs-demo-old/_ilm/explain?pretty"'`
- Kibana: **Index Management** (type `battleship-logs-demo` in the search, **Reload indices**), open the index > **Index lifecycle** / summary: phase and action.

**Phase 1 - Create the old index**

```bash
make demo-retention
```

Expected:

```
demo-retention: created battleship-logs-demo-old, 8 days old (<date>), with 1 log
demo-retention: within 1 minute ILM moves it to the delete phase and waits for a snapshot
demo-retention: watch it in Kibana: Stack Management > Index Management > battleship-logs-demo-old
```

Right after, `_ilm/explain` shows `"policy" : "battleship-logs-retention"`, `"age" : "8d"` (about 8 days) and `"phase" : "hot"`.

![Demo index created](.img/elk_doc/rt_demo_created.png)

**Phase 2 - ILM wants to delete it, but waits for a copy**

Wait about 1 minute and reload `_ilm/explain`:

| Field | Value | Meaning |
|---|---|---|
| `"phase"` | `"delete"` | Older than 7 days: it must be deleted |
| `"action"` | `"wait_for_snapshot"` | First action of the delete phase |
| `"step"` | `"wait-for-snapshot"` | Waiting for a snapshot of `battleship-logs-daily` taken **after** the index entered this phase |

The index still exists (Index Management lists it): without a copy, nothing is deleted.

![Demo index waiting for a snapshot](.img/elk_doc/rt_demo_waiting.png)

**Phase 3 - Archive it**

```bash
make archive-logs
```

![Make Archive Logs](.img/elk_doc/rt_make_archivelogs.png)

The snapshot now includes `battleship-logs-demo-old` (newest snapshot, *Indices*).



**Phase 4 - The index is deleted**

Wait about 1 minute and reload `_ilm/explain`: it answers `index_not_found_exception`. The index no longer exists:

- Index Management (**Reload indices**): `battleship-logs-demo-old` is not listed.

![Index Management shows OLD](.img/elk_doc/rt_show_index_management_old_list.png)

- Terminal:

  ```bash
  docker compose exec elasticsearch sh -c 'curl -s -u elastic:$ELASTIC_PASSWORD "http://localhost:9200/_cat/indices/battleship-logs-*?v&h=index,docs.count&s=index"'
  ```

  `battleship-logs-demo-old` is not in the list.

![Demo index deleted](.img/elk_doc/rt_demo_deleted.png)

**Bonus: it was archived, so it can come back**

```bash
make restore-logs
```

![Restore logs after demo](.img/elk_doc/rt_restore_logs_after_demo.png)

`battleship-logs-restored-demo-old` appears with its 1 log: the index was deleted by retention, but its copy was kept by archiving.

![Evidence restore working after demo](.img/elk_doc/rt_evidence_restore_working.png

**Summary**

| Phase | `_ilm/explain` | Index exists? |
|---|---|---|
| 1. `make demo-retention` | `phase: hot`, `age: 8d` | Yes |
| 2. About 1 minute later | `phase: delete`, `step: wait-for-snapshot` | **Yes: waiting for a copy** |
| 3. `make archive-logs` | (snapshot taken) | Yes |
| 4. About 1 minute later | `index_not_found_exception` | **No: deleted by retention** |

</details>

<details>
<summary><b>4.9 Troubleshooting</b></summary>

<br>

| Symptom | Likely cause |
|---|---|
| `es-init` fails on `/_snapshot/battleship_logs_archive` with `repository_verification_exception` or `AccessDeniedException` | Elasticsearch cannot write to the snapshot folder: `es-init` must run as root (`user: "0:0"`). `docker compose up -d es-init` |
| `es-init` fails with `path.repo` / `location ... doesn't match any of the locations specified by path.repo` | `path.repo` missing in the `elasticsearch` service: add it and `make up` |
| `make archive-logs`: `service "elasticsearch" is not running` | Start the stack first: `make up` |
| `make archive-logs`: `FAILED to start the snapshot` | `es-init` did not create the SLM policy: `make logs s=es-init` |
| `_ilm/explain` shows `"managed" : false` | The index has no policy: `docker compose up es-init` applies it to existing indices |
| Health still `yellow` | Indices created before step 4 still have 1 replica: `docker compose up es-init` sets 0 on them |
| An index older than 7 days is not deleted | Expected until a snapshot exists: `_ilm/explain` shows `wait_for_snapshot`. Run `make archive-logs` (or wait for 01:30) |
| Demo index stays in `wait-for-snapshot` after `make archive-logs` | The snapshot must be taken **after** the index entered the delete phase. Wait until `_ilm/explain` shows `phase: delete`, then run `make archive-logs` again |
| Demo index stays in `hot` | ILM checks every minute (`poll_interval: 1m`, set by `es-init`). If it was reset, `docker compose up es-init` |
| `make restore-logs`: `No archive found` | There is no `.tar.gz` in `backups/logs/`: run `make archive-logs` first |
| `make restore-logs`: `this is not an archive made by make archive-logs` | The file is not a snapshot archive, or it is incomplete |
| `make restore-logs` fails with `path.repo` / `location ... doesn't match` | `path.repo` must list `/usr/share/elasticsearch/restore` too: `make up` after updating `compose.yml` |
| Logs appear twice in Kibana or the dashboard | Restored copies are counted too. Delete `battleship-logs-restored-*` in **Index Management** |

</details>

<br>

**Result of Step 4:** every log index is managed by a 7-day retention policy that never deletes without a snapshot, snapshots are taken every night, `make archive-logs` saves a `.tar.gz` copy outside Docker, `make restore-logs` brings an archive back into Kibana, and `make demo-retention` shows the whole cycle in a few minutes.

</details>

---

## 4. Subject checklist (IV.7)

| Requirement | Where | Status |
|---|---|---|
| Elasticsearch to store and index logs | `compose.yml` (`elasticsearch`) | Done |
| Logstash to collect and transform logs | `infra/logstash/`, `AsyncLogstashHandler`, `AccessLogMiddleware` | Done |
| Kibana for visualization and dashboards | `kibana`, `kibana-init`, data view `Battleship logs`, Discover, dashboard `Battleship - Logs overview` in `infra/kibana/objects/` | Done |
| Log retention and archiving policies | ILM `battleship-logs-retention` (7 days, waits for a snapshot), SLM `battleship-logs-daily` (nightly snapshots, 30 days), `make archive-logs` (`.tar.gz`). Restore pending | In progress |
| Secure access to all components | Elasticsearch: `xpack.security`, password from `.env`, port only on `127.0.0.1`. Logstash: least-privilege `logstash_internal` user, no published ports. Kibana: login required, connects as `kibana_system`, port only on `127.0.0.1`. HTTPS pending (Nginx) | In progress |

---

## 5. Glossary

| Term | Meaning |
|---|---|
| **Log** | A text line a program writes to record that something happened (a request, an error...) |
| **Index** | A "folder" of documents in Elasticsearch. Here, one index per day: `battleship-logs-YYYY.MM.DD` |
| **Document** | One stored item inside an index. Here, one log line saved as JSON |
| **Node** | One running Elasticsearch server. This project uses one |
| **Cluster** | A group of nodes working together. Here, a cluster of a single node (`single-node`) |
| **Cluster health** | `green`: all fine. `yellow`: all data available, but no replica copies (normal with one node). `red`: some data is missing |
| **Replica** | A backup copy of an index on another node. With one node there is nowhere to put it, hence `yellow` |
| **JVM / heap** | Elasticsearch and Logstash are Java programs; the heap is the memory Java is allowed to use (`-Xms` / `-Xmx`) |
| **`xpack.security`** | Elastic's built-in module for users, passwords and roles |
| **`elastic` user** | Built-in superuser of Elasticsearch. Only used for setup and checks, never by the app |
| **Pipeline** | Logstash's processing chain: `input` (receive) -> `filter` (transform) -> `output` (send) |
| **ILM** | Index Lifecycle Management: Elasticsearch rules that act on indices by age (e.g. delete after 7 days) |
| **Retention** | How long logs are kept before being deleted |
| **Archiving** | Saving a copy of old logs (here, as `.tar.gz`) before they are deleted |
| **`.env`** | File with your passwords and settings, read by Docker Compose. Never committed |
| **`401`** | HTTP status "Unauthorized": the request has no valid user/password |
| **Named volume** | Storage managed by Docker (`es_data`) that survives container restarts |
| **Logger** | The name of the part of the code that wrote a log (`battleship.access`, `django.request`...). Stored in the `logger` field |
| **UDP** | A way to send data over the network without a connection and without waiting for an answer. Fast and never blocks, but a message can be lost |
| **Healthcheck** | A command Docker runs every few seconds to know if a container works. Shown as `(healthy)` in `make ps` |
| **Exit code `0`** | A container that finished without errors (`Exited (0)`), e.g. `es-init` and `kibana-init` |
| **`kibana_system` user** | Built-in user that Kibana uses to talk to Elasticsearch. Cannot log in to the web UI |
| **Data view** | Tells Kibana which indices to read (`battleship-logs-*`) and which field is the time (`@timestamp`) |
| **Discover** | Kibana page to search and read logs one by one |
| **KQL** | Kibana Query Language, the search syntax of Discover: `status_code >= 400`, `tags : "access"` |
| **Dashboard** | A Kibana page with several charts about the logs |
| **Snapshot** | A copy of one or more indices at a point in time, stored in a snapshot repository |
| **Snapshot repository** | The place where snapshots are stored. Here a folder in the `es_snapshots` volume (`battleship_logs_archive`) |
| **SLM** | Snapshot Lifecycle Management: Elasticsearch takes snapshots on a schedule and deletes old ones |
| **Index template** | Settings applied automatically to every new index whose name matches a pattern |
| **Shard** | A piece of an index. Our indices have one shard each |
| **`.tar.gz`** | A folder packed into one file (`tar`) and compressed (`gzip`) |
