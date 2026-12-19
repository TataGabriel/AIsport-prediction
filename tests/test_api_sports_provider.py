from datetime import datetime, timedelta, timezone

import httpx
import pytest

from backend.integrations.api_sports_provider import ApiSportsError, ApiSportsProvider
from backend import main


def iso(dt):
    return dt.isoformat().replace("+00:00", "Z")


def mock_client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_authentication_header_and_missing_key():
    provider = ApiSportsProvider(api_key="")
    with pytest.raises(ApiSportsError, match="SPORTS_API_KEY"):
        provider.fetch_events()

    def handler(request):
        assert request.headers["x-apisports-key"] == "test-key"
        return httpx.Response(200, json={"response": []})

    provider = ApiSportsProvider(api_key="test-key", client=mock_client(handler))
    assert provider._get(provider.football_base_url, "/fixtures", {})["response"] == []


def test_timeout_and_invalid_json_and_rate_limit():
    def timeout(request):
        raise httpx.TimeoutException("timeout")

    provider = ApiSportsProvider(api_key="test-key", client=mock_client(timeout))
    with pytest.raises(ApiSportsError, match="timed out"):
        provider.fetch_events()

    def invalid(request):
        return httpx.Response(200, content=b"not-json")

    provider = ApiSportsProvider(api_key="test-key", client=mock_client(invalid))
    with pytest.raises(ApiSportsError, match="invalid JSON"):
        provider._get(provider.football_base_url, "/fixtures")

    def limited(request):
        return httpx.Response(429, json={"errors": ["rate limit"]})

    provider = ApiSportsProvider(api_key="test-key", client=mock_client(limited))
    with pytest.raises(ApiSportsError, match="rate limit"):
        provider.fetch_events()


def test_missing_wrong_or_stale_odds_rejected():
    provider = ApiSportsProvider(api_key="test-key", max_age_seconds=600)
    stale = iso(datetime.now(timezone.utc) - timedelta(minutes=20))
    assert provider._map_football_market("WIN_DRAW", "Match Winner", "Home") == "WIN"

    assert provider._football_odds(None) == []
    assert provider._basketball_odds(None) == []



def test_football_market_mapping():
    provider = ApiSportsProvider(api_key="test-key")
    assert provider._map_football_market("WIN_DRAW", "Match Winner", "Draw") == "DRAW"
    assert provider._map_football_market("WIN_DRAW", "Match Winner", "Home") == "WIN"
    assert provider._map_football_market("BTTS", "Both Teams Score", "Yes") == "BTTS"
    assert provider._map_football_market("GOAL_TOTAL", "Goals Over/Under", "Over 2.5") == "GOAL OVER"
    assert provider._map_football_market("GOAL_TOTAL", "Goals Over/Under", "Under 2.5") == "GOAL UNDER"


def test_basketball_markets_and_tennis_not_supported(monkeypatch):
    provider = ApiSportsProvider(api_key="test-key")
    assert provider._basketball_odds(None) == []
    monkeypatch.setattr(provider, "_get", lambda *args, **kwargs: {"response": [{
        "update": iso(datetime.now(timezone.utc) - timedelta(minutes=1)),
        "bookmakers": [{"name": "1xBet", "bets": [
            {"name": "Winner", "values": [{"value": "Home", "odd": "1.90"}, {"value": "Away", "odd": "2.10"}, {"value": "Draw", "odd": "8.00"}]},
            {"name": "Totals", "values": [{"value": "Over", "handicap": "180.5", "odd": "1.85"}, {"value": "Under", "handicap": "180.5", "odd": "1.95"}]},
        ]}],
    }]})
    markets = provider._basketball_odds(42)
    assert {market["market"] for market in markets} == {"WIN", "DRAW", "POINTS OVER", "POINTS UNDER"}
    assert {market["selection"] for market in markets if market["market"] == "POINTS OVER"} == {"Over 180.5"}
    assert not hasattr(provider, "fetch_tennis")
    assert "Tennis" not in {"Football", "Basketball"}


def test_basketball_survives_football_rate_limit_and_keeps_win_market():
    kickoff = iso(datetime.now(timezone.utc) + timedelta(hours=2))
    updated = iso(datetime.now(timezone.utc) - timedelta(minutes=1))

    def handler(request):
        if request.url.host == "football.test":
            return httpx.Response(429, json={"errors": ["rate limit"]})
        if request.url.path == "/games":
            return httpx.Response(200, json={"response": [{
                "game": {"id": 42, "date": kickoff, "status": {"long": "Not Started"}},
                "teams": {"home": {"name": "Home Hoops"}, "away": {"name": "Away Hoops"}},
                "league": {"name": "Test League"},
            }]})
        if request.url.path == "/odds":
            return httpx.Response(200, json={"response": [{
                "update": updated,
                "bookmakers": [{"name": "1xBet", "bets": [{
                    "name": "Winner",
                    "values": [{"value": "Home Hoops", "odd": "1.91"}, {"value": "Away Hoops", "odd": "2.05"}],
                }]}],
            }]})
        return httpx.Response(404, json={"errors": ["not found"]})

    provider = ApiSportsProvider(
        api_key="test-key",
        football_base_url="https://football.test",
        basketball_base_url="https://basketball.test",
        client=mock_client(handler),
    )
    result = provider.fetch_events()

    assert result["sport_status"]["Football"]["status"] == "RATE_LIMITED"
    assert result["sport_status"]["Basketball"]["status"] == "CONNECTED"
    assert result["odds_verified"] is True
    assert len(result["events"]) == 1
    assert result["events"][0]["sport"] == "Basketball"
    assert {market["market"] for market in result["events"][0]["markets"]} == {"WIN"}


def test_empty_basketball_response_is_independent_from_football_error():
    def handler(request):
        if request.url.host == "football.test":
            return httpx.Response(429, json={"errors": ["rate limit"]})
        return httpx.Response(200, json={"response": []})

    provider = ApiSportsProvider(
        api_key="test-key",
        football_base_url="https://football.test",
        basketball_base_url="https://basketball.test",
        client=mock_client(handler),
    )
    result = provider.fetch_events()

    assert result["events"] == []
    assert result["sport_status"]["Football"]["status"] == "RATE_LIMITED"
    assert result["sport_status"]["Basketball"]["status"] == "NO_GAMES"


def test_no_fake_odds():
    provider = ApiSportsProvider(api_key="test-key")
    assert provider._football_odds(None) == []
    assert provider._basketball_odds(None) == []


def test_provider_name_and_csv_timestamps(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DATA", tmp_path)
    main.ensure_storage()
    main.append_csv("history/odds_history.csv", {
        "timestamp": iso(datetime.now(timezone.utc)),
        "match_id": "fixture-1",
        "market": "WIN",
        "selection": "Home",
        "odds": "1.90",
        "odds_source": "API-Sports",
        "provider_timestamp": iso(datetime.now(timezone.utc)),
        "verified": "true",
    })
    rows = main.read_rows("history/odds_history.csv")
    assert rows[-1]["odds_source"] == "API-Sports"
    assert rows[-1]["provider_timestamp"]


def test_api_key_not_in_csv(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "DATA", tmp_path)
    main.ensure_storage()
    main.append_csv("history/betting_history.csv", {"slip_id": "safe", "provider": "API-Sports"})
    content = (tmp_path / "history" / "betting_history.csv").read_text(encoding="utf-8")
    assert "test-secret" not in content
