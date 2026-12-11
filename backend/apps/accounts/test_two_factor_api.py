import time
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from apps.accounts import authenticator_codes, google

User = get_user_model()
PASSWORD = "pw-2fa-12345"


def now_code(secret, offset=0):
    step = int(time.time() // authenticator_codes.PERIOD) + offset
    return authenticator_codes.code_at(secret, step)


class TotpTests(TestCase):
    def test_rfc_6238_vector(self):
        # RFC 6238 appendix B, SHA-1, T = 59 s: 94287082 (last 6 digits).
        secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # "12345678901234567890"
        self.assertEqual(authenticator_codes.code_at(secret, 1), "287082")
        self.assertEqual(authenticator_codes.matching_step(secret, "287082", now=59), 1)

    def test_old_and_reused_codes_are_refused(self):
        secret = authenticator_codes.new_secret()
        self.assertIsNone(authenticator_codes.matching_step(secret, now_code(secret, -2)))
        step = authenticator_codes.matching_step(secret, now_code(secret))
        self.assertIsNotNone(step)
        reused = authenticator_codes.matching_step(secret, now_code(secret), last_step=step)
        self.assertIsNone(reused)
        self.assertIsNone(authenticator_codes.matching_step(secret, "12a456"))


class TwoFactorTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="twofa", email="twofa@example.com", password=PASSWORD
        )

    def post(self, path, body=None):
        return self.client.post(path, body or {}, content_type="application/json")

    def turn_on(self):
        """Setup + enable as the signed-in user; returns (secret, recovery codes)."""
        self.client.force_login(self.user)
        setup = self.post("/api/auth/2fa/setup/").json()
        enable = self.post("/api/auth/2fa/enable/", {"code": now_code(setup["secret"])})
        self.assertEqual(enable.status_code, 200)
        self.client.logout()
        # The enable code is spent; start the tests from a fresh time step.
        User.objects.filter(pk=self.user.pk).update(totp_last_step=None)
        return setup["secret"], enable.json()["recovery_codes"]

    def login(self):
        return self.post("/api/auth/login/", {"email": "twofa@example.com", "password": PASSWORD})

    def me(self):
        return self.client.get("/api/auth/me/").json()

    def test_setup_gives_a_qr_code_and_enable_needs_a_valid_code(self):
        self.client.force_login(self.user)
        setup = self.post("/api/auth/2fa/setup/").json()
        self.assertTrue(setup["qr_svg"].startswith("data:image/svg+xml"))
        self.assertIn(setup["secret"], setup["otpauth_uri"])

        wrong = self.post("/api/auth/2fa/enable/", {"code": "000000"})
        self.assertEqual(wrong.json()["code"], "INVALID_CODE")
        self.user.refresh_from_db()
        self.assertFalse(self.user.two_factor_enabled)

        right = self.post("/api/auth/2fa/enable/", {"code": now_code(setup["secret"])})
        self.assertEqual(len(right.json()["recovery_codes"]), authenticator_codes.RECOVERY_CODES)
        status = self.client.get("/api/auth/2fa/status/").json()
        expected = {"enabled": True, "recovery_codes_left": authenticator_codes.RECOVERY_CODES}
        self.assertEqual(status, expected)
        self.user.refresh_from_db()
        # Only hashes are stored.
        self.assertNotIn(right.json()["recovery_codes"][0], self.user.recovery_codes)

    def test_enable_without_setup_is_refused(self):
        self.client.force_login(self.user)
        response = self.post("/api/auth/2fa/enable/", {"code": "123456"})
        self.assertEqual(response.json()["code"], "TWO_FACTOR_SETUP_REQUIRED")

    def test_login_waits_for_the_code(self):
        secret, _ = self.turn_on()

        response = self.login()
        self.assertEqual(response.status_code, 202)
        self.assertTrue(response.json()["two_factor_required"])
        self.assertIsNone(self.me())

        self.assertEqual(self.post("/api/auth/2fa/verify/", {"code": "000000"}).status_code, 400)
        self.assertIsNone(self.me())

        response = self.post("/api/auth/2fa/verify/", {"code": now_code(secret)})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.me()["username"], "twofa")

    def test_a_code_works_only_once(self):
        secret, _ = self.turn_on()
        code = now_code(secret)
        self.login()
        self.assertEqual(self.post("/api/auth/2fa/verify/", {"code": code}).status_code, 200)
        self.client.logout()

        self.login()
        response = self.post("/api/auth/2fa/verify/", {"code": code})
        self.assertEqual(response.json()["code"], "INVALID_CODE")

    def test_recovery_code_works_once(self):
        _, codes = self.turn_on()
        self.login()
        self.assertEqual(self.post("/api/auth/2fa/verify/", {"code": codes[0]}).status_code, 200)
        self.assertEqual(self.client.get("/api/auth/2fa/status/").json()["recovery_codes_left"], 7)
        self.client.logout()

        self.login()
        response = self.post("/api/auth/2fa/verify/", {"code": codes[0].upper()})
        self.assertEqual(response.json()["code"], "INVALID_CODE")

    def test_too_many_wrong_codes_need_the_password_again(self):
        secret, _ = self.turn_on()
        self.login()
        for _ in range(4):
            self.post("/api/auth/2fa/verify/", {"code": "000000"})
        response = self.post("/api/auth/2fa/verify/", {"code": "000000"})
        self.assertEqual(response.json()["code"], "TOO_MANY_ATTEMPTS")

        response = self.post("/api/auth/2fa/verify/", {"code": now_code(secret)})
        self.assertEqual(response.json()["code"], "TWO_FACTOR_EXPIRED")
        self.assertIsNone(self.me())

    def test_verify_without_password_step_is_refused(self):
        secret, _ = self.turn_on()
        response = self.post("/api/auth/2fa/verify/", {"code": now_code(secret)})
        self.assertEqual(response.json()["code"], "TWO_FACTOR_EXPIRED")

    def test_disable_needs_password_and_code(self):
        secret, _ = self.turn_on()
        self.client.force_login(self.user)

        wrong_password = self.post(
            "/api/auth/2fa/disable/", {"password": "nope", "code": now_code(secret)}
        )
        self.assertEqual(wrong_password.json()["code"], "INVALID_PASSWORD")
        wrong_code = self.post("/api/auth/2fa/disable/", {"password": PASSWORD, "code": "000000"})
        self.assertEqual(wrong_code.json()["code"], "INVALID_CODE")

        response = self.post(
            "/api/auth/2fa/disable/", {"password": PASSWORD, "code": now_code(secret)}
        )
        self.assertEqual(response.status_code, 204)
        self.user.refresh_from_db()
        self.assertFalse(self.user.two_factor_enabled)
        self.assertEqual(self.user.recovery_codes, [])
        self.client.logout()
        self.assertEqual(self.login().status_code, 200)

    def test_export_says_if_it_is_on_without_the_secret(self):
        secret, _ = self.turn_on()
        self.client.force_login(self.user)
        account = self.client.get("/api/account/data/").json()["account"]
        self.assertTrue(account["two_factor_enabled"])
        self.assertNotIn(secret, str(account))


