import pytest

from openterm.commands import FUNCTIONS, PERIODS, completions, is_symbol, parse
from openterm.errors import CommandError


@pytest.mark.parametrize(
    ("line", "function", "symbols", "args"),
    [
        ("AAPL DES", "DES", ("AAPL",), ()),
        ("aapl gp 6m", "GP", ("AAPL",), ("6M",)),
        ("AAPL", "DES", ("AAPL",), ()),
        ("AAPL 1Y", "GP", ("AAPL",), ("1Y",)),
        ("NEWS AAPL", "NEWS", ("AAPL",), ()),
        ("AAPL NEWS", "NEWS", ("AAPL",), ()),
        ("NEWS", "NEWS", (), ()),
        ("WEI", "WEI", (), ()),
        ("fx", "FX", (), ()),
        ("CRV", "CRV", (), ()),
        ("CMP AAPL MSFT", "CMP", ("AAPL", "MSFT"), ()),
        ("CMP AAPL, MSFT NVDA 5Y", "CMP", ("AAPL", "MSFT", "NVDA"), ("5Y",)),
        ("WATCH", "WATCH", (), ()),
        ("WATCH tech", "WATCH", (), ("TECH",)),
        ("WATCH ADD AMD INTC", "WATCH", ("AMD", "INTC"), ("ADD",)),
        ("WATCH DEL AMD @tech", "WATCH", ("AMD",), ("RM", "TECH")),
        ("BRK-B FA", "FA", ("BRK-B",), ()),
        ("EURUSD=X Q", "Q", ("EURUSD=X",), ()),
        ("^GSPC GP MAX", "GP", ("^GSPC",), ("MAX",)),
        ("?", "HELP", (), ()),
    ],
)
def test_parse_valid(line: str, function: str, symbols: tuple, args: tuple) -> None:
    cmd = parse(line)
    assert (cmd.function, cmd.symbols, cmd.args) == (function, symbols, args)


@pytest.mark.parametrize(
    ("line", "fragment"),
    [
        ("", "Type a command"),
        ("DES", "needs a ticker"),
        ("CMP AAPL", "at least two"),
        ("AAPL GPX", "Did you mean AAPL GP"),
        ("AAPL GP 7Q", "Unexpected"),
        ("WEI AAPL", "takes no tickers"),
        ("AAPL WEI", "does not take a ticker"),
        ("WATCH ADD", "at least one ticker"),
        ("$$$", "not a ticker"),
        ("CMP A B C D E F G H I", "up to 8"),
    ],
)
def test_parse_errors(line: str, fragment: str) -> None:
    with pytest.raises(CommandError, match=fragment):
        parse(line)


def test_canonical_and_period() -> None:
    assert parse("aapl gp 6m").canonical() == "AAPL GP 6M"
    assert parse("cmp aapl msft 1y").canonical() == "CMP AAPL MSFT 1Y"
    assert parse("AAPL GP").period is None


def test_symbol_rules_and_completions() -> None:
    assert is_symbol("BTC-USD") and is_symbol("000001.SS") and not is_symbol("A B")
    assert "AAPL GP 6M" in completions() and "WEI" in completions()
    assert set(PERIODS) >= {"1M", "1Y", "MAX"}
    assert all(spec.example for spec in FUNCTIONS.values())
