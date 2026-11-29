"""Plain data objects returned by the core. Both front ends render these."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class Quote:
    symbol: str
    name: str
    price: float | None
    change: float | None
    change_pct: float | None
    currency: str = ""
    as_of: str = ""
    group: str = ""


@dataclass
class Bar:
    date: str
    open: float | None
    high: float | None
    low: float | None
    close: float
    volume: float | None = None


@dataclass
class PriceHistory:
    symbol: str
    period: str
    interval: str
    bars: list[Bar]
    currency: str = ""

    @property
    def closes(self) -> list[float]:
        return [b.close for b in self.bars]


@dataclass
class Profile:
    symbol: str
    name: str
    summary: str = ""
    fields: dict[str, Any] = field(default_factory=dict)


@dataclass
class TableData:
    """A generic table: column headers and rows of cells."""

    columns: list[str]
    rows: list[list[Any]]
    title: str = ""
    note: str = ""


@dataclass
class NewsItem:
    title: str
    publisher: str
    published: str
    url: str
    summary: str = ""


@dataclass
class CurvePoint:
    tenor: str
    years: float
    rate: float | None


@dataclass
class YieldCurve:
    date: str
    points: list[CurvePoint]
    compare: dict[str, list[CurvePoint]] = field(default_factory=dict)
    source: str = ""


@dataclass
class View:
    """One screen of output for a command."""

    kind: str  # profile | chart | table | tables | news | quotes | curve | compare | help | message
    title: str
    data: Any = None
    source: str = ""
    stale: bool = False
    notes: list[str] = field(default_factory=list)
    command: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
