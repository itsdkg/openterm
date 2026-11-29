"""Serve bundled public-data fixtures in place of HTTP (demo mode and tests)."""

from __future__ import annotations

import json
import re
from importlib.resources import files
from typing import Any

from ..errors import SourceError
from . import edgar, rates

FIXTURES = files("openterm") / "fixtures"


class FixtureFetcher:
    """Same interface as ``net.Fetcher`` but reads from ``openterm/fixtures``."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def close(self) -> None:
        pass

    def _resolve(self, source: str, url: str) -> str:
        self.calls.append(url)
        if url == rates.FRED_CSV:
            return "fred_treasury_constant_maturity.csv"
        m = re.search(r"daily-treasury-rates\.csv/(\d{4})/", url)
        if m:
            return f"treasury_{m.group(1)}.csv"
        m = re.search(r"companyfacts/CIK(\d{10})\.json", url)
        if m:
            return f"sec_companyfacts_{m.group(1)}.json"
        m = re.search(r"submissions/CIK(\d{10})\.json", url)
        if m:
            return f"sec_submissions_{m.group(1)}.json"
        if url == edgar.TICKERS_URL:
            raise SourceError(source, "demo mode: ticker list not bundled")
        raise SourceError(source, f"demo mode: no bundled data for {url}")

    def get_text(
        self, source: str, url: str, params: dict[str, Any] | None = None, timeout: float | None = None
    ) -> str:
        name = self._resolve(source, url)
        path = FIXTURES / name
        if not path.is_file():
            if name.startswith("treasury_"):
                return 'Date,"1 Mo"\n'  # a year with no bundled rows
            raise SourceError(source, f"demo mode: {name} is not bundled")
        return path.read_text(encoding="utf-8")

    def get_json(
        self, source: str, url: str, params: dict[str, Any] | None = None, timeout: float | None = None
    ) -> Any:
        return json.loads(self.get_text(source, url, params, timeout))
