"""US Treasury yields: FRED public CSV (primary) and Treasury.gov CSV (fallback).

Both are US government data in the public domain. FRED's ``fredgraph.csv``
endpoint needs no API key.
"""

from __future__ import annotations

import csv
import io
from datetime import date, datetime, timedelta
from typing import Any

from ..universe import TREASURY_SERIES

FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv"
TREASURY_CSV = (
    "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/{year}/all"
)

TENOR_YEARS = {tenor: years for _, tenor, years in TREASURY_SERIES}
FRED_TO_TENOR = {sid: tenor for sid, tenor, _ in TREASURY_SERIES}
TREASURY_TO_TENOR = {
    "1 Mo": "1M",
    "3 Mo": "3M",
    "6 Mo": "6M",
    "1 Yr": "1Y",
    "2 Yr": "2Y",
    "3 Yr": "3Y",
    "5 Yr": "5Y",
    "7 Yr": "7Y",
    "10 Yr": "10Y",
    "20 Yr": "20Y",
    "30 Yr": "30Y",
}

Rows = dict[str, dict[str, float]]  # ISO date -> tenor -> rate


def _rate(text: str | None) -> float | None:
    if text is None:
        return None
    text = text.strip()
    if text in ("", ".", "NA", "N/A"):
        return None
    try:
        return float(text)
    except ValueError:
        return None


def fred_params(start: date) -> dict[str, str]:
    return {"id": ",".join(sid for sid, _, _ in TREASURY_SERIES), "cosd": start.isoformat()}


def parse_fred_csv(text: str) -> Rows:
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        return {}
    date_col = reader.fieldnames[0]  # "observation_date" (older files: "DATE")
    rows: Rows = {}
    for rec in reader:
        day = (rec.get(date_col) or "").strip()
        if not day:
            continue
        values = {FRED_TO_TENOR[k]: v for k, raw in rec.items() if k in FRED_TO_TENOR and (v := _rate(raw)) is not None}
        if values:
            rows[day] = values
    return rows


def treasury_params(year: int) -> dict[str, str]:
    return {"type": "daily_treasury_yield_curve", "field_tdr_date_value": str(year), "page": "", "_format": "csv"}


def parse_treasury_csv(text: str) -> Rows:
    reader = csv.DictReader(io.StringIO(text))
    rows: Rows = {}
    for rec in reader:
        raw_day = (rec.get("Date") or "").strip()
        try:
            day = datetime.strptime(raw_day, "%m/%d/%Y").date().isoformat()
        except ValueError:
            continue
        values = {
            TREASURY_TO_TENOR[k]: v
            for k, raw in rec.items()
            if k in TREASURY_TO_TENOR and (v := _rate(raw)) is not None
        }
        if values:
            rows[day] = values
    return rows


def _points(values: dict[str, float]) -> list[dict[str, Any]]:
    return [{"tenor": t, "years": TENOR_YEARS[t], "rate": values.get(t)} for _, t, _ in TREASURY_SERIES]


def _on_or_before(rows: Rows, target: date) -> str | None:
    candidates = [d for d in rows if d <= target.isoformat()]
    return max(candidates) if candidates else None


def build_curve(rows: Rows, source: str) -> dict[str, Any]:
    """Latest curve plus the curves one month and one year earlier."""
    complete = {d: v for d, v in rows.items() if len(v) >= 6}
    if not complete:
        raise ValueError("no yield data")
    latest = max(complete)
    latest_day = date.fromisoformat(latest)
    compare: dict[str, list[dict[str, Any]]] = {}
    for label, delta in (("1M ago", 30), ("1Y ago", 365)):
        d = _on_or_before(complete, latest_day - timedelta(days=delta))
        if d:
            compare[f"{label} ({d})"] = _points(complete[d])
    return {"date": latest, "points": _points(complete[latest]), "compare": compare, "source": source}


def spread(curve: dict[str, Any], long: str = "10Y", short: str = "2Y") -> float | None:
    rates = {p["tenor"]: p["rate"] for p in curve["points"]}
    if rates.get(long) is None or rates.get(short) is None:
        return None
    return round((rates[long] - rates[short]) * 100, 1)  # basis points