@override_settings(GOOGLE_CLIENT_ID="cid", GOOGLE_CLIENT_SECRET="secret")
class GoogleTwoFactorTests(TestCase):
    def test_google_sign_in_also_asks_for_the_code(self):
        secret = authenticator_codes.new_secret()
        User.objects.create_user(
            username="gtwofa", email="g@example.com", google_sub="g-2fa", totp_secret=secret
        )
        start = self.client.get("/api/auth/google/start/")
        params = {k: v[0] for k, v in parse_qs(urlparse(start.url).query).items()}
        claims = {
            "iss": "https://accounts.google.com",
            "aud": "cid",
            "exp": time.time() + 300,
            "nonce": params["nonce"],
            "sub": "g-2fa",
            "email": "g@example.com",
            "email_verified": True,
        }
        with patch.object(google, "_exchange_code", return_value=claims):
            response = self.client.get(
                "/api/auth/google/callback/", {"state": params["state"], "code": "c"}
            )

        self.assertEqual(response.url, "/?two_factor=1")
        self.assertIsNone(self.client.get("/api/auth/me/").json())
        verify = self.client.post(
            "/api/auth/2fa/verify/", {"code": now_code(secret)}, content_type="application/json"
        )
        self.assertEqual(verify.status_code, 200)
        self.assertEqual(self.client.get("/api/auth/me/").json()["username"], "gtwofa")
