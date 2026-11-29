"""The terminal UI: a command bar, a watchlist rail and one main view."""

from __future__ import annotations

from datetime import datetime

from rich.text import Text
from textual import events, on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, VerticalScroll
from textual.suggester import SuggestFromList
from textual.widgets import Footer, Input, Static

from .. import __version__, theme
from ..commands import completions
from ..core import Terminal
from ..models import View
from ..render import fmt_num, fmt_pct, render_view, tone

AUTO_REFRESH = ("WATCH", "WEI", "FX", "Q")


class CommandBar(Input):
    """Input with shell-style history on the up and down keys."""

    BINDINGS = [
        Binding("up", "history(-1)", "Previous", show=False),
        Binding("down", "history(1)", "Next", show=False),
    ]

    def __init__(self) -> None:
        super().__init__(
            placeholder="Type a command:  AAPL DES   AAPL GP 6M   CMP AAPL MSFT   WEI   CRV   HELP",
            suggester=SuggestFromList(completions(), case_sensitive=False),
            id="cmd",
        )
        self.history: list[str] = []
        self._pos = 0

    def remember(self, line: str) -> None:
        if line and (not self.history or self.history[-1] != line):
            self.history.append(line)
        self._pos = len(self.history)

    def action_history(self, step: int) -> None:
        if not self.history:
            return
        self._pos = max(0, min(len(self.history), self._pos + step))
        self.value = self.history[self._pos] if self._pos < len(self.history) else ""
        self.cursor_position = len(self.value)


class OpenTermApp(App[None]):
    TITLE = "openterm"
    CSS_PATH = "app.tcss"
    BINDINGS = [
        Binding("f1", "run('HELP')", "Help"),
        Binding("f2", "run('WEI')", "Indices"),
        Binding("f3", "run('FX')", "FX"),
        Binding("f4", "run('CRV')", "Curve"),
        Binding("f6", "run('WATCH')", "Watch"),
        Binding("f5", "refresh_view", "Refresh"),
        Binding("escape", "focus_command", "Command", show=False),
        Binding("ctrl+l", "focus_command", "Command", show=False),
        Binding("ctrl+q", "quit", "Quit"),
    ]

    def __init__(self, terminal: Terminal, first_command: str = "WATCH") -> None:
        super().__init__()
        self.terminal = terminal
        self.first_command = first_command
        self.current: View | None = None
        self.current_line = ""
        self.last_update = ""

    # ---------------------------------------------------------------- layout
    def compose(self) -> ComposeResult:
        yield Static(id="topbar")
        yield CommandBar()
        with Horizontal(id="main"):
            yield Static(id="rail")
            with VerticalScroll(id="body"):
                yield Static(id="view")
        yield Static(id="status")
        yield Footer()

    def on_mount(self) -> None:
        self.query_one("#cmd", CommandBar).focus()
        self._draw_topbar()
        self.set_interval(1.0, self._draw_topbar)
        self.set_interval(max(5, self.terminal.settings.refresh_seconds), self._auto_refresh)
        self.refresh_rail()
        self.execute(self.first_command)

    def _draw_topbar(self) -> None:
        t = Text()
        t.append(" openterm ", style=f"bold {theme.BG} on {theme.ACCENT}")
        t.append(f" v{__version__}  ", style=theme.MUTED)
        mode = (
            "DEMO DATA"
            if self.terminal.settings.demo
            else "OFFLINE"
            if self.terminal.settings.offline
            else "delayed data"
        )
        t.append(mode, style=theme.WARN if mode != "delayed data" else theme.MUTED)
        t.append("   For research and education. Not investment advice.", style=theme.MUTED)
        t.append(f"   {datetime.now():%Y-%m-%d %H:%M:%S}", style=theme.ACCENT_2)
        self.query_one("#topbar", Static).update(t)

    # ---------------------------------------------------------------- commands
    @on(Input.Submitted, "#cmd")
    def _submitted(self, event: Input.Submitted) -> None:
        line = event.value.strip()
        bar = self.query_one("#cmd", CommandBar)
        bar.remember(line)
        bar.value = ""
        if line.upper() in {"QUIT", "EXIT"}:
            self.exit()
            return
        if line:
            self.execute(line)

    def action_run(self, line: str) -> None:
        self.execute(line)

    def action_focus_command(self) -> None:
        self.query_one("#cmd", CommandBar).focus()

    def action_refresh_view(self) -> None:
        if self.current_line:
            self.execute(self.current_line, quiet=True)
        self.refresh_rail()

    def execute(self, line: str, quiet: bool = False) -> None:
        if not quiet:
            self._status(f"Running {line.upper()} …", theme.ACCENT_2)
        self._fetch(line)

    @work(thread=True, exclusive=True, group="command")
    def _fetch(self, line: str) -> None:
        view = self.terminal.execute(line)
        self.call_from_thread(self._show, line, view)

    def _show(self, line: str, view: View) -> None:
        self.current, self.last_update = view, datetime.now().strftime("%H:%M:%S")
        if view.kind != "message":
            self.current_line = view.command or line
        self._render_current()
        if view.kind == "message":
            self._status(view.title, theme.DOWN if view.data.get("level") == "error" else theme.WARN)
        else:
            stale = "  STALE (cached)" if view.stale else ""
            self._status(
                f"{view.command}   updated {self.last_update}   {view.source}{stale}",
                theme.WARN if view.stale else theme.MUTED,
            )
        if view.command.startswith("WATCH"):
            self.refresh_rail()

    def _render_current(self) -> None:
        if self.current is None:
            return
        body = self.query_one("#body")
        width = max(40, body.size.width - 2)
        height = max(12, body.size.height - 1)
        self.query_one("#view", Static).update(render_view(self.current, width, height))

    def on_resize(self, event: events.Resize) -> None:
        self.call_after_refresh(self._render_current)

    def _status(self, text: str, color: str) -> None:
        self.query_one("#status", Static).update(Text(f" {text}", style=color))

    def _auto_refresh(self) -> None:
        if self.current_line.split(" ")[0] in AUTO_REFRESH or self.current_line.endswith(" Q"):
            self.execute(self.current_line, quiet=True)
        self.refresh_rail()

    # ---------------------------------------------------------------- rail
    @work(thread=True, exclusive=True, group="rail")
    def refresh_rail(self) -> None:
        symbols = self.terminal.store.watchlist("default")[:20]
        view = self.terminal.board([(s, s, "") for s in symbols], "Watchlist") if symbols else None
        self.call_from_thread(self._draw_rail, view)

    def _draw_rail(self, view: View | None) -> None:
        t = Text()
        t.append("WATCHLIST\n", style=f"bold {theme.ACCENT_2}")
        if view is None or view.kind != "quotes":
            t.append("empty\nWATCH ADD AAPL", style=theme.MUTED)
        else:
            for q in view.data:
                t.append(f"{q['symbol']:<9}", style=f"bold {theme.TEXT}")
                t.append(f"{fmt_num(q['price']):>10}", style=theme.TEXT)
                t.append(f"{fmt_pct(q['change_pct']):>9}\n", style=tone(q["change_pct"]))
            if view.stale:
                t.append("\ncached", style=theme.WARN)
        self.query_one("#rail", Static).update(t)


def run_tui(terminal: Terminal, first_command: str = "WATCH") -> None:
    OpenTermApp(terminal, first_command).run()
