import json
import unittest

from fastapi.testclient import TestClient
from test_api import PASSWORD, ApiTestCase, _parse_sse

from deskpilot.agent import AssistantMessage
from deskpilot.api import app, get_chat_fn
from deskpilot.auth import ADMIN, COOKIE_NAMES, CUSTOMER

ORIGIN = "http://localhost:3000"


class LoginTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.visitor = TestClient(app)  # not signed in

    def test_login_sets_an_httponly_samesite_cookie(self):
        response = self.visitor.post(
            "/auth/login", json={"email": "ops@aeon.example", "password": PASSWORD}
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["email"], "ops@aeon.example")
        self.assertNotIn("password", response.text.lower().replace("password_hash", ""))
        cookie = response.headers["set-cookie"]
        self.assertIn(COOKIE_NAMES[CUSTOMER] + "=", cookie)
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=lax", cookie)
        self.assertNotIn("Secure", cookie)

    def test_the_cookie_is_secure_when_asked(self):
        from unittest.mock import patch

        with patch.dict("os.environ", {"COOKIE_SECURE": "1"}):
            response = self.visitor.post(
                "/auth/login", json={"email": "ops@aeon.example", "password": PASSWORD}
            )

        self.assertIn("Secure", response.headers["set-cookie"])

    def test_wrong_password_and_unknown_email_get_the_same_401(self):
        wrong = self.visitor.post(
            "/auth/login", json={"email": "ops@aeon.example", "password": "nope nope nope"}
        )
        unknown = self.visitor.post(
            "/auth/login", json={"email": "who@aeon.example", "password": PASSWORD}
        )

        self.assertEqual((wrong.status_code, unknown.status_code), (401, 401))
        self.assertEqual(wrong.json(), unknown.json())
        self.assertNotIn("set-cookie", wrong.headers)

    def test_repeated_failures_get_a_429(self):
        for _ in range(5):
            self.visitor.post("/auth/login", json={"email": "ops@aeon.example", "password": "x"})

        response = self.visitor.post(
            "/auth/login", json={"email": "ops@aeon.example", "password": PASSWORD}
        )

        self.assertEqual(response.status_code, 429)

    def test_the_admin_cannot_use_the_customer_login_and_the_reverse(self):
        as_customer = self.visitor.post(
            "/auth/login", json={"email": "admin@acme.example", "password": PASSWORD}
        )
        as_admin = self.visitor.post(
            "/auth/admin/login", json={"email": "ops@aeon.example", "password": PASSWORD}
        )

        self.assertEqual((as_customer.status_code, as_admin.status_code), (401, 401))

    def test_me_returns_the_login_and_its_account(self):
        me = self.client.get("/auth/me")

        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()["email"], "ops@aeon.example")
        self.assertEqual(me.json()["account"]["name"], "Aeon Robotics")
        self.assertEqual(me.json()["account"]["plan"], "pro")
        self.assertNotIn("password_hash", me.text)

    def test_me_needs_a_login(self):
        self.assertEqual(self.visitor.get("/auth/me").status_code, 401)

    def test_logout_ends_the_session_and_clears_the_cookie(self):
        response = self.client.post("/auth/logout", headers={"Origin": ORIGIN})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get("/auth/me").status_code, 401)

    def test_logout_from_another_origin_is_refused(self):
        response = self.client.post("/auth/logout", headers={"Origin": "https://evil.example"})

        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.get("/auth/me").status_code, 200)

    def test_logout_without_a_session_is_fine(self):
        self.assertEqual(self.visitor.post("/auth/logout").status_code, 200)

    def test_a_customer_session_is_not_an_admin_session(self):
        # same cookie value under the admin cookie name must not work either
        token = self.client.cookies.get(COOKIE_NAMES[CUSTOMER])
        forged = TestClient(app, cookies={COOKIE_NAMES[ADMIN]: token})

        self.assertEqual(forged.get("/auth/admin/me").status_code, 401)

    def test_admin_login_and_me(self):
        admin = TestClient(app)
        self.login(admin, "admin@acme.example", ADMIN)

        me = admin.get("/auth/admin/me")

        self.assertEqual(me.status_code, 200)
        self.assertEqual((me.json()["email"], me.json()["role"]), ("admin@acme.example", ADMIN))
        self.assertEqual(admin.get("/auth/me").status_code, 401)  # no customer cookie

    def test_admin_logout(self):
        admin = TestClient(app)
        self.login(admin, "admin@acme.example", ADMIN)

        admin.post("/auth/admin/logout")

        self.assertEqual(admin.get("/auth/admin/me").status_code, 401)


