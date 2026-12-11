# Makefile Guide

Everything you need to run the project is a `make` command. Run them from the repository root.

## The 3 commands you will use every day

| I want to... | Command |
|---|---|
| Start the project | `make up` |
| See if everything is running | `make ps` |
| Stop the project | `make down` |

Forgot a command? Just type `make`:

![make help](.img/makefile_doc/make_help.png)

---

## I want to...

### Start the project for the first time

Create your config file, then fill in the values and change some of the values (like 'djanjo secret')

```bash
cp .env.example .env
openssl rand -hex 32
```

And execute the up of the infraestructure

```bash
make up
```

When it finishes, it prints the address of every service:

![make up](.img/makefile_doc/make_up_output.png)

### Check that everything is running

```bash
make ps
```

All services should say `running` (`db` and `redis` also say `healthy`):

![make ps](.img/makefile_doc/make_ps_output.png)

### See what a service is doing (logs)

```bash
make logs s=backend
```

Press `Ctrl+C` to exit.

![make logs](.img/makefile_doc/make_logs_backend.png)

Service names: `db`, `redis`, `backend`, `nginx`, `postgres-exporter`, `redis-exporter`, `prometheus`, `grafana`, `elasticsearch`, `logstash`, `kibana`, and the one-shot `es-init` and `kibana-init` (see [elk_logging.md](elk_logging.md)).

In case you want to see all the logs, you would execute the following:

```bash
make logs
```

### See the URLs again

```bash
make urls
```

![Make Urls](.img/makefile_doc/make_urls.png)

### Stop the project

```bash
make down
```

Your data (users, matches, metrics) is **kept**.

![make down](.img/makefile_doc/make_down.png)

### Apply a change I just made

| I changed... | Run |
|---|---|
| Python code in `backend/` | Nothing, it reloads by itself |
| A Django model | `make makemigrations` then `make migrate` |
| A dependency in `backend/pyproject.toml` | `make up` |
| `compose.yml` or `.env` | `make up` |
| React code in `frontend/` | `make up` (the app is built into the Nginx image) |
| The Nginx config (`infra/nginx/`) | `make up` |
| A Prometheus config file (`infra/prometheus/`) | `make restart s=prometheus` |
| A Grafana dashboard (`infra/grafana/dashboards/`) | Nothing, Grafana reloads it in 10 s |
| A Grafana provisioning file (`infra/grafana/provisioning/`) | `make restart s=grafana` |

When in doubt: `make up`.

### Use the Django tools

The project must be running (`make up`) first.

| I want to... | Command |
|---|---|
| Create migrations after changing a model | `make makemigrations` |
| Apply migrations | `make migrate` |
| Open a Django shell | `make shell` |

### Restart something

```bash
make restart s=backend
```

![Restart One service](.img/makefile_doc/restart_one_service.png)

Restart all the services

```bash
make restart
```

![Make restart](.img/makefile_doc/make_restart.png)

Rebuilds the images (Stop and start)

```bash
make re
```


### Play from another computer (LAN)

`make up` detects the LAN IP of this computer (`HOST_IP`) and uses it for the HTTPS certificate and Django. The other computer opens the address shown by `make lan`, for example `https://192.168.1.42:8443`.

If the detected IP is wrong (several network cards, VPN), set it by hand:

```bash
make up HOST_IP=192.168.1.42
```

`make help` shows the detected IP. If you change network (another Wi-Fi, another campus computer), run `make up` again: `make restart` keeps the IP of the last `make up`. See [nginx.md](nginx.md).

### Start completely from zero

```bash
make fclean
make up
```

> **Warning:** `make fclean` **deletes all data**: database (users, matches), metrics history and Grafana data. Only use it if you really want to lose everything.

---

## Something went wrong

### `.env not found`

Try running the infraestructure creation without .env file being created.

```bash
make up
```

![.env not found](.img/makefile_doc/error_env_missing.png)

You have no config file yet.

```bash
cp .env.example .env
```

Then fill in the values and run `make up` again.

![Make up after .env creation](.img/makefile_doc/make_retry_after_env_creation.png)

### `required variable X is missing a value`

Your `.env` is missing a variable. Open `.env.example`, copy the missing line into your `.env`, and run `make up` again.

![missing variable](.img/makefile_doc/error_variable_missing.png)

### `Missing or weak <PASSWORD> in .env`

`make up` and `make build` refuse to start when a password in `.env` is empty, `admin` or `change_me` (checked passwords: `GRAFANA_ADMIN_PASSWORD`, `PROMETHEUS_PASSWORD`, `ELASTIC_PASSWORD`, `LOGSTASH_PASSWORD`, `KIBANA_SYSTEM_PASSWORD`). Generate one with `openssl rand -hex 16`, put it in `.env` and run `make up` again.

