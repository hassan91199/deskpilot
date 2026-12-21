import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from deskpilot.auth import (
    ADMIN,
    CUSTOMER,
    AuthService,
    LoginLimiter,
    TooManyAttempts,
    hash_password,
    hash_token,
    verify_password,
)
from deskpilot.auth_store import InMemoryAuthStore

PASSWORD = "correct horse battery staple"
NOW = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)


class Clock:
    def __init__(self):
        self.now = NOW

    def __call__(self):
        return self.now

    def advance(self, **kwargs):
        self.now += timedelta(**kwargs)


class PasswordTests(unittest.TestCase):
    def test_hash_is_argon2id_and_verifies(self):
        hashed = hash_password(PASSWORD)

        self.assertTrue(hashed.startswith("$argon2id$"))
        self.assertNotIn(PASSWORD, hashed)
        self.assertTrue(verify_password(hashed, PASSWORD))

    def test_wrong_password_and_garbage_hash_are_false(self):
        hashed = hash_password(PASSWORD)

        self.assertFalse(verify_password(hashed, "wrong"))
        self.assertFalse(verify_password("not a hash", PASSWORD))

    def test_two_hashes_of_one_password_differ(self):
        self.assertNotEqual(hash_password(PASSWORD), hash_password(PASSWORD))

    def test_token_hash_is_stable_and_hides_the_token(self):
        self.assertEqual(hash_token("abc"), hash_token("abc"))
        self.assertNotIn("abc", hash_token("abc"))


class AuthServiceTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.store = InMemoryAuthStore()
        self.store.create_user("ops@aeon.example", hash_password(PASSWORD), CUSTOMER, "acct-1")
        self.store.create_user("admin@acme.example", hash_password(PASSWORD), ADMIN, None)
        self.auth = AuthService(self.store, clock=self.clock)

    def test_login_returns_a_token_that_authenticates_the_user(self):
        token = self.auth.login("ops@aeon.example", PASSWORD, CUSTOMER)

        user = self.auth.authenticate(token, CUSTOMER)
        self.assertEqual(
            (user.email, user.role, user.account_id), ("ops@aeon.example", CUSTOMER, "acct-1")
        )

    def test_only_a_hash_of_the_token_is_stored(self):
        token = self.auth.login("ops@aeon.example", PASSWORD, CUSTOMER)

        self.assertIsNone(self.store.get_session(token))
        self.assertIsNotNone(self.store.get_session(hash_token(token)))

    def test_email_is_not_case_sensitive(self):
        self.assertIsNotNone(self.auth.login("OPS@Aeon.Example", PASSWORD, CUSTOMER))

    def test_wrong_password_unknown_email_and_wrong_role_all_fail_the_same_way(self):
        self.assertIsNone(self.auth.login("ops@aeon.example", "wrong", CUSTOMER))
        self.assertIsNone(self.auth.login("nobody@aeon.example", PASSWORD, CUSTOMER))
        self.assertIsNone(self.auth.login("ops@aeon.example", PASSWORD, ADMIN))
        self.assertIsNone(self.auth.login("admin@acme.example", PASSWORD, CUSTOMER))

    def test_a_customer_token_does_not_work_as_an_admin_token(self):
        token = self.auth.login("ops@aeon.example", PASSWORD, CUSTOMER)

        self.assertIsNone(self.auth.authenticate(token, ADMIN))

    def test_unknown_or_missing_token_is_none(self):
        self.assertIsNone(self.auth.authenticate("nope", CUSTOMER))
        self.assertIsNone(self.auth.authenticate(None, CUSTOMER))

    def test_customer_sessions_last_eight_hours_admin_sessions_one(self):
        customer = self.auth.login("ops@aeon.example", PASSWORD, CUSTOMER)
        admin = self.auth.login("admin@acme.example", PASSWORD, ADMIN)

        self.clock.advance(hours=1, minutes=1)
        self.assertIsNotNone(self.auth.authenticate(customer, CUSTOMER))
        self.assertIsNone(self.auth.authenticate(admin, ADMIN))
        self.clock.advance(hours=7)
        self.assertIsNone(self.auth.authenticate(customer, CUSTOMER))

    def test_an_expired_session_is_removed(self):
        token = self.auth.login("ops@aeon.example", PASSWORD, CUSTOMER)
        self.clock.advance(hours=9)

        self.auth.authenticate(token, CUSTOMER)

        self.assertIsNone(self.store.get_session(hash_token(token)))

    def test_a_session_whose_user_is_gone_or_changed_role_is_refused(self):
        token = self.auth.login("ops@aeon.example", PASSWORD, CUSTOMER)
        session = self.store.get_session(hash_token(token))

        self.store._users.pop(session.user_id)
        self.assertIsNone(self.auth.authenticate(token, CUSTOMER))

        token = self.auth.login("admin@acme.example", PASSWORD, ADMIN)
        admin = self.store.get_user_by_email("admin@acme.example")
        self.store._users[admin.id] = replace(admin, role=CUSTOMER)
        self.assertIsNone(self.auth.authenticate(token, ADMIN))

    def test_logout_ends_the_session(self):
        token = self.auth.login("ops@aeon.example", PASSWORD, CUSTOMER)

        self.auth.logout(token)

        self.assertIsNone(self.auth.authenticate(token, CUSTOMER))
        self.auth.logout(token)
        self.auth.logout(None)

    def test_each_login_gets_a_new_token(self):
        first = self.auth.login("ops@aeon.example", PASSWORD, CUSTOMER)
        second = self.auth.login("ops@aeon.example", PASSWORD, CUSTOMER)

        self.assertNotEqual(first, second)

    def test_five_failures_lock_the_email_even_for_the_right_password(self):
        for _ in range(5):
            self.assertIsNone(self.auth.login("ops@aeon.example", "wrong", CUSTOMER))

        with self.assertRaises(TooManyAttempts):
            self.auth.login("ops@aeon.example", PASSWORD, CUSTOMER)

    def test_the_lock_ends_after_five_minutes(self):
        for _ in range(5):
            self.auth.login("ops@aeon.example", "wrong", CUSTOMER)
        self.clock.advance(minutes=5, seconds=1)

        self.assertIsNotNone(self.auth.login("ops@aeon.example", PASSWORD, CUSTOMER))

    def test_a_success_clears_the_failures(self):
        for _ in range(4):
            self.auth.login("ops@aeon.example", "wrong", CUSTOMER)
        self.auth.login("ops@aeon.example", PASSWORD, CUSTOMER)
        for _ in range(4):
            self.auth.login("ops@aeon.example", "wrong", CUSTOMER)

        self.assertIsNotNone(self.auth.login("ops@aeon.example", PASSWORD, CUSTOMER))


class LoginLimiterTests(unittest.TestCase):
    def test_old_failures_age_out(self):
        clock = Clock()
        limiter = LoginLimiter(max_failures=2, window=timedelta(minutes=1), clock=clock)
        limiter.failed("a")
        clock.advance(seconds=61)
        limiter.failed("a")

        self.assertFalse(limiter.blocked("a"))
        limiter.failed("a")
        self.assertTrue(limiter.blocked("a"))
        self.assertFalse(limiter.blocked("b"))


if __name__ == "__main__":
    unittest.main()
