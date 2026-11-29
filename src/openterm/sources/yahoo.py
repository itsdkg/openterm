"""Yahoo Finance via the ``yfinance`` library.

Yahoo data is delayed, unofficial and for personal use. The functions here only
convert yfinance objects (pandas frames, dicts) into plain JSON-friendly data so
the rest of the app never touches pandas and caching stays simple.
"""

from __future__ import annotations

import contextlib
import logging
import math
from pathlib import Path
from typing import Any

import pandas as pd

from ..errors import NotFoundError, SourceError
from ..ratelimit import RateLimits

SOURCE = "Yahoo Finance (yfinance)"

# Command period -> (yfinance period, interval)
PERIOD_MAP: dict[str, tuple[str, str]] = {
    "1D": ("1d", "5m"),
    "5D": ("5d", "30m"),
    "1M": ("1mo", "1d"),
    "3M": ("3mo", "1d"),
    "6M": ("6mo", "1d"),
    "YTD": ("ytd", "1d"),
    "1Y": ("1y", "1d"),
    "2Y": ("2y", "1d"),
    "5Y": ("5y", "1wk"),
    "10Y": ("10y", "1wk"),
    "MAX": ("max", "1mo"),
}


def _num(value: Any) -> float | None:
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else f


def _stamp(ts: Any, intraday: bool) -> str:
    t = pd.Timestamp(ts)
    return t.strftime("%Y-%m-%d %H:%M") if intraday else t.strftime("%Y-%m-%d")


def bars_from_frame(df: pd.DataFrame | None, intraday: bool = False) -> list[dict[str, Any]]:
    """Convert an OHLCV frame (Open/High/Low/Close/Volume columns) to bar dicts."""
    if df is None or df.empty or "Close" not in df.columns:
        return []
    out: list[dict[str, Any]] = []
    for ts, row in df.iterrows():
        close = _num(row.get("Close"))
        if close is None:
            continue
        out.append(
            {
                "date": _stamp(ts, intraday),
                "open": _num(row.get("Open")),
                "high": _num(row.get("High")),
                "low": _num(row.get("Low")),
                "close": close,
                "volume": _num(row.get("Volume")),
            }
        )
    return out


def split_batch(df: pd.DataFrame | None, symbols: list[str]) -> dict[str, list[dict[str, Any]]]:
    """Split a ``yf.download(..., group_by="ticker")`` frame into per-symbol bars."""
    result: dict[str, list[dict[str, Any]]] = {s: [] for s in symbols}
    if df is None or df.empty:
        return result
    if isinstance(df.columns, pd.MultiIndex):
        top = set(df.columns.get_level_values(0))
        for s in symbols:
            if s in top:
                result[s] = bars_from_frame(df[s])
    elif len(symbols) == 1:
        result[symbols[0]] = bars_from_frame(df)
    return result


def quote_from_bars(symbol: str, bars: list[dict[str, Any]], name: str = "", group: str = "") -> dict[str, Any]:
    if not bars:
        return {
            "symbol": symbol,
            "name": name or symbol,
            "price": None,
            "change": None,
            "change_pct": None,
            "currency": "",
            "as_of": "",
            "group": group,
        }
    last = bars[-1]["close"]
    prev = bars[-2]["close"] if len(bars) > 1 else None
    change = last - prev if prev is not None else None
    pct = (change / prev * 100) if prev not in (None, 0) and change is not None else None
    return {
        "symbol": symbol,
        "name": name or symbol,
        "price": last,
        "change": change,
        "change_pct": pct,
        "currency": "",
        "as_of": bars[-1]["date"],
        "group": group,
    }


PROFILE_FIELDS: list[tuple[str, str]] = [
    ("quoteType", "Type"),
    ("fullExchangeName", "Exchange"),
    ("currency", "Currency"),
    ("sector", "Sector"),
    ("industry", "Industry"),
    ("country", "Country"),
    ("fullTimeEmployees", "Employees"),
    ("website", "Website"),
    ("marketCap", "Market cap"),
    ("enterpriseValue", "Enterprise value"),
    ("trailingPE", "P/E (trailing)"),
    ("forwardPE", "P/E (forward)"),
    ("priceToBook", "Price/Book"),
    ("dividendYield", "Dividend yield %"),
    ("beta", "Beta"),
    ("profitMargins", "Profit margin"),
    ("returnOnEquity", "Return on equity"),
    ("fiftyTwoWeekLow", "52w low"),
    ("fiftyTwoWeekHigh", "52w high"),
    ("averageVolume", "Avg volume"),
    ("sharesOutstanding", "Shares out"),
]


