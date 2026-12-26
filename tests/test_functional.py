"""Normal features. Every test here runs in both modes."""
import pytest
from sqlalchemy import select

from app.models import SecurityEvent, User
from tests.helpers import balance, send, transaction_count

pytestmark = pytest.mark.usefixtures("both_modes")


def test_register_login_logout(new_client, db):
    client = new_client()
    form = {"username": "Dave_1", "password": "a-long-password", "role": "admin"}
    assert client.post("/register", data=form).headers["location"] == "/login"

    user = db.scalar(select(User).where(User.username == "dave_1"))
    assert user.role == "user"  # the extra "role" field was ignored
    assert user.password_hash.startswith("$argon2id$")

    assert client.post("/login", data=form).status_code == 303
    assert "₹1,000.00" in client.get("/wallet").text

    old_cookie = client.cookies["session"]
    client.post("/logout")
    client.cookies.set("session", old_cookie)
    assert client.get("/wallet").headers["location"] == "/login"


@pytest.mark.parametrize(
    "username, password",
    [("ab", "a-long-password"), ("bad name", "a-long-password"),
     ("dave", "short"), ("alice", "a-long-password")],
)
def test_bad_registration_is_refused(new_client, username, password):
    response = new_client().post(
        "/register", data={"username": username, "password": password}
    )
    assert response.status_code == 400


def test_wrong_password_and_unknown_user_look_the_same(new_client):
    client = new_client()
    wrong = client.post("/login", data={"username": "alice", "password": "nope"})
    unknown = client.post("/login", data={"username": "nobody", "password": "nope"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.text == unknown.text


@pytest.mark.parametrize("path", ["/wallet", "/transactions", "/transactions/1", "/admin"])
def test_pages_need_login(new_client, path):
    response = new_client().get(path)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"


def test_send_money(login):
    alice, bob = login("alice"), login("bob")
    response = send(alice, "bob", "150.25", "Books")
    assert response.status_code == 303
    assert balance("alice") == 5_000_00 - 150_25
    assert balance("bob") == 3_000_00 + 150_25
    detail = alice.get(response.headers["location"])
    assert "₹150.25" in detail.text
    assert "Books" in bob.get("/transactions").text


@pytest.mark.parametrize(
    "recipient, amount",
    [("nobody", "10"), ("alice", "10"), ("bob", "999999"), ("bob", "abc"),
     ("bob", ""), ("bob", "NaN"), ("bob", "1e99")],
)
def test_bad_transfer_is_refused(login, recipient, amount):
    before = transaction_count()
    assert send(login("alice"), recipient, amount).status_code == 400
    assert balance("alice") == 5_000_00
    assert transaction_count() == before


def test_note_html_is_escaped(login):
    alice = login("alice")
    send(alice, note="<script>alert(1)</script>")
    page = alice.get("/transactions").text
    assert "<script>" not in page
    assert "&lt;script&gt;" in page


def test_admin_page_is_for_admins(login):
    assert login("alice").get("/admin").status_code == 403
    assert "admin_access_denied" in login("admin").get("/admin").text


def test_events_never_contain_secrets(login, new_client, db, caplog):
    alice = login("alice")
    new_client().post("/login", data={"username": "bob", "password": "my-typo-secret"})
    send(alice, key="visible-key-1234567890")
    events = db.scalars(select(SecurityEvent)).all()
    assert {"login_success", "login_failed", "transfer_completed"} <= {
        e.event for e in events
    }
    logged = caplog.text + str([(e.event, e.details) for e in events])
    for secret in (
        "alice-demo-pass-1", "my-typo-secret", "visible-key", alice.cookies["session"]
    ):
        assert secret not in logged


def test_unknown_host_is_refused(new_client):
    response = new_client().get("/health", headers={"host": "evil.example"})
    assert response.status_code == 400
