import httpx
import pytest

from openterm import USER_AGENT
from openterm.cache import Cache
from openterm.config import DEFAULT_WATCHLIST, Settings, Store
from openterm.errors import NotFoundError, SourceError
from openterm.net import Fetcher
from openterm.ratelimit import RateLimits, TokenBucket


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def test_cache_ttl_and_stale() -> None:
    clock = FakeClock()
    cache = Cache(":memory:", clock=clock)
    cache.set("k", {"a": 1}, ttl=10)
    assert cache.get("k") == {"a": 1}
    clock.now += 11
    assert cache.get("k") is None
    hit = cache.lookup("k")
    assert hit is not None and not hit.fresh and hit.value == {"a": 1}
    assert cache.stats() == {"entries": 1, "fresh": 0}
    assert cache.clear() == 1 and cache.lookup("k") is None


def test_cache_persists_on_disk(tmp_path) -> None:
    Cache(tmp_path / "c.sqlite").set("x", [1, 2], 60)
    assert Cache(tmp_path / "c.sqlite").get("x") == [1, 2]


def test_token_bucket_waits_when_empty() -> None:
    clock = FakeClock()
    bucket = TokenBucket(rate=2, capacity=2, clock=clock, sleep=clock.sleep)
    assert bucket.acquire() == 0 and bucket.acquire() == 0
    waited = bucket.acquire()
    assert waited == pytest.approx(0.5)


def test_rate_limits_defaults() -> None:
    limits = RateLimits()
    assert limits.bucket("sec").rate <= 10  # SEC fair access limit
    assert limits.bucket("sec") is limits.bucket("sec")


def _fetcher(handler, **kw) -> Fetcher:
    return Fetcher(transport=httpx.MockTransport(handler), backoff=0, **kw)


def test_fetcher_sends_app_user_agent_without_email() -> None:
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["ua"] = request.headers["user-agent"]
        return httpx.Response(200, json={"ok": True})

    assert _fetcher(handler).get_json("sec", "https://data.sec.gov/x") == {"ok": True}
    assert seen["ua"] == USER_AGENT == "openterm/0.1.0 (open-source research tool)"
    assert "@" not in seen["ua"]


def test_fetcher_retries_server_errors() -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(503) if len(calls) < 3 else httpx.Response(200, text="fine")

    assert _fetcher(handler).get_text("fred", "https://example.test/a") == "fine"
    assert len(calls) == 3


def test_fetcher_404_and_4xx() -> None:
    with pytest.raises(NotFoundError):
        _fetcher(lambda r: httpx.Response(404)).get_text("sec", "https://example.test/missing")
    with pytest.raises(SourceError, match="HTTP 403"):
        _fetcher(lambda r: httpx.Response(403)).get_text("sec", "https://example.test/forbidden")


def test_fetcher_network_error_triggers_cooldown() -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        raise httpx.ConnectError("down")

    f = _fetcher(handler)
    with pytest.raises(SourceError, match="network error"):
        f.get_text("fred", "https://example.test/a")
    assert len(calls) == 2
    with pytest.raises(SourceError, match="retry in"):
        f.get_text("fred", "https://example.test/a")
    assert len(calls) == 2  # no new request during cooldown


def test_fetcher_offline_mode() -> None:
    with pytest.raises(SourceError, match="offline"):
        _fetcher(lambda r: httpx.Response(200), offline=True).get_text("sec", "https://example.test/")


def test_store_settings_and_watchlists(store: Store, monkeypatch) -> None:
    assert store.watchlist() == DEFAULT_WATCHLIST
    store.save_settings(Settings(refresh_seconds=10, extra={"theme": "harbor"}))
    loaded = store.load_settings()
    assert loaded.refresh_seconds == 10 and loaded.extra == {"theme": "harbor"}
    monkeypatch.setenv("OPENTERM_OFFLINE", "1")
    assert store.load_settings().offline
    assert store.add_to_watchlist(["amd", "AAPL"], "tech") == ["AMD", "AAPL"]
    assert store.remove_from_watchlist(["AMD"], "tech") == ["AAPL"]
    assert set(store.watchlists()) == {"default", "tech"}


def test_store_ignores_corrupt_files(store: Store) -> None:
    store.watchlists_path.write_text("{not json")
    store.config_path.write_text("[]")
    assert store.watchlist() == DEFAULT_WATCHLIST
    assert store.load_settings().refresh_seconds == 30
