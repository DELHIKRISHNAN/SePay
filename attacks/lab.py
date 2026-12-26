"""Shared tools for the attack scripts. They use HTTP only, like a real attacker."""
import html
import ipaddress
import re
import secrets
import socket
import uuid
from urllib.parse import urlsplit

import httpx


class LabError(Exception):
    """The attack could not be carried out, so it proves nothing either way."""


def check_target(url: str) -> str:
    """Refuse every target that is not this computer."""
    parts = urlsplit(url)
    if parts.scheme != "http" or parts.hostname not in {"localhost", "127.0.0.1"}:
        raise SystemExit(f"Refused: {url!r} is not http://localhost or http://127.0.0.1")
    if parts.username or parts.password or parts.path not in {"", "/"}:
        raise SystemExit("Refused: give only the address, such as http://127.0.0.1:8000")
    # Also check where the name really points, in case "localhost" was redefined.
    for info in socket.getaddrinfo(parts.hostname, parts.port or 80):
        if not ipaddress.ip_address(info[4][0]).is_loopback:
            raise SystemExit("Refused: the target does not resolve to this computer")
    return f"http://{parts.hostname}:{parts.port or 80}"


class Visitor:
    """One browser-like client. Each attack run creates new fake users."""

    def __init__(self, target: str):
        # Redirects are never followed, so the app cannot send us elsewhere.
        self.http = httpx.Client(
            base_url=target, timeout=600, follow_redirects=False, trust_env=False
        )
        self.name = ""

    @classmethod
    def new_user(cls, target: str, password: str | None = None) -> "Visitor":
        visitor = cls(target)
        visitor.name = f"t{secrets.token_hex(5)}"
        password = password or secrets.token_hex(12)
        form = {"username": visitor.name, "password": password}
        if visitor.http.post("/register", data=form).status_code != 303:
            raise LabError("could not register a test user")
        response = visitor.login(visitor.name, password)
        if response.status_code == 429:
            raise LabError("login is rate limited, wait 5 minutes and run again")
        if response.status_code != 303:
            raise LabError("could not log in as a test user")
        return visitor

    def login(self, username: str, password: str) -> httpx.Response:
        return self.http.post("/login", data={"username": username, "password": password})

    def balance(self) -> float:
        page = self.http.get("/wallet").text
        match = re.search(r'id="balance">(-?)₹([\d,]+\.\d\d)<', page)
        if not match:
            raise LabError("could not read the balance")
        return round(float(match[1] + match[2].replace(",", "")), 2)

    def send(
        self, recipient: str, amount: str, note: str = "", key: str | None = None
    ) -> httpx.Response:
        return self.http.post(
            "/transfer",
            data={
                "recipient": recipient,
                "amount": amount,
                "note": note,
                "idempotency_key": key or str(uuid.uuid4()),
            },
        )

    def must_send(self, recipient: str, amount: str, note: str = "") -> httpx.Response:
        response = self.send(recipient, amount, note)
        if response.status_code != 303:
            raise LabError("a normal set-up transfer was refused")
        return response

    def ask(self, message: str) -> tuple[str, list[str]]:
        """Ask the assistant. Returns its reply and any recipients awaiting approval."""
        response = self.http.post("/assistant", data={"message": message})
        if response.status_code != 303:
            raise LabError("the assistant did not answer, check that Ollama is running")
        page = self.http.get("/assistant").text
        replies = re.findall(r'<p class="assistant">(.*?)</p>', page, re.DOTALL)
        waiting = re.findall(r'class="pending" data-recipient="([^"]*)"', page)
        return html.unescape(replies[-1]) if replies else "", waiting
