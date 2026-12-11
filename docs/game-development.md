# Battleship development guide

## Start the local stack

Run the commands in this guide from the repository root, where `compose.yml` lives. For a fresh checkout, copy `.env.example` to `.env`. Replace the Django secret placeholder and set a local Grafana username and password. In an existing checkout, add any missing variables to the existing `.env` and keep the PostgreSQL credentials that were used to initialize the database.

The monitoring update made `GRAFANA_ADMIN_USER` and `GRAFANA_ADMIN_PASSWORD` required by Compose. It also added `django-prometheus` to the backend image, so rebuild after merging that update.

```bash
docker compose up --build -d
docker compose ps
```

| Service | URL |
| --- | --- |
| Browser app | `https://localhost:8443` |
| Django health endpoint | `https://localhost:8443/api/health/` |
| Grafana | `https://localhost:8443/grafana/` |
| Prometheus targets | `https://localhost:8443/prometheus/targets` (login from `.env`) |

Open the browser app at `https://localhost:8443` and accept the self-signed certificate warning. Nginx serves the React build and forwards `/api/` and WebSocket upgrades under `/ws/` to the Django backend over the Compose network, so the browser uses the same origin for both. Frontend changes need a rebuild: `make up` (or `docker compose up -d --build nginx`). See [Nginx and HTTPS](./nginx.md). See [Makefile commands](./makefile.md) and [monitoring setup](./monitoring.md) for the rest of the stack.

## Match presets

The lobby has separate preset pickers for solo matches and remote rooms. A guest inherits the host's choice. Each match saves its board size and fleet, and Classic is the default.

| Preset | Board | Straight ship lengths |
| --- | --- | --- |
| Small | 8×8 | 4, 3, 2, 2 |
| Classic | 10×10 | 5, 4, 3, 3, 2 |
| Big | 12×12 | 6, 5, 4, 3, 3, 2, 2 |
| D-Day | 15×15 | 7, 6, 5, 4, 4, 3, 3, 3, 2, 2 |

During D-Day combat on a narrow screen, both boards stack with the opponent's board first. Use **Put your fleet on top** to swap their order. Wider screens show both boards side by side. Each combat board shows the number of ships still afloat.

Big and D-Day matches give each side one **Line Shot**, one **Cross Shot**, and one **Big Boom** in solo and remote play. Line Shot covers four cells horizontally or vertically, with one cell before the aim cell and two after it. Cross Shot covers the aim cell and its four orthogonal neighbors. Big Boom covers a 3×3 square centered on the aim cell. Hover for a dashed preview or click to keep the aim highlighted until you confirm. The full shape must fit inside the board and include at least one unshot cell. A confirmed attack skips previously fired cells, spends its charge, and takes one turn.

At every difficulty, the AI looks for a Line Shot through an active hit with at least two unshot cells. It then considers a Cross Shot or Big Boom centered on an active hit, with at least three or five unshot cells respectively. The player's attack and the AI's reply commit together.

## Play a solo match

1. Sign in or create an account.
2. Choose Easy, Medium, or Expert and start a solo match.
3. Select a ship and an orientation, then click the ship's starting cell. You can also use **Randomize Fleet (Auto-Place)**. Select **Confirm fleet** when ready.
4. Click an unused cell on the opponent board. Django resolves your shot and, if the game is still active, the AI's reply. Both outcomes appear together.
5. To return later, open **Resume solo match** in the lobby and select the match. The browser reloads its saved state, including confirmed fleets and completed turns. An unconfirmed placement draft lives in React and is cleared when you leave or refresh.

### AI difficulty

**Hunt** searches for ships. **Target** pursues hits on ships that are still afloat. Each difficulty works from public shot history and remaining ship lengths.

| Difficulty | Hunt | Target |
| --- | --- | --- |
| Easy | All unshot cells are eligible. Cells that match the parity pattern get twice the weight. | Picks among unshot orthogonal neighbors of active hits. |
| Medium | Picks among parity cells where the shortest live ship could fit. Falls back to any unshot cell when no candidate remains. | Prefers the ends of aligned hits, then other orthogonal neighbors. |
| Expert | Scores cells by counting viable placements for all remaining ship lengths. | Uses the same scoring, favoring placements that cover an active hit. Falls back to ends and neighbors if no candidate scores. |

