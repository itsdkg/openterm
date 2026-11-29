"""Shared fixtures. The whole suite runs offline: outbound sockets are blocked."""

from __future__ import annotations

import socket
from datetime import date
from pathlib import Path

import pytest

from openterm.cache import Cache
from openterm.config import Settings, Store
from openterm.core import Terminal
from openterm.sources.demo import DemoProvider
from openterm.sources.fixtures import FixtureFetcher

FIXTURES = Path(__file__).resolve().parents[1] / "src" / "openterm" / "fixtures"


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    real_connect = socket.socket.connect

    def guarded(self: socket.socket, address: object) -> object:
        host = address[0] if isinstance(address, tuple) else address
        if host not in ("127.0.0.1", "::1", "localhost") and not str(host).startswith("/"):
            raise RuntimeError(f"network access blocked in tests: {address}")
        return real_connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", guarded)


@pytest.fixture
def store(tmp_path: Path) -> Store:
    return Store(tmp_path / "home")


@pytest.fixture
def terminal(store: Store) -> Terminal:
    settings = Settings(demo=True)
    return Terminal(
        store,
        settings,
        market=DemoProvider(),
        fetcher=FixtureFetcher(),
        cache=Cache(":memory:"),
        today=lambda: date(2026, 11, 29),
    )
