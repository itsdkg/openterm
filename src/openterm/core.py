"""The shared core: parse a command, fetch through the cache, return a ``View``.

The TUI and the web server both call ``Terminal.execute``; neither talks to a
data source directly.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Protocol

from . import analytics
from .cache import Cache
from .commands import FUNCTIONS, Command, parse
from .config import Settings, Store
from .errors import CommandError, NotFoundError, OpenTermError, SourceError
from .models import View
from .net import Fetcher
from .ratelimit import RateLimits
from .sources import edgar, rates
from .sources.demo import DemoProvider
from .sources.fixtures import FixtureFetcher
from .sources.yahoo import PERIOD_MAP, YahooProvider, quote_from_bars
from .universe import FX_PAIRS, WORLD_INDICES

# Cache lifetimes in seconds.
TTL = {
    "quotes": 20,
    "intraday": 120,
    "daily": 3600,
    "profile": 86400,
    "holders": 86400,
    "news": 900,
    "financials": 86400,
    "curve": 6 * 3600,
    "tickers": 7 * 86400,
    "facts": 86400,
    "filings": 3600,
}


class MarketProvider(Protocol):
    name: str

    def history(self, symbol: str, period: str) -> list[dict[str, Any]]: ...
    def batch_history(self, symbols: list[str], period: str = "5D") -> dict[str, list[dict[str, Any]]]: ...
    def info(self, symbol: str) -> dict[str, Any]: ...
    def holders(self, symbol: str) -> list[dict[str, Any]]: ...
    def news(self, symbol: str) -> list[dict[str, Any]]: ...
    def financials(self, symbol: str) -> dict[str, Any] | None: ...


@dataclass
class Fetched:
    value: Any
    stale: bool
    stored_at: float
    error: str = ""


class Terminal:
    def __init__(
        self,
        store: Store | None = None,
        settings: Settings | None = None,
        market: MarketProvider | None = None,
        fetcher: Fetcher | FixtureFetcher | None = None,
        cache: Cache | None = None,
        today: Callable[[], date] = date.today,
    ) -> None:
        self.store = store or Store()
        self.settings = settings or self.store.load_settings()
        self.limits = RateLimits()
        if market is None:
            if self.settings.demo:
                market = DemoProvider()
            else:
                market = YahooProvider(self.limits, self.store.home / "yfinance", offline=self.settings.offline)
        self.market = market
        if fetcher is None:
            if self.settings.demo:
                fetcher = FixtureFetcher()
            else:
                fetcher = Fetcher(
                    self.limits,
                    user_agent=self.settings.sec_user_agent,
                    timeout=self.settings.http_timeout,
                    offline=self.settings.offline,
                )
        self.fetcher: Fetcher | FixtureFetcher = fetcher
        if cache is None:
            cache = Cache(":memory:") if self.settings.demo else Cache(self.store.cache_path)
        self.cache = cache
        self.today = today

    # ------------------------------------------------------------------ plumbing
    def _cached(self, key: str, ttl: float, producer: Callable[[], Any]) -> Fetched:
        hit = self.cache.lookup(key)
        if hit and hit.fresh:
            return Fetched(hit.value, False, hit.stored_at)
        try:
            value = producer()
        except SourceError as exc:
            if hit is not None:
                return Fetched(hit.value, True, hit.stored_at, error=str(exc))
            raise
        self.cache.set(key, value, ttl)
        return Fetched(value, False, time.time())

    @staticmethod
    def _stale_note(f: Fetched) -> list[str]:
        if not f.stale:
            return []
        when = datetime.fromtimestamp(f.stored_at).strftime("%Y-%m-%d %H:%M")
        return [f"Offline or source error ({f.error}). Showing cached data from {when}."]

    def execute(self, line: str) -> View:
        """Parse and run one command line. Never raises for user or network errors."""
        try:
            cmd = parse(line)
        except CommandError as exc:
            return _message("Command error", str(exc), "error", line)
        return self.run(cmd)

    def run(self, cmd: Command) -> View:
        handlers: dict[str, Callable[[Command], View]] = {
            "DES": lambda c: self.describe(c.symbol or ""),
            "GP": lambda c: self.chart(c.symbol or "", c.period or self.settings.default_period),
            "FA": lambda c: self.fundamentals(c.symbol or ""),
            "HDS": lambda c: self.holders(c.symbol or ""),
            "FIL": lambda c: self.filings(c.symbol or ""),
            "NEWS": lambda c: self.news(c.symbol or "SPY"),
            "Q": lambda c: self.board([(c.symbol or "", c.symbol or "", "")], f"{c.symbol} quote"),
            "CMP": lambda c: self.compare(list(c.symbols), c.period or self.settings.default_period),
            "WEI": lambda c: self.board(WORLD_INDICES, "World equity indices"),
            "FX": lambda c: self.board(FX_PAIRS, "Major currencies"),
            "CRV": lambda c: self.curve(),
            "WATCH": self.watch,
            "HELP": lambda c: self.help(),
        }
        try:
            view = handlers[cmd.function](cmd)
        except NotFoundError as exc:
            view = _message("No data", str(exc), "warning", cmd.raw)
        except SourceError as exc:
            view = _message(
                "Data source unavailable",
                f"{exc}. Check your connection; cached results are used when available.",
                "error",
                cmd.raw,
            )
        except OpenTermError as exc:
            view = _message("Error", str(exc), "error", cmd.raw)
        view.command = cmd.canonical()
        if self.settings.demo and view.source and "Demo" not in view.source:
            view.source += " (bundled sample)"
        return view

    # ------------------------------------------------------------------ market data
    def history(self, symbol: str, period: str) -> Fetched:
        _, interval = PERIOD_MAP[period]
        ttl = TTL["intraday"] if interval.endswith("m") else TTL["daily"]
        return self._cached(f"hist:{symbol}:{period}", ttl, lambda: self.market.history(symbol, period))

    def describe(self, symbol: str) -> View:
        prof = self._cached(f"info:{symbol}", TTL["profile"], lambda: self.market.info(symbol))
        data: dict[str, Any] = {"profile": prof.value, "spark": [], "spark_dates": []}
        notes = self._stale_note(prof)
        try:
            bars = self.history(symbol, "3M").value
            data["spark"] = [b["close"] for b in bars]
            data["spark_dates"] = [b["date"] for b in bars]
        except OpenTermError:
            notes.append("3 month price line unavailable.")
        p = prof.value
        if p.get("price") is not None and p.get("previous_close"):
            data["change"] = p["price"] - p["previous_close"]
            data["change_pct"] = data["change"] / p["previous_close"] * 100
        return View("profile", f"{symbol}  {p['name']}", data, self.market.name, prof.stale, notes)

    def chart(self, symbol: str, period: str) -> View:
        f = self.history(symbol, period)
        bars = f.value
        closes = [b["close"] for b in bars]
        _, interval = PERIOD_MAP[period]
        stats = {
            "last": closes[-1],
            "first": closes[0],
            "change_pct": analytics.total_return(closes),
            "high": max((b["high"] or b["close"]) for b in bars),
            "low": min((b["low"] or b["close"]) for b in bars),
            "volatility_pct": analytics.volatility(closes, analytics.periods_per_year(interval)),
            "max_drawdown_pct": analytics.max_drawdown(closes),
            "bars": len(bars),
        }
        data = {"symbol": symbol, "period": period, "interval": interval, "bars": bars, "stats": stats}
        return View("chart", f"{symbol}  price  {period}", data, self.market.name, f.stale, self._stale_note(f))

    def board(self, universe: list[tuple[str, str, str]], title: str) -> View:
        symbols = [s for s, _, _ in universe]
        key = "quotes:" + ",".join(sorted(symbols))
        f = self._cached(key, TTL["quotes"], lambda: self.market.batch_history(symbols, "5D"))
        quotes = [quote_from_bars(s, f.value.get(s, []), name, group) for s, name, group in universe]
        missing = [q["symbol"] for q in quotes if q["price"] is None]
        notes = self._stale_note(f)
        if missing and len(missing) == len(quotes):
            raise NotFoundError(f"No quotes for {', '.join(missing)}")
        if missing:
            notes.append(f"No data for: {', '.join(missing)}")
        return View("quotes", title, quotes, self.market.name, f.stale, notes)

    def watch(self, cmd: Command) -> View:
        action = cmd.args[0] if cmd.args else ""
        if action in {"ADD", "RM"}:
            name = cmd.args[1].lower() if len(cmd.args) > 1 else "default"
            if action == "ADD":
                self.store.add_to_watchlist(list(cmd.symbols), name)
            else:
                self.store.remove_from_watchlist(list(cmd.symbols), name)
        else:
            name = action.lower() or "default"
        symbols = self.store.watchlist(name)
        if not symbols:
            lists = ", ".join(self.store.watchlists())
            return _message(
                f"Watchlist '{name}' is empty", f"Add tickers with WATCH ADD AAPL @{name}. Lists: {lists}", "info"
            )
        view = self.board([(s, s, "") for s in symbols], f"Watchlist: {name}")
        view.notes.append(f"Auto refresh every {self.settings.refresh_seconds}s. Quotes are delayed.")
        return view

    def holders(self, symbol: str) -> View:
        f = self._cached(f"holders:{symbol}", TTL["holders"], lambda: self.market.holders(symbol))
        return View("tables", f"{symbol}  holders", f.value, self.market.name, f.stale, self._stale_note(f))

    def news(self, symbol: str) -> View:
        f = self._cached(f"news:{symbol}", TTL["news"], lambda: self.market.news(symbol))
        if not f.value:
            raise NotFoundError(f"No headlines for {symbol}")
        return View("news", f"{symbol}  news", f.value, self.market.name, f.stale, self._stale_note(f))

    def compare(self, symbols: list[str], period: str) -> View:
        _, interval = PERIOD_MAP[period]
        series: dict[str, list[tuple[str, float]]] = {}
        notes: list[str] = []
        stale = False
        for s in symbols:
            try:
                f = self.history(s, period)
            except NotFoundError:
                notes.append(f"No data for {s}")
                continue
            stale = stale or f.stale
            notes += self._stale_note(f)
            series[s] = [(b["date"], b["close"]) for b in f.value]
        if len(series) < 2:
            raise NotFoundError("Need price history for at least two tickers to compare")
        rets = analytics.aligned_returns(series)
        first = next(iter(series))
        rows = []
        for s, pts in series.items():
            closes = [c for _, c in pts]
            rows.append(
                [
                    s,
                    closes[-1],
                    analytics.total_return(closes),
                    analytics.volatility(closes, analytics.periods_per_year(interval)),
                    analytics.max_drawdown(closes),
                    analytics.correlation(rets[first], rets[s]),
                ]
            )
        lines = {
            s: [[d, round(v, 3)] for d, v in zip([d for d, _ in pts], analytics.normalize([c for _, c in pts]))]
            for s, pts in series.items()
        }
        table = {
            "title": f"Compare {period}",
            "columns": ["Ticker", "Last", "Return %", "Volatility %", "Max drawdown %", f"Corr vs {first}"],
            "rows": rows,
            "note": "Volatility is annualised from log returns. Correlation uses shared dates.",
        }
        return View(
            "compare",
            f"Compare  {' vs '.join(series)}  {period}",
            {"period": period, "lines": lines, "table": table},
            self.market.name,
            stale,
            notes,
        )

    # ------------------------------------------------------------------ SEC EDGAR
    def _cik(self, symbol: str) -> int:
        try:
            f = self._cached(
                "sec:tickers",
                TTL["tickers"],
                lambda: edgar.parse_tickers(self.fetcher.get_json("sec", edgar.TICKERS_URL)),
            )
            mapping = f.value
        except SourceError:
            mapping = {}
        cik = mapping.get(symbol) or edgar.SEED_CIKS.get(symbol)
        if not cik:
            raise NotFoundError(f"{symbol} is not in the SEC ticker list (not a US filer?)")
        return int(cik)

    def fundamentals(self, symbol: str) -> View:
        sec_error = ""
        try:
            cik = self._cik(symbol)
            f = self._cached(
                f"sec:facts:{cik}",
                TTL["facts"],
                lambda: edgar.fundamentals_from_facts(self.fetcher.get_json("sec", edgar.FACTS_URL.format(cik=cik))),
            )
            return View(
                "tables", f"{symbol}  fundamentals", [f.value], "SEC EDGAR company facts", f.stale, self._stale_note(f)
            )
        except (NotFoundError, ValueError) as exc:
            sec_error = str(exc)
        except SourceError as exc:
            sec_error = str(exc)
        f = self._cached(f"fin:{symbol}", TTL["financials"], lambda: self.market.financials(symbol))
        if not f.value:
            raise NotFoundError(f"No fundamentals for {symbol}. SEC: {sec_error}")
        notes = [f"SEC EDGAR not used ({sec_error}); showing Yahoo Finance statements."] + self._stale_note(f)
        return View("tables", f"{symbol}  fundamentals", [f.value], self.market.name, f.stale, notes)

    def filings(self, symbol: str) -> View:
        cik = self._cik(symbol)
        f = self._cached(
            f"sec:subs:{cik}",
            TTL["filings"],
            lambda: edgar.filings_from_submissions(self.fetcher.get_json("sec", edgar.SUBMISSIONS_URL.format(cik=cik))),
        )
        return View("table", f"{symbol}  SEC filings", f.value, "SEC EDGAR submissions", f.stale, self._stale_note(f))

    # ------------------------------------------------------------------ rates
    def curve(self) -> View:
        notes: list[str] = []

        def from_fred() -> dict[str, Any]:
            start = self.today() - timedelta(days=400)
            text = self.fetcher.get_text("fred", rates.FRED_CSV, rates.fred_params(start), timeout=8.0)
            return rates.build_curve(rates.parse_fred_csv(text), "FRED (H.15 constant maturity)")

        def from_treasury() -> dict[str, Any]:
            year = self.today().year
            rows: rates.Rows = {}
            for y in (year - 1, year):
                text = self.fetcher.get_text("treasury", rates.TREASURY_CSV.format(year=y), rates.treasury_params(y))
                rows.update(rates.parse_treasury_csv(text))
            return rates.build_curve(rows, "US Treasury daily par yield curve")

        try:
            f = self._cached("curve:fred", TTL["curve"], from_fred)
        except (SourceError, ValueError) as exc:
            notes.append(f"FRED unavailable ({exc}); using Treasury.gov instead.")
            f = self._cached("curve:treasury", TTL["curve"], from_treasury)
        curve = f.value
        data = dict(curve)
        data["spreads"] = {
            "10Y-2Y (bp)": rates.spread(curve, "10Y", "2Y"),
            "10Y-3M (bp)": rates.spread(curve, "10Y", "3M"),
            "30Y-5Y (bp)": rates.spread(curve, "30Y", "5Y"),
        }
        return View(
            "curve",
            f"US Treasury yield curve  {curve['date']}",
            data,
            curve["source"],
            f.stale,
            notes + self._stale_note(f),
        )

    # ------------------------------------------------------------------ help
    def help(self) -> View:
        rows = [[spec.usage, spec.title, spec.example] for spec in FUNCTIONS.values()]
        table = {
            "title": "Functions",
            "columns": ["Usage", "What it shows", "Example"],
            "rows": rows,
            "note": "A ticker alone opens DES. 'AAPL 6M' is a shortcut for 'AAPL GP 6M'.",
        }
        return View(
            "help",
            "openterm help",
            table,
            "",
            False,
            ["For research and education. Not investment advice. Market data is delayed."],
        )

    def close(self) -> None:
        self.fetcher.close()


def _message(title: str, text: str, level: str, command: str = "") -> View:
    return View("message", title, {"level": level, "text": text}, command=command)
