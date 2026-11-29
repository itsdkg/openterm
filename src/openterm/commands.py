"""Command-bar grammar.

Security functions take the ticker first (``AAPL GP 6M``). Market screens stand
alone (``WEI``, ``FX``, ``CRV``). A few accept either order (``NEWS AAPL``).
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field

from .errors import CommandError


@dataclass(frozen=True)
class FunctionSpec:
    code: str
    title: str
    usage: str
    needs_symbol: bool
    example: str


FUNCTIONS: dict[str, FunctionSpec] = {
    spec.code: spec
    for spec in [
        FunctionSpec("DES", "Description and key stats", "<TICKER> DES", True, "AAPL DES"),
        FunctionSpec(
            "GP", "Price chart (1M 3M 6M YTD 1Y 2Y 5Y MAX, 1D 5D intraday)", "<TICKER> GP [PERIOD]", True, "AAPL GP 6M"
        ),
        FunctionSpec("FA", "Fundamentals: annual figures from SEC filings", "<TICKER> FA", True, "MSFT FA"),
        FunctionSpec("HDS", "Major, institutional and fund holders", "<TICKER> HDS", True, "NVDA HDS"),
        FunctionSpec("FIL", "Recent SEC filings", "<TICKER> FIL", True, "AAPL FIL"),
        FunctionSpec("NEWS", "Headlines for a ticker (default: SPY)", "NEWS [TICKER]", False, "NEWS TSLA"),
        FunctionSpec("Q", "Quick quote", "<TICKER> Q", True, "BTC-USD Q"),
        FunctionSpec(
            "CMP",
            "Compare total return, volatility and drawdown",
            "CMP <T1> <T2> [...] [PERIOD]",
            False,
            "CMP AAPL MSFT 1Y",
        ),
        FunctionSpec("WEI", "World equity indices", "WEI", False, "WEI"),
        FunctionSpec("FX", "Major currencies", "FX", False, "FX"),
        FunctionSpec("CRV", "US Treasury yield curve (FRED)", "CRV", False, "CRV"),
        FunctionSpec(
            "WATCH", "Watchlist with auto refresh", "WATCH [LIST] | WATCH ADD|RM <T...>", False, "WATCH ADD AMD"
        ),
        FunctionSpec("HELP", "List all functions", "HELP", False, "HELP"),
    ]
}

PERIODS = ["1D", "5D", "1M", "3M", "6M", "YTD", "1Y", "2Y", "5Y", "10Y", "MAX"]
_SYMBOL_RE = re.compile(r"^[A-Z0-9^][A-Z0-9.\-=^]{0,19}$")
_EITHER_ORDER = {"NEWS"}
_ALIASES = {"?": "HELP", "H": "HELP", "W": "WATCH", "COMP": "CMP", "QUOTE": "Q", "DESC": "DES", "CHART": "GP"}


@dataclass(frozen=True)
class Command:
    function: str
    symbols: tuple[str, ...] = ()
    args: tuple[str, ...] = field(default_factory=tuple)
    raw: str = ""

    @property
    def symbol(self) -> str | None:
        return self.symbols[0] if self.symbols else None

    @property
    def period(self) -> str | None:
        for a in self.args:
            if a in PERIODS:
                return a
        return None

    def canonical(self) -> str:
        if self.function in FUNCTIONS and FUNCTIONS[self.function].needs_symbol:
            return " ".join([*self.symbols, self.function, *self.args])
        return " ".join([self.function, *self.symbols, *self.args])


def is_symbol(token: str) -> bool:
    return bool(_SYMBOL_RE.match(token))


def suggest(token: str) -> str | None:
    matches = difflib.get_close_matches(token, list(FUNCTIONS), n=1, cutoff=0.5)
    return matches[0] if matches else None


def parse(line: str) -> Command:
    raw = line.strip()
    tokens = [_ALIASES.get(t, t) for t in raw.upper().replace(",", " ").split()]
    if not tokens:
        raise CommandError("Type a command, for example: AAPL DES. Type HELP for the list.")

    head = tokens[0]

    if head == "WATCH":
        rest = tokens[1:]
        if rest and rest[0] in {"ADD", "RM", "DEL"}:
            action = "RM" if rest[0] == "DEL" else rest[0]
            names = [t for t in rest[1:] if not t.startswith("@")]
            lists = [t[1:] for t in rest[1:] if t.startswith("@")]
            _check_symbols(names)
            if not names:
                raise CommandError(f"WATCH {action} needs at least one ticker, e.g. WATCH {action} AAPL")
            return Command("WATCH", tuple(names), (action, *lists[:1]), raw)
        return Command("WATCH", (), tuple(rest[:1]), raw)

    if head in FUNCTIONS and not FUNCTIONS[head].needs_symbol:
        rest = tokens[1:]
        args = tuple(t for t in rest if t in PERIODS)
        symbols = [t for t in rest if t not in PERIODS]
        _check_symbols(symbols)
        if head == "CMP" and len(symbols) < 2:
            raise CommandError("CMP needs at least two tickers, e.g. CMP AAPL MSFT")
        if head == "CMP" and len(symbols) > 8:
            raise CommandError("CMP supports up to 8 tickers")
        if head in {"WEI", "FX", "CRV", "HELP"} and symbols:
            raise CommandError(f"{head} takes no tickers")
        return Command(head, tuple(symbols), args, raw)

    if head in FUNCTIONS:
        raise CommandError(f"{head} needs a ticker first, e.g. {FUNCTIONS[head].example}")

    # Ticker-first form.
    if not is_symbol(head):
        raise CommandError(f"'{head}' is not a ticker or function. Type HELP for the list.")
    if len(tokens) == 1:
        return Command("DES", (head,), (), raw)
    func = tokens[1]
    if func in PERIODS:  # "AAPL 6M" is a chart shortcut
        return Command("GP", (head,), (func,), raw)
    if func not in FUNCTIONS:
        hint = suggest(func)
        extra = f" Did you mean {head} {hint}?" if hint else ""
        raise CommandError(f"Unknown function '{func}'.{extra}")
    if not FUNCTIONS[func].needs_symbol and func not in _EITHER_ORDER:
        raise CommandError(f"{func} does not take a ticker first. Try: {FUNCTIONS[func].usage}")
    args = tuple(tokens[2:])
    bad = [a for a in args if a not in PERIODS]
    if bad:
        raise CommandError(f"Unexpected '{' '.join(bad)}'. Periods: {' '.join(PERIODS)}")
    return Command(func, (head,), args, raw)


def _check_symbols(symbols: list[str]) -> None:
    for s in symbols:
        if not is_symbol(s):
            raise CommandError(f"'{s}' does not look like a ticker")


def completions() -> list[str]:
    """Strings offered by the command-bar autocomplete."""
    items = [spec.example for spec in FUNCTIONS.values()]
    items += [code for code, spec in FUNCTIONS.items() if not spec.needs_symbol]
    return sorted(set(items))