class ChatNeedsALoginTests(ApiTestCase):
    def test_chat_without_a_login_is_401_and_calls_nothing(self):
        called = []
        app.dependency_overrides[get_chat_fn] = lambda: lambda m, t: called.append(1)

        response = TestClient(app).post("/chat", json={"query": "hi"})

        self.assertEqual(response.status_code, 401)
        self.assertEqual(called, [])

    def test_an_admin_session_cannot_chat(self):
        admin = TestClient(app)
        self.login(admin, "admin@acme.example", ADMIN)

        self.assertEqual(admin.post("/chat", json={"query": "hi"}).status_code, 401)

    def test_a_signed_in_customer_can_chat(self):
        self._use_chat_fn([AssistantMessage(content="Hello.", tool_calls=[])])

        response = self.client.post("/chat", json={"query": "hi"})

        self.assertEqual(response.status_code, 200)
        final = json.loads(_parse_sse(response.text)[-1][1])
        self.assertEqual(final["reply"], "Hello.")

    def test_someone_elses_conversation_id_is_refused(self):
        self._use_chat_fn([AssistantMessage(content="a", tool_calls=[])] * 2)
        mine = self.client.post("/chat", json={"query": "one"})
        conversation_id = json.loads(_parse_sse(mine.text)[-1][1])["conversation_id"]
        blue = TestClient(app)
        self.login(blue, "billing@blue.example")

        response = blue.post("/chat", json={"query": "two", "conversation_id": conversation_id})

        self.assertEqual(response.status_code, 403)

    def test_a_session_that_has_expired_is_401(self):
        from datetime import timedelta

        self.auth._clock = lambda: (
            __import__("datetime").datetime.now(__import__("datetime").timezone.utc)
            + timedelta(hours=9)
        )

        self.assertEqual(self.client.post("/chat", json={"query": "hi"}).status_code, 401)


class RequestCheckTests(ApiTestCase):
    def test_a_post_from_another_origin_is_refused(self):
        self._use_chat_fn([AssistantMessage(content="a", tool_calls=[])])

        response = self.client.post(
            "/chat", json={"query": "hi"}, headers={"Origin": "https://evil.example"}
        )

        self.assertEqual(response.status_code, 403)

    def test_a_post_from_the_frontend_origin_is_fine(self):
        self._use_chat_fn([AssistantMessage(content="a", tool_calls=[])])

        response = self.client.post("/chat", json={"query": "hi"}, headers={"Origin": ORIGIN})

        self.assertEqual(response.status_code, 200)

    def test_login_from_another_origin_is_refused(self):
        response = TestClient(app).post(
            "/auth/login",
            json={"email": "ops@aeon.example", "password": PASSWORD},
            headers={"Origin": "https://evil.example"},
        )

        self.assertEqual(response.status_code, 403)

    def test_a_post_that_is_not_json_is_refused(self):
        response = self.client.post(
            "/chat", content=json.dumps({"query": "hi"}), headers={"Content-Type": "text/plain"}
        )

        self.assertEqual(response.status_code, 415)

    def test_credentials_are_allowed_for_the_frontend_origin_only(self):
        response = self.client.options(
            "/chat",
            headers={"Origin": ORIGIN, "Access-Control-Request-Method": "POST"},
        )

        self.assertEqual(response.headers["access-control-allow-origin"], ORIGIN)
        self.assertEqual(response.headers["access-control-allow-credentials"], "true")
        other = self.client.options(
            "/chat",
            headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"},
        )
        self.assertNotIn("access-control-allow-origin", other.headers)


if __name__ == "__main__":
    unittest.main()
