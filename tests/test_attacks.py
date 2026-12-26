"""The attack scripts must only ever run against this computer."""
import socket

import pytest

from attacks import lab


@pytest.mark.parametrize("url", ["http://127.0.0.1:8000", "http://localhost:8000/"])
def test_local_targets_are_allowed(url):
    assert lab.check_target(url).startswith("http://")


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com",
        "https://localhost:8000",
        "http://192.168.1.10:8000",
        "http://0.0.0.0:8000",
        "http://localhost.example.com",
        "http://localhost@example.com",
        "http://example.com#localhost",
        "http://user:pw@localhost:8000",
        "http://localhost:8000/path",
        "localhost:8000",
        "",
    ],
)
def test_other_targets_are_refused(url):
    with pytest.raises(SystemExit):
        lab.check_target(url)


def test_redefined_localhost_is_refused(monkeypatch):
    fake = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 80))]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_: fake)
    with pytest.raises(SystemExit):
        lab.check_target("http://localhost:8000")
