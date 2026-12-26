"""Flaws 1 to 5: present in vulnerable mode, fixed in secure mode.

These are quick checks. The full attack suite comes in Phase 4.
"""
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier

import pytest
from sqlalchemy import update

from app.config import settings
from app.database import SessionLocal
from app.models import LoginFailure, UserSession
from app.services import wallet as service
from tests.helpers import balance, send, transaction_count

ALICE_ID = 2
BOB_TO_CAROL = "/transactions/2"  # alice is not part of this transaction


# Flaw 1: IDOR
def test_idor_vulnerable(login, vulnerable):
    assert "Rent share" in login("alice").get(BOB_TO_CAROL).text


def test_idor_secure(login, secure):
    assert login("alice").get(BOB_TO_CAROL).status_code == 404
    assert "Rent share" in login("bob").get(BOB_TO_CAROL).text


# Flaw 2: brute force
def guess(client, username="bob", password="wrong"):
    return client.post("/login", data={"username": username, "password": password})


def test_brute_force_vulnerable(new_client, vulnerable):
    client = new_client()
    assert [guess(client).status_code for _ in range(10)] == [401] * 10
    assert guess(client, password="Welcome123").status_code == 303


def test_brute_force_secure(new_client, secure, db):
    client = new_client()
    assert [guess(client).status_code for _ in range(7)] == [401] * 5 + [429] * 2
    # Even the right password is refused while blocked.
    assert guess(client, password="Welcome123").status_code == 429
    # After the time window, login works again.
    old = datetime.now(UTC) - timedelta(seconds=settings.login_window_seconds + 1)
    db.execute(update(LoginFailure).values(created_at=old))
    db.commit()
    assert guess(client, password="Welcome123").status_code == 303


def test_password_spraying_secure(new_client, secure):
    client = new_client()
    codes = [guess(client, username=f"user_{n}").status_code for n in range(22)]
    assert codes == [401] * 20 + [429] * 2


# Flaw 3: session cookies
def cookie_header(client):
    response = guess(client, "alice", "alice-demo-pass-1")
    return response.headers["set-cookie"].lower()


def test_cookie_vulnerable(new_client, vulnerable):
    header = cookie_header(new_client())
    for flag in ("httponly", "samesite", "max-age", "secure"):
        assert flag not in header


def test_cookie_secure(new_client, secure):
    header = cookie_header(new_client())
    assert "httponly" in header
    assert "samesite=strict" in header
    assert "max-age=1800" in header
    assert "secure" not in header  # plain HTTP on localhost


def test_cookie_is_secure_under_https(new_client, secure):
    client = new_client()
    client.base_url = "https://testserver"
    assert "secure" in cookie_header(client)


def test_expired_session_secure(login, secure, db):
    alice = login("alice")
    assert alice.get("/wallet").status_code == 200
    db.execute(update(UserSession).values(expires_at=datetime.now(UTC)))
    db.commit()
    assert alice.get("/wallet").status_code == 303


def test_vulnerable_session_is_refused_in_secure_mode(login, vulnerable, monkeypatch):
    alice = login("alice")
    monkeypatch.setattr(settings, "app_mode", "secure")
    assert alice.get("/wallet").status_code == 303


def test_cross_origin_post_secure(login, secure):
    alice = login("alice")
    alice.headers["origin"] = "http://localhost:9999"
    assert send(alice).status_code == 403
    alice.headers["origin"] = "http://testserver"
    assert send(alice).status_code == 303


# Flaw 4: negative amounts
def test_negative_amount_vulnerable(login, vulnerable):
    send(login("alice"), "bob", "-500")
    assert balance("alice") == 5_500_00
    assert balance("bob") == 2_500_00


@pytest.mark.parametrize("amount", ["-500", "0", "0.001", "1e3", "+5", "100000.01", "५"])
def test_strict_amount_secure(login, secure, amount):
    assert send(login("alice"), "bob", amount).status_code == 400
    assert balance("alice") == 5_000_00


# Flaw 5: repeated transfers
def test_repeat_vulnerable(login, vulnerable):
    alice, key = login("alice"), str(uuid.uuid4())
    send(alice, key=key)
    send(alice, key=key)
    assert balance("alice") == 4_800_00  # paid twice


def test_repeat_secure(login, secure):
    alice, key = login("alice"), str(uuid.uuid4())
    first, second = send(alice, key=key), send(alice, key=key)
    assert first.headers["location"] == second.headers["location"]
    assert balance("alice") == 4_900_00  # paid once
    # The same key with different details is an error, not a silent success.
    assert send(alice, amount="200", key=key).status_code == 400
    assert send(alice, key="short").status_code == 400


def run_together(keys: list[str], amount: int) -> int:
    """Send one transfer per key at the same moment. Returns new transfers."""
    barrier = Barrier(len(keys))

    def one(key: str) -> bool:
        with SessionLocal() as db:
            barrier.wait()
            try:
                return service.transfer(db, ALICE_ID, "bob", amount, "", key)[1]
            except service.TransferError:
                return False

    with ThreadPoolExecutor(len(keys)) as pool:
        return sum(pool.map(one, keys))


def test_simultaneous_repeats_secure(secure):
    before = transaction_count()
    assert run_together([str(uuid.uuid4())] * 8, 100_00) == 1
    assert transaction_count() == before + 1
    assert balance("alice") == 4_900_00


def test_simultaneous_transfers_cannot_overspend_secure(secure):
    # Alice has 5000, so only one of these 3000 transfers can succeed.
    assert run_together([str(uuid.uuid4()) for _ in range(8)], 3_000_00) == 1
    assert balance("alice") == 2_000_00
    assert balance("bob") == 6_000_00
