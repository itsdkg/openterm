# openterm

A free, keyboard-driven market terminal for your laptop: type `AAPL GP 1Y` and get a chart, in your terminal or in a local browser tab.

> **For research and education. Not investment advice.** Market data is delayed and comes from free public sources. Do not use openterm to make trading decisions.

![openterm TUI showing a one-year AAPL price chart next to a watchlist](docs/tui-chart.svg)

openterm has two front ends on one core. The **terminal UI** is built with [Textual](https://textual.textualize.io/) and draws charts with braille characters. The **web view** is a small FastAPI server with a hand-written canvas chart library, for when you want hover readouts and a bigger chart. Both speak the same command language and share one cache.

## Features

- **Command bar** with ticker-first functions (`AAPL DES`, `MSFT FA`, `CMP AAPL MSFT NVDA 1Y`), autocomplete, history on the arrow keys and "did you mean" hints.
- **Price charts** from 1 day (5 minute bars) to max history, with return, high/low, annualised volatility and max drawdown.
- **Fundamentals from SEC filings**: five fiscal years of revenue, margins, EPS, cash flow and balance sheet items, read from EDGAR XBRL company facts. Falls back to Yahoo statements for non-US filers.
- **US Treasury yield curve** from FRED, with the curve one month and one year earlier and the 10Y-2Y, 10Y-3M and 30Y-5Y spreads. Falls back to Treasury.gov if FRED does not answer.
- **World indices, FX majors, holders, headlines, recent SEC filings.**
- **Watchlists** stored locally, with auto refresh (default every 30 s).
- **Offline friendly**: every result is cached in SQLite. If a source is down you get the last cached copy, clearly marked STALE, instead of a crash. `--offline` never touches the network.
- **Polite to free sources**: per-source token-bucket rate limits, retries with backoff on 429/5xx, a short cooldown after network failures.
- **Demo mode** (`--demo`): synthetic prices plus bundled SEC and Treasury samples. Works with no network at all.

## Quick start

Requires Python 3.12 and [uv](https://docs.astral.sh/uv/).

```bash
git clone <this repo> openterm && cd openterm
uv sync

uv run openterm                 # terminal UI (starts on your watchlist)
uv run openterm tui AAPL GP 1Y  # terminal UI, opening a chart
uv run openterm web --open      # web view on http://127.0.0.1:8765
uv run openterm run CRV         # one command, printed to stdout
uv run openterm run AAPL FA --json

uv run openterm --demo          # no network needed
```

Inside the TUI: type a command and press Enter. `F1` help, `F2` indices, `F3` FX, `F4` yield curve, `F6` watchlist, `F5` refresh, `Up`/`Down` history, `Esc` back to the command bar, `Ctrl+Q` quit. In the web view press `/` to focus the command bar and click any quote row to open its chart.

## Command reference

| Command | What it shows | Source |
| --- | --- | --- |
| `<TICKER> DES` (or just `<TICKER>`) | Description, key figures, 3 month price line | Yahoo Finance |
| `<TICKER> GP [PERIOD]` | Price chart. Periods: `1D 5D 1M 3M 6M YTD 1Y 2Y 5Y 10Y MAX`. `AAPL 6M` is a shortcut | Yahoo Finance |
| `<TICKER> FA` | Five fiscal years of annual figures plus margins, growth and free cash flow | SEC EDGAR (Yahoo fallback) |
| `<TICKER> HDS` | Ownership summary, top institutional and mutual fund holders | Yahoo Finance |
| `<TICKER> FIL` | 25 most recent SEC filings with links | SEC EDGAR |
| `NEWS [TICKER]` / `<TICKER> NEWS` | Recent headlines (default SPY) | Yahoo Finance |
| `<TICKER> Q` | Quick quote | Yahoo Finance |
| `CMP <T1> <T2> [...] [PERIOD]` | Growth-of-100 chart, return, volatility, max drawdown, correlation (2 to 8 tickers) | Yahoo Finance |
| `WEI` | 18 world equity indices grouped by region | Yahoo Finance |
| `FX` | Major, cross and emerging-market currency pairs plus the dollar index | Yahoo Finance |
| `CRV` | US Treasury curve 1M to 30Y, compared with 1 month and 1 year ago | FRED (Treasury.gov fallback) |
| `WATCH [LIST]` | Watchlist board with auto refresh | Yahoo Finance |
| `WATCH ADD <T...> [@LIST]` / `WATCH RM <T...> [@LIST]` | Edit a watchlist (default list: `default`) | local file |
| `HELP` | All functions | |

Tickers use Yahoo symbols: `BRK-B`, `^GSPC`, `EURUSD=X`, `BTC-USD`, `NESN.SW`.

## Screenshots

All screenshots are real openterm output from 2026-11-29 in demo mode: prices, quotes and company descriptions are synthetic (no Yahoo data is redistributed); fundamentals come from public SEC filings and the yield curve from Treasury.gov. The TUI images are Textual's own SVG export; the web images are headless Chrome. Regenerate them with `scripts/screenshots.py` (set `OPENTERM_DEMO=1` to match).

| Terminal UI | |
| --- | --- |
| ![MSFT DES](docs/tui-des.svg) | ![Yield curve](docs/tui-crv.svg) |
| ![World indices](docs/tui-wei.svg) | ![AAPL fundamentals from SEC](docs/tui-fa.svg) |

Web view:

![Web view: AAPL one-year chart with volume](docs/web-chart.png)
![Web view: compare AAPL, MSFT and NVDA](docs/web-cmp.png)
![Web view: Treasury yield curve](docs/web-crv.png)

## How it works

```mermaid
flowchart LR
    subgraph Front ends
        TUI["Textual TUI<br/>braille charts"]
        WEB["Web view<br/>FastAPI + canvas charts"]
        CLI["openterm run"]
    end
    TUI --> CORE
    WEB -->|GET /api/run?q=...| CORE
    CLI --> CORE
    CORE["core.Terminal<br/>parse command, dispatch, build View"] --> CACHE[("SQLite cache<br/>TTL + stale reads")]
    CACHE -->|miss or expired| SRC
    subgraph SRC [Sources, rate limited]
        YF["Yahoo Finance<br/>via yfinance"]
        FRED["FRED CSV"]
        UST["Treasury.gov CSV"]
        SEC["SEC EDGAR JSON"]
    end
```

1. `commands.parse` turns a line like `cmp aapl msft 1y` into a `Command`.
2. `core.Terminal.run` calls the handler, which asks the cache first. On a miss it fetches through a source module, which normalises the payload into plain dicts (no pandas leaves the source layer).
3. If the source fails and an expired copy exists, the expired copy is returned with `stale=True` and a note. If nothing is cached, the user gets a clear message, never a traceback.
4. The handler returns a `View` (kind, title, data, source, notes). `render.py` draws it with Rich for the TUI and `openterm run`; the web page gets the same `View` as JSON and draws it with `charts.js`.

Local files live in `./data/` by default (set `OPENTERM_HOME` or `--home` to move them): `config.json`, `watchlists.json`, `cache.sqlite`. The folder is gitignored.

## Data sources and terms

| Source | Used for | Access | Terms notes |
| --- | --- | --- | --- |
| Yahoo Finance via [yfinance](https://github.com/ranaroussi/yfinance) | Prices, quotes, profiles, holders, news, fallback statements | Unofficial, no key | yfinance is not affiliated with Yahoo. Yahoo's terms limit the data to personal use; do not redistribute it. Data is delayed and the unofficial API can change or rate-limit without notice. |
| [FRED](https://fred.stlouisfed.org/) `fredgraph.csv` | Treasury constant maturity yields (DGS1MO ... DGS30) | Public CSV, no key | Series come from the Federal Reserve Board's H.15 release. FRED's terms ask you to cite FRED, Federal Reserve Bank of St. Louis, when you publish results. |
| [US Treasury](https://home.treasury.gov/resource-center/data-chart-center/interest-rates) daily par yield curve CSV | Yield curve fallback | Public CSV, no key | US government work, public domain. |
| [SEC EDGAR](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) company facts, submissions, ticker list | Fundamentals, filings, ticker to CIK | Public JSON, no key | SEC fair access: at most 10 requests per second and a descriptive User-Agent. openterm sends `openterm/0.1.0 (open-source research tool)` and stays at 5 per second. |

Cache lifetimes: quotes 20 s, intraday bars 2 min, daily bars 1 h, news 15 min, yield curve 6 h, profiles, holders and SEC facts 1 day, SEC ticker list 7 days.

## Verified run

Every command below was run against live sources on 2026-11-29. This is a functional check, not a performance claim.

| Command | Result | Source that answered |
| --- | --- | --- |
| `AAPL DES`, `AAPL GP 1Y`, `AAPL HDS`, `NEWS AAPL`, `WEI`, `FX`, `WATCH`, `CMP AAPL MSFT NVDA 1Y` | OK | Yahoo Finance |
| `AAPL FA` | OK. FY2023 revenue 383.285B USD and diluted EPS 6.13 match Apple's 10-K | SEC EDGAR company facts |
| `AAPL FIL` | OK | SEC EDGAR submissions |
| `SAP FA` | OK through the fallback (SAP files IFRS 20-F, not us-gaap) | Yahoo Finance |
| `CRV` | OK through the fallback. FRED's CSV endpoint timed out on every attempt during the build session | Treasury.gov |
| `CMP AAPL MSFT NVDA 1Y` correlations (0.17, 0.10) | Matched an independent pandas calculation on the same data | |

Test suite: 102 tests, all offline (outbound sockets are blocked in `conftest.py`), about 2 seconds.

## Configuration

`data/config.json` (create it by hand; every key is optional):

```json
{
  "refresh_seconds": 30,
  "default_period": "1Y",
  "http_timeout": 15.0,
  "sec_user_agent": "openterm/0.1.0 (open-source research tool)"
}
```

Environment variables: `OPENTERM_HOME`, `OPENTERM_OFFLINE=1`, `OPENTERM_DEMO=1` (see `.env.example`). openterm needs no API keys.

## Limitations

- **Delayed and unofficial prices.** Yahoo quotes are typically 15 minutes delayed or end of day, and the "live" refresh only re-reads that delayed feed. Not suitable for trading.
- **Quotes are computed from daily bars** (last close vs. previous close), so intraday change on a board can lag the exchange.
- **yfinance can break** when Yahoo changes its site, and Yahoo rate-limits heavy use. Cached data and STALE marks soften this but cannot replace a licensed feed.
- **FA covers us-gaap filers.** IFRS filers (many foreign private issuers) fall back to Yahoo's income statement with fewer rows.
- **SEC ticker list**: www.sec.gov sometimes refuses clients without contact details in the User-Agent. openterm then uses a built-in list of about 30 large US tickers. To widen coverage, put your own contact in `sec_user_agent`.
- **FRED availability**: if FRED's CSV endpoint does not answer, the curve comes from Treasury.gov. FRED's DGS series are taken from the same Treasury par yield curve.
- **No authentication on the web view.** It binds to 127.0.0.1; do not expose it to a network.
- No order entry, no broker connection, no portfolio tracking by design.

## Development

```bash
uv sync
uv run pytest           # offline, uses src/openterm/fixtures
uv run ruff check . && uv run ruff format --check .
OPENTERM_DEMO=1 uv run python scripts/screenshots.py tui     # writes docs/tui-*.svg (demo data)
uv run openterm web &   # then:
uv run python scripts/screenshots.py web     # writes docs/web-*.png (needs Google Chrome)
```

Layout: `commands.py` (grammar), `core.py` (dispatch, caching, fallbacks), `sources/` (Yahoo, FRED/Treasury, EDGAR, demo, fixtures), `render.py` (Rich renderers and braille charts), `tui/` (Textual app), `web/` (FastAPI server and static page).

## Roadmap

- IFRS concepts (`ifrs-full`) in FA for foreign filers.
- Quarterly view in FA and a TTM column.
- More FRED screens: inflation, unemployment, Fed funds, credit spreads.
- Candlestick mode and simple overlays (moving averages) in GP.
- Named function keys and layouts saved in `config.json`.
- Export any view to CSV.

## Credits

Built on [Textual](https://github.com/Textualize/textual) and [Rich](https://github.com/Textualize/rich) by Textualize, [FastAPI](https://fastapi.tiangolo.com/) and [Uvicorn](https://www.uvicorn.org/), [HTTPX](https://www.python-httpx.org/), [yfinance](https://github.com/ranaroussi/yfinance), [pandas](https://pandas.pydata.org/), and tooling from [uv](https://github.com/astral-sh/uv), [Ruff](https://github.com/astral-sh/ruff) and [pytest](https://pytest.org/). Data from Yahoo Finance, the Federal Reserve Bank of St. Louis (FRED), the US Department of the Treasury and the US Securities and Exchange Commission. openterm is an independent project and is not affiliated with any of them.

## License

MIT. See [LICENSE](LICENSE).
