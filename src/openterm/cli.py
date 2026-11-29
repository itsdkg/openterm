"""Command-line entry point: ``openterm [tui|web|run|cache]``."""

from __future__ import annotations

import argparse
import json
import sys
import webbrowser
from pathlib import Path

from . import __version__


def _terminal(args: argparse.Namespace):
    from .config import Store
    from .core import Terminal

    store = Store(Path(args.home) if args.home else None)
    settings = store.load_settings()
    if args.demo:
        settings.demo = True
    if args.offline:
        settings.offline = True
    return Terminal(store, settings)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="openterm",
        description="Keyboard-driven market terminal. For research and education. Not investment advice.",
    )
    parser.add_argument("--version", action="version", version=f"openterm {__version__}")
    parser.add_argument(
        "--home", help="data folder for config, watchlists and cache (default: ./data or $OPENTERM_HOME)"
    )
    parser.add_argument("--demo", action="store_true", help="use synthetic prices; no network for market data")
    parser.add_argument("--offline", action="store_true", help="never touch the network; serve cached data only")
    sub = parser.add_subparsers(dest="cmd")

    p_tui = sub.add_parser("tui", help="start the terminal UI (default)")
    p_tui.add_argument("command", nargs="*", help="first command to run, e.g. AAPL GP 6M")

    p_web = sub.add_parser("web", help="start the local web view")
    p_web.add_argument("--host", default="127.0.0.1")
    p_web.add_argument("--port", type=int, default=8765)
    p_web.add_argument("--open", action="store_true", help="open a browser tab")

    p_run = sub.add_parser("run", help="run one command and print the result")
    p_run.add_argument("command", nargs="+", help="e.g. AAPL FA")
    p_run.add_argument("--json", action="store_true", help="print the raw view as JSON")
    p_run.add_argument("--width", type=int, default=None)

    p_cache = sub.add_parser("cache", help="cache maintenance")
    p_cache.add_argument("action", choices=["stats", "clear"])

    args = parser.parse_args(argv)
    cmd = args.cmd or "tui"

    if cmd == "tui":
        from .tui.app import run_tui

        term = _terminal(args)
        run_tui(term, " ".join(getattr(args, "command", []) or []) or "WATCH")
        return 0

    if cmd == "web":
        import uvicorn

        from .web.server import create_app

        term = _terminal(args)
        url = f"http://{args.host}:{args.port}/"
        print(f"openterm web view on {url}  (Ctrl+C to stop)")
        if args.open:
            webbrowser.open(url)
        uvicorn.run(create_app(term), host=args.host, port=args.port, log_level="warning")
        return 0

    if cmd == "run":
        term = _terminal(args)
        view = term.execute(" ".join(args.command))
        if args.json:
            print(json.dumps(view.to_dict(), indent=2, default=str))
        else:
            from rich.console import Console

            from .render import render_view

            console = Console(width=args.width)
            console.print(render_view(view, console.width - 2, min(40, console.height)))
        term.close()
        return 1 if view.kind == "message" and view.data.get("level") == "error" else 0

    if cmd == "cache":
        term = _terminal(args)
        if args.action == "clear":
            print(f"removed {term.cache.clear()} cached entries")
        else:
            print(json.dumps(term.cache.stats()))
        return 0

    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
