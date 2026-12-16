"""Login for the demo product (DP-17): argon2id password hashes, server-side sessions.

`AuthService.login` checks a password and returns a random session token (the
browser keeps it in an HttpOnly cookie; only its SHA-256 hash is stored).
`authenticate` turns a token back into a user. There are two kinds of login,
`customer` and `admin`, each with its own cookie and lifetime, and a session of
one kind never works for the other. Not in scope, and said so in the README:
password reset, email verification, 2FA and SSO.
"""

import hashlib
import secrets
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from deskpilot.auth_store import AuthStore, User

CUSTOMER = "customer"
ADMIN = "admin"

SESSION_LIFETIME = {CUSTOMER: timedelta(hours=8), ADMIN: timedelta(hours=1)}
COOKIE_NAMES = {CUSTOMER: "dp_session", ADMIN: "dp_admin"}

_hasher = PasswordHasher()
# Checked when the email is unknown or has the wrong role, so a wrong guess takes
# as long as a real one.
_DUMMY_HASH = _hasher.hash("no such user")

Clock = Callable[[], datetime]


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class TooManyAttempts(Exception):
    pass


class LoginLimiter:
    """Locks an email after `max_failures` failed logins inside `window`."""

    def __init__(
        self,
        max_failures: int = 5,
        window: timedelta = timedelta(minutes=5),
        clock: Clock = _utcnow,
    ) -> None:
        self._max, self._window, self._clock = max_failures, window, clock
        self._failures: dict[str, list[datetime]] = {}

    def _recent(self, key: str) -> list[datetime]:
        cutoff = self._clock() - self._window
        recent = [t for t in self._failures.get(key, []) if t > cutoff]
        self._failures[key] = recent
        return recent

    def blocked(self, key: str) -> bool:
        return len(self._recent(key)) >= self._max

    def failed(self, key: str) -> None:
        self._recent(key).append(self._clock())

    def succeeded(self, key: str) -> None:
        self._failures.pop(key, None)


class AuthService:
    def __init__(
        self, store: AuthStore, clock: Clock = _utcnow, limiter: LoginLimiter | None = None
    ) -> None:
        self._store = store
        self._clock = clock
        self._limiter = limiter or LoginLimiter(clock=clock)

    def login(self, email: str, password: str, kind: str) -> str | None:
        """A session token, or None for any wrong email, password or role (same answer for all)."""
        key = f"{kind}:{email.strip().lower()}"
        if self._limiter.blocked(key):
            raise TooManyAttempts(key)
        user = self._store.get_user_by_email(email)
        if user is None or user.role != kind:
            verify_password(_DUMMY_HASH, password)
            self._limiter.failed(key)
            return None
        if not verify_password(user.password_hash, password):
            self._limiter.failed(key)
            return None
        self._limiter.succeeded(key)
        token = secrets.token_urlsafe(32)
        self._store.create_session(
            hash_token(token), user.id, kind, self._clock() + SESSION_LIFETIME[kind]
        )
        return token

    def authenticate(self, token: str | None, kind: str) -> User | None:
        if not token:
            return None
        session = self._store.get_session(hash_token(token))
        if session is None or session.kind != kind:
            return None
        if session.expires_at <= self._clock():
            self._store.delete_session(session.token_hash)
            return None
        user = self._store.get_user(session.user_id)
        if user is None or user.role != kind:
            return None
        return user

    def logout(self, token: str | None) -> None:
        if token:
            self._store.delete_session(hash_token(token))
