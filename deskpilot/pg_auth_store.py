"""Real Postgres implementation of `deskpilot.auth_store.AuthStore`.

Deliberately untouched by the default unit-test gate (AGENTS.md: no network
calls, ever, in `tests/`) — same pattern as `deskpilot.pg_ticket_store`.
"""

from datetime import datetime

import psycopg
from psycopg.errors import UniqueViolation

from deskpilot.auth_store import Session, User


class PgAuthStore:  # pragma: no cover
    def __init__(self, dsn: str) -> None:
        self._dsn = dsn

    def ensure_schema(self) -> None:
        with psycopg.connect(self._dsn) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id SERIAL PRIMARY KEY,
                    email TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL CHECK (role IN ('customer', 'admin')),
                    account_id TEXT,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    kind TEXT NOT NULL,
                    expires_at TIMESTAMPTZ NOT NULL,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
                )
                """
            )

    @staticmethod
    def _user(row) -> User:
        return User(str(row[0]), row[1], row[2], row[3], row[4])

    def create_user(
        self, email: str, password_hash: str, role: str, account_id: str | None
    ) -> User:
        try:
            with psycopg.connect(self._dsn) as conn:
                row = conn.execute(
                    """
                    INSERT INTO users (email, password_hash, role, account_id)
                    VALUES (%s, %s, %s, %s)
                    RETURNING id, email, password_hash, role, account_id
                    """,
                    (email.strip().lower(), password_hash, role, account_id),
                ).fetchone()
        except UniqueViolation as exc:
            raise ValueError("that email already has an account") from exc
        return self._user(row)

    def get_user_by_email(self, email: str) -> User | None:
        with psycopg.connect(self._dsn) as conn:
            row = conn.execute(
                "SELECT id, email, password_hash, role, account_id FROM users WHERE email = %s",
                (email.strip().lower(),),
            ).fetchone()
        return self._user(row) if row else None

    def get_user(self, user_id: str) -> User | None:
        with psycopg.connect(self._dsn) as conn:
            row = conn.execute(
                "SELECT id, email, password_hash, role, account_id FROM users WHERE id = %s",
                (int(user_id),),
            ).fetchone()
        return self._user(row) if row else None

    def set_password_hash(self, user_id: str, password_hash: str) -> None:
        with psycopg.connect(self._dsn) as conn:
            conn.execute(
                "UPDATE users SET password_hash = %s WHERE id = %s", (password_hash, int(user_id))
            )

    def create_session(
        self, token_hash: str, user_id: str, kind: str, expires_at: datetime
    ) -> None:
        with psycopg.connect(self._dsn) as conn:
            conn.execute(
                "INSERT INTO sessions (token_hash, user_id, kind, expires_at) "
                "VALUES (%s, %s, %s, %s)",
                (token_hash, int(user_id), kind, expires_at),
            )

    def get_session(self, token_hash: str) -> Session | None:
        with psycopg.connect(self._dsn) as conn:
            row = conn.execute(
                "SELECT token_hash, user_id, kind, expires_at FROM sessions WHERE token_hash = %s",
                (token_hash,),
            ).fetchone()
        return Session(row[0], str(row[1]), row[2], row[3]) if row else None

    def delete_session(self, token_hash: str) -> None:
        with psycopg.connect(self._dsn) as conn:
            conn.execute("DELETE FROM sessions WHERE token_hash = %s", (token_hash,))

    def delete_user_sessions(self, user_id: str) -> None:
        with psycopg.connect(self._dsn) as conn:
            conn.execute("DELETE FROM sessions WHERE user_id = %s", (int(user_id),))
