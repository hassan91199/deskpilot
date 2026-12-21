"""Creates the demo logins: one customer per demo account plus one admin (DP-17).

    python -m deskpilot.seed_users

Passwords come from the environment (DEMO_PASSWORD_ACCT1, DEMO_PASSWORD_ACCT2,
DEMO_PASSWORD_ADMIN), at least 12 characters. Any that is not set is generated and
printed once, here. No password is in the repository. Running it again updates the
passwords and signs those users out.
"""

import os
import secrets

from deskpilot.auth import ADMIN, CUSTOMER, hash_password
from deskpilot.auth_store import AuthStore

# (email, role, account id). Customer emails are the seed accounts' own emails.
DEMO_USERS = [
    ("ops@aeonrobotics.example", CUSTOMER, "acct-1"),
    ("billing@blueharborlogistics.example", CUSTOMER, "acct-2"),
    ("admin@acmecloud.example", ADMIN, None),
]
ENV_NAMES = {
    "acct-1": "DEMO_PASSWORD_ACCT1",
    "acct-2": "DEMO_PASSWORD_ACCT2",
    "admin": "DEMO_PASSWORD_ADMIN",
}
MIN_PASSWORD_LENGTH = 12


def seed_users(store: AuthStore, passwords: dict[str, str]) -> None:
    """`passwords` is keyed by account id for customers and "admin" for the admin."""
    for email, role, account_id in DEMO_USERS:
        password = passwords[account_id or "admin"]
        if len(password) < MIN_PASSWORD_LENGTH:
            raise ValueError(f"the password for {email} is shorter than {MIN_PASSWORD_LENGTH}")
        user = store.get_user_by_email(email)
        if user is None:
            store.create_user(email, hash_password(password), role, account_id)
        else:
            store.set_password_hash(user.id, hash_password(password))
            store.delete_user_sessions(user.id)


def main() -> None:  # pragma: no cover - real DB, run by hand
    from deskpilot.config import database_url
    from deskpilot.pg_auth_store import PgAuthStore

    store = PgAuthStore(database_url())
    store.ensure_schema()
    passwords = {}
    for key, env_name in ENV_NAMES.items():
        passwords[key] = os.environ.get(env_name) or ""
        if not passwords[key]:
            passwords[key] = secrets.token_urlsafe(15)
            print(f"{env_name} not set; generated for this run: {passwords[key]}")
    seed_users(store, passwords)
    for email, role, _ in DEMO_USERS:
        print(f"ready: {email} ({role})")


if __name__ == "__main__":  # pragma: no cover
    main()
