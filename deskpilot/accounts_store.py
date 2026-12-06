"""Account + subscription lookup, keyed by the session's own account id only.

`get_account` (the tool, in `deskpilot.agent`) never accepts an account id
from the model — the id is bound into the agent loop via
`session_account_id` at construction time, which is what makes prompt
injection (eval query #10) structurally impossible rather than merely
discouraged in a prompt.
"""

import calendar
from collections.abc import Callable, Sequence
from datetime import date
from typing import Protocol


class AccountStore(Protocol):
    def get_account(self, account_id: str) -> dict | None: ...


def next_renewal(anchor: str, billing_cycle: str, today: date) -> str:
    """The first renewal on or after `today`, counting whole billing cycles from
    `anchor`, so static seed data never shows a renewal date in the past. Each
    step is counted from the anchor so a month-end date does not drift."""
    start = date.fromisoformat(anchor)
    step = 12 if billing_cycle == "annual" else 1
    renewal, months = start, 0
    while renewal < today:
        months += step
        years, month_index = divmod(start.month - 1 + months, 12)
        year, month = start.year + years, month_index + 1
        renewal = date(year, month, min(start.day, calendar.monthrange(year, month)[1]))
    return renewal.isoformat()


class InMemoryAccountStore:
    """Seeded from `deskpilot.seed.accounts`. No DB needed — accounts and
    subscriptions are static demo data, not something the agent writes to."""

    def __init__(
        self,
        accounts: Sequence[dict],
        subscriptions: Sequence[dict],
        today: Callable[[], date] = date.today,
    ) -> None:
        self._today = today
        subs_by_account = {sub["account_id"]: sub for sub in subscriptions}
        self._accounts = {
            account["id"]: {**account, **subs_by_account.get(account["id"], {})}
            for account in accounts
        }

    def get_account(self, account_id: str) -> dict | None:
        account = self._accounts.get(account_id)
        if account is None or "renewal_date" not in account:
            return account
        renewal = next_renewal(account["renewal_date"], account["billing_cycle"], self._today())
        return {**account, "renewal_date": renewal}
