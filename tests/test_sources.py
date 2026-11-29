import json

import pandas as pd
import pytest

from openterm.errors import NotFoundError
from openterm.sources import edgar, rates
from openterm.sources.yahoo import (
    bars_from_frame,
    financials_from_frame,
    major_holders_table,
    news_from_items,
    profile_from_info,
    quote_from_bars,
    split_batch,
    table_from_frame,
)

from .conftest import FIXTURES

# ---------------------------------------------------------------- rates


def test_parse_fred_csv_fixture() -> None:
    rows = rates.parse_fred_csv((FIXTURES / "fred_treasury_constant_maturity.csv").read_text())
    assert rows["2026-11-27"]["10Y"] == 4.94
    assert rows["2026-11-27"]["1M"] == 4.27


def test_parse_fred_handles_missing_values_and_old_header() -> None:
    text = "DATE,DGS2,DGS10\n2024-01-01,.,\n2024-01-02,4.33,3.95\n"
    assert rates.parse_fred_csv(text) == {"2024-01-02": {"2Y": 4.33, "10Y": 3.95}}


def test_treasury_and_fred_fixtures_agree() -> None:
    fred = rates.parse_fred_csv((FIXTURES / "fred_treasury_constant_maturity.csv").read_text())
    treas = rates.parse_treasury_csv((FIXTURES / "treasury_2026.csv").read_text())
    for day, values in treas.items():
        assert fred[day] == values


def test_build_curve_and_spread() -> None:
    rows = rates.parse_fred_csv((FIXTURES / "fred_treasury_constant_maturity.csv").read_text())
    curve = rates.build_curve(rows, "test")
    assert curve["date"] == "2026-11-27"
    assert next(p["tenor"] for p in curve["points"]) == "1M"
    assert any(k.startswith("1Y ago") for k in curve["compare"])
    assert any(k.startswith("1M ago") for k in curve["compare"])
    assert rates.spread(curve, "10Y", "2Y") == pytest.approx((4.94 - 4.69) * 100)
    with pytest.raises(ValueError):
        rates.build_curve({}, "empty")


# ---------------------------------------------------------------- edgar


def _facts() -> dict:
    return json.loads((FIXTURES / "sec_companyfacts_0000320193.json").read_text())


def test_fundamentals_from_company_facts() -> None:
    table = edgar.fundamentals_from_facts(_facts())
    rows = {r[0]: r[1:] for r in table["rows"]}
    cols = table["columns"][1:]
    assert len(cols) == 5 and cols == sorted(cols)
    # Apple FY2023 (ended 2023-09-30) revenue as filed in its 10-K: 383,285 million USD
    assert rows["Revenue"][cols.index("2023-09-30")] == 383_285_000_000
    assert rows["EPS (diluted)"][cols.index("2023-09-30")] == pytest.approx(6.13)
    assert "Gross margin %" in rows and "Free cash flow" in rows
    assert rows["Revenue growth %"][0] is None


def test_fundamentals_skip_quarterly_flows() -> None:
    facts = {
        "facts": {
            "us-gaap": {
                "Revenues": {
                    "units": {
                        "USD": [
                            {
                                "start": "2023-01-01",
                                "end": "2023-12-31",
                                "val": 100,
                                "form": "10-K",
                                "filed": "2024-02-01",
                            },
                            {
                                "start": "2023-10-01",
                                "end": "2023-12-31",
                                "val": 30,
                                "form": "10-K",
                                "filed": "2024-02-01",
                            },
                            {
                                "start": "2023-01-01",
                                "end": "2023-12-31",
                                "val": 101,
                                "form": "10-K/A",
                                "filed": "2024-05-01",
                            },
                        ]
                    }
                }
            }
        }
    }
    table = edgar.fundamentals_from_facts(facts)
    assert table["rows"][0] == ["Revenue", 101.0]  # restated amendment wins, the quarter is ignored
    with pytest.raises(ValueError):
        edgar.fundamentals_from_facts({"facts": {}})


def test_filings_from_submissions() -> None:
    sub = json.loads((FIXTURES / "sec_submissions_0000320193.json").read_text())
    table = edgar.filings_from_submissions(sub, limit=10)
    assert len(table["rows"]) == 10
    assert table["rows"][0][4].startswith("https://www.sec.gov/Archives/edgar/data/320193/")
    assert "CIK 0000320193" in table["note"]


def test_parse_tickers() -> None:
    payload = {
        "0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple"},
        "1": {"cik_str": 1067983, "ticker": "BRK.B", "title": "Berkshire"},
        "2": {"bad": 1},
    }
    assert edgar.parse_tickers(payload) == {"AAPL": 320193, "BRK-B": 1067983}


