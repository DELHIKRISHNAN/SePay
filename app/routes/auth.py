"""Register, login and logout."""
import re

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.events import log_event
from app.models import User, Wallet
from app.security import (
    clear_login_failures,
    client_ip,
    end_session,
    get_optional_user,
    hash_password,
    reserve_login_attempt,
    start_session,
    verify_password,
)
from app.templating import render

router = APIRouter()

STARTING_BALANCE = 1_000_00  # fake paise given to each new user
_USERNAME = re.compile(r"[a-z0-9_]{3,30}")


@router.get("/register")
def register_form(request: Request):
    return render(request, "register.html")


@router.post("/register")
def register(
    request: Request,
    username: str = Form(""),
    password: str = Form(""),
    db: Session = Depends(get_db),
):
    username = username.strip().lower()
    error = None
    if not _USERNAME.fullmatch(username):
        error = "Username must be 3 to 30 letters, digits or underscores."
    elif not 10 <= len(password) <= 128:
        error = "Password must be 10 to 128 characters."
    else:
        # The role is always "user". It is never read from the form.
        user = User(username=username, password_hash=hash_password(password), role="user")
        user.wallet = Wallet(balance=STARTING_BALANCE)
        db.add(user)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            error = "That username is taken."
    if error:
        return render(request, "register.html", error=error, status_code=400)

    log_event("user_registered", user_id=user.id, ip=client_ip(request))
    return RedirectResponse("/login", status_code=303)


@router.get("/login")
def login_form(request: Request, user: User | None = Depends(get_optional_user)):
    if user:
        return RedirectResponse("/wallet", status_code=303)
    return render(request, "login.html")


@router.post("/login")
def login(
    request: Request,
    username: str = Form(""),
    password: str = Form(""),
    db: Session = Depends(get_db),
):
    ip = client_ip(request)
    username = username.strip().lower()
    if not _USERNAME.fullmatch(username) or len(password) > 128:
        return render(
            request, "login.html", error="Wrong username or password.", status_code=401
        )

    user = db.scalar(select(User).where(User.username == username))
    user_id = user.id if user else None

    # VULNERABLE 2: vulnerable mode skips this block, so passwords can be
    # guessed without any limit.
    if settings.is_secure and reserve_login_attempt(db, username, ip) is None:
        log_event("login_rate_limited", user_id=user_id, ip=ip)
        response = render(
            request,
            "login.html",
            error="Too many failed logins. Try again in a few minutes.",
            status_code=429,
        )
        response.headers["Retry-After"] = str(settings.login_window_seconds)
        return response

    if not verify_password(user, password):
        # The typed username is not logged: people sometimes type their
        # password into the username box.
        log_event("login_failed", user_id=user_id, ip=ip, known_user=user is not None)
        return render(
            request, "login.html", error="Wrong username or password.", status_code=401
        )

    if settings.is_secure:
        clear_login_failures(db, username, ip)
    response = RedirectResponse("/wallet", status_code=303)
    start_session(db, request, response, user)
    log_event("login_success", user_id=user.id, ip=ip)
    return response


@router.post("/logout")
def logout(
    request: Request,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    response = RedirectResponse("/login", status_code=303)
    end_session(db, request, response)
    if user:
        log_event("logout", user_id=user.id, ip=client_ip(request))
    return response
