import unittest

from deskpilot.auth import verify_password
from deskpilot.auth_store import InMemoryAuthStore
from deskpilot.seed.accounts import ACCOUNTS
from deskpilot.seed_users import DEMO_USERS, seed_users

PASSWORDS = {
    "acct-1": "aeon demo password 1",
    "acct-2": "blue demo password 2",
    "admin": "admin demo password 3",
}


class SeedUsersTests(unittest.TestCase):
    def test_one_customer_per_demo_account_plus_one_admin(self):
        store = InMemoryAuthStore()

        seed_users(store, PASSWORDS)

        aeon = store.get_user_by_email("ops@aeonrobotics.example")
        blue = store.get_user_by_email("billing@blueharborlogistics.example")
        admin = store.get_user_by_email("admin@acmecloud.example")
        self.assertEqual((aeon.role, aeon.account_id), ("customer", "acct-1"))
        self.assertEqual((blue.role, blue.account_id), ("customer", "acct-2"))
        self.assertEqual((admin.role, admin.account_id), ("admin", None))
        self.assertTrue(verify_password(aeon.password_hash, PASSWORDS["acct-1"]))
        self.assertNotIn(PASSWORDS["admin"], admin.password_hash)

    def test_customer_emails_are_the_seed_accounts_emails(self):
        emails = {a["id"]: a["email"] for a in ACCOUNTS}
        for email, role, account_id in DEMO_USERS:
            if role == "customer":
                self.assertEqual(email, emails[account_id])

    def test_running_it_again_updates_passwords_without_duplicating(self):
        store = InMemoryAuthStore()
        seed_users(store, PASSWORDS)

        seed_users(store, {**PASSWORDS, "acct-1": "a brand new password"})

        aeon = store.get_user_by_email("ops@aeonrobotics.example")
        self.assertTrue(verify_password(aeon.password_hash, "a brand new password"))
        self.assertFalse(verify_password(aeon.password_hash, PASSWORDS["acct-1"]))

    def test_changing_a_password_ends_that_users_sessions(self):
        store = InMemoryAuthStore()
        seed_users(store, PASSWORDS)
        user = store.get_user_by_email("ops@aeonrobotics.example")
        from datetime import datetime, timezone

        store.create_session("t", user.id, "customer", datetime(2030, 1, 1, tzinfo=timezone.utc))

        seed_users(store, {**PASSWORDS, "acct-1": "a brand new password"})

        self.assertIsNone(store.get_session("t"))

    def test_short_passwords_are_refused(self):
        with self.assertRaises(ValueError):
            seed_users(InMemoryAuthStore(), {**PASSWORDS, "admin": "short"})

    def test_a_missing_password_is_refused(self):
        with self.assertRaises(KeyError):
            seed_users(InMemoryAuthStore(), {"acct-1": "x" * 12})


if __name__ == "__main__":
    unittest.main()
