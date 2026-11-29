"""Render the README screenshots into docs/.

TUI: Textual's own SVG export, driven headlessly.
Web: headless Google Chrome pointed at a running ``openterm web`` server.

    uv run python scripts/screenshots.py tui            # live data
    uv run python scripts/screenshots.py web --port 8765
"""

from __future__ import annotations

import argparse
import asyncio
import shutil
import subprocess
import sys
from pathlib import Path

DOCS = Path(__file__).resolve().parents[1] / "docs"
TUI_SHOTS = {
    "tui-chart.svg": "AAPL GP 1Y",
    "tui-des.svg": "MSFT DES",
    "tui-wei.svg": "WEI",
    "tui-crv.svg": "CRV",
    "tui-fa.svg": "AAPL FA",
    "tui-cmp.svg": "CMP AAPL MSFT NVDA 1Y",
}
WEB_SHOTS = {
    "web-chart.png": "AAPL GP 1Y",
    "web-cmp.png": "CMP AAPL MSFT NVDA 1Y",
    "web-crv.png": "CRV",
}
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


async def tui(size: tuple[int, int]) -> None:
    from openterm.core import Terminal
    from openterm.tui.app import OpenTermApp

    term = Terminal()
    for name, command in TUI_SHOTS.items():
        app = OpenTermApp(term, command)
        async with app.run_test(size=size) as pilot:
            await app.workers.wait_for_complete()
            await pilot.pause(0.3)
            app.save_screenshot(name, str(DOCS))
            print("wrote", DOCS / name, "->", app.current.title if app.current else "?")


def web(port: int) -> None:
    chrome = shutil.which("google-chrome") or shutil.which("chromium") or CHROME
    for name, command in WEB_SHOTS.items():
        url = f"http://127.0.0.1:{port}/?q={command.replace(' ', '%20')}"
        subprocess.run(
            [
                chrome,
                "--headless=new",
                "--disable-gpu",
                "--hide-scrollbars",
                "--window-size=1440,960",
                "--virtual-time-budget=8000",
                f"--screenshot={DOCS / name}",
                url,
            ],
            check=True,
            capture_output=True,
        )
        print("wrote", DOCS / name)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("target", choices=["tui", "web"])
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    DOCS.mkdir(exist_ok=True)
    if args.target == "tui":
        asyncio.run(tui((150, 46)))
    else:
        web(args.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
