"""Error types shared by the core and both front ends."""

from __future__ import annotations


class OpenTermError(Exception):
    """Base class for all openterm errors."""


class CommandError(OpenTermError):
    """The command line could not be parsed."""


class SourceError(OpenTermError):
    """A data source failed (network down, rate limited, bad payload)."""

    def __init__(self, source: str, message: str) -> None:
        super().__init__(f"{source}: {message}")
        self.source = source
        self.message = message


class NotFoundError(OpenTermError):
    """The source answered, but has no data for the request."""
