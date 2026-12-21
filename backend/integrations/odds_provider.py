from __future__ import annotations

from typing import Any, Protocol


class SportsProviderError(RuntimeError):
    """A provider request or response could not be used safely."""


class SportsProvider(Protocol):
    name: str
    bookmaker_name: str

    def fetch_events(self) -> dict[str, Any]: ...