def profile_from_info(symbol: str, info: dict[str, Any] | None) -> dict[str, Any]:
    info = info or {}
    name = info.get("longName") or info.get("shortName") or info.get("displayName")
    if not name and not info.get("regularMarketPrice"):
        raise NotFoundError(f"No profile for {symbol}")
    fields: dict[str, Any] = {}
    for key, label in PROFILE_FIELDS:
        value = info.get(key)
        if value not in (None, "", "N/A"):
            fields[label] = value
    price = _num(info.get("regularMarketPrice") or info.get("currentPrice"))
    prev = _num(info.get("regularMarketPreviousClose") or info.get("previousClose"))
    return {
        "symbol": symbol,
        "name": name or symbol,
        "summary": info.get("longBusinessSummary") or "",
        "fields": fields,
        "price": price,
        "previous_close": prev,
        "currency": info.get("currency") or "",
    }


def table_from_frame(df: pd.DataFrame | None, title: str, limit: int = 15) -> dict[str, Any] | None:
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return None
    df = df.head(limit)
    columns = [str(c) for c in df.columns]
    rows: list[list[Any]] = []
    for _, row in df.iterrows():
        cells: list[Any] = []
        for value in row.tolist():
            if isinstance(value, pd.Timestamp):
                cells.append(value.strftime("%Y-%m-%d"))
            elif isinstance(value, (int, float)) and not isinstance(value, bool):
                cells.append(_num(value))
            else:
                cells.append(None if value is None else str(value))
        rows.append(cells)
    return {"title": title, "columns": columns, "rows": rows, "note": ""}


_MAJOR_LABELS = {
    "insidersPercentHeld": "Held by insiders",
    "institutionsPercentHeld": "Held by institutions",
    "institutionsFloatPercentHeld": "Institutions, % of float",
    "institutionsCount": "Number of institutions",
}


def major_holders_table(df: pd.DataFrame | None) -> dict[str, Any] | None:
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return None
    rows: list[list[Any]] = []
    col = "Value" if "Value" in df.columns else df.columns[0]
    for key, value in df[col].items():
        label = _MAJOR_LABELS.get(str(key), str(key))
        num = _num(value)
        if num is not None and "Percent" in str(key):
            rows.append([label, f"{num * 100:.2f}%"])
        elif num is not None:
            rows.append([label, f"{num:,.0f}"])
        else:
            rows.append([label, str(value)])
    return {"title": "Ownership summary", "columns": ["Measure", "Value"], "rows": rows, "note": ""}


def news_from_items(items: list[dict[str, Any]] | None, limit: int = 20) -> list[dict[str, Any]]:
    """Handle both the old flat and the newer nested ``content`` news shapes."""
    out: list[dict[str, Any]] = []
    for item in items or []:
        content = item.get("content") if isinstance(item.get("content"), dict) else item
        title = content.get("title")
        if not title:
            continue
        provider = content.get("provider") or {}
        publisher = provider.get("displayName") if isinstance(provider, dict) else None
        publisher = publisher or content.get("publisher") or ""
        url_obj = content.get("canonicalUrl") or content.get("clickThroughUrl") or {}
        url = url_obj.get("url") if isinstance(url_obj, dict) else None
        url = url or content.get("link") or ""
        published = content.get("pubDate") or content.get("displayTime") or ""
        if not published and content.get("providerPublishTime"):
            published = pd.Timestamp(content["providerPublishTime"], unit="s", tz="UTC").isoformat()
        out.append(
            {
                "title": str(title),
                "publisher": str(publisher),
                "published": str(published).replace("T", " ").replace("Z", " UTC")[:20].strip(),
                "url": str(url),
                "summary": str(content.get("summary") or "")[:400],
            }
        )
        if len(out) >= limit:
            break
    return out


