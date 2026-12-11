from django.contrib.auth import get_user_model
from django.test import TestCase


class MeEndpointTests(TestCase):
    def test_signed_out_returns_200_with_null(self):
        # No 401: the sign-in page must not log a console error.
        response = self.client.get("/api/auth/me/")
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json())

    def test_signed_in_returns_the_user(self):
        user = get_user_model().objects.create_user(
            username="meuser", email="me@example.com", password="pw-me-12345"
        )
        self.client.force_login(user)
        response = self.client.get("/api/auth/me/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["username"], "meuser")
