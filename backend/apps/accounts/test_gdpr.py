from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase

from apps.game.models import Match, Shot

User = get_user_model()


class GdprTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="gdpruser", email="gdpr@example.com", password="pw-gdpr-12345"
        )
        self.rival = User.objects.create_user(
            username="rival", email="rival@example.com", password="pw-rival-12345"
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

    def delete(self, password="pw-gdpr-12345", confirm=True):
        return self.client.post(
            "/api/account/delete/",
            {"password": password, "confirm": confirm},
            content_type="application/json",
        )

    def test_export_requires_a_session(self):
        self.assertEqual(self.client.get("/api/account/data/").status_code, 401)

    def test_export_contains_account_and_matches(self):
        won = self.match(status=Match.Status.FINISHED, winner="PLAYER_1", finish_reason="VICTORY")
        Shot.objects.create(
            match=won, shooter="PLAYER_1", turn_number=1, row=0, col=0, result="HIT"
        )
        Shot.objects.create(match=won, shooter="AI", turn_number=2, row=1, col=1, result="MISS")
        self.client.force_login(self.user)

        response = self.client.get("/api/account/data/")

        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment", response["Content-Disposition"])
        data = response.json()
        self.assertEqual(data["account"]["email"], "gdpr@example.com")
        self.assertNotIn("password", data["account"])
        self.assertEqual(len(data["matches"]), 1)
        self.assertEqual(data["matches"][0]["opponent"], "AI")
        self.assertEqual(data["matches"][0]["result"], "won")
        self.assertEqual(data["matches"][0]["shots_fired"], 1)

    def test_delete_needs_the_right_password_and_confirmation(self):
        self.client.force_login(self.user)
        self.assertEqual(self.delete(password="wrong").json()["code"], "INVALID_PASSWORD")
        self.assertEqual(self.delete(confirm=False).json()["code"], "CONFIRMATION_REQUIRED")
        self.assertTrue(User.objects.filter(pk=self.user.pk).exists())

    def test_delete_is_blocked_during_a_remote_match(self):
        self.match(is_vs_ai=False, player2=self.rival, status=Match.Status.IN_PROGRESS)
        self.client.force_login(self.user)

        response = self.delete()

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "ACTIVE_REMOTE_MATCH")
        self.assertTrue(User.objects.filter(pk=self.user.pk).exists())

    def test_delete_removes_the_account_its_matches_and_the_session(self):
        self.match(status=Match.Status.IN_PROGRESS)
        self.match(is_vs_ai=False, status=Match.Status.WAITING_FOR_OPPONENT)
        self.client.force_login(self.user)

        response = self.delete()

        self.assertEqual(response.status_code, 204)
        self.assertFalse(User.objects.filter(pk=self.user.pk).exists())
        self.assertFalse(Match.objects.filter(player1=self.user.pk).exists())
        # Signed out: /auth/me answers 200 with null (401 before that fix).
        me = self.client.get("/api/auth/me/")
        self.assertTrue(me.status_code == 401 or me.json() is None)

    def test_google_only_account_deletes_without_a_password(self):
        google_user = User.objects.create_user(
            username="googler", email="googler@example.com", google_sub="g-123"
        )
        google_user.set_unusable_password()
        google_user.save()
        self.client.force_login(google_user)

        self.assertFalse(self.client.get("/api/account/data/").json()["account"]["has_password"])
        response = self.delete(password="")

        self.assertEqual(response.status_code, 204)
        self.assertFalse(User.objects.filter(pk=google_user.pk).exists())

    def test_export_sends_a_confirmation_email(self):
        self.client.force_login(self.user)
        self.client.get("/api/account/data/?download=1")
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["gdpr@example.com"])

    def test_deletion_sends_a_confirmation_email(self):
        self.client.force_login(self.user)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.delete().status_code, 204)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("deleted", mail.outbox[0].subject)

    def test_a_mail_failure_does_not_break_the_export(self):
        self.client.force_login(self.user)
        with patch("apps.accounts.emails.send_mail", side_effect=OSError("no network")):
            response = self.client.get("/api/account/data/?download=1")
        self.assertEqual(response.status_code, 200)

    def test_reading_the_data_sends_no_email(self):
        self.client.force_login(self.user)
        self.client.get("/api/account/data/")
        self.assertEqual(len(mail.outbox), 0)
