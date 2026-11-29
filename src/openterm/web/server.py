"""A small local web server: one JSON endpoint plus static files.

Binds to 127.0.0.1 by default. There is no authentication, so do not expose it
to a network you do not trust.
"""

from __future__ import annotations

from importlib.resources import files
from typing import Any

from fastapi import FastAPI, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .. import __version__
from ..commands import FUNCTIONS, completions
from ..core import Terminal

STATIC = files("openterm.web") / "static"


def create_app(terminal: Terminal) -> FastAPI:
    app = FastAPI(title="openterm", version=__version__, docs_url="/api/docs", redoc_url=None)
    app.state.terminal = terminal

    @app.get("/api/run")
    def run(q: str = Query(..., max_length=200, description="A command line, e.g. 'AAPL GP 6M'")) -> dict[str, Any]:
        return terminal.execute(q).to_dict()

    @app.get("/api/meta")
    def meta() -> dict[str, Any]:
        s = terminal.settings
        return {
            "version": __version__,
            "demo": s.demo,
            "offline": s.offline,
            "refresh_seconds": s.refresh_seconds,
            "completions": completions(),
            "functions": [
                {"code": f.code, "title": f.title, "usage": f.usage, "example": f.example} for f in FUNCTIONS.values()
            ],
            "watchlists": terminal.store.watchlists(),
        }

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(str(STATIC / "index.html"))

    app.mount("/static", StaticFiles(directory=str(STATIC)), name="static")
    return app