![Check Kibana password](.img/makefile_doc/check_env_variable.png)

| Command | Needs every password in `.env`? |
|---|---|
| `make up`, `make build`, `make re` | **Yes**: they create containers |
| `make down`, `make clean`, `make fclean` | No |
| `make ps`, `make logs`, `make restart` | No |
| `make help`, `make urls`, `make lan` | No |
| `make migrate`, `make makemigrations`, `make shell` | No |
| `make archive-logs`, `make restore-logs`, `make demo-retention` | No |
| `make backup`, `make show-backups`, `make restore` | No |

How:
Docker Compose checks every `${VAR:?}` in `compose.yml` even just to stop. 
The `Makefile` passes placeholder values (`COMPOSE_NOENV`) to the commands that do not create containers; running containers keep the real passwords they were created with.

To check it: put a `#` in front of one password in `.env`, run `make down` (it works) and `make up` (it stops with `Missing or weak ...`). Then remove the `#` and run `make up`.

### `uv not installed locally, using the ... image`

Not an error. The project still works; it is just a bit slower the first time.

### `service "backend" is not running`

The project is stopped. Run `make up` first.

---

## All commands

| Command | What it does | Deletes data? |
|---|---|---|
| `make` / `make help` | Lists all commands | No |
| `make up [HOST_IP=...]` | Builds and starts everything (detects the LAN IP, or uses the one given) | No |
| `make build` | Builds the images without starting them | No |
| `make down` | Stops everything | No |
| `make restart [s=...]` | Restarts everything, or one service (keeps the LAN IP of the last `up`) | No |
| `make re` | `down` + `up` | No |
| `make ps` | Shows the status of each container | No |
| `make logs [s=...]` | Shows live logs | No |
| `make urls` | Shows the URL of each service | No |
| `make lan` | Shows the address another computer on the network uses to play | No |
| `make archive-logs` | Saves a copy of the ELK logs in `backups/logs/*.tar.gz` (see [elk_logging.md](elk_logging.md)) | No |
| `make restore-logs [f=...]` | Restores an archive as `battleship-logs-restored-*` (default: latest archive) | No |
| `make demo-retention` | Creates an 8-day-old log index to watch the 7-day retention delete it | No |
| `make backup` | Saves a copy of the database in `backups/postgres/` now (it is also done every day; see [backups.md](backups.md)) | No |
| `make show-backups` | Lists the database backups, newest first | No |
| `make restore [f=...]` | Replaces the database with a backup (default: latest); asks for confirmation and saves the current one first | **Replaces** the database |
| `make lock` | Updates `backend/uv.lock` (`up` already does it) | No |
| `make migrate` | Applies database migrations | No |
| `make makemigrations` | Creates migrations from model changes | No |
| `make shell` | Opens a Django shell | No |
| `make clean` | Stops everything and removes leftover containers | No |
| `make fclean` | Stops everything and **deletes all data and images** | **Yes** |

---

## How it works (for the curious)

<details>
<summary>What <code>make up</code> does, step by step</summary>

```
make up
  |
  +-- 0. Detect the LAN IP (HOST_IP)    macOS: ipconfig getifaddr en0
  |                                      Linux: hostname -I
  |
  +-- 1. Is there a .env file?          No -> stop with a message
  |
  +-- 2. uv lock                         Keep backend/uv.lock in sync with pyproject.toml
  |                                      (uses local uv, or a uv Docker image if not installed)
  |
  +-- 3. docker compose up -d --build    Rebuild what changed, recreate only
  |                                      the containers whose config changed
  |
  +-- 4. Print the URLs
```

</details>

<details>
<summary>Why <code>uv lock</code> runs before every build</summary>

The backend `Dockerfile` installs dependencies with `uv sync --locked`, which **fails** if `uv.lock` does not match `pyproject.toml`. Running `uv lock` first keeps them in sync, so adding a dependency is just: add it to `pyproject.toml`, run `make up`.

</details>

<details>
<summary>Why <code>make restart</code> does not apply changes to <code>compose.yml</code></summary>

`restart` only restarts containers with the configuration they were created with. `make up` compares each container with `compose.yml` and recreates the ones that changed. That is why changes to `compose.yml` or `.env` need `make up`.

</details>

<details>
<summary>Adding a new command to the Makefile</summary>

Any target written as `name: ## description` appears automatically in `make help`. Targets without `##` (like `check-env`) stay hidden. Add new commands to `.PHONY` so `make` always runs them.

</details>
