# Bundled fixtures

Small, trimmed copies of public US government data. They power `--demo` mode
and the offline test suite. All were downloaded on 2026-11-29.

| File | Source | Notes |
| --- | --- | --- |
| `treasury_2025.csv`, `treasury_2026.csv` | US Treasury daily par yield curve CSV (home.treasury.gov) | Rows trimmed to a few weeks |
| `fred_treasury_constant_maturity.csv` | Built in FRED's `fredgraph.csv` layout (DGS1MO ... DGS30) from the Treasury rows above | FRED's CSV endpoint did not answer from the build machine on 2026-11-29. FRED's DGS series are taken from the same Treasury par yield curve, so the values match. |
| `sec_companyfacts_0000320193.json` | SEC EDGAR XBRL company facts for Apple Inc. | Only the concepts openterm uses, 10-K entries since 2020 |
| `sec_submissions_0000320193.json` | SEC EDGAR submissions for Apple Inc. | 30 most recent filings |

Market prices in demo mode are synthetic random walks (see `sources/demo.py`), not Yahoo data.
