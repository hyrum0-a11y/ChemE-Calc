"""Accounts: username + password, server-side sessions in an HttpOnly cookie.

- Passwords: scrypt (Python stdlib), random salt per user.
- Sessions: a random token in the cookie; only its sha256 is stored, so a copy
  of the database can't be used to log in. 30-day expiry, cleared on logout.
- Sign-up: the first account is always allowed and becomes the admin. After that
  sign-up is closed unless the server's .env sets ALLOW_SIGNUP=true.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import secrets
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import LoginSession, User

COOKIE = "cheme_session"
SESSION_DAYS = 30
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")
MIN_PASSWORD = 8

_SCRYPT = {"n": 2**14, "r": 8, "p": 1}  # ~16 MB, fits the container's memory cap


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, dklen=32, **_SCRYPT)
    return f"scrypt${_SCRYPT['n']}${_SCRYPT['r']}${_SCRYPT['p']}${_b64(salt)}${_b64(dk)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt, dk = stored.split("$")
        if algo != "scrypt":
            return False
        expected = base64.b64decode(dk)
        got = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p),
                             dklen=len(expected))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got, expected)


def signup_allowed(db: Session) -> bool:
    if db.scalar(select(func.count()).select_from(User)) == 0:
        return True
    return os.environ.get("ALLOW_SIGNUP", "").strip().lower() in {"1", "true", "yes"}


def validate_credentials(username: str, password: str) -> None:
    if not USERNAME_RE.match(username):
        raise HTTPException(422, "Username: 3–32 letters, digits, '.', '_' or '-'")
    if len(password) < MIN_PASSWORD:
        raise HTTPException(422, f"Password must be at least {MIN_PASSWORD} characters")


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _aware(dt: datetime) -> datetime:  # SQLite hands back naive datetimes (stored as UTC)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _cookie_secure() -> bool:
    return os.environ.get("COOKIE_SECURE", "true").strip().lower() not in {"0", "false", "no"}


def start_session(db: Session, user: User, response: Response) -> None:
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    db.execute(delete(LoginSession).where(LoginSession.expires_at < now))  # tidy expired ones
    db.add(LoginSession(token_hash=_token_hash(token), user_id=user.id, expires_at=now + timedelta(days=SESSION_DAYS)))
    db.commit()
    response.set_cookie(COOKIE, token, max_age=SESSION_DAYS * 86400, httponly=True, secure=_cookie_secure(),
                        samesite="lax", path="/")


def end_session(db: Session, request: Request, response: Response) -> None:
    token = request.cookies.get(COOKIE)
    if token:
        db.execute(delete(LoginSession).where(LoginSession.token_hash == _token_hash(token)))
        db.commit()
    response.delete_cookie(COOKIE, path="/")


def optional_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    token = request.cookies.get(COOKIE)
    if not token:
        return None
    s = db.get(LoginSession, _token_hash(token))
    if s is None or _aware(s.expires_at) < datetime.now(timezone.utc):
        return None
    return db.get(User, s.user_id)


def current_user(user: User | None = Depends(optional_user)) -> User:
    if user is None:
        raise HTTPException(401, "Sign in to use saved calculations")
    return user


class LoginThrottle:
    """At most `limit` failed logins per username and per client in `window` seconds."""

    def __init__(self, limit: int = 10, window: float = 900):
        self.limit, self.window = limit, window
        self.fails: dict[str, deque[float]] = defaultdict(deque)

    def _recent(self, key: str) -> deque[float]:
        q, cutoff = self.fails[key], time.monotonic() - self.window
        while q and q[0] < cutoff:
            q.popleft()
        return q

    def check(self, *keys: str) -> None:
        if any(len(self._recent(k)) >= self.limit for k in keys):
            raise HTTPException(429, "Too many failed sign-ins. Try again in 15 minutes.")

    def fail(self, *keys: str) -> None:
        for k in keys:
            self._recent(k).append(time.monotonic())

    def reset(self) -> None:
        self.fails.clear()


throttle = LoginThrottle()