# ---------------------------------------------------------------- yahoo normalizers


def _frame() -> pd.DataFrame:
    idx = pd.to_datetime(["2026-11-24", "2026-11-25", "2026-11-26"])
    return pd.DataFrame(
        {
            "Open": [1.0, 2.0, 3.0],
            "High": [1.5, 2.5, 3.5],
            "Low": [0.5, 1.5, 2.5],
            "Close": [1.2, float("nan"), 3.3],
            "Volume": [10, 20, 30],
        },
        index=idx,
    )


def test_bars_from_frame_drops_nan_closes() -> None:
    bars = bars_from_frame(_frame())
    assert [b["date"] for b in bars] == ["2026-11-24", "2026-11-26"]
    assert bars[-1]["close"] == 3.3 and bars[-1]["volume"] == 30
    assert bars_from_frame(None) == [] and bars_from_frame(pd.DataFrame()) == []
    intraday = bars_from_frame(_frame(), intraday=True)
    assert intraday[0]["date"] == "2026-11-24 00:00"


def test_split_batch_multiindex() -> None:
    df = pd.concat({"AAPL": _frame(), "MSFT": _frame() * 2}, axis=1)
    out = split_batch(df, ["AAPL", "MSFT", "NOPE"])
    assert out["MSFT"][-1]["close"] == 6.6 and out["NOPE"] == []
    assert split_batch(_frame(), ["ONE"])["ONE"][0]["close"] == 1.2


def test_quote_from_bars() -> None:
    q = quote_from_bars("X", [{"date": "d1", "close": 100.0}, {"date": "d2", "close": 105.0}], "Name", "G")
    assert q["change"] == 5 and q["change_pct"] == pytest.approx(5.0) and q["as_of"] == "d2"
    assert quote_from_bars("X", [])["price"] is None


def test_profile_from_info() -> None:
    info = {
        "longName": "Example Corp",
        "sector": "Tech",
        "marketCap": 1e9,
        "regularMarketPrice": 10,
        "regularMarketPreviousClose": 8,
        "currency": "USD",
        "longBusinessSummary": "Makes things.",
    }
    p = profile_from_info("EX", info)
    assert p["name"] == "Example Corp" and p["fields"]["Sector"] == "Tech" and p["price"] == 10
    with pytest.raises(NotFoundError):
        profile_from_info("NONE", {})


def test_holder_tables() -> None:
    major = pd.DataFrame(
        {"Value": [0.0169, 0.665, 6000]}, index=["insidersPercentHeld", "institutionsPercentHeld", "institutionsCount"]
    )
    t = major_holders_table(major)
    assert t["rows"][0] == ["Held by insiders", "1.69%"] and t["rows"][2] == ["Number of institutions", "6,000"]
    inst = pd.DataFrame(
        {
            "Date Reported": [pd.Timestamp("2026-09-30")],
            "Holder": ["Fund A"],
            "pctHeld": [0.07],
            "Shares": [1000],
            "Value": [5e9],
            "pctChange": [-0.01],
        }
    )
    t2 = table_from_frame(inst, "Top")
    assert t2["rows"][0][0] == "2026-09-30" and t2["rows"][0][1] == "Fund A"
    assert major_holders_table(None) is None and table_from_frame(pd.DataFrame(), "x") is None


def test_news_shapes() -> None:
    new = [
        {
            "id": "1",
            "content": {
                "title": "New style",
                "pubDate": "2026-11-29T04:23:00Z",
                "provider": {"displayName": "Wire"},
                "canonicalUrl": {"url": "https://x/1"},
            },
        }
    ]
    old = [{"title": "Old style", "publisher": "Paper", "link": "https://x/2", "providerPublishTime": 1764000000}]
    items = news_from_items(new + old + [{"content": {}}])
    assert [i["title"] for i in items] == ["New style", "Old style"]
    assert items[0]["publisher"] == "Wire" and items[0]["published"] == "2026-11-29 04:23:00"
    assert items[1]["url"] == "https://x/2" and items[1]["published"].startswith("2025-")


def test_financials_from_frame() -> None:
    cols = [pd.Timestamp("2025-12-31"), pd.Timestamp("2024-12-31")]
    df = pd.DataFrame({cols[0]: [200.0, 20.0], cols[1]: [100.0, 10.0]}, index=["Total Revenue", "Net Income"])
    t = financials_from_frame(df)
    assert t["columns"] == ["Item", "FY2024", "FY2025"] and t["rows"][0] == ["Revenue", 100.0, 200.0]
    assert financials_from_frame(None) is None
