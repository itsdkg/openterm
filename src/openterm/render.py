"""Turn a ``View`` into Rich renderables. Used by the TUI and ``openterm run``."""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

from rich.console import Group, RenderableType
from rich.padding import Padding
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from . import theme
from .models import View

# ---------------------------------------------------------------- formatting


def fmt_num(value: Any, digits: int = 2) -> str:
    if value is None:
        return "-"
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return str(value)
    v = float(value)
    if math.isnan(v):
        return "-"
    a = abs(v)
    for size, suffix in ((1e12, "T"), (1e9, "B"), (1e6, "M")):
        if a >= size:
            return f"{v / size:,.2f}{suffix}"
    if a >= 1000:
        return f"{v:,.0f}" if v == int(v) else f"{v:,.2f}"
    if a and a < 0.01:
        return f"{v:.4f}"
    return f"{v:,.{digits}f}"


def fmt_pct(value: float | None, signed: bool = True) -> str:
    if value is None:
        return "-"
    return f"{value:+.2f}%" if signed else f"{value:.2f}%"


def tone(value: float | None) -> str:
    if value is None or value == 0:
        return theme.MUTED
    return theme.UP if value > 0 else theme.DOWN


def signed(value: float | None, text: str | None = None) -> Text:
    return Text(text if text is not None else fmt_num(value), style=tone(value))


# ---------------------------------------------------------------- braille canvas

_DOTS = ((0x01, 0x08), (0x02, 0x10), (0x04, 0x20), (0x40, 0x80))


class BrailleCanvas:
    """A character grid where each cell holds a 2x4 dot braille pattern."""

    def __init__(self, width: int, height: int) -> None:
        self.width, self.height = max(1, width), max(1, height)
        self.cells = [[0] * self.width for _ in range(self.height)]
        self.styles: list[list[str | None]] = [[None] * self.width for _ in range(self.height)]

    @property
    def dot_width(self) -> int:
        return self.width * 2

    @property
    def dot_height(self) -> int:
        return self.height * 4

    def set(self, x: int, y: int, style: str) -> None:
        if 0 <= x < self.dot_width and 0 <= y < self.dot_height:
            row, col = y // 4, x // 2
            self.cells[row][col] |= _DOTS[y % 4][x % 2]
            self.styles[row][col] = style

    def line(self, x0: int, y0: int, x1: int, y1: int, style: str) -> None:
        steps = max(abs(x1 - x0), abs(y1 - y0), 1)
        for i in range(steps + 1):
            self.set(round(x0 + (x1 - x0) * i / steps), round(y0 + (y1 - y0) * i / steps), style)

    def rows(self) -> list[Text]:
        out = []
        for r in range(self.height):
            t = Text()
            for c in range(self.width):
                bits = self.cells[r][c]
                t.append(chr(0x2800 + bits) if bits else " ", style=self.styles[r][c] or "")
            out.append(t)
        return out


