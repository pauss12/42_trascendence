import time
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from apps.accounts import google

User = get_user_model()
CLIENT_ID = "test-client.apps.googleusercontent.com"


@override_settings(GOOGLE_CLIENT_ID=CLIENT_ID, GOOGLE_CLIENT_SECRET="test-secret")
class GoogleLoginTests(TestCase):
    def start(self):
        response = self.client.get("/api/auth/google/start/")
        self.assertEqual(response.status_code, 302)
        return {key: values[0] for key, values in parse_qs(urlparse(response.url).query).items()}

    def claims(self, nonce, **overrides):
        return {
            "iss": "https://accounts.google.com",
            "aud": CLIENT_ID,
            "exp": time.time() + 300,
            "nonce": nonce,
            "sub": "google-sub-1",
            "email": "Ana.Lopez@gmail.com",
            "email_verified": True,
            "given_name": "Ana",
            **overrides,
        }

    def callback(self, params, claims):
        with patch.object(google, "_exchange_code", return_value=claims) as exchange:
            response = self.client.get(
                "/api/auth/google/callback/", {"state": params["state"], "code": "the-code"}
            )
        return response, exchange

    def test_start_redirects_to_google_with_state_and_pkce(self):
        params = self.start()
        self.assertEqual(params["client_id"], CLIENT_ID)
        self.assertEqual(params["code_challenge_method"], "S256")
        self.assertTrue(params["redirect_uri"].endswith("/api/auth/google/callback/"))
        self.assertIn("state", params)
        self.assertIn("nonce", params)

    def test_first_sign_in_creates_an_account_without_password(self):
        params = self.start()

        response, exchange = self.callback(params, self.claims(params["nonce"]))

        self.assertEqual(response.url, "/")
        exchange.assert_called_once()
        user = User.objects.get(google_sub="google-sub-1")
        self.assertEqual(user.email, "ana.lopez@gmail.com")
        self.assertEqual(user.username, "Ana")
        self.assertFalse(user.has_usable_password())
        self.assertEqual(self.client.get("/api/auth/me/").json()["username"], "Ana")

    def test_same_email_links_the_existing_account(self):
        existing = User.objects.create_user(
            username="ana", email="ana.lopez@gmail.com", password="pw-ana-12345"
        )
        params = self.start()

        response, _ = self.callback(params, self.claims(params["nonce"]))

        self.assertEqual(response.url, "/")
        existing.refresh_from_db()
        self.assertEqual(existing.google_sub, "google-sub-1")
        self.assertTrue(existing.has_usable_password())
        self.assertEqual(User.objects.count(), 1)

    def test_username_taken_gets_a_number(self):
        User.objects.create_user(username="Ana", email="other@example.com", password="pw-12345678")
        params = self.start()

        self.callback(params, self.claims(params["nonce"]))

        username = User.objects.get(google_sub="google-sub-1").username
        self.assertRegex(username, r"^Ana\d+$")
        self.assertLessEqual(len(username), 12)

    def test_wrong_state_is_rejected(self):
        params = self.start()
        params["state"] = "forged"

        response, exchange = self.callback(params, self.claims(params["nonce"]))

        self.assertEqual(response.url, "/?auth_error=GOOGLE_FAILED")
        exchange.assert_not_called()
        self.assertIsNone(self.client.get("/api/auth/me/").json())

    def test_bad_claims_are_rejected(self):
        for overrides, code in [
            ({"aud": "someone-else"}, "GOOGLE_FAILED"),
            ({"exp": time.time() - 1}, "GOOGLE_FAILED"),
            ({"nonce": "replayed"}, "GOOGLE_FAILED"),
            ({"email_verified": False}, "GOOGLE_EMAIL_UNVERIFIED"),
        ]:
            with self.subTest(overrides=overrides):
                params = self.start()
                response, _ = self.callback(params, {**self.claims(params["nonce"]), **overrides})
                self.assertEqual(response.url, f"/?auth_error={code}")
        self.assertFalse(User.objects.exists())

    def test_cancel_on_google(self):
        self.start()
        response = self.client.get("/api/auth/google/callback/", {"error": "access_denied"})
        self.assertEqual(response.url, "/?auth_error=GOOGLE_CANCELLED")

    @override_settings(GOOGLE_CLIENT_ID="", GOOGLE_CLIENT_SECRET="")
    def test_not_configured(self):
        response = self.client.get("/api/auth/google/start/")
        self.assertEqual(response.url, "/?auth_error=GOOGLE_NOT_CONFIGURED")

    @override_settings(
        HOST_IP="10.0.0.7",
        HOST_DOMAIN="10.0.0.7.nip.io",
        ALLOWED_HOSTS=["testserver", "10.0.0.7"],
    )
    def test_lan_ip_moves_to_nip_io(self):
        response = self.client.get("/api/auth/google/start/", HTTP_HOST="10.0.0.7:8443")
        self.assertEqual(response.url, "https://10.0.0.7.nip.io:8443/api/auth/google/start/")
        self.assertNotIn(google.SESSION_KEY, self.client.session)
