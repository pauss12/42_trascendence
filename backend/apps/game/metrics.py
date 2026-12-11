"""Game metrics for Prometheus (dashboard "Battleship Live Telemetry").

The values are read from PostgreSQL every time Prometheus scrapes /metrics
(every 15 s). The database is the single source of truth, so the numbers
survive backend restarts and never drift from the real state.
"""

import logging

from django.db import DatabaseError
from django.db.models import Count
from prometheus_client.core import CounterMetricFamily, GaugeMetricFamily

from .models import Match, Shot

logger = logging.getLogger(__name__)

MODES = {True: "ai", False: "remote"}
# Statuses each mode can really have: an AI match never waits for a player.
STATUSES = {
    "ai": ("PLACING_SHIPS", "IN_PROGRESS", "FINISHED"),
    "remote": ("WAITING_FOR_OPPONENT", "PLACING_SHIPS", "IN_PROGRESS", "FINISHED", "CANCELLED"),
}
SHOOTERS = {"PLAYER_1": "player", "PLAYER_2": "player", "AI": "ai"}
SHOT_RESULTS = ("MISS", "HIT", "SUNK")
# A timeout win only exists in remote matches.
FINISH_REASONS = {"ai": ("VICTORY", "FORFEIT"), "remote": ("VICTORY", "TIMEOUT", "FORFEIT")}


def _families():
    return {
        "matches": GaugeMetricFamily(
            "battleship_matches",
            "Matches currently in each status, by mode (ai or remote).",
            labels=["mode", "status"],
        ),
        "created": CounterMetricFamily(
            "battleship_matches_created",
            "Matches created since the database was set up, by mode.",
            labels=["mode"],
        ),
        "finished": CounterMetricFamily(
            "battleship_matches_finished",
            "Finished matches, by mode and reason (VICTORY or TIMEOUT).",
            labels=["mode", "reason"],
        ),
        "shots": CounterMetricFamily(
            "battleship_shots",
            "Shots fired, by shooter (player or ai) and result (MISS, HIT, SUNK).",
            labels=["shooter", "result"],
        ),
    }


class GameMetricsCollector:
    def describe(self):
        # Names only, so registering the collector does not query the database.
        return list(_families().values())

    def collect(self):
        families = _families()
        try:
            self._fill(families)
        except DatabaseError:
            # A database outage must not break /metrics: the backend target
            # stays UP and DatabaseDown (pg_up) reports the problem.
            logger.warning("Game metrics skipped: database unavailable")
            return []
        return list(families.values())

    @staticmethod
    def _fill(families):
        # Every label combination is always exported (0 if empty) so the
        # Grafana panels never show "No data".
        matches = {(mode, status): 0 for mode, statuses in STATUSES.items() for status in statuses}
        created = dict.fromkeys(MODES.values(), 0)
        finished = {
            (mode, reason): 0 for mode, reasons in FINISH_REASONS.items() for reason in reasons
        }
        rows = Match.objects.values("is_vs_ai", "status", "finish_reason").annotate(n=Count("id"))
        for row in rows:
            mode = MODES[row["is_vs_ai"]]
            matches[(mode, row["status"])] = matches.get((mode, row["status"]), 0) + row["n"]
            created[mode] += row["n"]
            if row["status"] == Match.Status.FINISHED and row["finish_reason"]:
                key = (mode, row["finish_reason"])
                finished[key] = finished.get(key, 0) + row["n"]

        shots = {(shooter, result): 0 for shooter in ("player", "ai") for result in SHOT_RESULTS}
        for row in Shot.objects.values("shooter", "result").annotate(n=Count("id")):
            key = (SHOOTERS.get(row["shooter"], "player"), row["result"])
            shots[key] = shots.get(key, 0) + row["n"]

        for (mode, status), n in matches.items():
            families["matches"].add_metric([mode, status], n)
        for mode, n in created.items():
            families["created"].add_metric([mode], n)
        for (mode, reason), n in finished.items():
            families["finished"].add_metric([mode, reason], n)
        for (shooter, result), n in shots.items():
            families["shots"].add_metric([shooter, result], n)