def line_chart(
    series: dict[str, Sequence[float]],
    width: int = 80,
    height: int = 16,
    x_labels: Sequence[str] = (),
    styles: Sequence[str] = tuple(theme.SERIES),
    y_fmt: Any = fmt_num,
) -> Text:
    """Line chart with a right-hand y axis and a few x labels underneath."""
    values = [v for s in series.values() for v in s if v is not None]
    if not values:
        return Text("no data", style=theme.MUTED)
    lo, hi = min(values), max(values)
    if hi == lo:
        hi, lo = hi + 1, lo - 1
    pad = (hi - lo) * 0.05
    lo, hi = lo - pad, hi + pad
    axis_w = max(len(y_fmt(hi)), len(y_fmt(lo))) + 1
    plot_w = max(10, width - axis_w - 1)
    canvas = BrailleCanvas(plot_w, height)
    for idx, (_, s) in enumerate(series.items()):
        pts = [v for v in s]
        n = len(pts)
        if n == 0:
            continue
        style = styles[idx % len(styles)]
        prev: tuple[int, int] | None = None
        for i, v in enumerate(pts):
            if v is None:
                prev = None
                continue
            x = round(i * (canvas.dot_width - 1) / max(1, n - 1))
            y = round((hi - v) * (canvas.dot_height - 1) / (hi - lo))
            if prev:
                canvas.line(prev[0], prev[1], x, y, style)
            else:
                canvas.set(x, y, style)
            prev = (x, y)
    rows = canvas.rows()
    out = Text()
    ticks = {0: hi, height // 2: (hi + lo) / 2, height - 1: lo}
    for r, row in enumerate(rows):
        out.append_text(row)
        out.append(" ┤" if r in ticks else " │", style=theme.BORDER)
        if r in ticks:
            out.append(y_fmt(ticks[r]), style=theme.MUTED)
        out.append("\n")
    if x_labels:
        out.append_text(_x_axis(list(x_labels), plot_w))
    return out


def _x_axis(labels: list[str], width: int) -> Text:
    line = [" "] * width
    n = len(labels)
    count = max(2, min(6, width // 16))
    for k in range(count):
        i = round(k * (n - 1) / (count - 1)) if n > 1 else 0
        label = labels[i]
        pos = round(i * (width - 1) / max(1, n - 1))
        start = min(max(0, pos - len(label) // 2), width - len(label))
        if all(c == " " for c in line[max(0, start - 1) : start + len(label) + 1]):
            line[start : start + len(label)] = list(label)
    return Text("".join(line), style=theme.MUTED)


def sparkline(values: Sequence[float], width: int = 40) -> Text:
    if not values:
        return Text("")
    blocks = "▁▂▃▄▅▆▇█"
    step = max(1, len(values) / width)
    sampled = [values[min(len(values) - 1, int(i * step))] for i in range(min(width, len(values)))]
    lo, hi = min(sampled), max(sampled)
    span = hi - lo or 1
    chars = "".join(blocks[min(7, int((v - lo) / span * 7.999))] for v in sampled)
    return Text(chars, style=tone(values[-1] - values[0]))


# ---------------------------------------------------------------- tables


def _table(title: str = "", columns: Sequence[str] = (), *, first_left: bool = True) -> Table:
    t = Table(
        title=Text(title, style=f"bold {theme.ACCENT_2}") if title else None,
        title_justify="left",
        header_style=f"bold {theme.ACCENT}",
        border_style=theme.BORDER,
        row_styles=["", f"on {theme.PANEL_ALT}"],
        expand=False,
        pad_edge=False,
        show_edge=False,
    )
    for i, c in enumerate(columns):
        t.add_column(c, justify="left" if (i == 0 and first_left) else "right", no_wrap=i > 0)
    return t


def data_table(spec: dict[str, Any], max_cell: int = 48) -> RenderableType:
    cols = spec.get("columns", [])
    t = _table(spec.get("title", ""), cols)
    text_cols = {
        i
        for i, c in enumerate(cols)
        if c.lower()
        in {
            "holder",
            "description",
            "form",
            "link",
            "measure",
            "value",
            "date reported",
            "filed",
            "period",
            "usage",
            "what it shows",
            "example",
        }
    }
    for i in text_cols:
        if i < len(t.columns):
            t.columns[i].justify = "left"
    for row in spec.get("rows", []):
        cells: list[RenderableType] = []
        for i, cell in enumerate(row):
            col = cols[i] if i < len(cols) else ""
            if isinstance(cell, (int, float)) and not isinstance(cell, bool):
                is_pct = "%" in col or col.lower().startswith("pct")
                if col.lower() in {"pctheld", "pctchange"}:
                    cells.append(
                        signed(cell, f"{cell * 100:+.2f}%") if "change" in col.lower() else Text(f"{cell * 100:.2f}%")
                    )
                elif is_pct and "corr" not in col.lower():
                    cells.append(
                        signed(cell, f"{cell:+.1f}")
                        if "growth" in str(row[0]).lower() or "return" in col.lower() or "drawdown" in col.lower()
                        else Text(f"{cell:.1f}")
                    )
                elif "corr" in col.lower():
                    cells.append(Text(f"{cell:.2f}"))
                elif isinstance(row[0], str) and "%" in row[0]:
                    cells.append(signed(cell, f"{cell:.1f}") if "growth" in row[0].lower() else Text(f"{cell:.1f}"))
                else:
                    cells.append(Text(fmt_num(cell)))
            else:
                s = "-" if cell is None else str(cell)
                if col.lower() == "link" and len(s) > max_cell:
                    s = "…" + s[-(max_cell - 1) :]
                elif len(s) > max_cell:
                    s = s[: max_cell - 1] + "…"
                cells.append(Text(s))
        t.add_row(*cells)
    parts: list[RenderableType] = [t]
    if spec.get("note"):
        parts.append(Text(spec["note"], style=theme.MUTED))
    return Group(*parts)


# ---------------------------------------------------------------- view renderers


def _header(view: View) -> Text:
    t = Text()
    t.append(f" {view.title} ", style=f"bold {theme.BG} on {theme.ACCENT}")
    if view.source:
        t.append(f"  {view.source}", style=theme.MUTED)
    if view.stale:
        t.append("  STALE", style=f"bold {theme.WARN}")
    return t


def render_profile(view: View, width: int) -> RenderableType:
    d = view.data
    p = d["profile"]
    head = Text()
    if p.get("price") is not None:
        head.append(f"{fmt_num(p['price'])} {p.get('currency', '')}", style=f"bold {theme.TEXT}")
        if d.get("change") is not None:
            head.append("  ")
            head.append(f"{d['change']:+,.2f} ({d['change_pct']:+.2f}%)", style=tone(d["change"]))
    if d.get("spark"):
        head.append("   3M ", style=theme.MUTED)
        head.append_text(sparkline(d["spark"], min(48, max(10, width - 50))))
    stats = _table("Key figures", ["Field", "Value", "Field ", "Value "])
    for c in stats.columns:
        c.justify = "left"
    items = list(p.get("fields", {}).items())
    half = math.ceil(len(items) / 2)
    left, right = items[:half], items[half:]
    for i in range(half):
        lk, lv = left[i]
        rk, rv = right[i] if i < len(right) else ("", "")
        stats.add_row(Text(lk, style=theme.MUTED), _field(lk, lv), Text(rk, style=theme.MUTED), _field(rk, rv))
    summary = p.get("summary") or ""
    if len(summary) > 900:
        summary = summary[:900].rsplit(" ", 1)[0] + " …"
    return Group(head, Text(""), stats, Text(""), Text(summary, style=theme.TEXT))


def _field(label: str, value: Any) -> Text:
    if value in ("", None):
        return Text("")
    if label in {"Profit margin", "Return on equity"} and isinstance(value, (int, float)):
        return Text(f"{value * 100:.1f}%")
    if label == "Dividend yield %" and isinstance(value, (int, float)):
        return Text(f"{value:.2f}%")
    if label == "Employees" and isinstance(value, (int, float)):
        return Text(f"{value:,.0f}")
    return Text(fmt_num(value))


def render_chart(view: View, width: int, height: int) -> RenderableType:
    d = view.data
    bars = d["bars"]
    closes = [b["close"] for b in bars]
    labels = [b["date"][5:] if d["interval"].endswith("m") else b["date"] for b in bars]
    st = d["stats"]
    color = theme.UP if (st["change_pct"] or 0) >= 0 else theme.DOWN
    chart = line_chart({d["symbol"]: closes}, width=width, height=max(8, height), x_labels=labels, styles=[color])
    summary = Text()
    summary.append(f"Last {fmt_num(st['last'])}  ", style=f"bold {theme.TEXT}")
    summary.append(f"{d['period']} {fmt_pct(st['change_pct'])}  ", style=tone(st["change_pct"]))
    summary.append(f"High {fmt_num(st['high'])}  Low {fmt_num(st['low'])}  ", style=theme.TEXT)
    summary.append(f"Vol {fmt_pct(st['volatility_pct'], False)} ann.  ", style=theme.MUTED)
    summary.append(f"Max DD {fmt_pct(st['max_drawdown_pct'])}  ", style=theme.MUTED)
    summary.append(f"{st['bars']} bars ({d['interval']})", style=theme.MUTED)
    return Group(summary, Text(""), chart)


def render_quotes(view: View, width: int) -> RenderableType:
    quotes = view.data
    has_names = any(q["name"] != q["symbol"] for q in quotes)
    has_groups = any(q.get("group") for q in quotes)
    cols = (
        (["Region"] if has_groups else [])
        + ["Symbol"]
        + (["Name"] if has_names else [])
        + ["Last", "Change", "Change %", "As of"]
    )
    t = _table("", cols)
    if has_groups:
        t.columns[1].justify = "left"
    if has_names:
        t.columns[cols.index("Name")].justify = "left"
    last_group = None
    for q in quotes:
        row: list[RenderableType] = []
        if has_groups:
            g = q.get("group", "")
            row.append(Text(g if g != last_group else "", style=theme.ACCENT_2))
            last_group = g
        row.append(Text(q["symbol"], style=f"bold {theme.TEXT}"))
        if has_names:
            row.append(Text(q["name"], style=theme.TEXT))
        row += [
            Text(fmt_num(q["price"], 4 if (q["price"] or 0) < 20 else 2)),
            signed(
                q["change"],
                "-"
                if q["change"] is None
                else f"{q['change']:+,.4f}"
                if abs(q["change"]) < 1
                else f"{q['change']:+,.2f}",
            ),
            signed(q["change_pct"], fmt_pct(q["change_pct"])),
            Text(q.get("as_of", ""), style=theme.MUTED),
        ]
        t.add_row(*row)
    return t


def render_news(view: View, width: int) -> RenderableType:
    parts: list[RenderableType] = []
    for i, n in enumerate(view.data, 1):
        t = Text()
        t.append(f"{i:>2}  ", style=theme.ACCENT)
        t.append(n["title"], style=f"bold {theme.TEXT}")
        t.append(f"\n    {n['publisher']}  {n['published']}", style=theme.MUTED)
        if n.get("url"):
            t.append(f"  {n['url'][:80]}", style=f"{theme.MUTED} underline")
        parts.append(t)
    return Group(*parts)


def render_curve(view: View, width: int, height: int) -> RenderableType:
    d = view.data
    tenors = [p["tenor"] for p in d["points"]]
    series = {f"Latest ({d['date']})": [p["rate"] for p in d["points"]]}
    for label, pts in d.get("compare", {}).items():
        series[label] = [p["rate"] for p in pts]
    styles = [theme.ACCENT, theme.ACCENT_2, theme.SERIES[2]]
    chart = line_chart(
        series,
        width=min(width, 100),
        height=max(8, height),
        x_labels=tenors,
        styles=styles,
        y_fmt=lambda v: f"{v:.2f}%",
    )
    legend = Text()
    for i, name in enumerate(series):
        legend.append("━━ ", style=styles[i % len(styles)])
        legend.append(f"{name}   ", style=theme.TEXT)
    t = _table("", ["Tenor", *series.keys()])
    for i, tenor in enumerate(tenors):
        t.add_row(tenor, *[Text("-" if s[i] is None else f"{s[i]:.2f}") for s in series.values()])
    spreads = Text()
    for k, v in d.get("spreads", {}).items():
        spreads.append(f"{k}: ", style=theme.MUTED)
        spreads.append(f"{v:+.0f}  " if v is not None else "-  ", style=tone(v))
    return Group(legend, Text(""), chart, Text(""), spreads, Text(""), t)


def render_compare(view: View, width: int, height: int) -> RenderableType:
    d = view.data
    lines = d["lines"]
    longest = max(lines.values(), key=len)
    chart = line_chart(
        {k: [v for _, v in pts] for k, pts in lines.items()},
        width=width,
        height=max(8, height),
        x_labels=[x for x, _ in longest],
        y_fmt=lambda v: f"{v:.0f}",
    )
    legend = Text("Growth of 100   ", style=theme.MUTED)
    for i, name in enumerate(lines):
        legend.append("━━ ", style=theme.SERIES[i % len(theme.SERIES)])
        legend.append(f"{name}   ", style=theme.TEXT)
    return Group(legend, chart, Text(""), data_table(d["table"]))


def render_message(view: View) -> RenderableType:
    level = view.data.get("level", "info")
    color = {"error": theme.DOWN, "warning": theme.WARN}.get(level, theme.ACCENT)
    return Panel(Text(view.data.get("text", "")), title=view.title, border_style=color, expand=False)


def render_view(view: View, width: int = 100, height: int = 30) -> RenderableType:
    width = max(40, width)
    chart_h = max(8, height - 7)
    if view.kind == "message":
        return Padding(render_message(view), (1, 0))
    body: RenderableType
    if view.kind == "profile":
        body = render_profile(view, width)
    elif view.kind == "chart":
        body = render_chart(view, width, chart_h)
    elif view.kind == "quotes":
        body = render_quotes(view, width)
    elif view.kind == "news":
        body = render_news(view, width)
    elif view.kind == "curve":
        body = render_curve(view, width, max(8, height - 26))
    elif view.kind == "compare":
        body = render_compare(view, width, max(8, chart_h - 4))
    elif view.kind == "tables":
        body = Group(*[x for t in view.data for x in (data_table(t), Text(""))])
    elif view.kind in {"table", "help"}:
        body = data_table(view.data)
    else:
        body = Text(str(view.data))
    parts: list[RenderableType] = [_header(view), Text(""), body]
    for note in view.notes:
        parts.append(
            Text(
                f"• {note}",
                style=theme.WARN if "cached" in note.lower() or "unavailable" in note.lower() else theme.MUTED,
            )
        )
    return Group(*parts)
