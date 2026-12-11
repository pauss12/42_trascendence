from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import DatabaseError
from django.test import TestCase

from .metrics import GameMetricsCollector
from .models import Match, Shot


def samples(collector):
    return {
        (sample.name, tuple(sorted(sample.labels.items()))): sample.value
        for family in collector.collect()
        for sample in family.samples
    }


class GameMetricsTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="metrics", email="metrics@example.com", password="pw-metrics-123"
        )

    def match(self, **fields):
        defaults = {
            "player1": self.user,
            "difficulty": "easy",
            "board_size": 10,
            "fleet_spec": [],
            "ai_fleet": [],
        }
        return Match.objects.create(**{**defaults, **fields})

    def test_counts_matches_finished_matches_and_shots(self):
        playing = self.match(status=Match.Status.IN_PROGRESS)
        self.match(status=Match.Status.FINISHED, finish_reason="VICTORY")
        self.match(is_vs_ai=False, status=Match.Status.WAITING_FOR_OPPONENT)
        Shot.objects.create(
            match=playing, shooter="PLAYER_1", turn_number=1, row=0, col=0, result="HIT"
        )
        Shot.objects.create(
            match=playing, shooter="AI", turn_number=2, row=1, col=1, result="MISS"
        )

        values = samples(GameMetricsCollector())

        def value(name, **labels):
            return values[(name, tuple(sorted(labels.items())))]

        self.assertEqual(value("battleship_matches", mode="ai", status="IN_PROGRESS"), 1)
        self.assertEqual(value("battleship_matches", mode="ai", status="FINISHED"), 1)
        waiting = value("battleship_matches", mode="remote", status="WAITING_FOR_OPPONENT")
        self.assertEqual(waiting, 1)
        self.assertEqual(value("battleship_matches", mode="remote", status="IN_PROGRESS"), 0)
        impossible = ("battleship_matches", (("mode", "ai"), ("status", "WAITING_FOR_OPPONENT")))
        self.assertNotIn(impossible, values)
        self.assertEqual(value("battleship_matches_created_total", mode="ai"), 2)
        self.assertEqual(value("battleship_matches_created_total", mode="remote"), 1)
        self.assertEqual(value("battleship_matches_finished_total", mode="ai", reason="VICTORY"), 1)
        timeouts = value("battleship_matches_finished_total", mode="remote", reason="TIMEOUT")
        self.assertEqual(timeouts, 0)
        self.assertEqual(value("battleship_shots_total", shooter="player", result="HIT"), 1)
        self.assertEqual(value("battleship_shots_total", shooter="ai", result="MISS"), 1)
        self.assertEqual(value("battleship_shots_total", shooter="ai", result="SUNK"), 0)

    def test_database_error_returns_no_metrics(self):
        with patch.object(GameMetricsCollector, "_fill", side_effect=DatabaseError):
            self.assertEqual(GameMetricsCollector().collect(), [])

    def test_metrics_endpoint_exposes_game_metrics(self):
        response = self.client.get("/metrics")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"battleship_matches{", response.content)
        self.assertIn(b"battleship_shots_total{", response.content)
