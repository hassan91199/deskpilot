import unittest
from datetime import datetime, timedelta, timezone

from deskpilot.auth_store import InMemoryAuthStore

LATER = datetime(2026, 12, 16, 20, 0, tzinfo=timezone.utc)


class InMemoryAuthStoreTests(unittest.TestCase):
    def setUp(self):
        self.store = InMemoryAuthStore()

    def test_create_and_find_a_user_by_email_in_any_case(self):
        user = self.store.create_user("Ops@Aeon.example", "hash", "customer", "acct-1")

        found = self.store.get_user_by_email("OPS@aeon.EXAMPLE")
        self.assertEqual(found, user)
        self.assertEqual(self.store.get_user(user.id), user)
        self.assertEqual(user.email, "ops@aeon.example")

    def test_duplicate_email_is_refused(self):
        self.store.create_user("a@x.example", "h", "customer", "acct-1")

        with self.assertRaises(ValueError):
            self.store.create_user("A@x.example", "h", "customer", "acct-2")

    def test_unknown_user_is_none(self):
        self.assertIsNone(self.store.get_user_by_email("no@x.example"))
        self.assertIsNone(self.store.get_user("999"))

    def test_set_password_hash_replaces_it(self):
        user = self.store.create_user("a@x.example", "old", "customer", "acct-1")

        self.store.set_password_hash(user.id, "new")

        self.assertEqual(self.store.get_user(user.id).password_hash, "new")

    def test_sessions_round_trip_and_delete(self):
        user = self.store.create_user("a@x.example", "h", "customer", "acct-1")
        self.store.create_session("tokhash", user.id, "customer", LATER)

        session = self.store.get_session("tokhash")
        self.assertEqual(
            (session.user_id, session.kind, session.expires_at), (user.id, "customer", LATER)
        )
        self.store.delete_session("tokhash")
        self.assertIsNone(self.store.get_session("tokhash"))
        self.store.delete_session("tokhash")

    def test_deleting_a_users_sessions(self):
        user = self.store.create_user("a@x.example", "h", "customer", "acct-1")
        self.store.create_session("t1", user.id, "customer", LATER)
        self.store.create_session("t2", user.id, "customer", LATER + timedelta(hours=1))

        self.store.delete_user_sessions(user.id)

        self.assertIsNone(self.store.get_session("t1"))
        self.assertIsNone(self.store.get_session("t2"))


if __name__ == "__main__":
    unittest.main()
