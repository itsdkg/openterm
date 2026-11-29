"""Synthetic market data for ``--demo`` mode and offline tests.

Prices are seeded random walks: deterministic per symbol, clearly not real.
"""

from __future__ import annotations

import hashlib
import math
import random
from datetime import date, datetime, timedelta
from typing import Any

from ..errors import NotFoundError
from .yahoo import PERIOD_MAP

SOURCE = "Demo (synthetic data)"

_PERIOD_DAYS = {"1M": 21, "3M": 63, "6M": 126, "YTD": 230, "1Y": 252, "2Y": 504, "5Y": 260, "10Y": 520, "MAX": 240}


def _seed(symbol: str) -> int:
    return int(hashlib.sha256(symbol.encode()).hexdigest()[:8], 16)


def _walk(symbol: str, n: int, anchor: date) -> list[float]:
    rng = random.Random(_seed(symbol))
    price = 20 + rng.random() * 380
    drift = rng.uniform(-0.0002, 0.0008)
    vol = rng.uniform(0.008, 0.025)
    out = []
    for _ in range(n):
        price *= math.exp(drift + vol * rng.gauss(0, 1))
        out.append(round(price, 2))
    return out


class DemoProvider:
    name = SOURCE

    def __init__(self, today: date | None = None) -> None:
        self.today = today or date(2026, 11, 27)

    def history(self, symbol: str, period: str) -> list[dict[str, Any]]:
        if symbol.startswith("ZZ"):
            raise NotFoundError(f"No price history for {symbol}")
        _, interval = PERIOD_MAP[period]
        if interval.endswith("m"):
            n = 78 if period == "1D" else 65
            closes = _walk(symbol + period, n, self.today)
            start = datetime(self.today.year, self.today.month, self.today.day, 9, 30)
            step = timedelta(minutes=5 if period == "1D" else 30)
            stamps = [(start + i * step).strftime("%Y-%m-%d %H:%M") for i in range(n)]
        else:
            n = _PERIOD_DAYS[period]
            closes = _walk(symbol, 600, self.today)[-n:]
            step_days = {"1d": 1, "1wk": 7, "1mo": 30}[interval]
            stamps, d = [], self.today
            for _ in range(n):
                stamps.append(d.isoformat())
                d -= timedelta(days=step_days)
                while step_days == 1 and d.weekday() >= 5:
                    d -= timedelta(days=1)
            stamps.reverse()
        rng = random.Random(_seed(symbol) + 1)
        bars = []
        for stamp, c in zip(stamps, closes):
            spread = c * rng.uniform(0.002, 0.015)
            o = round(c + rng.uniform(-spread, spread), 2)
            bars.append(
                {
                    "date": stamp,
                    "open": o,
                    "high": round(max(o, c) + spread / 2, 2),
                    "low": round(min(o, c) - spread / 2, 2),
                    "close": c,
                    "volume": float(rng.randint(2_000_000, 60_000_000)),
                }
            )
        return bars

    def batch_history(self, symbols: list[str], period: str = "5D") -> dict[str, list[dict[str, Any]]]:
        return {s: self.history(s, "1M")[-5:] for s in symbols}

    def info(self, symbol: str) -> dict[str, Any]:
        bars = self.history(symbol, "1Y")
        closes = [b["close"] for b in bars]
        return {
            "symbol": symbol,
            "name": f"{symbol} (demo)",
            "summary": "Synthetic demo data. Run openterm without --demo to load live data from Yahoo Finance.",
            "fields": {
                "Type": "EQUITY",
                "Currency": "USD",
                "52w low": min(closes),
                "52w high": max(closes),
                "Market cap": round(closes[-1] * 1_000_000_000),
            },
            "price": closes[-1],
            "previous_close": closes[-2],
            "currency": "USD",
        }

    def holders(self, symbol: str) -> list[dict[str, Any]]:
        return [
            {
                "title": "Ownership summary (demo)",
                "columns": ["Measure", "Value"],
                "rows": [["Held by insiders", "1.00%"], ["Held by institutions", "60.00%"]],
                "note": "synthetic",
            }
        ]

    def news(self, symbol: str) -> list[dict[str, Any]]:
        return [
            {
                "title": f"Demo headline {i + 1} for {symbol}",
                "publisher": "openterm demo",
                "published": self.today.isoformat(),
                "url": "",
                "summary": "Synthetic item.",
            }
            for i in range(5)
        ]

    def financials(self, symbol: str) -> dict[str, Any] | None:
        return None
