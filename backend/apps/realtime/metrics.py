"""WebSocket metrics for Prometheus (dashboard "Battleship Live Telemetry").

Open connections live in this process only (they close when it restarts),
so a Gauge in memory is the right tool: it goes up when a socket joins a
match and down when it leaves.
"""

from prometheus_client import Gauge

websocket_connections = Gauge(
    "battleship_websocket_connections",
    "Open match WebSockets, by role (player or spectator).",
    ["role"],
)

# Export both roles from the start (0), so Grafana never shows "No data".
for _role in ("player", "spectator"):
    websocket_connections.labels(role=_role)


def metric_role(role: str) -> str:
    return "spectator" if role == "SPECTATOR" else "player"