_FIN_ROWS = [
    ("Total Revenue", "Revenue"),
    ("Gross Profit", "Gross profit"),
    ("Operating Income", "Operating income"),
    ("Net Income", "Net income"),
    ("Diluted EPS", "EPS (diluted)"),
]


def financials_from_frame(df: pd.DataFrame | None) -> dict[str, Any] | None:
    """Fallback fundamentals from ``Ticker.income_stmt`` for non-SEC filers."""
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return None
    cols = list(df.columns)[:5][::-1]
    columns = ["Item"] + [pd.Timestamp(c).strftime("FY%Y") for c in cols]
    rows: list[list[Any]] = []
    for key, label in _FIN_ROWS:
        if key in df.index:
            rows.append([label] + [_num(df.at[key, c]) for c in cols])
    if not rows:
        return None
    return {"title": "Income statement (annual)", "columns": columns, "rows": rows, "note": ""}


class YahooProvider:
    """Thin wrapper around yfinance with a shared rate limiter."""

    name = SOURCE

    def __init__(self, limits: RateLimits, cache_dir: Path | None = None, offline: bool = False) -> None:
        import yfinance as yf  # imported lazily: heavy, and unused in tests

        self._yf = yf
        logging.getLogger("yfinance").setLevel(logging.CRITICAL)  # errors are reported in the UI instead
        self._limits = limits
        self.offline = offline
        if cache_dir is not None:
            cache_dir.mkdir(parents=True, exist_ok=True)
            with contextlib.suppress(Exception):
                yf.set_tz_cache_location(str(cache_dir))

    def _guard(self) -> None:
        if self.offline:
            raise SourceError(SOURCE, "offline mode is on")
        self._limits.acquire("yahoo")

    def _wrap(self, what: str, fn: Any) -> Any:
        self._guard()
        try:
            return fn()
        except (NotFoundError, SourceError):
            raise
        except Exception as exc:
            raise SourceError(SOURCE, f"{what} failed ({type(exc).__name__}: {str(exc)[:120]})") from exc

    def history(self, symbol: str, period: str) -> list[dict[str, Any]]:
        yp, interval = PERIOD_MAP[period]
        intraday = interval.endswith("m")

        def run() -> list[dict[str, Any]]:
            df = self._yf.Ticker(symbol).history(period=yp, interval=interval, auto_adjust=True)
            return bars_from_frame(df, intraday=intraday)

        bars = self._wrap(f"history for {symbol}", run)
        if not bars:
            raise NotFoundError(f"No price history for {symbol}")
        return bars

    def batch_history(self, symbols: list[str], period: str = "5D") -> dict[str, list[dict[str, Any]]]:
        yp, interval = PERIOD_MAP[period]
        if period == "5D":
            yp, interval = "5d", "1d"

        def run() -> dict[str, list[dict[str, Any]]]:
            df = self._yf.download(
                symbols,
                period=yp,
                interval=interval,
                group_by="ticker",
                auto_adjust=True,
                progress=False,
                threads=True,
            )
            return split_batch(df, symbols)

        result = self._wrap("quotes", run)
        if not any(result.values()):
            raise SourceError(SOURCE, "no quotes returned (rate limited or offline?)")
        return result

    def info(self, symbol: str) -> dict[str, Any]:
        return self._wrap(f"profile for {symbol}", lambda: profile_from_info(symbol, self._yf.Ticker(symbol).info))

    def holders(self, symbol: str) -> list[dict[str, Any]]:
        def run() -> list[dict[str, Any]]:
            t = self._yf.Ticker(symbol)
            tables = [
                major_holders_table(t.major_holders),
                table_from_frame(t.institutional_holders, "Top institutional holders"),
                table_from_frame(t.mutualfund_holders, "Top mutual fund holders"),
            ]
            return [x for x in tables if x]

        tables = self._wrap(f"holders for {symbol}", run)
        if not tables:
            raise NotFoundError(f"No holder data for {symbol}")
        return tables

    def news(self, symbol: str) -> list[dict[str, Any]]:
        return self._wrap(f"news for {symbol}", lambda: news_from_items(self._yf.Ticker(symbol).news))

    def financials(self, symbol: str) -> dict[str, Any] | None:
        return self._wrap(
            f"financials for {symbol}", lambda: financials_from_frame(self._yf.Ticker(symbol).income_stmt)
        )
