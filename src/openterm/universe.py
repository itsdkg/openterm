"""Fixed symbol sets for the overview screens. Yahoo Finance symbols."""

from __future__ import annotations

WORLD_INDICES: list[tuple[str, str, str]] = [
    ("^GSPC", "S&P 500", "Americas"),
    ("^DJI", "Dow Jones Industrial", "Americas"),
    ("^IXIC", "Nasdaq Composite", "Americas"),
    ("^RUT", "Russell 2000", "Americas"),
    ("^GSPTSE", "S&P/TSX Composite", "Americas"),
    ("^BVSP", "Bovespa", "Americas"),
    ("^STOXX50E", "Euro Stoxx 50", "EMEA"),
    ("^FTSE", "FTSE 100", "EMEA"),
    ("^GDAXI", "DAX", "EMEA"),
    ("^FCHI", "CAC 40", "EMEA"),
    ("^SSMI", "SMI", "EMEA"),
    ("^AEX", "AEX", "EMEA"),
    ("^N225", "Nikkei 225", "Asia/Pacific"),
    ("^HSI", "Hang Seng", "Asia/Pacific"),
    ("000001.SS", "Shanghai Composite", "Asia/Pacific"),
    ("^KS11", "KOSPI", "Asia/Pacific"),
    ("^NSEI", "Nifty 50", "Asia/Pacific"),
    ("^AXJO", "S&P/ASX 200", "Asia/Pacific"),
]

FX_PAIRS: list[tuple[str, str, str]] = [
    ("EURUSD=X", "EUR/USD", "Majors"),
    ("USDJPY=X", "USD/JPY", "Majors"),
    ("GBPUSD=X", "GBP/USD", "Majors"),
    ("USDCHF=X", "USD/CHF", "Majors"),
    ("AUDUSD=X", "AUD/USD", "Majors"),
    ("USDCAD=X", "USD/CAD", "Majors"),
    ("NZDUSD=X", "NZD/USD", "Majors"),
    ("EURCHF=X", "EUR/CHF", "Crosses"),
    ("EURGBP=X", "EUR/GBP", "Crosses"),
    ("EURJPY=X", "EUR/JPY", "Crosses"),
    ("USDCNY=X", "USD/CNY", "Emerging"),
    ("USDINR=X", "USD/INR", "Emerging"),
    ("USDMXN=X", "USD/MXN", "Emerging"),
    ("DX-Y.NYB", "US Dollar Index", "Index"),
]

# FRED constant-maturity Treasury series, ordered by maturity.
TREASURY_SERIES: list[tuple[str, str, float]] = [
    ("DGS1MO", "1M", 1 / 12),
    ("DGS3MO", "3M", 0.25),
    ("DGS6MO", "6M", 0.5),
    ("DGS1", "1Y", 1.0),
    ("DGS2", "2Y", 2.0),
    ("DGS3", "3Y", 3.0),
    ("DGS5", "5Y", 5.0),
    ("DGS7", "7Y", 7.0),
    ("DGS10", "10Y", 10.0),
    ("DGS20", "20Y", 20.0),
    ("DGS30", "30Y", 30.0),
]
