# Realtime Module (`apps.realtime`)

> **Specification**: 42 `ft_transcendence` (v21.2) — Remote Players (Major, 2 pts) & Spectator Mode (Minor, 1 pt).  
> **Source of Truth**: `ADR-003`, `ADR-004`, `minimal-websockets-and-spa.md`, `websockets-implementation-guide.md`.

---

## 1. Architecture Overview: The Invalidation Pattern

This module maintains **ONLY ONE** WebSocket route in the entire application:
```text
wss://<host>:8443/ws/matches/<match_id>/
```

### Core Invalidation Rule
* **The WebSocket carries ZERO game data and mutates ZERO state.**
* All state mutations (`join`, `place_ships`, `fire`, `forfeit`) happen via **HTTPS REST** with ACID row locks (`select_for_update()`).
* The WebSocket strictly emits signals:
  ```json
  {"event": "match_updated", "seq": 15}
  ```
* Upon receiving this signal, the frontend fetches its own sanitized snapshot from `GET /api/matches/<id>/`. This guarantees Server-Side Fog of War for both players and spectators.

---

## 2. Backend Teammate Contract (Calling from REST)

Whenever you mutate a match inside a transaction, call `notify_match_updated()`:

```python
from django.db import transaction
from apps.realtime.notify import notify_match_updated

with transaction.atomic():
    match = Match.objects.select_for_update().get(pk=match_id)
    # ... execute move ...
    match.version += 1
    match.save()

    # Dispatched automatically ONLY after PostgreSQL successfully commits
    notify_match_updated(match.id, match.version)
```

* **Rollback Safe**: If the transaction fails or rolls back, `on_commit` discards the notification automatically.
* **Resilient**: If Redis has a momentary blip, the notification fails safely without rolling back committed database moves.

---

## 3. Frontend Teammate Contract (React / TypeScript)

