*This project has been created as part of the 42 curriculum by acaceres, alcacere, adrlinei, pmendez-.*

# Battleship

## Description

**Battleship** is an online version of the classic naval strategy game, built as a full web application for the 42 `ft_transcendence` project.

Two players place a fleet of ships on a 10x10 grid and take turns firing at the opponent's grid. The first player to sink the whole enemy fleet wins. A match can be played against another person over the network, in real time, or against an AI opponent.

Key features:

- **Accounts:** sign up and log in with email and password (hashed passwords, secure session cookies, CSRF protection).
- **Play against the AI:** three Hunt & Target difficulty levels. Easy uses weighted parity, Medium checks where a ship can fit and follows aligned hits, and Expert scores possible ship placements.
- **Remote 1v1:** create or join a room, confirm fleets, then alternate shots. The browser sends moves over HTTPS and receives match updates over WebSocket.
- **Spectator mode:** watch an active remote match with Fog of War on both boards. The final result and both fleets are available at the same room URL.
- **Ship placement:** click to place each ship, or place the whole fleet automatically.
- **Sign-in options:** Google (OAuth 2.0) and two-step verification with an authenticator app.
- **Languages:** English, Spanish, French, Portuguese and Arabic, with a mirrored right-to-left layout for Arabic.
- **Your data:** download your data or delete your account; Privacy Policy and Terms of Service pages.
- **Reliability:** status page, daily database backups and a restore command.
- **Observability:** metrics and alerts with Prometheus and Grafana; centralized, searchable logs with Elasticsearch, Logstash and Kibana (ELK), with retention and archiving.

## Instructions

### Prerequisites

- Linux or macOS with **Docker Engine** and **Docker Compose v2** (rootless Docker on the 42 machines works; no `sudo` needed).
- `make` and `openssl`.
- About **3 GB of free RAM** for the whole stack (the ELK containers alone use about 1.5 GB) and **5 GB of free disk** for the images.

### Configuration

Non-sensitive configuration lives in `.env` (copied from `.env.example`), while all passwords and keys are generated and managed in **HashiCorp Vault** (see [docs/waf-vault.md](docs/waf-vault.md)).

```bash
cp .env.example .env
```

> **Existing installations:** If you ran the stack before Vault was added, `pg_data`, `es_data`, `grafana_data`, and `nginx_certs` still hold old passwords or root ownership. Run `cp .env.example .env && make fclean && make up` once to re-initialize them with Vault-managed secrets (this deletes existing local data).

Use `make secret s=grafana|prometheus|elastic` to view generated credentials.

### Run

```bash
make up       # builds and starts every container
make urls     # prints the URL of each service
make help     # lists every command
```

Everything is served over HTTPS by Nginx on a single entry point. The certificate is self-signed, so the browser shows a warning the first time: accept it to continue.

| Service | URL |
|---|---|
| Game | https://localhost:8443 |
| Game from another computer (LAN) | `https://<HOST_IP>:8443` (shown by `make lan`) |
| Backend API (health) | https://localhost:8443/api/health/ |
| Grafana | https://localhost:8443/grafana/ |
| Kibana | https://localhost:8443/kibana/ |
| Prometheus (login: `PROMETHEUS_USER` / `PROMETHEUS_PASSWORD`) | https://localhost:8443/prometheus/targets |

More details in [docs/nginx.md](docs/nginx.md).

Other useful commands: `make down` (stop, data is kept), `make logs s=<service>`, `make ps`, `make fclean` (stop and **delete all data**). The full guide is in [docs/makefile.md](docs/makefile.md).

### Play or watch a match

- **Solo:** choose an AI difficulty, place ships manually or with **Randomize Fleet (Auto-Place)**, then confirm the fleet. Each shot and the AI's reply are resolved together by the server.
- **Remote:** create a room and share its ID with a second signed-in player. The host can cancel before anyone joins. Once both fleets are confirmed, the host fires first. Either player can forfeit after joining.
- **Reconnect:** a recorded disconnect pauses play and starts a 60-second grace period. The opponent can claim a win after the grace period if the player is still offline. A separate remote match deadline starts when Player 2 joins and cancels an unfinished match without awarding a winner.
- **Watch:** sign in with a third account and select an active room under **Watch a live match**. Spectators see shots, sunk ships, and disconnect messages. They can revisit the final board by opening the same room URL. Solo matches are private.

