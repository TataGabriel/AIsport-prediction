from __future__ import annotations

import os
import time
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx

from .odds_provider import SportsProviderError


SPORT_ID_ALIASES = {10: "Football", 11: "Basketball", 12: "Tennis"}

SPORT_ALIASES = {
    "football": "Football",
    "soccer": "Football",
    "basketball": "Basketball",
    "tennis": "Tennis",
}


class OddsPapiProvider:
    name = "OddsPapi"
    bookmaker_name = "1xBet"
    supported_sports = ("Football", "Basketball", "Tennis")

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout_seconds: float = 10,
        max_age_seconds: int = 600,
        client: httpx.Client | None = None,
        max_fixtures: int = 2,
        display_timezone: str | None = None,
        sports: str | None = None,
    ) -> None:
        # Each sport costs extra requests, so only fetch the ones asked for.
        requested = {name.strip().lower() for name in (sports or os.getenv("SPORTS_API_SPORTS", "football")).split(",")}
        self.supported_sports = tuple(s for s in type(self).supported_sports if s.lower() in requested) or ("Football",)
        self.api_key = api_key if api_key is not None else os.getenv("ODDSPAPI_KEY", "")
        self.base_url = (base_url or os.getenv("ODDSPAPI_BASE_URL", "https://api.oddspapi.io/v4")).rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.max_age_seconds = max_age_seconds
        self.client = client
        self.max_fixtures = max(1, max_fixtures)
        timezone_name = display_timezone or os.getenv("SPORTS_TIMEZONE", "Africa/Douala")
        try:
            self.display_timezone = ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError:
            self.display_timezone = ZoneInfo("UTC")
            timezone_name = "UTC"
        self.display_timezone_name = timezone_name
        self.last_error: str | None = None
        self.rate_limit_reset: str | None = None

    @property
    def configured(self) -> bool:
        return bool(self.api_key.strip())

    @staticmethod
    def parse_timestamp(value: Any) -> datetime | None:
        if isinstance(value, (int, float)):
            try:
                return datetime.fromtimestamp(value, timezone.utc)
            except (OverflowError, OSError, ValueError):
                return None
        if not isinstance(value, str) or not value.strip():
            return None
        try:
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
            return (parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)
        except ValueError:
            return None

    def display_timestamp(self, value: Any) -> str | None:
        parsed = self.parse_timestamp(value)
        return parsed.astimezone(self.display_timezone).isoformat(timespec="seconds") if parsed else None

    def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        if not self.configured:
            raise SportsProviderError("ODDSPAPI_KEY is missing")
        query = {**(params or {}), "apiKey": self.api_key}
        last_error = "OddsPapi request failed"
        for attempt in range(3):
            try:
                request = self.client.get if self.client is not None else httpx.get
                response = request(f"{self.base_url}{path}", params=query, timeout=self.timeout_seconds)
            except httpx.TimeoutException as exc:
                last_error = "OddsPapi request timed out"
            except httpx.HTTPError as exc:
                last_error = "OddsPapi request failed"
            else:
                if response.status_code == 429:
                    retry_after = response.headers.get("retry-after")
                    self.rate_limit_reset = retry_after
                    last_error = f"OddsPapi rate limit reached{f'; retry after {retry_after}s' if retry_after else ''}"
                elif response.status_code >= 400:
                    detail = ""
                    try:
                        payload = response.json()
                        detail = str(payload.get("error", {}).get("message") or payload.get("message") or "") if isinstance(payload, dict) else ""
                    except (TypeError, ValueError):
                        pass
                    raise SportsProviderError(f"OddsPapi HTTP {response.status_code}{f': {detail}' if detail else ''}")
                else:
                    try:
                        payload = response.json()
                    except (TypeError, ValueError) as exc:
                        raise SportsProviderError("OddsPapi returned invalid JSON") from exc
                    if not isinstance(payload, (dict, list)):
                        raise SportsProviderError("OddsPapi returned an invalid response")
                    self.last_error = None
                    return payload
            if attempt < 2:
                time.sleep(0.25 * (2**attempt))
        raise SportsProviderError(last_error)

    @staticmethod
    def _rows(payload: Any, *keys: str) -> list[dict[str, Any]]:
        if isinstance(payload, list):
            return [row for row in payload if isinstance(row, dict)]
        if isinstance(payload, dict):
            for key in keys:
                value = payload.get(key)
                if isinstance(value, list):
                    return [row for row in value if isinstance(row, dict)]
        return []

    @staticmethod
    def _sport(fixture: dict[str, Any]) -> str | None:
        sport_id = fixture.get("sportId")
        if sport_id in SPORT_ID_ALIASES:
            return SPORT_ID_ALIASES[sport_id]
        values = [fixture.get("sport"), fixture.get("sportName"), fixture.get("sportKey"), fixture.get("sportType")]
        for value in values:
            if isinstance(value, dict):
                value = value.get("name") or value.get("key")
            mapped = SPORT_ALIASES.get(str(value or "").strip().lower())
            if mapped:
                return mapped
        return None

    @staticmethod
    def _teams(fixture: dict[str, Any]) -> tuple[str | None, str | None]:
        home = fixture.get("homeTeam") or fixture.get("home") or fixture.get("participant1Name") or fixture.get("team1")
        away = fixture.get("awayTeam") or fixture.get("away") or fixture.get("participant2Name") or fixture.get("team2")
        def name(value: Any) -> str | None:
            if isinstance(value, dict):
                value = value.get("name") or value.get("teamName")
            return str(value).strip() if value else None
        return name(home), name(away)

    @staticmethod
    def _event_status(fixture: dict[str, Any], kickoff: datetime, now: datetime) -> str | None:
        """Return normalized status while tolerating incomplete OddsPapi metadata."""
        raw_name = fixture.get("statusName") or fixture.get("status") or fixture.get("fixtureStatus") or ""
        status_name = str(raw_name).strip().lower()
        try:
            status_id = int(fixture.get("statusId"))
        except (TypeError, ValueError):
            status_id = None

        if status_id == 1 or any(word in status_name for word in ("live", "in-play", "in play", "ongoing")):
            return "live"
        if any(word in status_name for word in ("cancel", "postpon", "finished", "ended", "closed", "abandoned")):
            return None
        # Future kickoff is the reliable fallback for pre-match fixtures when the
        # provider omits or changes its scheduled-status label/id.
        if kickoff > now:
            return "scheduled"
        return None

    @staticmethod
    def _markets(payload: dict[str, Any], sport: str, home: str, away: str) -> list[dict[str, Any]]:
        bookmaker_odds = payload.get("bookmakerOdds") or payload.get("bookmakers") or {}
        bookmaker = bookmaker_odds.get("1xbet") if isinstance(bookmaker_odds, dict) else None
        if bookmaker is None and isinstance(bookmaker_odds, list):
            bookmaker = next((row for row in bookmaker_odds if str(row.get("name", "")).lower() == "1xbet"), None)
        if not isinstance(bookmaker, dict):
            return []
        raw_markets = bookmaker.get("markets", [])
        if isinstance(raw_markets, dict):
            raw_markets = list(raw_markets.items())
        result: list[dict[str, Any]] = []
        for market_entry in raw_markets if isinstance(raw_markets, list) else []:
            market_id = None
            market = market_entry
            if isinstance(market_entry, tuple) and len(market_entry) == 2:
                market_id, market = market_entry
            if not isinstance(market, dict):
                continue
            if not isinstance(market, dict):
                continue
            market_name = str(market.get("name") or market.get("marketName") or market.get("key") or market.get("bookmakerMarketId") or "").strip()
            try:
                market_number = int(str(market_id)) if market_id is not None else None
            except ValueError:
                market_number = None
            primary_winner = {"Football": 101, "Basketball": 111, "Tennis": 121}.get(sport)
            primary_btts = 104 if sport == "Football" else None
            if primary_winner is not None and market_number == primary_winner:
                market_name = "Match Winner"
            elif primary_btts is not None and market_number == primary_btts:
                market_name = "Both Teams To Score"
            outcomes = market.get("outcomes") or market.get("selections") or []
            if isinstance(outcomes, dict):
                outcomes = list(outcomes.values())
            expanded_outcomes: list[dict[str, Any]] = []
            for outcome in outcomes if isinstance(outcomes, list) else []:
                if not isinstance(outcome, dict):
                    continue
                players = outcome.get("players")
                if isinstance(players, dict):
                    expanded_outcomes.extend(row for row in players.values() if isinstance(row, dict))
                else:
                    expanded_outcomes.append(outcome)
            for outcome in expanded_outcomes:
                selection = outcome.get("name") or outcome.get("label") or outcome.get("selection") or outcome.get("value") or outcome.get("playerName")
                outcome_id = str(outcome.get("outcomeId") or "")
                if not selection and market_number in {101, 111, 121}:
                    if sport == "Football":
                        selection = {"101": home, "102": "Draw", "103": away}.get(outcome_id)
                    else:
                        selection = {str(market_number): home, str(market_number + 1): away}.get(outcome_id)
                price = outcome.get("price") or outcome.get("odd") or outcome.get("odds")
                try:
                    odds = float(price)
                except (TypeError, ValueError):
                    continue
                if not selection or odds <= 1:
                    continue
                lower = market_name.lower()
                if any(token in lower for token in ("winner", "moneyline", "match winner", "1x2")):
                    normalized = "DRAW" if str(selection).lower() in {"draw", "x"} else "WIN"
                elif "both teams" in lower or "btts" in lower:
                    normalized = "BTTS"
                elif "total" in lower or "over/under" in lower:
                    normalized = "POINTS OVER" if str(selection).lower().startswith("over") else "POINTS UNDER" if str(selection).lower().startswith("under") else "GOAL OVER"
                else:
                    continue
                updated = outcome.get("updatedAt") or market.get("lastUpdate") or payload.get("updatedAt")
                result.append({"market": normalized, "selection": str(selection), "odds": odds, "bookmaker": "1xBet", "odds_timestamp": updated})
        return result

    def fetch_events(self) -> dict[str, Any]:
        if not self.configured:
            raise SportsProviderError("ODDSPAPI_KEY is missing")
        now = datetime.now(timezone.utc)
        try:
            account = self._get("/account")
        except SportsProviderError:
            account = None
        if isinstance(account, dict):
            for subscription in account.get("subscriptions", []) if isinstance(account.get("subscriptions"), list) else []:
                if not isinstance(subscription, dict) or not subscription.get("is_active"):
                    continue
                limit = subscription.get("request_limit")
                used = subscription.get("request_count")
                try:
                    limit_value = int(limit)
                    used_value = int(used)
                except (TypeError, ValueError):
                    continue
                if limit_value > 0 and used_value >= limit_value:
                    raise SportsProviderError(
                        f"OddsPapi monthly request limit reached ({used_value}/{limit_value}). "
                        "Wait for the monthly quota to reset or upgrade the plan."
                    )
        # OddsPapi requires ISO 8601 timestamps and a range under 48 hours
        # when only from/to are supplied. Select live and upcoming fixtures
        # by their actual kickoff and status after the response is returned.
        from_time = (now - timedelta(hours=1)).isoformat(timespec="seconds").replace("+00:00", "Z")
        to_time = (now + timedelta(hours=47)).isoformat(timespec="seconds").replace("+00:00", "Z")
        fixtures_payload = self._get(
            "/fixtures",
            {"from": from_time, "to": to_time, "hasOdds": "true", "bookmakers": "1xbet"},
        )
        fixtures = self._rows(fixtures_payload, "fixtures", "data", "response")
        events: list[dict[str, Any]] = []
        sport_status = {sport: {"status": "NO_GAMES", "message": "No fixtures returned"} for sport in self.supported_sports}
        candidates: list[tuple[dict[str, Any], str, Any, datetime, str, str, str]] = []
        for fixture in fixtures:
            sport = self._sport(fixture)
            if sport not in self.supported_sports:
                continue
            fixture_id = fixture.get("fixtureId") or fixture.get("id")
            kickoff = fixture.get("startTime") or fixture.get("commenceTime") or fixture.get("kickoff")
            kickoff_dt = self.parse_timestamp(kickoff)
            home, away = self._teams(fixture)
            if not fixture_id or not kickoff_dt or not home or not away:
                continue
            event_status = self._event_status(fixture, kickoff_dt, now)
            if event_status is None:
                continue
            candidates.append((fixture, sport, fixture_id, kickoff_dt, home, away, event_status))
        candidates.sort(key=lambda item: (item[1], 0 if item[6] == "live" else 1, item[3]))
        attempted_by_sport = {sport: 0 for sport in self.supported_sports}
        for fixture, sport, fixture_id, kickoff_dt, home, away, event_status in candidates:
            if attempted_by_sport[sport] >= self.max_fixtures:
                continue
            attempted_by_sport[sport] += 1
            try:
                odds_payload = self._get("/odds", {"fixtureId": fixture_id, "bookmakers": "1xbet"})
            except SportsProviderError as exc:
                self.last_error = str(exc)
                continue
            if not isinstance(odds_payload, dict):
                continue
            markets = self._markets(odds_payload, sport, home, away)
            processed = odds_payload.get("processedAt") or odds_payload.get("updatedAt") or fixture.get("updatedAt")
            processed_dt = self.parse_timestamp(processed)
            if processed_dt and (now - processed_dt).total_seconds() > self.max_age_seconds:
                markets = []
            if not markets:
                continue
            for market in markets:
                market["provider_timestamp"] = self.display_timestamp(market.get("odds_timestamp") or processed) or market.get("odds_timestamp") or processed
                market["data_timestamp"] = kickoff
                market["changed_at"] = self.display_timestamp(market.get("odds_timestamp") or processed) or market.get("odds_timestamp") or processed
                market["probability"] = None
            events.append({"id": str(fixture_id), "sport": sport, "competition": str(fixture.get("tournamentName") or fixture.get("leagueName") or fixture.get("competition") or ""), "home": home, "away": away, "kickoff": self.display_timestamp(kickoff) or kickoff, "status": event_status, "last_updated": self.display_timestamp(processed or kickoff) or processed or kickoff, "markets": markets, "timezone": self.display_timezone_name})
            sport_status[sport] = {"status": "CONNECTED", "message": "1xBet odds connected"}
        events.sort(key=lambda event: (event["sport"], 0 if event["status"] == "live" else 1, event["kickoff"]))
        return {"events": events, "supported_sports": [sport for sport in self.supported_sports if sport_status[sport]["status"] == "CONNECTED" or any(event["sport"] == sport for event in events)], "sport_status": sport_status, "provider_timestamp": max((event["last_updated"] for event in events), default=None), "source": self.name, "odds_verified": bool(events), "timezone": self.display_timezone_name, "limitations": ["The free OddsPapi plan provides pre-game REST access; live odds depend on the account plan and are not assumed."]}
