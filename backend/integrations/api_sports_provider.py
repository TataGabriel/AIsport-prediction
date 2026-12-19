from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any

import httpx


ALLOWED_MARKETS = {"WIN", "DRAW", "BTTS", "GOAL OVER", "GOAL UNDER", "POINTS OVER", "POINTS UNDER"}


class ApiSportsError(RuntimeError):
    pass


def parse_timestamp(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


class ApiSportsProvider:
    name = "API-Sports"
    bookmaker_name = "1xBet"

    def __init__(
        self,
        api_key: str | None = None,
        football_base_url: str | None = None,
        basketball_base_url: str | None = None,
        timeout_seconds: float = 10,
        max_age_seconds: int = 600,
        client: httpx.Client | None = None,
    ) -> None:
        self.api_key = api_key if api_key is not None else os.getenv("SPORTS_API_KEY", "")
        self.football_base_url = (
            football_base_url
            or os.getenv("FOOTBALL_API_BASE_URL", "https://v3.football.api-sports.io")
        ).rstrip("/")
        self.basketball_base_url = (
            basketball_base_url
            or os.getenv("BASKETBALL_API_BASE_URL", "https://v1.basketball.api-sports.io")
        ).rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.max_age_seconds = max_age_seconds
        self.client = client
        self.last_error: str | None = None

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def _headers(self) -> dict[str, str]:
        return {"x-apisports-key": self.api_key, "Accept": "application/json"}

    def _get(self, base_url: str, path: str, params: dict[str, str] | None = None) -> dict[str, Any]:
        if not self.configured:
            raise ApiSportsError("SPORTS_API_KEY is missing")
        try:
            if self.client is not None:
                response = self.client.get(
                    f"{base_url}{path}",
                    headers=self._headers(),
                    params=params,
                    timeout=self.timeout_seconds,
                )
            else:
                response = httpx.get(
                    f"{base_url}{path}",
                    headers=self._headers(),
                    params=params,
                    timeout=self.timeout_seconds,
                )
        except httpx.TimeoutException as exc:
            self.last_error = "API-Sports request timed out"
            raise ApiSportsError(self.last_error) from exc
        except httpx.HTTPError as exc:
            self.last_error = "API-Sports request failed"
            raise ApiSportsError(self.last_error) from exc

        if response.status_code == 429:
            self.last_error = "API-Sports rate limit reached"
            raise ApiSportsError(self.last_error)
        if response.status_code >= 400:
            self.last_error = f"API-Sports HTTP error {response.status_code}"
            raise ApiSportsError(self.last_error)
        try:
            payload = response.json()
        except (ValueError, TypeError) as exc:
            self.last_error = "API-Sports returned invalid JSON"
            raise ApiSportsError(self.last_error) from exc
        if not isinstance(payload, dict):
            self.last_error = "API-Sports returned an invalid response"
            raise ApiSportsError(self.last_error)
        errors = payload.get("errors")
        if errors:
            self.last_error = "API-Sports returned an account or request error"
            raise ApiSportsError(self.last_error)
        return payload

    @staticmethod
    def _data(payload: dict[str, Any]) -> list[Any]:
        data = payload.get("response")
        return data if isinstance(data, list) else []

    def fetch_events(self) -> dict[str, Any]:
        if not self.configured:
            raise ApiSportsError("SPORTS_API_KEY is missing")

        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        events: list[dict[str, Any]] = []
        supported_sports: list[str] = []
        sport_status: dict[str, dict[str, Any]] = {}
        last_updated: str | None = None

        def error_status(exc: ApiSportsError) -> dict[str, Any]:
            message = str(exc)
            return {
                "status": "RATE_LIMITED" if "rate limit" in message.lower() else "ERROR",
                "message": message,
                "error": message,
            }

        successful_requests = 0
        try:
            football_payload = self._get(
                self.football_base_url,
                "/fixtures",
                {"date": today},
            )
            successful_requests += 1
            try:
                live_football_payload = self._get(
                    self.football_base_url,
                    "/fixtures",
                    {"live": "all"},
                )
                live_rows = live_football_payload.get("response")
                if isinstance(live_rows, list) and live_rows:
                    football_payload = {
                        "response": [
                            *(
                                football_payload.get("response", [])
                                if isinstance(football_payload.get("response"), list)
                                else []
                            ),
                            *live_rows,
                        ]
                    }
            except ApiSportsError:
                pass
            football_rows = football_payload.get("response")
            if isinstance(football_rows, list):
                supported_sports.append("Football")
                football_events = self._parse_football(football_payload)
                events.extend(football_events)
                sport_status["Football"] = {
                    "status": "CONNECTED" if football_events else ("NO_GAMES" if not football_rows else "NO_ODDS"),
                    "message": "Football odds connected" if football_events else "No verified football 1xBet odds were returned",
                    "error": None,
                }
        except ApiSportsError as exc:
            sport_status["Football"] = error_status(exc)

        try:
            basketball_payload = self._get(
                self.basketball_base_url,
                "/games",
                {"date": today},
            )
            successful_requests += 1
            basketball_rows = basketball_payload.get("response")
            if isinstance(basketball_rows, list):
                supported_sports.append("Basketball")
                basketball_events = self._parse_basketball(basketball_payload)
                events.extend(basketball_events)
                sport_status["Basketball"] = {
                    "status": "CONNECTED" if basketball_events else ("NO_GAMES" if not basketball_rows else "NO_ODDS"),
                    "message": "Basketball WIN odds connected" if basketball_events else "No verified basketball WIN odds were returned",
                    "error": None,
                }
        except ApiSportsError as exc:
            sport_status["Basketball"] = error_status(exc)

        if successful_requests == 0:
            messages = [status["message"] for status in sport_status.values() if status.get("message")]
            raise ApiSportsError("; ".join(messages) or "API-Sports requests failed")

        for event in events:
            candidate = event.get("odds_timestamp") or event.get("data_timestamp") or event.get("last_updated")
            if isinstance(candidate, str) and parse_timestamp(candidate) is not None:
                if last_updated is None or parse_timestamp(candidate) > parse_timestamp(last_updated):
                    last_updated = candidate

        odds_verified = any(
            bool(event.get("markets"))
            for event in events
        )
        if odds_verified and last_updated is None:
            raise ApiSportsError("API-Sports did not provide a valid odds timestamp")

        self.last_error = None
        return {
            "events": events,
            "supported_sports": supported_sports,
            "sport_status": sport_status,
            "provider_timestamp": last_updated if odds_verified else None,
            "source": self.name,
            "odds_verified": odds_verified,
        }

    def _football_odds(self, fixture_id: Any) -> list[dict[str, Any]]:
        if fixture_id is None:
            return []
        payload = self._get(
            self.football_base_url,
            "/odds",
            {"fixture": str(fixture_id)},
        )
        result: list[dict[str, Any]] = []
        for row in self._data(payload):
            if not isinstance(row, dict):
                continue
            bookmakers = row.get("bookmakers")
            if not isinstance(bookmakers, list):
                continue
            odds_timestamp = row.get("update") or row.get("updated_at")
            if not isinstance(odds_timestamp, str):
                odds_timestamp = None
            if odds_timestamp is None:
                continue
            for bookmaker in bookmakers:
                if not isinstance(bookmaker, dict):
                    continue
                name = str(bookmaker.get("name") or "").strip()
                if name.lower() != "1xbet":
                    continue
                bets = bookmaker.get("bets")
                if not isinstance(bets, list):
                    continue
                for bet in bets:
                    if not isinstance(bet, dict):
                        continue
                    bet_name = str(bet.get("name") or "").strip().lower()
                    values = bet.get("values")
                    if not isinstance(values, list):
                        continue
                    mapped_kind: str | None = None
                    if "match winner" in bet_name or bet_name in {"1x2", "home/draw/away"}:
                        mapped_kind = "WIN_DRAW"
                    elif "both teams score" in bet_name or "both teams to score" in bet_name:
                        mapped_kind = "BTTS"
                    elif "goals over under" in bet_name or "over/under" in bet_name:
                        mapped_kind = "GOAL_TOTAL"
                    if mapped_kind is None:
                        continue
                    for value in values:
                        if not isinstance(value, dict):
                            continue
                        selection = str(value.get("value") or "").strip()
                        try:
                            odds = float(value.get("odd"))
                        except (TypeError, ValueError):
                            continue
                        if odds <= 1:
                            continue
                        market = self._map_football_market(mapped_kind, bet_name, selection)
                        if market:
                            result.append({
                                "market": market,
                                "selection": selection,
                                "odds": odds,
                                "odds_timestamp": odds_timestamp,
                                "bookmaker": "1xBet",
                            })
        return result

    @staticmethod
    def _map_football_market(kind: str, bet_name: str, selection: str) -> str | None:
        selection_lower = selection.lower()
        if kind == "WIN_DRAW":
            if selection_lower in {"draw", "x"}:
                return "DRAW"
            if selection_lower in {"home", "1", "away", "2"} or selection:
                return "WIN"
        if kind == "BTTS" and selection_lower in {"yes", "no"}:
            return "BTTS"
        if kind == "GOAL_TOTAL":
            if selection_lower.startswith("over"):
                return "GOAL OVER"
            if selection_lower.startswith("under"):
                return "GOAL UNDER"
        return None

    def _parse_football(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = []
        now = datetime.now(timezone.utc)
        for row in self._data(payload):
            if not isinstance(row, dict):
                continue
            fixture = row.get("fixture")
            teams = row.get("teams")
            league = row.get("league")
            if not isinstance(fixture, dict) or not isinstance(teams, dict) or not isinstance(league, dict):
                continue
            fixture_id = fixture.get("id")
            kickoff = fixture.get("date")
            status = fixture.get("status")
            status_short = status.get("short") if isinstance(status, dict) else None
            live_statuses = {"1H", "HT", "2H", "ET", "BT", "P", "LIVE"}
            if status_short in {"SUSP", "CANC", "PST", "ABD", "FT", "AET", "PEN"}:
                continue
            home = teams.get("home")
            away = teams.get("away")
            home_name = home.get("name") if isinstance(home, dict) else None
            away_name = away.get("name") if isinstance(away, dict) else None
            if not all(isinstance(value, str) and value for value in (fixture_id is not None and str(fixture_id), kickoff, home_name, away_name)):
                continue
            kickoff_dt = parse_timestamp(kickoff)
            if kickoff_dt is None:
                continue
            if kickoff_dt <= now and status_short not in live_statuses:
                continue
            competition = league.get("name")
            if not isinstance(competition, str):
                competition = ""
            odds_markets = self._football_odds(fixture_id)
            if not odds_markets:
                if status_short in live_statuses:
                    events.append({
                        "id": str(fixture_id),
                        "sport": "Football",
                        "competition": competition,
                        "home": home_name,
                        "away": away_name,
                        "kickoff": kickoff,
                        "status": "live",
                        "last_updated": kickoff,
                        "markets": [],
                    })
                continue
            parsed_markets: list[dict[str, Any]] = []
            for market in odds_markets:
                odds_dt = parse_timestamp(market["odds_timestamp"])
                if odds_dt is None:
                    continue
                age = (now - odds_dt).total_seconds()
                if not -10 <= age <= self.max_age_seconds:
                    continue
                parsed_markets.append({
                    **market,
                    "probability": None,
                    "confidence": None,
                    "provider_timestamp": market["odds_timestamp"],
                    "data_timestamp": kickoff,
                    "changed_at": market["odds_timestamp"],
                })
            if parsed_markets:
                events.append({
                    "id": str(fixture_id),
                    "sport": "Football",
                    "competition": competition,
                    "home": home_name,
                    "away": away_name,
                    "kickoff": kickoff,
                    "status": "scheduled",
                    "last_updated": parsed_markets[0]["odds_timestamp"],
                    "markets": parsed_markets,
                })
        return events

    def _basketball_odds(self, game_id: Any) -> list[dict[str, Any]]:
        if game_id is None:
            return []
        payload = self._get(self.basketball_base_url, "/odds", {"game": str(game_id)})
        result: list[dict[str, Any]] = []
        for row in self._data(payload):
            if not isinstance(row, dict):
                continue
            odds_timestamp = row.get("update") or row.get("updated_at")
            bookmakers = row.get("bookmakers")
            if not isinstance(odds_timestamp, str) or not isinstance(bookmakers, list):
                continue
            for bookmaker in bookmakers:
                if not isinstance(bookmaker, dict):
                    continue
                if str(bookmaker.get("name") or "").strip().lower() != "1xbet":
                    continue
                bets = bookmaker.get("bets")
                if not isinstance(bets, list):
                    continue
                for bet in bets:
                    if not isinstance(bet, dict):
                        continue
                    bet_name = str(bet.get("name") or "").strip().lower()
                    if "player" in bet_name:
                        continue
                    if bet_name not in {"winner", "match winner", "money line"} and not (
                        "total" in bet_name or "over/under" in bet_name or "over under" in bet_name
                    ):
                        continue
                    values = bet.get("values")
                    if not isinstance(values, list):
                        continue
                    for value in values:
                        if not isinstance(value, dict):
                            continue
                        try:
                            odds = float(value.get("odd"))
                        except (TypeError, ValueError):
                            continue
                        if odds <= 1:
                            continue
                        selection = str(value.get("value") or "").strip()
                        if not selection:
                            continue
                        selection_lower = selection.lower()
                        line = value.get("handicap") or value.get("line")
                        if line is not None and selection_lower in {"over", "under"}:
                            selection = f"{selection} {line}"
                            selection_lower = selection.lower()
                        if bet_name in {"winner", "match winner", "money line"}:
                            market = "DRAW" if selection_lower == "draw" else "WIN"
                        elif selection_lower.startswith("over"):
                            market = "POINTS OVER"
                        elif selection_lower.startswith("under"):
                            market = "POINTS UNDER"
                        else:
                            continue
                        result.append({
                            "market": market,
                            "selection": selection,
                            "odds": odds,
                            "odds_timestamp": odds_timestamp,
                            "bookmaker": "1xBet",
                        })
        return result

    def _parse_basketball(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = []
        now = datetime.now(timezone.utc)
        for row in self._data(payload):
            if not isinstance(row, dict):
                continue
            game = row.get("game")
            teams = row.get("teams")
            league = row.get("league")
            if not isinstance(game, dict) or not isinstance(teams, dict) or not isinstance(league, dict):
                continue
            game_id = game.get("id")
            kickoff = game.get("date") or game.get("start")
            status = game.get("status")
            status_long = status.get("long") if isinstance(status, dict) else status
            if isinstance(status_long, str) and status_long.lower() in {"cancelled", "suspended", "postponed", "finished"}:
                continue
            home = teams.get("home")
            away = teams.get("away")
            home_name = home.get("name") if isinstance(home, dict) else None
            away_name = away.get("name") if isinstance(away, dict) else None
            if not all(isinstance(value, str) and value for value in (game_id is not None and str(game_id), kickoff, home_name, away_name)):
                continue
            kickoff_dt = parse_timestamp(kickoff)
            if kickoff_dt is None or kickoff_dt <= now:
                continue
            competition = league.get("name")
            if not isinstance(competition, str):
                competition = ""
            parsed_markets: list[dict[str, Any]] = []
            for market in self._basketball_odds(game_id):
                odds_dt = parse_timestamp(market["odds_timestamp"])
                if odds_dt is None:
                    continue
                age = (now - odds_dt).total_seconds()
                if not -10 <= age <= self.max_age_seconds:
                    continue
                parsed_markets.append({
                    **market,
                    "probability": None,
                    "confidence": None,
                    "provider_timestamp": market["odds_timestamp"],
                    "data_timestamp": kickoff,
                    "changed_at": market["odds_timestamp"],
                })
            if parsed_markets:
                events.append({
                    "id": str(game_id),
                    "sport": "Basketball",
                    "competition": competition,
                    "home": home_name,
                    "away": away_name,
                    "kickoff": kickoff,
                    "status": "scheduled",
                    "last_updated": parsed_markets[0]["odds_timestamp"],
                    "markets": parsed_markets,
                })
        return events