See the [game development guide](docs/game-development.md) for the LAN test, AI benchmarks, and integration tests.

## Team Information

| Login | Role(s) | Responsibilities |
|---|---|---|
| **acaceres** | Technical Lead / Architect, Developer | Initial project structure and technical stack decisions; reviews and merges the Pull Requests; frontend (React app, shared components, API client, authentication UI); initial backend setup (accounts, health check) |
| **alcacere** | Developer | Backend: real-time layer (WebSockets with Django Channels, player presence in Redis, reconnection and timeouts), integration between the game and the real-time layer, backend tests |
| **adrlinei** | Product Owner, Developer | Game rules and engine, AI difficulty design and benchmarking, solo and remote match API and UI, reconnect and timeout controls, spectator mode, and gameplay tests |
| **pmendez-** | Project Manager / Scrum Master, Developer | Team tooling and documentation; DevOps: single-command stack (`Makefile`, Docker Compose), monitoring (Prometheus, Grafana) and log management (ELK) |

## Project Management

- **Communication:** [Zulip](https://zulip.com/), the team chat. A GitHub bot posts every push and Pull Request to a dedicated channel, so everyone sees what the others are working on.
- **Work organization:** the project is split by area (frontend, backend, game and AI, DevOps), each with an owner. Larger areas are broken down into smaller tasks.
- **Git workflow:**
  - One branch per feature (`feat/<area>-<topic>`, e.g. `feat/backend-websocket`, `feat/configuring_elk`).
  - Changes reach `main` only through **Pull Requests**, reviewed and merged by another member (mostly the Technical Lead).
  - Commit messages follow the *Conventional Commits* style (`feat:`, `fix:`, `docs:`, `chore:`) and explain what changed and why.
- **Documentation:** each module is documented in [`docs/`](docs/) with a step-by-step setup guide, how to verify it and screenshots.
- **Meetings:** no fixed schedule. The team coordinated continuously on Zulip and met whenever a decision or a problem needed it.
- **Task tracking:** no board or issue tracker. Work was divided by area, each with an owner, and followed through branches and Pull Requests.

## Technical Stack

| Layer | Technology | Why |
|---|---|---|
| **Frontend** | React 19 + TypeScript + Vite | Component-based UI, static typing, fast dev server with hot reload |
| | Tailwind CSS 4 | Consistent, responsive styling without writing custom CSS for every component |
| | React Router | Client-side navigation between pages |
| **Backend** | Python + Django 5 | Mature framework: authentication, ORM, migrations, security (CSRF, password hashing) built in |
| | Django Ninja | Typed REST API with automatic validation (Pydantic) and OpenAPI docs |
| | Django Channels + Daphne | WebSockets in the same application for real-time match updates |
| **Database** | PostgreSQL 16 | Relational database with transactions and row locking, used to keep matches consistent when two players act at the same time |
| **Cache / messaging** | Redis 7 | Channel layer for WebSockets and short-lived player presence |
| **Monitoring** | Prometheus + Grafana | Metrics from Django, PostgreSQL and Redis, alert rules and dashboards |
| **Logs** | Elasticsearch + Logstash + Kibana 8.17 | Centralized, searchable logs with a dashboard, 7-day retention and archiving |
| **Deployment** | Docker Compose + `make` | The whole stack starts with one command |

Known limitations:

| Browser | Status |
|---|---|
| Google Chrome | Tested |
| Mozilla Firefox | Tested |
| Safari | Tested (the certificate must be trusted first, see below) |

- **Self-signed certificate:** every browser shows a warning the first time. Safari accepts the page but rejects the WebSocket (`wss://`) until the certificate is marked as trusted in the macOS Keychain, so real-time updates do not work before that.
- **Form validation bubbles** (for example "Fill in this field") are drawn by the browser and follow the browser language, not the language selected in the app.
- **Server errors:** if a service is down, the browser logs the failed request (502/503) in its console.

## Database Schema

```mermaid
erDiagram
    USER ||--o{ MATCH : "plays as player1"
    USER |o--o{ MATCH : "plays as player2"
    MATCH ||--o{ SHOT : "has"

    USER {
        int id PK
        string username UK
        string email UK
        string password "hashed"
        string google_sub UK "null without Google sign-in"
        string totp_secret "empty when 2FA is off"
        bigint totp_last_step "prevents reusing a code"
        json recovery_codes "SHA-256 hashes"
    }
    MATCH {
        int id PK
        int player1_id FK
        int player2_id FK "null when vs AI or waiting"
        bool is_vs_ai
        string status "WAITING_FOR_OPPONENT, PLACING_SHIPS, IN_PROGRESS, FINISHED, CANCELLED"
        string winner "PLAYER_1, PLAYER_2, AI"
        string difficulty
        int board_size
        json fleet_spec
        json player_fleet
        json player2_fleet
        json ai_fleet
        int turn_number
        int version "incremented on every change"
        string finish_reason
        datetime started_at "remote deadline starts when Player 2 joins"
        datetime player1_disconnected_at
        datetime player2_disconnected_at
    }
    SHOT {
        int id PK
        int match_id FK
        string shooter "PLAYER_1, PLAYER_2, AI"
        int turn_number
        int shot_index "position within the turn"
        bool is_line_shot
        bool is_cross_shot
        bool is_big_boom_shot
        int row
        int col
        string result "MISS, HIT or SUNK"
        string sunk_ship_type
        json sunk_cells
    }
```

| Table | Purpose | Key rules |
|---|---|---|
| `User` | Accounts (Django user model) | Email is unique; passwords are stored hashed |
| `Match` | One game: players, status, fleets, turn | A solo match has no `player2`. Remote matches record `started_at` on join. The match version advances with state updates so clients can refresh. |
| `Shot` | Every cell fired at in a match | Unique per `(match, shooter, row, col)` and per `(match, turn_number, shot_index)`. A special shot can store several cells in one turn. |

## Features List

| Feature | Description | Implemented by |
|---|---|---|
| Sign up, log in, log out | Email and password accounts, session cookies, CSRF | acaceres |
| Health check | `GET /api/health/` checks the database and Redis | acaceres |
| Frontend base | React app, shared UI components, API client, authentication session | acaceres |
| Game engine | Board, fleet, placement validation, shots, sinking, win detection | adrlinei |
| AI opponent | Three difficulty levels | adrlinei |
| Auto-place | Places the whole fleet randomly and validly | adrlinei |
| Game UI | Dynamic two-board view, manual placement, Auto-Place, turn feedback and match results | adrlinei |
| Remote matches | Create, join and play a match between two players | adrlinei, alcacere |
| Real-time updates | WebSocket per match pushing updates to players and spectators | alcacere |
| Presence and reconnection | Redis presence, 60-second grace period, browser countdown and timeout claim | alcacere, adrlinei |
| Remote match deadline | Cancels overdue remote matches without a winner | alcacere |
| Spectator mode | Live lobby list, read-only view with double Fog of War, disconnect messages and final boards | adrlinei |
| Single-command stack | `Makefile` with checks, guided commands and documentation | pmendez- |
| Monitoring | Prometheus metrics, alert rules, 6 Grafana dashboards | pmendez- |
| Log management | ELK with non-blocking log shipping, Kibana dashboard, retention and archiving | pmendez- |
| Game interface | Lobby, ship placement, boards and match screens | acaceres, alcacere, adrlinei, pmendez- |
| Status page | `/status` shows the state of the API, PostgreSQL and Redis | acaceres |
| Database backups | Daily `pg_dump`, rotation and restore command | pmendez- |
| Privacy Policy and Terms of Service | Pages linked from the footer, translated | pmendez- |
| Languages and RTL | Five languages and a mirrored layout for Arabic | pmendez- |
| GDPR | Download your data, delete your account, confirmation emails | pmendez- |
| Google sign-in | OAuth 2.0 | pmendez- |
| Two-step verification | TOTP codes and single-use recovery codes | pmendez- |

## Modules

**23 points** (14 required + 9 of margin): **7 Major** (2 points each) and **9 Minor** (1 point each) modules.

| # | Module | Type | Points | Owner(s) | Status |
|---|---|---|---|---|---|
| 1 | DevOps: Monitoring system with Prometheus and Grafana | Major | 2 | pmendez- | Done |
| 2 | DevOps: Infrastructure for log management using ELK | Major | 2 | pmendez- | Done |
| 3 | Web: Frontend (React) and backend (Django) frameworks | Major | 2 | acaceres, alcacere | Done |
| 4 | Gaming: Complete web-based game (Battleship) | Major | 2 | adrlinei, acaceres | Done |
| 5 | Gaming: Remote players | Major | 2 | alcacere, adrlinei | Done |
| 6 | AI: AI opponent | Major | 2 | adrlinei | Done |
| 7 | DevOps: Health check, status page, automated backups and disaster recovery | Minor | 1 | pmendez-, acaceres | Done |
| 8 | Web: ORM for the database (Django ORM) | Minor | 1 | alcacere, adrlinei | Done |
| 9 | Accessibility: Support for additional browsers | Minor | 1 | pmendez- | Done |
| 10 | Gaming: Spectator mode | Minor | 1 | adrlinei | Done |
| 11 | Accessibility: Support for multiple languages (English, Spanish, French, Portuguese, Arabic) | Minor | 1 | pmendez- | Done |
| 12 | Accessibility: Right-to-left (RTL) language support (Arabic) | Minor | 1 | pmendez- | Done |
| 13 | Data and Analytics: GDPR compliance features | Minor | 1 | pmendez- | Done |
| 14 | User Management: Remote authentication with OAuth 2.0 (Google) | Minor | 1 | pmendez- | Done |
| 15 | User Management: Two-factor authentication (2FA) with an authenticator app | Minor | 1 | pmendez- | Done |
| 16 | Cybersecurity: Implement WAF/ModSecurity (hardened) + HashiCorp Vault for secrets | Major | 2 | alcacere | Done |
| | **Total** | | **23** | | |

**Points by subject category**

| Category | Modules | Points |
|---|---|---|
| Web | 3, 8 | 3 |
| Accessibility and Internationalization | 9, 11, 12 | 3 |
| User Management | 14, 15 | 2 |
| Artificial Intelligence | 6 | 2 |
| Gaming | 4, 5, 10 | 5 |
| DevOps | 1, 2, 7 | 5 |
| Data and Analytics | 13 | 1 |
| Cybersecurity | 16 | 2 |
| **Total** | **16 modules** | **23** |

**Why these modules**

- **Monitoring and ELK (Major):** a real-time game must be observable. Metrics answer *"is it up, how fast, how many errors"*; logs answer *"what exactly happened"*. Both run as separate containers and never block the game.
- **Frameworks (Major):** React and Django are mature and well documented, and Django brings security features (authentication, CSRF, password hashing) the project needs.
- **Web game, remote players, AI (Major):** together they make Battleship playable both against a person on another machine and alone against the computer.
- **Health check and backups (Minor):** recovery from failures, complementing monitoring.
- **ORM (Minor):** all database access goes through the Django ORM, with migrations and no raw SQL.
- **Additional browsers and spectator mode (Minor):** small extensions of existing work that add value with low risk.
- **Multiple languages (Minor):** frontend-only, with no new dependencies.
- **GDPR compliance (Minor):** users can see and download their data and delete their account; it also backs up what the Privacy Policy promises.
- **Remote authentication with Google (Minor):** sign in without creating a password, on top of the existing session login; no new dependencies.
- **Two-factor authentication (Minor):** a 6-digit code from Google Authenticator (or any TOTP app) on top of the password or Google, with single-use recovery codes; the codes are computed with the Python standard library, only the QR code uses a small library.
- **Right-to-left languages (Minor):** builds on the languages module: Arabic with the whole layout mirrored, at almost no extra cost because the interface only uses direction-neutral styles.
- **WAF / ModSecurity + HashiCorp Vault (Major):** protects the single HTTPS entry point with OWASP CRS v4 blocking rules and removes all plaintext passwords from `.env`, `compose.yml`, and `docker inspect` by delivering secrets from Vault into isolated in-memory `tmpfs` mounts.

### How each module was implemented

**1. Monitoring (Prometheus and Grafana).** Prometheus scrapes four targets every 15 seconds: itself, Django (`django-prometheus` plus our own game and WebSocket metrics), PostgreSQL and Redis (through exporters). Alert rules in `infra/prometheus/alert.rules.yml` cover backend, database and Redis down, 5xx rate, p95 latency and database connections. Grafana dashboards and the data source are provisioned from files. Grafana requires login (no anonymous access or sign-up) and Prometheus is protected with a password in Nginx.

**2. Log management (ELK).** A custom Django log handler puts records in a queue and a background thread sends them as JSON over UDP to Logstash, so logging never blocks a request. Logstash types the fields and writes one Elasticsearch index per day. A one-shot `es-init` container creates least-privilege users, a daily snapshot policy and a retention policy that deletes indices older than 7 days only after they are archived. `make archive-logs` packs the snapshots into a `.tar.gz`. Kibana requires login.

**3. Frontend and backend frameworks.** The frontend is a React and TypeScript single-page app built with Vite and styled with Tailwind CSS. The backend is Django with Django Ninja for the typed REST API and Django Channels for WebSockets. Nginx serves both over HTTPS on a single origin.

**4. Web-based game.** The rules run on the server (`backend/apps/game`): fleet placement is validated, every shot is checked for turn, bounds and repetition, and hits, sinking and victory are computed there. Board size and fleet are defined in `game_settings.py`. The client only draws the state it receives and never gets the position of unsunk enemy ships. Ships can be placed by clicking or automatically.

**5. Remote players.** One player creates a room and another joins it. Actions go through REST inside database transactions with row locking; a WebSocket per match (`/ws/matches/<id>/`) only notifies that the state changed. Presence is kept in Redis with expiring heartbeats. A disconnected player has 60 seconds to reconnect before the opponent can claim the win.

**6. AI opponent.** A hunt-and-target algorithm (`engine.py`) that only sees the results of its own shots, never the hidden fleet. After a hit it targets neighbouring cells and follows the line. There are three levels: *easy* and *medium* take a random shot 20% of the time while searching, to play less perfectly; *expert* scores each cell by how many remaining ships could occupy it.

**7. Health check, status page and backups.** `/api/health/` checks PostgreSQL and Redis and answers 503 if either fails; the `/status` page shows the result. A `db-backup` container runs `pg_dump` every day and keeps the newest 7. `make restore` saves the current database first and restores in a single transaction.

**8. ORM.** Models and migrations with the Django ORM on PostgreSQL. The application code uses no raw SQL; concurrency is handled with `transaction.atomic()`, `select_for_update()` and unique constraints on shots.

**9. Additional browsers.** Besides Chrome, the application was tested on Firefox and Safari. It relies on standard web APIs; the limitations found are listed under *Known limitations*.

**10. Spectator mode.** Logged-in users can list live remote matches and watch one on the same game page and WebSocket. The server sends spectators a read-only view in which unsunk ships of both players are hidden.

**11. Multiple languages.** A small in-house i18n layer with one dictionary per language (English, Spanish, French, Portuguese, Arabic), a language selector and the choice saved in the browser.

**12. Right-to-left support.** Choosing Arabic sets `dir="rtl"` on the document, which mirrors the layout. Content that must stay left-to-right, such as email addresses and usernames, is marked explicitly.

**13. GDPR.** From the account page users can see their data, download it as JSON and delete their account after confirming (with their password, if the account has one). Deletion is blocked while a remote match with an opponent is unfinished. Download and deletion send a confirmation email.

**14. OAuth 2.0 (Google).** Authorization code flow with PKCE, `state` and `nonce`, implemented in the backend. A verified Google email that matches an existing account is linked to it; otherwise a new account without password is created.

**15. Two-factor authentication.** TOTP (RFC 6238) computed with the Python standard library. The user scans a QR code, confirms with a code and receives single-use recovery codes, stored hashed. Each time-based code is accepted only once, and the second step also applies to Google sign-in.

**Module documentation** (index: [docs/README.md](docs/README.md))

- Game development (local setup, solo play, remote matches, tests): [docs/game-development.md](docs/game-development.md)
- Monitoring: [docs/monitoring.md](docs/monitoring.md)
- Log management (ELK): [docs/elk_logging.md](docs/elk_logging.md)
- Database backups and restore: [docs/backups.md](docs/backups.md)
- Makefile and running the project: [docs/makefile.md](docs/makefile.md)
- Nginx and HTTPS (single entry point): [docs/nginx.md](docs/nginx.md)
- Cybersecurity (WAF / ModSecurity + HashiCorp Vault): [docs/waf-vault.md](docs/waf-vault.md)
- Multiple languages (i18n): [docs/i18n.md](docs/i18n.md)
- GDPR (see, download and delete your data): [docs/gdpr.md](docs/gdpr.md)
- Sign in with Google (OAuth 2.0): [docs/google_auth.md](docs/google_auth.md)
- Two-step verification (2FA): [docs/two_factor_auth.md](docs/two_factor_auth.md)

## Individual Contributions

### pmendez-

- **Monitoring (Prometheus + Grafana):** `/metrics` endpoint in Django with `django-prometheus`; `postgres-exporter` and `redis-exporter`; Prometheus scrape configuration and 6 alert rules (backend, database and Redis down, 5xx rate, p95 latency, database connections); 6 Grafana dashboards provisioned from files (an overview home page and 5 detail dashboards); secured access (login only, no sign-up, hardened settings, ports bound to localhost).
- **Log management (ELK):** Elasticsearch with security enabled, tuned for rootless Docker without `sudo`; non-blocking JSON log shipping from Django over UDP and an access log middleware; Logstash pipeline with a least-privilege user; Kibana with a data view and a dashboard imported automatically from Git; 7-day retention (ILM) that waits for a snapshot before deleting, nightly snapshots (SLM), and `make archive-logs`, `make restore-logs` and `make demo-retention`.
- **Tooling:** `Makefile` (single-command start, password checks, service URLs, commands that work even with missing passwords) and the documentation in `docs/`.
- **Challenges:**
  - Elasticsearch images timed out from the 42 network: switched to the official Docker Hub images.
  - Since Python 3.12, Django's logging setup builds `QueueHandler` subclasses in a special way, which silently broke log shipping: the handler was rewritten as a plain `logging.Handler` with its own queue.
  - Kibana panels kept an old search query and showed wrong numbers: fixed in the exported dashboard and documented.
  - A secret scanner flagged a database URL in `compose.yml` as a password: credentials are now passed as separate variables.

### acaceres

- **Project foundation:** initial repository structure; backend base configuration; first Docker setup with PostgreSQL and Redis, including a backend startup that retries the database migrations until PostgreSQL is ready.
- **Accounts and security (backend):** sign up, log in and log out API with Django Ninja schemas; case-insensitive unique email constraint and email normalization; first health check endpoint, later extended with Redis.
- **Frontend foundation:** React + Vite + TypeScript development environment with ESLint, Prettier and EditorConfig; Tailwind color palette; shared UI components.
- **Frontend API client and authentication:** a generic, typed `apiFetch` client (JSON headers, same-origin credentials for the session cookie), an `ApiError` class and helpers to turn Django Ninja and custom server errors into readable messages, typed auth services.
- **Technical leadership:** owner of the repository, set up the GitHub bot notifications for Zulip, reviewed and merged most of the Pull Requests, kept dependencies secure.
- **Challenges:**
  - The backend container started before PostgreSQL was ready: solved with a retry loop around the migrations at startup.
  - Duplicate accounts differing only in letter case: solved with a case-insensitive unique constraint and email normalization.
  - Logout answers without a body, which broke JSON parsing in the client: the client now handles empty responses explicitly.

### alcacere

- **Real-time layer (Django Channels):** ASGI configuration with Daphne, a Redis channel layer, a single WebSocket route per match and a `MatchConsumer` that authenticates the session, authorizes the user (player or spectator), joins the match group and forwards `match_updated` events to every connected client. State changes stay in the REST API; the socket only notifies.
- **Security of the WebSocket:** session authentication and origin validation against cross-site WebSocket hijacking; protocol hardening with a token-bucket rate limit, maximum message size, rejection of binary frames, malformed JSON and unknown message types (e.g. a client trying to fire a shot over the socket); close codes that explain why a connection was closed. Added the missing authentication class on the REST endpoints so CSRF validation always applies.
- **Presence and reconnection:** player presence in Redis with TTL heartbeats (sorted sets, one member per open tab, automatic expiry if a computer crashes); a 60-second reconnection grace period stored in PostgreSQL; timeout claims that lock the match row (`select_for_update`) so parallel requests cannot cause race conditions; machine-readable error codes for the frontend.
- **Game integration:** connected the real-time layer with the game models, added match cancellation for the host of a waiting room, and kept migrations in sync with the models.
- **Testing:** pytest and pytest-asyncio suite for the consumer, presence, timeouts, authorization and the REST API (isolated test settings with SQLite and a fake Redis), plus a `ws_scenario.py` script that simulates a full match with several connections and failure cases.
- **Challenges:**
  - On a page reload, the old socket closed just after the new one connected and marked the player as disconnected: fixed by re-checking presence in Redis under the row lock and touching presence before marking the reconnection.
  - A stale disconnect timestamp could make a player lose by timeout although they were online: fixed by resetting it when the opponent is online.
  - A frozen Redis could block the server indefinitely: fixed with explicit socket timeouts on the Redis client.

### adrlinei

- **Game engine and database:** implemented fleet validation, Auto-Place, shot resolution, sinking and victory detection. Board size and fleet rules are centralized and sent to the browser. Added Django models and migrations for persistent matches and shots, turn validation, and database constraints against duplicate shots.
- **AI opponent:** designed and tuned three Hunt & Target levels using public shot history. Ran a seeded 200-fleet benchmark that averaged 61.9 shots for Easy, 51.7 for Medium, and 46.8 for Expert, and built a head-to-head comparison that swaps which difficulty fires first.
- **Solo and remote play:** built the solo API and playable game screen, then extended them with waiting rooms, fleet confirmation, alternating turns and a saved result. Integrated the shared realtime layer for browser updates, reconnect countdowns and timeout claims.
- **Spectator mode:** added discovery from the lobby and a read-only board view. The server filters both fleets during play, while spectators see shots, sunk ships, disconnect notices and the final result.
- **Testing and troubleshooting:** added integration coverage for stale and out-of-turn shots, atomic solo turns, the remote match lifecycle, reconnects and spectator permissions. Tested browser gameplay on the LAN and documented migrations, startup and connection errors.

## Resources

**Documentation**

- Django: https://docs.djangoproject.com/
- Django Ninja: https://django-ninja.dev/
- Django Channels: https://channels.readthedocs.io/
- React: https://react.dev/
- Vite: https://vite.dev/
- Tailwind CSS: https://tailwindcss.com/docs
- PostgreSQL: https://www.postgresql.org/docs/
- Redis: https://redis.io/docs/
- Prometheus: https://prometheus.io/docs/
- Grafana: https://grafana.com/docs/
- Elasticsearch, Logstash and Kibana: https://www.elastic.co/guide/
- Docker Compose: https://docs.docker.com/compose/

**Use of AI**

AI assistants were used as a support tool during development, mainly to explain concepts and technologies new to the team, to propose first drafts of configuration and documentation, and to help find the cause of errors.

The team kept control of every change:

- Architecture, technology and scope decisions were made by the team.
- Every AI suggestion was read, adapted to the project and tested before being committed; many were rejected or corrected along the way.
- Each feature was verified by hand (the module guides in `docs/` include the commands and screenshots of those checks).
- Every member can explain the code of their own area.

Per member:

| Member | How AI was used |
|---|---|
| **pmendez-** | To understand the DevOps tools (Prometheus, Grafana, Elasticsearch, Logstash, Kibana), to draft configuration files, scripts and documentation, and to debug problems found while testing. Every step was run, checked and documented with screenshots before moving on; issues such as log shipping not reaching Logstash, wrong Kibana panel queries or slow image downloads were found during that testing and then fixed. |
| **acaceres** | Used for general guidance on the frameworks and research |
| **alcacere** | Used AI assistants as a support tool in the ways described above, mainly to understand concepts of the real-time and backend area and to help find the cause of errors. Every suggestion was read, adapted and tested before being committed, and the results were checked with the backend test suite and the `ws_scenario.py` script. |
| **adrlinei** | Used Codex to draft and review game engine, match API, React and test changes, explain Django migrations, and diagnose startup and LAN issues. Checked the results with seeded AI benchmarks, Django tests, and browser playthroughs for solo play, remote play, reconnects and spectators. |

