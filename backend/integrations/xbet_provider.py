"""Legacy external betting provider boundary.

No direct 1xBet scraping or account credentials are implemented here.
Use apisport-online for verified sports data and a separate official placement API for betting.
"""

from dataclasses import dataclass
from typing import Any


@dataclass
class ProviderStatus:
    configured: bool
    source: str
    last_updated: str | None = None


class AuthorizedOddsProvider:
    def __init__(self, base_url: str | None, api_key: str | None):
        self.base_url = base_url
        self.api_key = api_key

    @property
    def configured(self) -> bool:
        return bool(self.base_url and self.api_key)

    def fetch_events(self) -> list[dict[str, Any]]:
        if not self.configured:
            raise RuntimeError("Authorized odds provider is not configured")
        raise NotImplementedError("Implement only with an authorized provider API contract")
