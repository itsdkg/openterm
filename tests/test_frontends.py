import pytest
from fastapi.testclient import TestClient
from rich.console import Console

from openterm.cli import main
from openterm.core import Terminal
from openterm.render import BrailleCanvas, fmt_num, line_chart, render_view, sparkline
from openterm.tui.app import OpenTermApp
from openterm.web.server import create_app

ALL = [
    "AAPL DES",
    "AAPL GP 6M",
    "AAPL FA",
    "AAPL HDS",
    "AAPL FIL",
    "NEWS AAPL",
    "WEI",
    "FX",
    "CRV",
    "WATCH",
    "CMP AAPL MSFT 1Y",
    "HELP",
    "BAD BAD",
]


@pytest.mark.parametrize("line", ALL)
def test_render_every_view(terminal: Terminal, line: str) -> None:
    console = Console(record=True, width=120, color_system=None)
    console.print(render_view(terminal.execute(line), 118, 40))
    assert console.export_text().strip()


def test_braille_and_formatting() -> None:
    c = BrailleCanvas(2, 1)
    c.set(0, 0, "red")
    c.set(3, 3, "red")
    assert c.rows()[0].plain == "⠁⢀"
    chart = line_chart({"a": [1, 2, 3, 2]}, width=40, height=5, x_labels=["d1", "d2", "d3", "d4"])
    assert "d1" in chart.plain and "┤" in chart.plain
    assert line_chart({"a": []}).plain == "no data"
    assert len(sparkline([1, 2, 3], 10).plain) == 3
    assert fmt_num(1.5e12) == "1.50T" and fmt_num(None) == "-" and fmt_num(2_500_000) == "2.50M"


def test_web_api(terminal: Terminal) -> None:
    client = TestClient(create_app(terminal))
    assert "openterm" in client.get("/").text
    meta = client.get("/api/meta").json()
    assert meta["demo"] is True and "AAPL GP 6M" in meta["completions"]
    view = client.get("/api/run", params={"q": "aapl gp 3m"}).json()
    assert view["kind"] == "chart" and view["command"] == "AAPL GP 3M"
    assert client.get("/api/run", params={"q": "x" * 300}).status_code == 422
    for asset in ("app.js", "charts.js", "style.css"):
        assert client.get(f"/static/{asset}").status_code == 200


async def test_tui_runs_commands(terminal: Terminal) -> None:
    app = OpenTermApp(terminal, "WEI")
    async with app.run_test(size=(140, 44)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert app.current is not None and app.current.kind == "quotes"
        await pilot.click("#cmd")
        await pilot.press(*"aapl gp 1y", "enter")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert app.current.command == "AAPL GP 1Y"
        await pilot.press("f4")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert app.current.kind == "curve"
        await pilot.press("up")
        assert app.query_one("#cmd").value == "aapl gp 1y"
        svg = app.export_screenshot()
        assert svg.startswith("<svg")


def test_cli_run_json(tmp_path, capsys) -> None:
    code = main(["--demo", "--home", str(tmp_path), "run", "AAPL", "GP", "1M", "--json"])
    assert code == 0 and '"kind": "chart"' in capsys.readouterr().out
    assert main(["--demo", "--home", str(tmp_path), "run", "DES"]) == 1
