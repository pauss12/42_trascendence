from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.utils import timezone

from apps.realtime import access

from .models import Match


class RemoteRoomTests(TestCase):
    def test_disconnect_pauses_placement_and_reconnect_preserves_turn(self):
        host, guest = Client(), Client()
        players = [
            get_user_model().objects.create_user(
                username=f"timeout{index}", email=f"timeout{index}@example.com"
            )
            for index in range(2)
        ]
        host.force_login(players[0])
        guest.force_login(players[1])
        match_id = host.post("/api/matches/remote/").json()["id"]
        url = f"/api/matches/{match_id}/"
        claim_url = f"/api/realtime/matches/{match_id}/claim-timeout/"
        self.assertEqual(guest.post(url + "join/").status_code, 200)

        with patch("apps.realtime.presence.is_online_sync", return_value=False):
            # A request can establish the deadline after a socket expires silently.
            started = host.post(claim_url)
            self.assertEqual(started.status_code, 200)
            self.assertEqual(started.json()["code"], "GRACE_PERIOD_RUNNING")
            self.assertEqual(started.json()["seconds_left"], 60)
            paused = host.get(url).json()
            self.assertEqual(paused["opponent_id"], players[1].pk)
            self.assertGreater(paused["opponent_grace_seconds"], 0)
            self.assertEqual(paused["turn_number"], 1)

            submission = host.post(
                url + "place-ships/", {"placements": []}, content_type="application/json"
            )
            self.assertEqual(submission.status_code, 409)
            self.assertEqual(submission.json()["detail"], "PLAYER_DISCONNECTED")

        self.assertTrue(access.mark_reconnected(match_id, players[1].pk))
        resumed = host.get(url).json()
        self.assertIsNone(resumed["opponent_grace_seconds"])
        self.assertEqual(resumed["turn_number"], paused["turn_number"])
        self.assertEqual(resumed["status"], "PLACING_SHIPS")

        with patch("apps.realtime.presence.is_online_sync", return_value=False):
            self.assertTrue(access.mark_disconnected(match_id, players[1].pk))
            Match.objects.filter(pk=match_id).update(
                player2_disconnected_at=timezone.now() - timedelta(seconds=61)
            )
            self.assertEqual(host.get(url).json()["opponent_grace_seconds"], 0)
            awarded = host.post(claim_url)
            self.assertEqual(awarded.status_code, 200)
            self.assertEqual(awarded.json()["winner_id"], players[0].pk)

        for client in (host, guest):
            result = client.get(url).json()
            self.assertEqual(result["status"], "FINISHED")
            self.assertEqual(result["winner"], "PLAYER_1")
            self.assertEqual(result["finish_reason"], "TIMEOUT")
            self.assertIsNone(result["opponent_grace_seconds"])

    def test_join_moves_both_players_to_placement_and_notifies_once(self):
        clients = [Client() for _ in range(3)]
        players = [
            get_user_model().objects.create_user(
                username=f"player{index}", email=f"player{index}@example.com"
            )
            for index in range(3)
        ]
        for client, player in zip(clients, players, strict=True):
            client.force_login(player)
        host, guest, outsider = clients

        created = host.post("/api/matches/remote/")
        self.assertEqual(created.status_code, 201)
        room = created.json()
        self.assertEqual(room["status"], "WAITING_FOR_OPPONENT")
        self.assertFalse(room["is_vs_ai"])
        match_id = room["id"]
        url = f"/api/matches/{match_id}/"
        self.assertEqual(host.get(url).json()["status"], "WAITING_FOR_OPPONENT")
        self.assertEqual(guest.get(url).status_code, 404)
        host_connection = access.resolve(match_id, players[0].pk)
        self.assertTrue(host_connection.watchable)

        with (
            patch("apps.realtime.notify._send") as send,
            self.captureOnCommitCallbacks(execute=True),
        ):
            joined = guest.post(url + "join/")
            self.assertEqual(joined.status_code, 200)
            self.assertEqual(guest.post(url + "join/").status_code, 200)
            send.assert_not_called()

        self.assertEqual(joined.json()["role"], "PLAYER_2")
        self.assertEqual(joined.json()["status"], "PLACING_SHIPS")
        self.assertEqual(host.get(url).json()["status"], "PLACING_SHIPS")
        self.assertEqual(access.resolve(match_id, players[1].pk).role, "PLAYER_2")
        send.assert_called_once_with(
            match_id, {"type": "match.updated", "seq": room["version"] + 1}
        )
        self.assertEqual(outsider.post(url + "join/").status_code, 409)
        self.assertEqual(outsider.get(url).status_code, 404)

    def test_remote_combat_alternates_and_reveals_fleets_only_at_finish(self):
        host, guest, viewer = Client(), Client(), Client()
        for index, client in enumerate((host, guest, viewer)):
            client.force_login(
                get_user_model().objects.create_user(
                    username=f"player{index}", email=f"player{index}@example.com"
                )
            )
        created = host.post("/api/matches/remote/")
        self.assertEqual(created.status_code, 201)
        match_id = created.json()["id"]
        url = f"/api/matches/{match_id}/"
        Match.objects.filter(pk=match_id).update(
            board_size=5, fleet_spec=[{"ship_type": "destroyer", "length": 2}]
        )
        self.assertEqual(guest.post(url + "join/").status_code, 200)
        self.assertEqual(viewer.get(url).status_code, 404)
        self.assertEqual(viewer.get("/api/matches/live/").json(), {"matches": []})

        def place(client, row):
            return client.post(
                url + "place-ships/",
                {
                    "placements": [
                        {
                            "ship_type": "destroyer",
                            "length": 2,
                            "start_row": row,
                            "start_col": 0,
                            "orientation": "H",
                        }
                    ]
                },
                content_type="application/json",
            )

        def fire(client, row, col, turn):
            return client.post(
                url + "fire/",
                {
                    "row": row,
                    "col": col,
                    "turn_number": turn,
                },
                content_type="application/json",
            )

        with (
            patch("apps.realtime.notify._send") as send,
            self.captureOnCommitCallbacks(execute=True),
        ):
            confirmed = place(host, 0)
            self.assertEqual(confirmed.status_code, 200)
            self.assertTrue(confirmed.json()["fleet_confirmed"])
            self.assertEqual(confirmed.json()["status"], "PLACING_SHIPS")
            self.assertEqual(guest.get(url).json()["opponent_board"]["ships"], [])
            self.assertEqual(place(host, 1).status_code, 409)

            started = place(guest, 4)
            self.assertEqual(started.status_code, 200)
            self.assertEqual(started.json()["status"], "IN_PROGRESS")
            self.assertEqual(started.json()["current_turn"], "PLAYER_1")
            self.assertEqual(started.json()["opponent_board"]["ships"], [])
            self.assertEqual(
                viewer.get("/api/matches/live/").json(), {"matches": [{"id": match_id}]}
            )
            self.assertEqual(host.get("/api/matches/live/").json(), {"matches": []})
            hidden = viewer.get(url).json()
            self.assertEqual(hidden["role"], "SPECTATOR")
            self.assertNotIn("my_board", hidden)
            self.assertEqual(hidden["player1_board"]["ships"], [])
            self.assertEqual(hidden["player2_board"]["ships"], [])
            self.assertEqual(hidden["player1_board"]["ships_remaining"], 1)
            self.assertEqual(hidden["player2_board"]["ships_remaining"], 1)
            self.assertEqual(fire(viewer, 0, 0, 1).status_code, 404)
            self.assertEqual(place(viewer, 0).status_code, 404)
            self.assertEqual(viewer.post(url + "auto-place/").status_code, 404)
            self.assertEqual(
                viewer.post(f"/api/realtime/matches/{match_id}/claim-timeout/").status_code, 403
            )
            early = fire(guest, 0, 0, 1)
            self.assertEqual(early.status_code, 409)
            self.assertEqual(early.json()["detail"], "NOT_YOUR_TURN")

            miss = fire(host, 2, 0, 1)
            self.assertEqual(miss.status_code, 200)
            self.assertEqual(miss.json()["current_turn"], "PLAYER_2")
            self.assertEqual(guest.get(url).json()["my_board"]["shots"][0]["result"], "MISS")
            hit = fire(guest, 0, 0, 2)
            self.assertEqual(hit.status_code, 200)
            self.assertEqual(hit.json()["opponent_board"]["shots"][0]["result"], "HIT")
            self.assertEqual(hit.json()["opponent_board"]["ships"], [])
            watched = viewer.get(url).json()
            self.assertEqual(watched["player1_board"]["ships"], [])
            self.assertEqual(watched["player2_board"]["ships"], [])
            self.assertEqual(watched["player1_board"]["shots"][0]["result"], "HIT")
            self.assertEqual(watched["player2_board"]["shots"][0]["result"], "MISS")
            self.assertEqual(watched["disconnected_players"], [])
            match = Match.objects.get(pk=match_id)
            with patch("apps.realtime.presence.is_online_sync", return_value=False):
                self.assertTrue(access.mark_disconnected(match_id, match.player2_id))
            self.assertEqual(viewer.get(url).json()["disconnected_players"], ["PLAYER_2"])
            self.assertTrue(access.mark_reconnected(match_id, match.player2_id))
            self.assertEqual(viewer.get(url).json()["disconnected_players"], [])
            stale = fire(host, 2, 1, 1)
            self.assertEqual(stale.status_code, 409)
            self.assertEqual(stale.json()["detail"], "STALE_TURN")
            self.assertEqual(fire(host, 2, 1, 3).status_code, 200)
            final = fire(guest, 0, 1, 4)
            self.assertEqual(final.status_code, 200)
            send.assert_not_called()

        result = final.json()
        self.assertEqual(result["status"], "FINISHED")
        self.assertEqual(result["winner"], "PLAYER_2")
        self.assertEqual(result["finish_reason"], "VICTORY")
        self.assertIsNone(result["current_turn"])
        self.assertTrue(result["opponent_board"]["ships"][0]["is_sunk"])
        host_view = host.get(url).json()
        self.assertEqual(host_view["winner"], "PLAYER_2")
        self.assertFalse(host_view["opponent_board"]["ships"][0]["is_sunk"])
        self.assertEqual(fire(host, 2, 2, 5).status_code, 409)
        self.assertEqual(Match.objects.get(pk=match_id).shots.count(), 4)
        self.assertEqual([call.args[1]["seq"] for call in send.call_args_list], list(range(3, 11)))
        watched_final = viewer.get(url).json()
        self.assertEqual(watched_final["winner"], "PLAYER_2")
        self.assertTrue(watched_final["player1_board"]["ships"][0]["is_sunk"])
        self.assertFalse(watched_final["player2_board"]["ships"][0]["is_sunk"])
        self.assertEqual(result["opponent_board"]["ships_remaining"], 0)
        self.assertEqual(watched_final["player1_board"]["ships_remaining"], 0)
        self.assertEqual(watched_final["player2_board"]["ships_remaining"], 1)
        self.assertEqual(viewer.get("/api/matches/live/").json(), {"matches": []})

    def test_cancel_waiting_room(self):
        host, guest = Client(), Client()
        user1 = get_user_model().objects.create_user(
            username="host_cancel", email="host_cancel@example.com"
        )
        user2 = get_user_model().objects.create_user(
            username="guest_cancel", email="guest_cancel@example.com"
        )
        host.force_login(user1)
        guest.force_login(user2)
        created = host.post("/api/matches/remote/")
        match_id = created.json()["id"]
        url = f"/api/matches/{match_id}/"

        self.assertEqual(guest.post(url + "cancel/").status_code, 404)

        with (
            patch("apps.realtime.notify._send") as send,
            self.captureOnCommitCallbacks(execute=True),
        ):
            cancelled = host.post(url + "cancel/")
            self.assertEqual(cancelled.status_code, 200)
            data = cancelled.json()
            self.assertEqual(data["status"], "CANCELLED")
            self.assertEqual(data["finish_reason"], "CANCELLED")

        send.assert_called_once_with(match_id, {"type": "match.updated", "seq": data["version"]})

        self.assertEqual(host.post(url + "cancel/").status_code, 409)
        self.assertEqual(guest.post(url + "join/").status_code, 409)

    def test_forfeit_active_match(self):
        host, guest, outsider = Client(), Client(), Client()
        user1 = get_user_model().objects.create_user(
            username="host_ff", email="host_ff@example.com"
        )
        user2 = get_user_model().objects.create_user(
            username="guest_ff", email="guest_ff@example.com"
        )
        user3 = get_user_model().objects.create_user(username="out_ff", email="out_ff@example.com")
        host.force_login(user1)
        guest.force_login(user2)
        outsider.force_login(user3)

        match_id = host.post("/api/matches/remote/").json()["id"]
        url = f"/api/matches/{match_id}/"
        guest.post(url + "join/")

        self.assertEqual(outsider.post(url + "forfeit/").status_code, 404)

        with (
            patch("apps.realtime.notify._send") as send,
            self.captureOnCommitCallbacks(execute=True),
        ):
            forfeited = host.post(url + "forfeit/")
            self.assertEqual(forfeited.status_code, 200)
            data = forfeited.json()
            self.assertEqual(data["status"], "FINISHED")
            self.assertEqual(data["winner"], "PLAYER_2")
            self.assertEqual(data["finish_reason"], "FORFEIT")

        send.assert_called_once_with(match_id, {"type": "match.updated", "seq": data["version"]})

        self.assertEqual(guest.post(url + "forfeit/").status_code, 409)
