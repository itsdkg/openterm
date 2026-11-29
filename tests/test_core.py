from typing import Any

import pytest

from openterm.cache import Cache
from openterm.config import Settings
from openterm.core import Terminal
from openterm.errors import SourceError
from openterm.sources.demo import DemoProvider
from openterm.sources.fixtures import FixtureFetcher


@pytest.mark.parametrize(
    ("line", "kind"),
    [
        ("AAPL DES", "profile"),
        ("AAPL GP 6M", "chart"),
        ("AAPL GP 1D", "chart"),
        ("AAPL FA", "tables"),
        ("AAPL HDS", "tables"),
        ("AAPL FIL", "table"),
        ("NEWS AAPL", "news"),
        ("WEI", "quotes"),
        ("FX", "quotes"),
        ("CRV", "curve"),
        ("WATCH", "quotes"),
        ("CMP AAPL MSFT NVDA 1Y", "compare"),
        ("MSFT Q", "quotes"),
        ("HELP", "help"),
        ("NOPE NOPE", "message"),
    ],
)
def test_every_function_returns_a_view(terminal: Terminal, line: str, kind: str) -> None:
    view = terminal.execute(line)
    assert view.kind == kind, view.data
    assert view.to_dict()["kind"] == kind


def test_chart_stats(terminal: Terminal) -> None:
    view = terminal.execute("AAPL GP 1Y")
    stats = view.data["stats"]
    assert stats["bars"] == len(view.data["bars"]) == 252
    assert stats["low"] <= stats["last"] <= stats["high"]
    assert view.command == "AAPL GP 1Y"
    assert "bundled sample" not in view.source  # synthetic prices are labelled as demo already


def test_curve_from_fred_fixture(terminal: Terminal) -> None:
    view = terminal.execute("CRV")
    assert view.data["date"] == "2026-11-27"
    assert view.data["spreads"]["10Y-2Y (bp)"] == pytest.approx(25.0)
    assert view.source.startswith("FRED")


class FredDown(FixtureFetcher):
    def get_text(self, source: str, url: str, params: Any = None, timeout: Any = None) -> str:
        if source == "fred":
            raise SourceError("fred", "network error (ConnectTimeout)")
        return super().get_text(source, url, params, timeout)


def test_curve_falls_back_to_treasury(store) -> None:
    term = Terminal(store, Settings(demo=True), market=DemoProvider(), fetcher=FredDown(), cache=Cache())
    view = term.execute("CRV")
    assert view.kind == "curve" and view.source.startswith("US Treasury")
    assert any("FRED unavailable" in n for n in view.notes)


def test_fundamentals_from_sec_and_missing_filer(terminal: Terminal) -> None:
    view = terminal.execute("AAPL FA")
    assert view.source.startswith("SEC EDGAR")
    missing = terminal.execute("ZZTOP FA")
    assert missing.kind == "message" and missing.data["level"] == "warning"


class Flaky(DemoProvider):
    def __init__(self) -> None:
        super().__init__()
        self.fail = False

    def history(self, symbol: str, period: str) -> list[dict[str, Any]]:
        if self.fail:
            raise SourceError("Yahoo", "network error")
        return super().history(symbol, period)


def test_stale_cache_is_served_when_source_fails(store) -> None:
    now = [1000.0]
    market = Flaky()
    term = Terminal(store, Settings(), market=market, fetcher=FixtureFetcher(), cache=Cache(clock=lambda: now[0]))
    fresh = term.execute("AAPL GP 1M")
    assert not fresh.stale
    market.fail = True
    now[0] += 10 * 3600  # cache entry has expired
    stale = term.execute("AAPL GP 1M")
    assert stale.stale and stale.data["bars"] == fresh.data["bars"]
    assert any("cached data" in n for n in stale.notes)
    error = term.execute("MSFT GP 1M")  # nothing cached: a clear error instead of a crash
    assert error.kind == "message" and "unavailable" in error.title


def test_watchlist_add_remove_persist(terminal: Terminal) -> None:
    view = terminal.execute("WATCH ADD AMD @tech")
    assert [q["symbol"] for q in view.data] == ["AMD"]
    terminal.execute("WATCH ADD INTC @tech")
    view = terminal.execute("WATCH RM AMD @tech")
    assert [q["symbol"] for q in view.data] == ["INTC"]
    assert terminal.store.watchlist("tech") == ["INTC"]
    empty = terminal.execute("WATCH nothing")
    assert empty.kind == "message"


def test_compare_table(terminal: Terminal) -> None:
    view = terminal.execute("CMP AAPL MSFT 6M")
    rows = view.data["table"]["rows"]
    assert [r[0] for r in rows] == ["AAPL", "MSFT"]
    assert rows[0][5] == pytest.approx(1.0)
    assert all(v[0][1] == 100.0 for v in view.data["lines"].values())


def test_compare_needs_two_with_data(terminal: Terminal) -> None:
    view = terminal.execute("CMP AAPL ZZNONE")
    assert view.kind == "message" and "at least two" in view.data["text"]
