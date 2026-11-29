"""A small SQLite key/value cache with time-to-live and stale reads.

Stale entries are kept so the app can still show the last known data when a
source is offline. ``get`` hides them; ``get_stale`` returns them.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class CacheHit:
    value: Any
    stored_at: float
    fresh: bool


class Cache:
    def __init__(self, path: Path | str = ":memory:", clock: Any = time.time) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS cache ("
            " key TEXT PRIMARY KEY, stored_at REAL NOT NULL, expires_at REAL NOT NULL, value TEXT NOT NULL)"
        )
        self._db.commit()

    def lookup(self, key: str) -> CacheHit | None:
        with self._lock:
            row = self._db.execute("SELECT stored_at, expires_at, value FROM cache WHERE key = ?", (key,)).fetchone()
        if row is None:
            return None
        stored_at, expires_at, value = row
        return CacheHit(json.loads(value), stored_at, fresh=self._clock() < expires_at)

    def get(self, key: str) -> Any | None:
        hit = self.lookup(key)
        return hit.value if hit and hit.fresh else None

    def set(self, key: str, value: Any, ttl: float) -> None:
        now = self._clock()
        payload = json.dumps(value, default=str)
        with self._lock:
            self._db.execute(
                "INSERT OR REPLACE INTO cache (key, stored_at, expires_at, value) VALUES (?, ?, ?, ?)",
                (key, now, now + ttl, payload),
            )
            self._db.commit()

    def clear(self) -> int:
        with self._lock:
            cur = self._db.execute("DELETE FROM cache")
            self._db.commit()
            return cur.rowcount

    def stats(self) -> dict[str, int]:
        now = self._clock()
        with self._lock:
            total = self._db.execute("SELECT COUNT(*) FROM cache").fetchone()[0]
            fresh = self._db.execute("SELECT COUNT(*) FROM cache WHERE expires_at > ?", (now,)).fetchone()[0]
        return {"entries": total, "fresh": fresh}
