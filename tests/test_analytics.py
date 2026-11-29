import pytest

from openterm import analytics as a


def test_returns_and_drawdown() -> None:
    closes = [100, 110, 99, 120]
    assert a.total_return(closes) == pytest.approx(20.0)
    assert a.max_drawdown(closes) == pytest.approx(-10.0)
    assert a.normalize([50, 75]) == [100.0, 150.0]
    assert a.total_return([5]) is None and a.max_drawdown([]) is None


def test_volatility_constant_growth_is_zero() -> None:
    closes = [100 * 1.01**i for i in range(30)]
    assert a.volatility(closes) == pytest.approx(0.0, abs=1e-9)
    assert a.volatility([1, 2]) is None


def test_correlation() -> None:
    x = [1.0, 2.0, 3.0, 4.0]
    assert a.correlation(x, [2 * v for v in x]) == pytest.approx(1.0)
    assert a.correlation(x, [-v for v in x]) == pytest.approx(-1.0)
    assert a.correlation(x, [1, 1, 1, 1]) is None


def test_aligned_returns_uses_shared_dates() -> None:
    out = a.aligned_returns({"A": [("d1", 1.0), ("d2", 2.0), ("d3", 4.0)], "B": [("d2", 1.0), ("d3", 1.0)]})
    assert len(out["A"]) == 1 and len(out["B"]) == 1
