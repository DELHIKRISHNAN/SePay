"""Password hashing, sessions and the login rate limiter."""
import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.events import log_event
from app.models import LoginFailure, User, UserSession

COOKIE_NAME = "session"

_hasher = PasswordHasher()  # Argon2id with the library's recommended settings
# Checked when the username does not exist, so both cases take similar time.
_DUMMY_HASH = _hasher.hash(secrets.token_hex(16))


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


# --- Passwords ---------------------------------------------------------------


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(user: User | None, password: str) -> bool:
    try:
        _hasher.verify(user.password_hash if user else _DUMMY_HASH, password)
    except (VerificationError, InvalidHashError):
        return False
    return user is not None


# --- Sessions ----------------------------------------------------------------


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def start_session(
    db: Session, request: Request, response: Response, user: User
) -> None:
    """Create a new random session at every login and set its cookie."""
    token = secrets.token_urlsafe(32)
    now = datetime.now(UTC)
    db.execute(delete(UserSession).where(UserSession.expires_at < now))

    if settings.is_secure:
        # FIX 3: the cookie is hidden from JavaScript, not sent on cross-site
        # requests, and expires in both the browser and the database.
        lifetime = timedelta(minutes=settings.session_minutes)
        expires_at = now + lifetime
        response.set_cookie(
            COOKIE_NAME,
            token,
            max_age=int(lifetime.total_seconds()),
            httponly=True,
            samesite="strict",
            secure=settings.force_secure_cookie or request.url.scheme == "https",
        )
    else:
        # VULNERABLE 3: JavaScript can read this cookie, no SameSite rule is
        # set, and the session never expires on the server.
        expires_at = None
        response.set_cookie(COOKIE_NAME, token, httponly=False, samesite=None)

    db.add(
        UserSession(token_hash=_hash_token(token), user_id=user.id, expires_at=expires_at)
    )
    db.commit()


def end_session(db: Session, request: Request, response: Response) -> None:
    """Delete the session on the server too, so a copied cookie stops working."""
    token = request.cookies.get(COOKIE_NAME, "")
    db.execute(delete(UserSession).where(UserSession.token_hash == _hash_token(token)))
    db.commit()
    response.delete_cookie(COOKIE_NAME)


def get_optional_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        return None
    session = db.get(UserSession, _hash_token(token))
    if session is None:
        return None
    if session.expires_at is None:
        # Sessions made in vulnerable mode are rejected in secure mode.
        if settings.is_secure:
            return None
    elif session.expires_at <= datetime.now(UTC):
        return None
    return db.get(User, session.user_id)


def current_user(user: User | None = Depends(get_optional_user)) -> User:
    if user is None:
        raise HTTPException(status_code=303, headers={"Location": "/login"})
    return user


def admin_user(request: Request, user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        log_event("admin_access_denied", user_id=user.id, ip=client_ip(request))
        raise HTTPException(status_code=403, detail="Admins only")
    return user


# --- Login rate limit --------------------------------------------------------


def reserve_login_attempt(db: Session, username: str, ip: str) -> int | None:
    """FIX 2: allow a few failures per account and per address.

    The attempt is saved as a failure before the password is checked, so many
    simultaneous guesses cannot slip past the count. Returns the row id, or
    None when the limit has been reached.
    """
    now = datetime.now(UTC)
    window_start = now - timedelta(seconds=settings.login_window_seconds)
    db.execute(delete(LoginFailure).where(LoginFailure.created_at < window_start))
    attempt = LoginFailure(username=username, ip=ip, created_at=now)
    db.add(attempt)
    db.commit()

    from_ip = select(func.count()).select_from(LoginFailure).where(LoginFailure.ip == ip)
    ip_count = db.scalar(from_ip)
    account_count = db.scalar(from_ip.where(LoginFailure.username == username))
    if (
        account_count > settings.login_max_failures
        or ip_count > settings.login_max_failures_per_ip
    ):
        # Blocked tries are not counted, so the block ends on time.
        db.delete(attempt)
        db.commit()
        return None
    return attempt.id


def clear_login_failures(db: Session, username: str, ip: str) -> None:
    db.execute(
        delete(LoginFailure).where(
            LoginFailure.username == username, LoginFailure.ip == ip
        )
    )
    db.commit()
