from django.test import TestCase

LOGIN = "/api/auth/login/"
BAD_LOGIN = {"email": "nobody@example.com", "password": "wrong-password"}


class QuietClientErrorsTests(TestCase):
    def login(self, **extra):
        return self.client.post(LOGIN, BAD_LOGIN, content_type="application/json", **extra)

    def test_real_status_without_the_header(self):
        response = self.login()
        self.assertEqual(response.status_code, 401)
        self.assertNotIn("X-Error-Status", response)

    def test_status_moves_to_a_header_for_the_web_app(self):
        response = self.login(HTTP_X_QUIET_ERRORS="1")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["X-Error-Status"], "401")
