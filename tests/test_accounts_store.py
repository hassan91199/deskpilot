import unittest
from datetime import date

from deskpilot.accounts_store import InMemoryAccountStore, next_renewal

ACCOUNTS = [{"id": "acct-1", "name": "Aeon Robotics", "email": "ops@aeon.example"}]
SUBSCRIPTIONS = [
    {"account_id": "acct-1", "plan": "pro", "seats_used": 8, "seat_limit": 10},
]


class InMemoryAccountStoreTests(unittest.TestCase):
    def test_merges_account_and_subscription_fields(self):
        store = InMemoryAccountStore(ACCOUNTS, SUBSCRIPTIONS)

        account = store.get_account("acct-1")

        self.assertEqual(account["name"], "Aeon Robotics")
        self.assertEqual(account["plan"], "pro")
        self.assertEqual(account["seats_used"], 8)

    def test_unknown_account_returns_none(self):
        store = InMemoryAccountStore(ACCOUNTS, SUBSCRIPTIONS)

        self.assertIsNone(store.get_account("acct-does-not-exist"))

    def test_returns_the_next_renewal_not_a_past_one(self):
        subscriptions = [
            {"account_id": "acct-1", "billing_cycle": "monthly", "renewal_date": "2026-11-15"}
        ]
        store = InMemoryAccountStore(ACCOUNTS, subscriptions, today=lambda: date(2026, 12, 6))

        self.assertEqual(store.get_account("acct-1")["renewal_date"], "2026-12-15")


class NextRenewalTests(unittest.TestCase):
    def test_future_date_is_unchanged(self):
        self.assertEqual(next_renewal("2027-01-20", "annual", date(2026, 12, 6)), "2027-01-20")

    def test_renewal_due_today_is_unchanged(self):
        self.assertEqual(next_renewal("2026-12-15", "monthly", date(2026, 12, 15)), "2026-12-15")

    def test_annual_rolls_forward_a_year(self):
        self.assertEqual(next_renewal("2026-10-01", "annual", date(2026, 12, 6)), "2027-10-01")

    def test_month_end_is_clamped_without_drifting(self):
        self.assertEqual(next_renewal("2026-01-31", "monthly", date(2026, 2, 1)), "2026-02-28")
        self.assertEqual(next_renewal("2026-01-31", "monthly", date(2026, 3, 1)), "2026-03-31")


if __name__ == "__main__":
    unittest.main()