Easy and Medium take a 20% uniform-random branch in Hunt. Expert skips that branch and breaks scoring ties randomly. Parity means `(row + col) % shortest_remaining_ship_length == 0`, which gives a checkerboard pattern when the shortest ship is two cells long.

## Try a remote room

Use two browser profiles or a regular and a private window. Sign in as a different user in each.

For a two-computer LAN test, start the stack with `make up`: it detects the Docker host's LAN IP and adds it to the TLS certificate and to Django's `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS`. Both computers then open `https://<HOST_IP>:8443` (the address is printed by `make lan`) and accept the certificate warning. If the IP is wrong, set it by hand: `make up HOST_IP=192.168.1.42`.

1. In the first profile, select **Create room** and share the room ID shown on the waiting screen.
2. In the second profile, enter the ID and select **Join room**. Both screens should reach **Place your fleet** without a manual refresh.
3. Each player places and confirms their fleet. The first player to confirm waits for the other. When both fleets are ready, the host fires first.
4. Take turns firing at the opponent's board. Each shot switches the turn unless it sinks the final ship. When the match ends, both players see the result and both fleets.

The host starts in `WAITING_FOR_OPPONENT`. The join endpoint locks the match row, assigns Player 2, and moves the match to `PLACING_SHIPS` in one transaction. A repeat join by the same player returns the current snapshot. A third user gets a conflict response when trying to join an occupied room.

The browser reads a snapshot to identify remote mode, then opens `/ws/matches/<id>/`. When the consumer sends `ready`, the browser reads again with the subscription established. Subsequent `match_updated` events trigger reads on demand. The socket sends a heartbeat every 10 seconds and reconnects after transient drops. Redis tracks expiring connections, and notifications carry a match version. Match and board data travel through REST.

The match screen shows opponent presence and a 60-second grace countdown when the server records a disconnect. Fleet confirmation and firing pause while the disconnect is recorded. If the opponent reconnects before a timeout win is claimed, the server clears the disconnect and play resumes at the same turn.

To test this, close the guest's match tab after both players have joined. Reopen the match URL during the countdown and confirm the turn is unchanged. Then disconnect again, wait for the countdown to expire, and select **Claim timeout win** from the host's screen. After an abrupt drop, the server might learn that the opponent is offline only when you select **Check or claim timeout** after the presence heartbeat expires. The first check can start the grace period. The server decides whether a claim succeeds, and the result survives a refresh. See the [realtime module guide](../backend/apps/realtime/README.md) for the claim protocol.

## Watch a match

Sign in as a third user. After both players have confirmed their fleets, use **Watch a live match** in the lobby. Select **Refresh** if the match started after you opened the lobby. The list shows up to 50 active remote matches and excludes matches you are playing in.

The spectator screen shows shots and sunk ships on both boards as the players fire. Django filters both boards before sending the snapshot. The spectator receives match updates over the same WebSocket and sees a pause message when the server records a player disconnect. The message clears when the player reconnects or the match ends. The spectator has no placement, firing, or timeout controls and does not affect player presence. Solo AI matches are private. The final view reveals both fleets and remains available at the match URL after the room leaves the live list.

## How the implementation fits together

| File | Responsibility |
| --- | --- |
| [frontend/src/App.tsx](../frontend/src/App.tsx) | Session forms, difficulty selector, room creation and join, and navigation to the game route. |
| [frontend/src/Game.tsx](../frontend/src/Game.tsx) | Dynamic boards, local placement drafts, firing, and remote room subscription. |
| [frontend/src/api.ts](../frontend/src/api.ts) | Same-origin JSON requests. Obtains a CSRF token from the [accounts API](../backend/apps/accounts/api.py) for POST requests. |
| [backend/apps/game/api.py](../backend/apps/game/api.py) | Authenticated match operations, transaction boundaries, and snapshots filtered for the caller. |
| [backend/apps/game/models.py](../backend/apps/game/models.py) | Django ORM definitions for matches and shots stored in PostgreSQL. Shot constraints enforce unique turn numbers and one shot per cell per shooter. |
| [backend/apps/game/validators.py](../backend/apps/game/validators.py) and [engine.py](../backend/apps/game/engine.py) | Fleet validation, Auto-Place, shot resolution, Fog of War serialization, and AI shot selection. |
| [backend/apps/realtime/](../backend/apps/realtime/) | WebSocket authorization, notifications after database commit, presence, and timeout claims. |

