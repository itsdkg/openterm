"""Local settings and watchlists.

Everything lives under one folder (``OPENTERM_HOME``, default ``./data``):

* ``config.json``     user settings
* ``watchlists.json`` named watchlists
* ``cache.sqlite``    HTTP / provider cache
"""

from __future__ import annotations

import json
import os
import threading
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

from . import USER_AGENT

DEFAULT_WATCHLIST = ["AAPL", "MSFT", "NVDA", "GOOGL", "AMZN", "SPY", "QQQ", "TLT", "GLD", "BTC-USD"]


def default_home() -> Path:
    env = os.environ.get("OPENTERM_HOME")
    return Path(env).expanduser() if env else Path.cwd() / "data"


@dataclass
class Settings:
    """User-editable settings stored in ``config.json``."""

    refresh_seconds: int = 30
    default_period: str = "1Y"
    sec_user_agent: str = USER_AGENT
    http_timeout: float = 15.0
    offline: bool = False
    demo: bool = False
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> Settings:
        known = {f.name for f in fields(cls)}
        kwargs = {k: v for k, v in raw.items() if k in known}
        settings = cls(**kwargs)
        settings.extra = {k: v for k, v in raw.items() if k not in known}
        return settings


class Store:
    """Reads and writes settings and watchlists inside the openterm home folder."""

    def __init__(self, home: Path | None = None) -> None:
        self.home = (home or default_home()).expanduser()
        self.home.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    # -- paths -------------------------------------------------------------
    @property
    def config_path(self) -> Path:
        return self.home / "config.json"

    @property
    def watchlists_path(self) -> Path:
        return self.home / "watchlists.json"

    @property
    def cache_path(self) -> Path:
        return self.home / "cache.sqlite"

    # -- settings ----------------------------------------------------------
    def load_settings(self) -> Settings:
        raw = _read_json(self.config_path, {})
        settings = Settings.from_dict(raw if isinstance(raw, dict) else {})
        if os.environ.get("OPENTERM_OFFLINE") == "1":
            settings.offline = True
        if os.environ.get("OPENTERM_DEMO") == "1":
            settings.demo = True
        return settings

    def save_settings(self, settings: Settings) -> None:
        data = asdict(settings)
        extra = data.pop("extra", {})
        data.update(extra)
        _write_json(self.config_path, data)

    # -- watchlists --------------------------------------------------------
    def watchlists(self) -> dict[str, list[str]]:
        raw = _read_json(self.watchlists_path, None)
        if not isinstance(raw, dict) or not raw:
            return {"default": list(DEFAULT_WATCHLIST)}
        return {str(k): [str(s).upper() for s in v] for k, v in raw.items() if isinstance(v, list)}

    def watchlist(self, name: str = "default") -> list[str]:
        return self.watchlists().get(name.lower(), [])

    def set_watchlist(self, name: str, symbols: list[str]) -> list[str]:
        with self._lock:
            lists = self.watchlists()
            unique: list[str] = []
            for s in symbols:
                s = s.upper()
                if s not in unique:
                    unique.append(s)
            lists[name.lower()] = unique
            _write_json(self.watchlists_path, lists)
            return unique

    def add_to_watchlist(self, symbols: list[str], name: str = "default") -> list[str]:
        return self.set_watchlist(name, self.watchlist(name) + symbols)

    def remove_from_watchlist(self, symbols: list[str], name: str = "default") -> list[str]:
        drop = {s.upper() for s in symbols}
        return self.set_watchlist(name, [s for s in self.watchlist(name) if s not in drop])


def _read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default
    except (OSError, json.JSONDecodeError):
        return default


def _write_json(path: Path, data: Any) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
    tmp.replace(path)
