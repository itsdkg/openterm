"""SEC EDGAR: ticker lookup, XBRL company facts and recent filings.

EDGAR data is public. The SEC asks automated clients to send a descriptive
User-Agent and stay under 10 requests per second; openterm sends
``openterm/0.1 (open-source research tool)`` and limits itself to 5 per second.
"""

from __future__ import annotations

import itertools
from datetime import date
from typing import Any

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
FILING_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/{doc}"

# Used when www.sec.gov refuses the ticker file (it throttles some clients).
SEED_CIKS: dict[str, int] = {
    "AAPL": 320193,
    "MSFT": 789019,
    "NVDA": 1045810,
    "GOOGL": 1652044,
    "GOOG": 1652044,
    "AMZN": 1018724,
    "META": 1326801,
    "TSLA": 1318605,
    "BRK-B": 1067983,
    "JPM": 19617,
    "V": 1403161,
    "MA": 1141391,
    "JNJ": 200406,
    "WMT": 104169,
    "PG": 80424,
    "XOM": 34088,
    "UNH": 731766,
    "HD": 354950,
    "KO": 21344,
    "PEP": 77476,
    "AMD": 2488,
    "INTC": 50863,
    "NFLX": 1065280,
    "DIS": 1744489,
    "BAC": 70858,
    "CSCO": 858877,
    "ORCL": 1341439,
    "CRM": 1108524,
    "ADBE": 796343,
    "COST": 909832,
    "AVGO": 1730168,
    "IBM": 51143,
}

