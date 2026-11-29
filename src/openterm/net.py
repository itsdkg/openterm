"""HTTP access for FRED, Treasury and SEC with rate limits and retries.

Caching happens one level up, on parsed results (see ``core.Terminal``).
"""

from __future__ import annotations

import time
from typing import Any

import httpx

from . import USER_AGENT
from .errors import NotFoundError, SourceError
from .ratelimit import RateLimits


class Fetcher:
    """GET text or JSON with a fixed User-Agent, per-source rate limits and retries."""

    def __init__(
        self,
        limits: RateLimits | None = None,
        user_agent: str = USER_AGENT,
        timeout: float = 15.0,
        offline: bool = False,
        transport: httpx.BaseTransport | None = None,
        retries: int = 2,
        backoff: float = 0.5,
        cooldown: float = 120.0,
    ) -> None:
        self.limits = limits or RateLimits()
        self.offline = offline
        self.retries = retries
        self.backoff = backoff
        self.cooldown = cooldown
        self._down_until: dict[str, float] = {}
        self._client = httpx.Client(
            headers={"User-Agent": user_agent, "Accept-Encoding": "gzip, deflate"},
            timeout=timeout,
            follow_redirects=True,
            transport=transport,
        )

    def close(self) -> None:
        self._client.close()

    def get_text(
        self, source: str, url: str, params: dict[str, Any] | None = None, timeout: float | None = None
    ) -> str:
        return self._download(source, url, params, as_json=False, timeout=timeout)

    def get_json(
        self, source: str, url: str, params: dict[str, Any] | None = None, timeout: float | None = None
    ) -> Any:
        return self._download(source, url, params, as_json=True, timeout=timeout)

    def _download(
        self, source: str, url: str, params: dict[str, Any] | None, as_json: bool, timeout: float | None = None
    ) -> Any:
        if self.offline:
            raise SourceError(source, "offline mode is on")
        wait = self._down_until.get(source, 0) - time.monotonic()
        if wait > 0:
            raise SourceError(source, f"unreachable a moment ago, will retry in {wait:.0f}s")
        last_error = "unknown error"
        network_failures = 0
        for attempt in range(self.retries + 1):
            self.limits.acquire(source)
            try:
                resp = self._client.get(url, params=params, timeout=timeout or self._client.timeout)
            except httpx.HTTPError as exc:
                last_error = f"network error ({type(exc).__name__})"
                network_failures += 1
                if network_failures >= 2:  # a dead host will not answer a third time either
                    break
            else:
                if resp.status_code == 404:
                    raise NotFoundError(f"{source}: no data at {url}")
                if resp.status_code == 200:
                    if as_json:
                        try:
                            return resp.json()
                        except ValueError as exc:
                            raise SourceError(source, "response was not valid JSON") from exc
                    return resp.text
                last_error = f"HTTP {resp.status_code}"
                if resp.status_code not in (429, 500, 502, 503, 504):
                    break
            if attempt < self.retries:
                time.sleep(min(4.0, self.backoff * 2**attempt))
        if network_failures:
            self._down_until[source] = time.monotonic() + self.cooldown
        raise SourceError(source, last_error)