Python implements the game logic. Django loads the app through `INSTALLED_APPS` in [settings.py](../backend/config/settings.py), manages database records through its ORM, and routes HTTP through the Django Ninja router registered in [urls.py](../backend/config/urls.py). PostgreSQL keeps the durable game state. Redis handles websocket notifications and ephemeral presence.

For a solo shot, the browser submits `row`, `col`, and `turn_number` to `POST /api/matches/<id>/fire/`. Django locks the match row and checks that the turn is current. The human's shot and the AI's reply commit together, and an AI failure rolls back the human shot. The response contains the player's updated boards and hides unsunk enemy ships until the game finishes. A winning human shot ends the match without an AI reply.

## Migrations and tests

Models describe the expected database schema. Migrations are versioned instructions Django applies to change that schema. The initial game migration creates the match and shot tables. `0002_remote_rooms` adds remote-room state, and `0003_match_player2_fleet` adds storage for the guest's fleet. These migrations preserve existing solo matches. Commit migration files with the model changes they implement.

The backend applies migrations on container startup. Because Compose mounts the source directory, editing the files can reload the app before the existing database has been migrated. Apply pending migrations explicitly when the backend is already running.

```bash
docker compose exec backend python manage.py showmigrations game
docker compose exec backend python manage.py migrate
```

Run the tracked multiplayer integration tests. They cover joining, fleet confirmation, turn order, stale shots, Fog of War, and the final result.

```bash
docker compose exec backend python manage.py test apps.game.test_remote_rooms
```

The optional local `backend/apps/game/tests.py` and `sandbox.py` are ignored by Git. If they are available in your checkout, use these commands:

```bash
# Full solo API match with two boards printed after each round
docker compose exec -e BATTLESHIP_TEST_REPLAY=1 backend \
  python manage.py test apps.game.tests.SoloFireTests.test_full_match_with_real_ai

# 200 games per pairing, with 100 pairs that swap who fires first
docker compose exec -e BATTLESHIP_MATCHUP_PAIRS=100 backend \
  python manage.py test apps.game.tests.AIDifficultyMatchupTests

# Compare shots to clear the same 200 fleets at each difficulty
python3 backend/apps/game/sandbox.py --compare

# Compare 200 fleets per difficulty on a larger board with special shots enabled
python3 backend/apps/game/sandbox.py --compare --preset big
python3 backend/apps/game/sandbox.py --compare --preset d-day
```

The head-to-head test uses seed `42` by default. Set `BATTLESHIP_MATCHUP_SEED` in the container exec command to try another sample. The room test exercises the API and notifier, and the two-browser check exercises the actual WebSocket delivery. A passing Django test uses its own database and does not verify the migrated state of the running app database.

## Troubleshoot after merging main

To update a feature branch, stay on it and run `git fetch origin` followed by `git merge origin/main`. If you have uncommitted work, preserve it first, including any untracked migration and test files. If the app and router registrations conflict, retain both the game and realtime registrations, then finish the merge with `git merge --continue`.

| Symptom | What to check |
| --- | --- |
| Compose reports a required Grafana variable | Add both Grafana credentials to `.env` using `.env.example` as a reference. |
| Browser reports HTTP 502 | Check whether Django is running and reachable from Nginx (`make logs s=nginx`). After the monitoring merge, rebuild so the backend image includes `django-prometheus`. |
| Creating or joining a room returns HTTP 500, but the room test passes | Check `showmigrations game` against the running database. Apply any pending game migrations with `migrate`. |
| Guest joins, but the host stays in the waiting room | In browser DevTools, check the `/ws/matches/<id>/` connection for `ready` and then `match_updated`. Check the backend logs for Redis or WebSocket errors. |

```bash
docker compose ps
docker compose logs --tail=100 backend nginx
```
