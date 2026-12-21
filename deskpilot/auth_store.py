"""Users and login sessions (DP-17). `InMemoryAuthStore` is the unit-test double;
`deskpilot.pg_auth_store.PgAuthStore` is the real Postgres one.

Passwords are stored only as argon2id hashes and session tokens only as SHA-256
hashes of the random token the browser holds, so a copy of the database can be
neither read for passwords nor used to take over a session.
"""

from dataclasses import dataclass, replace
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class User:
    id: str
    email: str
    password_hash: str
    role: str  # "customer" | "admin"
    account_id: str | None  # a customer's demo account; None for an admin


@dataclass(frozen=True)
class Session:
    token_hash: str
    user_id: str
    kind: str  # "customer" | "admin": which login page made it
    expires_at: datetime


class AuthStore(Protocol):
    def create_user(
        self, email: str, password_hash: str, role: str, account_id: str | None
    ) -> User: ...

    def get_user_by_email(self, email: str) -> User | None: ...

    def get_user(self, user_id: str) -> User | None: ...

    def set_password_hash(self, user_id: str, password_hash: str) -> None: ...

    def create_session(
        self, token_hash: str, user_id: str, kind: str, expires_at: datetime
    ) -> None: ...

    def get_session(self, token_hash: str) -> Session | None: ...

    def delete_session(self, token_hash: str) -> None: ...

    def delete_user_sessions(self, user_id: str) -> None: ...


class InMemoryAuthStore:
    def __init__(self) -> None:
        self._users: dict[str, User] = {}
        self._sessions: dict[str, Session] = {}

    def create_user(
        self, email: str, password_hash: str, role: str, account_id: str | None
    ) -> User:
        email = email.strip().lower()
        if self.get_user_by_email(email) is not None:
            raise ValueError("that email already has an account")
        user = User(str(len(self._users) + 1), email, password_hash, role, account_id)
        self._users[user.id] = user
        return user

    def get_user_by_email(self, email: str) -> User | None:
        email = email.strip().lower()
        return next((u for u in self._users.values() if u.email == email), None)

    def get_user(self, user_id: str) -> User | None:
        return self._users.get(user_id)

    def set_password_hash(self, user_id: str, password_hash: str) -> None:
        self._users[user_id] = replace(self._users[user_id], password_hash=password_hash)

    def create_session(
        self, token_hash: str, user_id: str, kind: str, expires_at: datetime
    ) -> None:
        self._sessions[token_hash] = Session(token_hash, user_id, kind, expires_at)

    def get_session(self, token_hash: str) -> Session | None:
        return self._sessions.get(token_hash)

    def delete_session(self, token_hash: str) -> None:
        self._sessions.pop(token_hash, None)

    def delete_user_sessions(self, user_id: str) -> None:
        self._sessions = {h: s for h, s in self._sessions.items() if s.user_id != user_id}
