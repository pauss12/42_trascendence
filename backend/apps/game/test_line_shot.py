from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, TestCase

from .engine import choose_special_shot
from .models import Match


class LineShotTests(TestCase):
    def test_line_shot_uses_one_turn_and_one_charge_per_player(self):
        host, guest = Client(), Client()
        for index, client in enumerate((host, guest)):
            client.force_login(get_user_model().objects.create_user(
                username=f"player{index}", email=f"player{index}@example.com"
            ))
        created = host.post("/api/matches/remote/", {"preset": "big"},
                            content_type="application/json")
        self.assertEqual(created.status_code, 201)
        url = f"/api/matches/{created.json()['id']}/"
        self.assertEqual(guest.post(url + "join/").status_code, 200)
        match = Match.objects.get(pk=created.json()["id"])
        match.status = Match.Status.IN_PROGRESS
        match.player_fleet = [
            {"ship_type": "destroyer", "length": 2, "start_row": 0, "start_col": 0,
             "orientation": "H", "hits": 0, "is_sunk": False}
        ]
        match.player2_fleet = [dict(match.player_fleet[0], start_row=4)]
        match.save(update_fields=["status", "player_fleet", "player2_fleet"])

        def fire(client, row, col, turn, orientation=None, *, cross=False, big_boom=False):
            return client.post(url + "fire/", {
                "row": row, "col": col, "turn_number": turn, "line_orientation": orientation,
                "cross_shot": cross,
                "big_boom": big_boom,
            }, content_type="application/json")

        invalid = fire(host, 0, 0, 1, "H")
        self.assertEqual(invalid.status_code, 422)
        self.assertTrue(host.get(url).json()["line_shot_available"])
        self.assertEqual(fire(host, 0, 0, 1).status_code, 200)
        self.assertEqual(fire(guest, 2, 0, 2).status_code, 200)

        line = fire(host, 0, 1, 3, "H")
        self.assertEqual(line.status_code, 200)
        self.assertEqual(line.json()["turn_number"], 4)
        self.assertEqual(line.json()["current_turn"], "PLAYER_2")
        self.assertFalse(line.json()["line_shot_available"])
        self.assertTrue(guest.get(url).json()["line_shot_available"])
        self.assertEqual(
            list(match.shots.filter(turn_number=3).order_by("shot_index")
                 .values_list("col", "is_line_shot")),
            [(1, True), (2, True), (3, True)],
        )

        edge_cross = fire(guest, 0, 1, 4, cross=True)
        self.assertEqual(edge_cross.status_code, 422)
        self.assertTrue(guest.get(url).json()["cross_shot_available"])
        mixed = fire(guest, 3, 1, 4, "H", cross=True)
        self.assertEqual(mixed.status_code, 422)
        self.assertEqual(mixed.json()["detail"], "ONE_WEAPON_PER_TURN")
        cross = fire(guest, 3, 1, 4, cross=True)
        self.assertEqual(cross.status_code, 200)
        self.assertEqual(cross.json()["turn_number"], 5)
        self.assertFalse(cross.json()["cross_shot_available"])
        self.assertTrue(cross.json()["line_shot_available"])
        self.assertEqual(
            list(match.shots.filter(turn_number=4, is_cross_shot=True).order_by("shot_index")
                 .values_list("row", "col")),
            [(2, 1), (3, 0), (3, 1), (3, 2), (4, 1)],
        )
        spent = fire(host, 1, 1, 5, "V")
        self.assertEqual(spent.status_code, 409)
        self.assertEqual(spent.json()["detail"], "LINE_SHOT_UNAVAILABLE")
        self.assertFalse(match.shots.filter(turn_number=5).exists())
        edge_boom = fire(host, 0, 6, 5, big_boom=True)
        self.assertEqual(edge_boom.status_code, 422)
        self.assertTrue(host.get(url).json()["big_boom_available"])
        boom = fire(host, 6, 6, 5, big_boom=True)
        self.assertEqual(boom.status_code, 200)
        self.assertEqual(boom.json()["turn_number"], 6)
        self.assertFalse(boom.json()["big_boom_available"])
        self.assertTrue(guest.get(url).json()["big_boom_available"])
        self.assertEqual(
            list(match.shots.filter(turn_number=5, is_big_boom_shot=True).order_by("shot_index")
                 .values_list("row", "col")),
            [(row, col) for row in range(5, 8) for col in range(5, 8)],
        )

        self.assertEqual(fire(guest, 2, 2, 6, cross=True).json()["detail"], "CROSS_SHOT_UNAVAILABLE")
        winning = fire(guest, 0, 1, 6, "H")
        self.assertEqual(winning.status_code, 200)
        self.assertEqual(winning.json()["winner"], "PLAYER_2")
        self.assertEqual(winning.json()["turn_number"], 7)
        self.assertEqual(
            list(match.shots.filter(turn_number=6).order_by("shot_index")
                 .values_list("result", flat=True)),
            ["HIT", "SUNK", "MISS", "MISS"],
        )

    def test_line_shot_is_unavailable_on_smaller_boards(self):
        user = get_user_model().objects.create_user(username="host", email="host@example.com")
        self.client.force_login(user)
        for path, preset in (("/api/matches/", "small"), ("/api/matches/remote/", "classic")):
            response = self.client.post(path, {"preset": preset}, content_type="application/json")
            self.assertEqual(response.status_code, 201)
            self.assertFalse(response.json()["line_shot_available"])

    def test_solo_player_and_ai_can_spend_their_own_line_shot(self):
        user = get_user_model().objects.create_user(username="solo", email="solo@example.com")
        self.client.force_login(user)
        created = self.client.post(
            "/api/matches/", {"preset": "big", "difficulty": "expert"},
            content_type="application/json",
        )
        self.assertEqual(created.status_code, 201)
        state = created.json()
        self.assertTrue(state["line_shot_available"])
        match = Match.objects.get(pk=state["id"])
        match.status = Match.Status.IN_PROGRESS
        destroyer = {
            "ship_type": "destroyer", "length": 2, "start_row": 0, "start_col": 0,
            "orientation": "H", "hits": 0, "is_sunk": False,
        }
        match.player_fleet = [destroyer, dict(destroyer, ship_type="destroyer_2", start_row=7)]
        match.ai_fleet = [dict(destroyer, start_row=11)]
        match.save(update_fields=["status", "player_fleet", "ai_fleet"])
        url = f"/api/matches/{match.pk}/"

        def fire(row, col, turn, orientation=None):
            return self.client.post(url + "fire/", {
                "row": row, "col": col, "turn_number": turn, "line_orientation": orientation,
            }, content_type="application/json")

        with patch("apps.game.api.choose_next_shot", side_effect=ValueError("test rollback")):
            self.assertEqual(fire(0, 4, 1, "H").status_code, 503)
        self.assertFalse(match.shots.exists())
        self.assertTrue(self.client.get(url).json()["line_shot_available"])

        with patch("apps.game.api.choose_next_shot", return_value=(0, 1)):
            self.assertEqual(fire(0, 0, 1).status_code, 200)

        with patch("apps.game.api.choose_next_shot") as single_shot:
            both_fire = fire(0, 4, 3, "H")
            single_shot.assert_not_called()
        self.assertEqual(both_fire.status_code, 200)
        state = both_fire.json()
        self.assertEqual(state["turn_number"], 5)
        self.assertFalse(state["line_shot_available"])
        self.assertEqual(state["my_board"]["ships_remaining"], 1)
        self.assertEqual(match.shots.filter(shooter=Match.Side.PLAYER_1, is_line_shot=True).count(), 4)
        self.assertEqual(
            list(match.shots.filter(shooter=Match.Side.AI, is_line_shot=True)
                 .order_by("shot_index").values_list("turn_number", "row", "col")),
            [(4, 0, 0), (4, 0, 2), (4, 0, 3)],
        )

        duplicate = fire(0, 6, 5)
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(duplicate.json()["detail"], "ALREADY_SHOT")
        with patch("apps.game.api.choose_next_shot", return_value=(7, 1)) as single_shot:
            self.assertEqual(fire(0, 7, 5).status_code, 200)
            single_shot.assert_called_once()
        self.assertEqual(match.shots.filter(shooter=Match.Side.AI, is_line_shot=True).count(), 3)
        final = fire(0, 8, 7)
        self.assertEqual(final.status_code, 200)
        self.assertEqual(final.json()["winner"], "AI")
        self.assertEqual(final.json()["turn_number"], 9)
        self.assertEqual(
            list(match.shots.filter(shooter=Match.Side.AI, is_cross_shot=True)
                 .order_by("shot_index").values_list("turn_number", "row", "col")),
            [(8, 6, 1), (8, 7, 0), (8, 7, 2), (8, 8, 1)],
        )

    def test_ai_can_aim_big_boom_using_public_hits(self):
        options = {"line_available": False, "cross_available": False, "big_boom_available": True}
        history = [{"row": 4, "col": 4, "result": "HIT"}]
        weapon, targets = choose_special_shot(history, 12, **options)
        self.assertEqual(weapon, "big_boom")
        self.assertEqual(
            targets,
            [(row, col) for row in range(3, 6) for col in range(3, 6) if (row, col) != (4, 4)],
        )
