"""Small, dependency-free return statistics used by GP and CMP."""

from __future__ import annotations

import itertools
import math
from collections.abc import Sequence


def total_return(closes: Sequence[float]) -> float | None:
    if len(closes) < 2 or not closes[0]:
        return None
    return (closes[-1] / closes[0] - 1) * 100


def log_returns(closes: Sequence[float]) -> list[float]:
    return [math.log(b / a) for a, b in itertools.pairwise(closes) if a > 0 and b > 0]


def volatility(closes: Sequence[float], periods_per_year: float = 252) -> float | None:
    r = log_returns(closes)
    if len(r) < 2:
        return None
    mean = sum(r) / len(r)
    var = sum((x - mean) ** 2 for x in r) / (len(r) - 1)
    return math.sqrt(var) * math.sqrt(periods_per_year) * 100


def max_drawdown(closes: Sequence[float]) -> float | None:
    if not closes:
        return None
    peak, worst = closes[0], 0.0
    for c in closes:
        peak = max(peak, c)
        if peak > 0:
            worst = min(worst, c / peak - 1)
    return worst * 100


def normalize(closes: Sequence[float], base: float = 100.0) -> list[float]:
    if not closes or not closes[0]:
        return []
    return [c / closes[0] * base for c in closes]


def correlation(a: Sequence[float], b: Sequence[float]) -> float | None:
    n = min(len(a), len(b))
    if n < 3:
        return None
    a, b = a[-n:], b[-n:]
    ma, mb = sum(a) / n, sum(b) / n
    cov = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    va = sum((x - ma) ** 2 for x in a)
    vb = sum((y - mb) ** 2 for y in b)
    if va == 0 or vb == 0:
        return None
    return cov / math.sqrt(va * vb)


def periods_per_year(interval: str) -> float:
    return {"1d": 252, "1wk": 52, "1mo": 12, "30m": 252 * 13, "5m": 252 * 78}.get(interval, 252)


def aligned_returns(series: dict[str, list[tuple[str, float]]]) -> dict[str, list[float]]:
    """Log returns on the dates every series shares."""
    common = None
    for points in series.values():
        dates = {d for d, _ in points}
        common = dates if common is None else common & dates
    if not common:
        return {k: [] for k in series}
    order = sorted(common)
    out = {}
    for k, points in series.items():
        lookup = dict(points)
        out[k] = log_returns([lookup[d] for d in order])
    return out
