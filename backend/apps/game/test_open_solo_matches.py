from django.contrib.auth import get_user_model
from django.test import Client, TestCase


class OpenSoloMatchesTests(TestCase):
    def test_lists_only_the_signed_in_players_unfinished_solo_matches(self):
        url = "/api/matches/solo/open/"
        self.assertEqual(self.client.get(url).status_code, 401)

        other_client = Client()
        for index, client in enumerate((self.client, other_client)):
            user = get_user_model().objects.create_user(
                username=f"player{index}", email=f"player{index}@example.com"
            )
            client.force_login(user)

        def create_solo(client, preset, difficulty):
            response = client.post(
                "/api/matches/", {"preset": preset, "difficulty": difficulty},
                content_type="application/json",
            )
            self.assertEqual(response.status_code, 201)
            return response.json()["id"]

        placing_id = create_solo(self.client, "small", "easy")
        active_id = create_solo(self.client, "big", "expert")
        active_url = f"/api/matches/{active_id}/"
        fleet = self.client.post(active_url + "auto-place/")
        self.assertEqual(fleet.status_code, 200)
        placed = self.client.post(
            active_url + "place-ships/", fleet.json(), content_type="application/json"
        )
        self.assertEqual(placed.status_code, 200)
        self.assertEqual(placed.json()["status"], "IN_PROGRESS")

        finished_id = create_solo(self.client, "classic", "medium")
        self.assertEqual(self.client.post(f"/api/matches/{finished_id}/forfeit/").status_code, 200)
        self.assertEqual(self.client.post("/api/matches/remote/").status_code, 201)
        other_id = create_solo(other_client, "classic", "medium")

        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"matches": [
            {"id": active_id, "difficulty": "expert", "board_size": 12, "status": "IN_PROGRESS"},
            {"id": placing_id, "difficulty": "easy", "board_size": 8, "status": "PLACING_SHIPS"},
        ]})
        self.assertEqual(other_client.get(url).json()["matches"][0]["id"], other_id)
