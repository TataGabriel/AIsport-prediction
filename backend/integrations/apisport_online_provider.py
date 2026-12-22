from __future__ import annotations

import os
import time
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx

from backend.services.prediction_service import (
    CAMEROON,
    best_pick,
    predict,
    predict_live,
    utc_to_cameroon,
)


DONE = {"FT", "AET", "PEN", "AOT"}
LIVE = {"LIVE", "1H", "HT", "2H", "ET", "BT", "P", "Q1", "Q2", "Q3", "Q4"}
OVER = DONE | {"PST", "CANC", "ABD", "AWD", "WO", "SUSP", "TBD"}


class ApisportOnlineError(RuntimeError):
    pass


class ApisportOnlineProvider:
    name = "apisport-online"

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout_seconds: float = 15,
        max_age_seconds: int = 600,
        cache_seconds: int = 120,
        client: httpx.Client | None = None,
        display_timezone: str | None = None,
    ) -> None:
        self.api_key = api_key if api_key is not None else os.getenv("APISPORT_KEY", "")
        self.base_url = (base_url or os.getenv("APISPORT_BASE_URL", "https://api.apisport.online/api/v1")).rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.max_age_seconds = max_age_seconds
        self.cache_seconds = cache_seconds
        self.client = client
        timezone_name = display_timezone or os.getenv("SPORTS_TIMEZONE", "Africa/Douala")
        try:
            self.display_timezone = ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError:
            self.display_timezone = CAMEROON
            timezone_name = "Africa/Douala"
        self.display_timezone_name = timezone_name
        self.last_error: str | None = None
        self._cache: dict[str, tuple[float, Any]] = {}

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
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.astimezone(timezone.utc)
        except ValueError:
            return None

    def display_timestamp(self, value: Any) -> str | None:
        parsed = self.parse_timestamp(value)
        if parsed is None:
            return None
        return parsed.astimezone(self.display_timezone).isoformat(timespec="seconds")

    def _get(self, path: str, params: dict[str, Any] | None = None) -> list[Any]:
        if not self.configured:
            raise ApisportOnlineError("APISPORT_KEY is missing")

        query = "&".join(f"{key}={value}" for key, value in (params or {}).items())
        url = f"{self.base_url}/{path.lstrip('/')}"
        if query:
            url = f"{url}?{query}"
        cache_key = url
        cached = self._cache.get(cache_key)
        if cached and time.monotonic() - cached[0] < self.cache_seconds and not url.endswith("/live"):
            return cached[1]

        last_error = "apisport-online request failed"
        for attempt in range(3):
            try:
                request = self.client.get if self.client is not None else httpx.get
                response = request(
                    url,
                    headers={"x-api-key": self.api_key, "User-Agent": "AI-Sports-Predictor/1.0", "Accept": "application/json"},
                    timeout=self.timeout_seconds,
                )
            except httpx.TimeoutException:
                last_error = "apisport-online request timed out"
            except httpx.HTTPError:
                last_error = "apisport-online request failed"
            else:
                if response.status_code == 429:
                    last_error = "apisport-online rate limit reached"
                    self.last_error = last_error
                elif response.status_code >= 400:
                    detail = ""
                    try:
                        payload = response.json()
                        if isinstance(payload, dict):
                            detail = str(payload.get("error") or payload.get("message") or "")
                    except (TypeError, ValueError):
                        pass
                    raise ApisportOnlineError(
                        f"apisport-online HTTP {response.status_code}{f': {detail}' if detail else ''}"
                    )
                else:
                    try:
                        payload = response.json()
                    except (TypeError, ValueError) as exc:
                        raise ApisportOnlineError("apisport-online returned invalid JSON") from exc
                    if not isinstance(payload, dict) or not payload.get("success"):
                        raise ApisportOnlineError("Unexpected apisport-online response")
                    rows = payload.get("response")
                    if not isinstance(rows, list):
                        raise ApisportOnlineError("Unexpected apisport-online response")
                    self.last_error = None
                    self._cache[cache_key] = (time.monotonic(), rows)
                    return rows
            if attempt < 2:
                time.sleep(0.25 * (2**attempt))
        raise ApisportOnlineError(last_error)

    def normalize_fixture(self, fixture: dict[str, Any], sport: str) -> dict[str, Any] | None:
        try:
            fixture_id = fixture["id"]
            date_value = fixture["date"]
            status = fixture["status"]["short"]
            league = fixture["league"]["name"]
            home = fixture["teams"]["home"]
            away = fixture["teams"]["away"]
            goals = fixture.get("goals") or {}
            kickoff = utc_to_cameroon(date_value)
        except (KeyError, TypeError, ValueError):
            return None
        return {
            "id": str(fixture_id),
            "sport": sport,
            "kickoff": kickoff,
            "kickoff_raw": date_value,
            "status": status,
            "elapsed": fixture.get("status", {}).get("elapsed"),
            "competition": league,
            "home": home["name"],
            "away": away["name"],
            "home_id": home["id"],
            "away_id": away["id"],
            "score": (goals.get("home"), goals.get("away")),
        }

    def parse_fixtures(self, rows: list[Any], sport: str) -> list[dict[str, Any]]:
        return [
            normalized
            for fixture in rows
            if isinstance(fixture, dict)
            for normalized in [self.normalize_fixture(fixture, sport)]
            if normalized is not None
        ]

    def team_history(self, sport: str, team_id: Any, before: datetime) -> list[tuple[int, int]]:
        rows = self._get(f"{sport.lower()}/fixtures", {"teamId": team_id, "limit": 50})
        games: list[tuple[int, int]] = []
        parsed = self.parse_fixtures(rows, sport)
        for match in sorted(parsed, key=lambda item: item["kickoff"], reverse=True):
            if match["status"] not in DONE or match["kickoff"] >= before:
                continue
            home_score, away_score = match["score"]
            if home_score is None or away_score is None:
                continue
            if team_id == match["home_id"]:
                games.append((int(home_score), int(away_score)))
            elif team_id == match["away_id"]:
                games.append((int(away_score), int(home_score)))
            if len(games) >= 10:
                break
        return games

    @staticmethod
    def fractional_odds(value: Any) -> float | None:
        if not isinstance(value, str) or "/" not in value:
            return None
        try:
            numerator, denominator = value.split("/", 1)
            result = 1 + int(numerator) / int(denominator)
        except (ValueError, ZeroDivisionError):
            return None
        return round(result, 3) if result > 1 else None

    def odds_rows(self, sport: str, fixture_id: str) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        try:
            rows = self._get(f"{sport.lower()}/fixtures/{fixture_id}/odds")
        except ApisportOnlineError:
            pass
        if not rows:
            try:
                rows = self._get(f"{sport.lower()}/odds", {"fixtureId": fixture_id})
            except ApisportOnlineError:
                pass
        return rows

    def parse_odds(self, sport: str, fixture: dict[str, Any], raw_rows: list[Any]) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        now = datetime.now(timezone.utc)
        for record in raw_rows:
            if not isinstance(record, dict):
                continue
            odds = record.get("odds")
            if not isinstance(odds, dict) or odds.get("suspended"):
                continue
            if str(odds.get("marketPeriod", "Full-time")).lower().replace(" ", "-") != "full-time":
                continue
            market_name = str(odds.get("marketName") or "").strip().lower()
            bookmaker = record.get("bookmaker")
            if isinstance(bookmaker, dict):
                bookmaker = bookmaker.get("name")
            bookmaker_name = str(bookmaker).strip() if bookmaker else ""
            updated = record.get("updatedAt") or odds.get("updatedAt")
            for choice in odds.get("choices", []) if isinstance(odds.get("choices"), list) else []:
                if not isinstance(choice, dict):
                    continue
                decimal_odds = self.fractional_odds(choice.get("fractionalValue"))
                selection = str(choice.get("name") or "").strip()
                if decimal_odds is None or not selection:
                    continue
                market: str | None = None
                normalized_selection = selection
                if "match winner" in market_name or market_name in {"1x2", "full time"}:
                    if selection.lower() in {"1", "home"}:
                        market, normalized_selection = "WIN", "WIN home"
                    elif selection.lower() in {"2", "away"}:
                        market, normalized_selection = "WIN", "WIN away"
                    elif selection.lower() in {"x", "draw"}:
                        market, normalized_selection = "DRAW", "DRAW"
                elif "both teams" in market_name:
                    if selection.lower() in {"yes", "no"}:
                        market = "BTTS"
                        normalized_selection = f"BTTS {selection.lower()}"
                elif "over/under" in market_name or "total" in market_name or "goals" in market_name:
                    selection_lower = selection.lower()
                    line = odds.get("choiceGroup")
                    if selection_lower.startswith("over"):
                        market = "GOAL OVER"
                        normalized_selection = f"GOAL OVER {line}" if line not in (None, "") else "GOAL OVER"
                    elif selection_lower.startswith("under"):
                        market = "GOAL UNDER"
                        normalized_selection = f"GOAL UNDER {line}" if line not in (None, "") else "GOAL UNDER"
                if market is None:
                    continue
                updated_dt = self.parse_timestamp(updated)
                stale = updated_dt is None or abs((now - updated_dt).total_seconds()) > self.max_age_seconds
                updated_text = self.display_timestamp(updated) if updated else None
                result.append({
                    "market": market,
                    "selection": normalized_selection,
                    "odds": decimal_odds,
                    "bookmaker": bookmaker_name,
                    "odds_source": bookmaker_name or "apisport-online",
                    "provider_timestamp": updated_text or updated or fixture["kickoff_raw"],
                    "changed_at": updated_text or updated,
                    "probability": None,
                    "stale": stale,
                })
        return result

    def search_teams(self, sport: str, term: str) -> list[dict[str, Any]]:
        aliases = {
            "internazionale": "Inter",
            "inter milan": "Inter",
            "inter milano": "Inter",
            "internazionale milano": "Inter",
            "internazionale milona": "Inter",
        }
        term = aliases.get(term.strip().lower(), term.strip())
        teams: list[dict[str, Any]] = []
        for candidate in dict.fromkeys([term, *sorted([word for word in term.split() if len(word) >= 4], key=len, reverse=True)]):
            rows = self._get(f"{sport.lower()}/teams", {"search": candidate})
            for item in rows:
                nested = item.get("team", item) if isinstance(item, dict) else {}
                team_id = nested.get("publicId") or nested.get("id")
                name = nested.get("name")
                if team_id and name:
                    teams.append({"id": team_id, "name": name})
            if teams:
                break
        return teams[:40]

    def matches_for_team(self, sport: str, team_id: Any) -> list[dict[str, Any]]:
        live: list[Any] = []
        scheduled: list[Any] = []
        try:
            live = self._get(f"{sport.lower()}/fixtures/live")
        except ApisportOnlineError as exc:
            self.last_error = str(exc)
        try:
            scheduled = self._get(
                f"{sport.lower()}/fixtures",
                {"teamId": str(team_id), "limit": 50},
            )
        except ApisportOnlineError as exc:
            self.last_error = str(exc)
        matches = self.parse_fixtures(live + scheduled, sport)
        now = datetime.now(timezone.utc)
        wanted_team_id = str(team_id)
        return [
            match for match in matches
            if wanted_team_id in (str(match["home_id"]), str(match["away_id"]))
            and match["status"] not in OVER
            and (match["status"] in LIVE or match["kickoff"] > now)
        ]

    def fetch_events(self) -> dict[str, Any]:
        if not self.configured:
            raise ApisportOnlineError("APISPORT_KEY is missing")

        now = datetime.now(timezone.utc)
        today = now.astimezone(self.display_timezone).date()
        events: list[dict[str, Any]] = []
        sport_status: dict[str, dict[str, Any]] = {}

        for sport in ("Football", "Basketball"):
            try:
                live_rows = self._get(f"{sport.lower()}/fixtures/live")
                fixture_rows = []
                fixture_rows.extend(self._get(f"{sport.lower()}/fixtures/by-date", {"date": today.isoformat()}))
                parsed = self.parse_fixtures(live_rows + fixture_rows, sport)
                deduplicated = {match["id"]: match for match in parsed}
                candidates = sorted(deduplicated.values(), key=lambda item: item["kickoff"])
                sport_events: list[dict[str, Any]] = []
                for match in candidates[:20]:
                    if match["status"] in OVER:
                        continue
                    is_live = match["status"] in LIVE
                    model = {
                        "prediction": None,
                        "reason": "Historical games are loaded on demand; provider fixtures are shown without invented odds.",
                    }

                    sport_events.append({
                        "id": match["id"],
                        "sport": sport,
                        "competition": match["competition"],
                        "home": match["home"],
                        "away": match["away"],
                        "kickoff": self.display_timestamp(match["kickoff_raw"]) or match["kickoff"].isoformat(),
                        "status": "live" if is_live else "scheduled",
                        "elapsed": match["elapsed"],
                        "score": match["score"],
                        "last_updated": now.astimezone(self.display_timezone).isoformat(timespec="seconds"),
                        "markets": [],
                        "model": model,
                        "recommended_pick": None,
                        "timezone": self.display_timezone_name,
                    })
                events.extend(sport_events)
                sport_status[sport] = {
                    "status": "CONNECTED" if sport_events else ("NO_GAMES" if not candidates else "NO_ODDS"),
                    "message": f"{sport} fixtures refreshed; odds are loaded separately" if sport_events else "No {sport} fixtures returned",
                }
            except ApisportOnlineError as exc:
                sport_status[sport] = {"status": "RATE_LIMITED" if "rate limit" in str(exc).lower() else "ERROR", "message": str(exc), "error": str(exc)}

        if not any(details["status"] == "CONNECTED" for details in sport_status.values()):
            messages = [details["message"] for details in sport_status.values() if details.get("message")]
            if all(details["status"] == "ERROR" for details in sport_status.values()):
                raise ApisportOnlineError("; ".join(messages) or "apisport-online requests failed")

        return {
            "events": events,
            "supported_sports": ["Football", "Basketball"],
            "sport_status": sport_status,
            "provider_timestamp": now.astimezone(self.display_timezone).isoformat(timespec="seconds"),
            "source": self.name,
            "odds_verified": any(bool(event["markets"]) for event in events),
            "timezone": self.display_timezone_name,
            "limitations": ["Odds are provider values only; never assume a bookmaker unless the payload identifies one."],
        }
