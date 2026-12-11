from django.contrib.auth import get_user_model
from django.test import Client, TestCase

from .models import Match
from .validators import validate_fleet_placement


class MatchPresetTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(username="host", email="host@example.com")
        self.client.force_login(user)

    def test_solo_presets_generate_valid_fleets(self):
        expected = {
            "small": (8, [4, 3, 2, 2]),
            "classic": (10, [5, 4, 3, 3, 2]),
            "big": (12, [6, 5, 4, 3, 3, 2, 2]),
            "d-day": (15, [7, 6, 5, 4, 4, 3, 3, 3, 2, 2]),
        }
        catalog = self.client.get("/api/matches/presets/").json()["presets"]
        self.assertEqual(
            {item["id"]: (item["board_size"], item["ship_count"]) for item in catalog},
            {name: (size, len(lengths)) for name, (size, lengths) in expected.items()},
        )
        for name, (size, lengths) in expected.items():
            with self.subTest(preset=name):
                response = self.client.post(
                    "/api/matches/", {"preset": name}, content_type="application/json"
                )
                self.assertEqual(response.status_code, 201)
                state = response.json()
                self.assertEqual(state["board_size"], size)
                self.assertEqual([ship["length"] for ship in state["fleet_spec"]], lengths)
                fleet = state["fleet_spec"]
                match = Match.objects.get(pk=state["id"])
                self.assertTrue(validate_fleet_placement(match.ai_fleet, size, fleet))
                auto = self.client.post(f"/api/matches/{match.pk}/auto-place/")
                self.assertEqual(auto.status_code, 200)
                self.assertTrue(validate_fleet_placement(auto.json()["placements"], size, fleet))

    def test_remote_guest_inherits_host_preset(self):
        response = self.client.post(
            "/api/matches/remote/", {"preset": "d-day"}, content_type="application/json"
        )
        self.assertEqual(response.status_code, 201)
        room = response.json()
        guest = Client()
        guest.force_login(
            get_user_model().objects.create_user(username="guest", email="guest@example.com")
        )
        joined = guest.post(f"/api/matches/{room['id']}/join/")
        self.assertEqual(joined.status_code, 200)
        self.assertEqual(joined.json()["board_size"], 15)
        self.assertEqual(joined.json()["fleet_spec"], room["fleet_spec"])

    def test_classic_is_default_and_unknown_preset_is_rejected(self):
        solo = self.client.post(
            "/api/matches/", {"difficulty": "easy"}, content_type="application/json"
        )
        remote = self.client.post("/api/matches/remote/")
        remote_json = self.client.post("/api/matches/remote/", {}, content_type="application/json")
        for response in (solo, remote, remote_json):
            self.assertEqual(response.status_code, 201)
            self.assertEqual(response.json()["board_size"], 10)
        for path in ("/api/matches/", "/api/matches/remote/"):
            invalid = self.client.post(path, {"preset": "unknown"}, content_type="application/json")
            self.assertEqual(invalid.status_code, 422)