### Connection Lifecycle
```javascript
const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
const socket = new WebSocket(`${protocol}//${window.location.host}/ws/matches/${matchId}/`);
```

### 1. The Golden Ordering Rule
> **NEVER fetch the match snapshot on `socket.onopen`.**  
> Wait for the `ready` event.

```javascript
socket.onmessage = (event) => {
  const data = JSON.parse(event.data);

  switch (data.event) {
    case "ready":
      // { "event": "ready", "seq": 5, "role": "PLAYER_1" | "PLAYER_2" | "SPECTATOR" }
      // Fetch initial snapshot now that you are subscribed to the room
      fetchMatchSnapshot();
      break;

    case "match_updated":
      // { "event": "match_updated", "seq": 6 }
      // A move was made. Fetch updated snapshot
      fetchMatchSnapshot();
      break;

    case "presence":
      // { "event": "presence", "user_id": 10, "online": true | false }
      // Filter out own user_id (retrieved from /api/auth/me/) when updating opponent status
      if (data.user_id !== myUserId) {
        updateOpponentPresence(data.online);
      }
      break;

    case "pong":
      // Heartbeat acknowledged
      break;
  }
};
```

### 2. Client Heartbeats (Ping)
Every 10 seconds, send a ping to renew your presence TTL:
```javascript
setInterval(() => {
  if (socket.readyState === WebSocket.OPEN) {
    socket.send(JSON.stringify({ type: "ping" }));
  }
}, 10000);
```

### 3. Application Close Codes
When `socket.onclose` fires with `event.code`:

| Code | Meaning | Required Frontend Action |
| :--- | :--- | :--- |
| `4400` | `INVALID_MESSAGE` | Protocol violation. Stop reconnecting, display error. |
| `4401` | `UNAUTHENTICATED` | Session expired or logged out. Redirect to `/login`. Do NOT reconnect. |
| `4403` | `FORBIDDEN` | Spectator attempted to watch a match not in progress, or the match reached its time limit (`MATCH_MAX_SECONDS`, default `3600`). Redirect to `/lobby`. |
| `4404` | `MATCH_NOT_FOUND` | Match ID does not exist. Redirect to `/lobby`. |
| `4429` | `RATE_LIMITED` | Message flooding detected. Back off before reconnecting. |
| `1000-1012` | Network drop / restart | Reconnect with exponential backoff + jitter, then fetch snapshot. |

### 4. Timeout Claim REST Endpoint
When an opponent stays offline for $\ge 60$ seconds, claim victory via REST:
```text
POST /api/realtime/matches/<match_id>/claim-timeout/
```
* **Authentication**: Requires session cookie and CSRF token header (`X-CSRFToken`).
* **Responses**:
  * `200 OK`: Victory awarded (`{"winner_id": 10, "finish_reason": "TIMEOUT", "version": 6}`), or the current eligibility status with `code: "GRACE_PERIOD_RUNNING"` and `seconds_left`, or `code: "OPPONENT_ONLINE"`.
  * `409 Conflict`: `code: "MATCH_NOT_ACTIVE"` (for example, the match ended before the claim was processed).
  * `503 Service Unavailable`: `code: "SERVICE_UNAVAILABLE"` when presence storage is unreachable (fails closed).

---

## 4. DevOps & Infra Teammate Contract (Nginx & ASGI)

### Daphne Production Invocation
```bash
daphne -b 0.0.0.0 -p 8000 --ping-interval 10 --ping-timeout 10 config.asgi:application
```

### Nginx Proxy Configuration
In `infra/nginx/nginx.conf`, route `/ws/` to the ASGI backend with WebSocket upgrade headers:

```nginx
location /ws/ {
    proxy_pass http://backend:8000;
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
    proxy_set_header Host $http_host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_read_timeout 75s;
    proxy_send_timeout 75s;
}
```

---

## 5. Architectural Decision: Multi-Tab Sorted Set Presence (ADR-005)

Rather than using simple string keys with TTL (`SET match:<id>:online:<uid> 1 EX 20`), this module uses Redis Sorted Sets:
* **Key**: `match:<match_id>:presence:<user_id>`
* **Member**: Connection identifier (Channels `channel_name`)
* **Score**: Expiration epoch (`now + 20s`)

### Rationale:
1. **Multi-Tab Support**: If a user opens a second tab or window, closing tab 1 removes only that specific connection. The player remains marked online if tab 2 is still open.
2. **Atomic State Transitions**: Redis pipeline atomic execution evaluates `before_count == 0` on connect and `after_count == 0` on disconnect, ensuring presence broadcast events fire exactly once per state change.
3. **Crash Resilience**: Expired connection members are automatically purged during `ZREMRANGEBYSCORE` on every touch, preventing ghost presence if a client crashes without sending a close frame.

---

## 6. Architectural Decision: Background Tabs, Throttling & Self-Healing Clocks

### 1. Browser Timer Throttling
Modern browsers throttle background tab timers (e.g. running chained `setInterval` once per minute instead of every 10 seconds).
* Because Redis presence TTL is 20s, a player whose tab is hidden for several minutes may temporarily appear offline in Redis.
* However, no victory is awarded automatically; an opponent must explicitly submit a `claim-timeout` request to start the 60s countdown.
* As soon as the background tab sends its next delayed ping, `presence.touch` and `mark_reconnected` execute and immediately clear the countdown.

### 2. Automatic Stale-Clock Healing
In `POST /api/realtime/matches/<match_id>/claim-timeout/`, if an opponent attempts to claim victory while the other player is online in Redis, but PostgreSQL still contains a lingering `disconnected_at` timestamp from an earlier network blip:
* `claim_timeout` detects `opp_online == True` under the `SELECT ... FOR UPDATE` row lock.
* It resets `disconnected_at = None`, increments `match.version`, and commits the healed state before raising `OpponentOnlineError`.
* A subsequent `match_updated` broadcast is pushed to all clients, automatically stopping any stale countdown timers in the frontend.