# (label, candidate us-gaap concepts in priority order, unit, kind)
CONCEPTS: list[tuple[str, list[str], str, str]] = [
    (
        "Revenue",
        [
            "Revenues",
            "RevenueFromContractWithCustomerExcludingAssessedTax",
            "SalesRevenueNet",
            "RevenueFromContractWithCustomerIncludingAssessedTax",
        ],
        "USD",
        "flow",
    ),
    ("Gross profit", ["GrossProfit"], "USD", "flow"),
    ("Operating income", ["OperatingIncomeLoss"], "USD", "flow"),
    ("Net income", ["NetIncomeLoss", "ProfitLoss"], "USD", "flow"),
    ("EPS (diluted)", ["EarningsPerShareDiluted"], "USD/shares", "flow"),
    ("Operating cash flow", ["NetCashProvidedByUsedInOperatingActivities"], "USD", "flow"),
    ("Capital expenditure", ["PaymentsToAcquirePropertyPlantAndEquipment"], "USD", "flow"),
    ("Cash and equivalents", ["CashAndCashEquivalentsAtCarryingValue"], "USD", "instant"),
    ("Total assets", ["Assets"], "USD", "instant"),
    ("Total liabilities", ["Liabilities"], "USD", "instant"),
    (
        "Shareholders' equity",
        ["StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
        "USD",
        "instant",
    ),
]

ANNUAL_FORMS = {"10-K", "10-K/A", "20-F", "20-F/A", "40-F"}


def parse_tickers(payload: dict[str, Any]) -> dict[str, int]:
    out: dict[str, int] = {}
    for rec in payload.values() if isinstance(payload, dict) else []:
        try:
            out[str(rec["ticker"]).upper().replace(".", "-")] = int(rec["cik_str"])
        except (KeyError, TypeError, ValueError):
            continue
    return out


def _days(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def _annual_values(entries: list[dict[str, Any]], kind: str) -> dict[str, tuple[float, str]]:
    """Map fiscal period end date -> (value, filed) from annual reports only."""
    best: dict[str, tuple[float, str]] = {}
    for e in entries:
        if e.get("form") not in ANNUAL_FORMS or "end" not in e or "val" not in e:
            continue
        if kind == "flow":
            if "start" not in e or not 330 <= _days(e["start"], e["end"]) <= 380:
                continue
        elif e.get("fp") not in (None, "FY"):
            continue
        end, filed = e["end"], e.get("filed", "")
        if end not in best or filed > best[end][1]:  # latest filing wins (restatements)
            best[end] = (float(e["val"]), filed)
    return best


def fundamentals_from_facts(facts: dict[str, Any], years: int = 5) -> dict[str, Any]:
    gaap = facts.get("facts", {}).get("us-gaap", {})
    series: dict[str, dict[str, float]] = {}
    for label, concepts, unit, kind in CONCEPTS:
        merged: dict[str, float] = {}
        for concept in concepts:
            entries = gaap.get(concept, {}).get("units", {}).get(unit, [])
            for end, (val, _) in _annual_values(entries, kind).items():
                merged.setdefault(end, val)
        if merged:
            series[label] = merged

    revenue_ends = sorted(series.get("Revenue", {}) or series.get("Net income", {}))
    ends = revenue_ends[-years:]
    if not ends:
        raise ValueError("no annual figures in company facts")

    # Match instant items (balance sheet) to the same fiscal year ends, allowing a few days of drift.
    def pick(values: dict[str, float], end: str) -> float | None:
        if end in values:
            return values[end]
        target = date.fromisoformat(end)
        near = [d for d in values if abs((date.fromisoformat(d) - target).days) <= 7]
        return values[near[0]] if near else None

    rows: list[list[Any]] = []
    for label, _, _, _ in CONCEPTS:
        if label in series:
            rows.append([label] + [pick(series[label], e) for e in ends])

    by_label = {r[0]: r[1:] for r in rows}
    rev = by_label.get("Revenue")
    if rev:
        for num_label, out_label in (
            ("Gross profit", "Gross margin %"),
            ("Operating income", "Operating margin %"),
            ("Net income", "Net margin %"),
        ):
            num = by_label.get(num_label)
            if num:
                rows.append(
                    [out_label] + [round(n / r * 100, 1) if n is not None and r else None for n, r in zip(num, rev)]
                )
        growth: list[Any] = [None]
        for prev, cur in itertools.pairwise(rev):
            growth.append(round((cur / prev - 1) * 100, 1) if prev and cur is not None else None)
        rows.append(["Revenue growth %"] + growth)
    ocf, capex = by_label.get("Operating cash flow"), by_label.get("Capital expenditure")
    if ocf and capex:
        rows.append(
            ["Free cash flow"] + [o - c if o is not None and c is not None else None for o, c in zip(ocf, capex)]
        )

    return {
        "title": f"{facts.get('entityName', '')} annual figures (fiscal year end)",
        "columns": ["Item"] + ends,
        "rows": rows,
        "note": "USD except EPS (USD/share) and % rows. From 10-K / 20-F XBRL company facts.",
    }


def filings_from_submissions(sub: dict[str, Any], limit: int = 25) -> dict[str, Any]:
    recent = sub.get("filings", {}).get("recent", {})
    forms = recent.get("form", [])
    cik = int(sub.get("cik", 0) or 0)
    rows: list[list[Any]] = []
    for i, form in enumerate(forms):
        acc = recent.get("accessionNumber", [""] * len(forms))[i]
        doc = recent.get("primaryDocument", [""] * len(forms))[i]
        url = FILING_URL.format(cik=cik, acc=acc.replace("-", ""), doc=doc) if acc and doc else ""
        rows.append(
            [
                recent.get("filingDate", [""] * len(forms))[i],
                form,
                recent.get("primaryDocDescription", [""] * len(forms))[i] or "",
                recent.get("reportDate", [""] * len(forms))[i] or "",
                url,
            ]
        )
        if len(rows) >= limit:
            break
    return {
        "title": f"{sub.get('name', '')} recent SEC filings",
        "columns": ["Filed", "Form", "Description", "Period", "Link"],
        "rows": rows,
        "note": f"CIK {cik:010d}. SIC {sub.get('sic', '')} {sub.get('sicDescription', '')}".strip(),
    }
