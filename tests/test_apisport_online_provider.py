import json
from pathlib import Path

import httpx

from backend.integrations.apisport_online_provider import ApisportOnlineProvider


SAMPLES = Path(__file__).parents[1] / "samples"


def test_fractional_odds_are_decimal_to_three_places():
    provider = ApisportOnlineProvider(api_key="test-key")
    assert provider.fractional_odds("2/11") == 1.182
    assert provider.fractional_odds("7/2") == 4.5
    assert provider.fractional_odds("28/1") == 29.0
    assert provider.fractional_odds("bad") is None


def test_real_odds_sample_layout_and_bookmaker_is_not_assumed():
    provider = ApisportOnlineProvider(api_key="test-key")
    rows = json.loads((SAMPLES / "odds_feed.json").read_text())
    match = {
        "id": "694798",
        "kickoff_raw": "2026-12-21T22:05:00Z",
    }
    markets = provider.parse_odds("Football", match, rows)
    one = next(row for row in markets if row["selection"] == "WIN home")
    assert one["odds"] == 1.182
    assert one["odds_source"] == "apisport-online"
    assert one["bookmaker"] == ""


def test_real_fixture_sample_normalizes_cameroon_time():
    provider = ApisportOnlineProvider(api_key="test-key")
    rows = json.loads((SAMPLES / "football_live.json").read_text())["response"]
    fixtures = provider.parse_fixtures(rows, "Football")
    assert fixtures
    assert fixtures[0]["kickoff"].tzinfo is not None
    assert fixtures[0]["kickoff"].utcoffset().total_seconds() == 3600


def test_provider_uses_ap_isport_online_host_and_key_header():
    def handler(request):
        assert request.url.host == "api.apisport.online"
        assert request.headers["x-api-key"] == "test-key"
        assert request.url.path.startswith("/api/v1/")
        return httpx.Response(200, json={"success": True, "count": 0, "response": []})

    provider = ApisportOnlineProvider(
        api_key="test-key",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    assert provider._get("football/fixtures/live") == []


def test_fetch_events_displays_fixtures_without_extra_history_or_odds_calls():
    requests = []

    def handler(request):
        requests.append(request.url.path)
        if request.url.path.endswith("/football/fixtures/live"):
            return httpx.Response(200, json={"success": True, "count": 1, "response": [{
                "id": 1,
                "date": "2026-12-23T10:00:00Z",
                "status": {"short": "1H", "elapsed": 20},
                "league": {"name": "Test League"},
                "teams": {
                    "home": {"id": 10, "name": "Home FC"},
                    "away": {"id": 20, "name": "Away FC"},
                },
                "goals": {"home": 1, "away": 0},
            }]})
        if request.url.path.endswith("/basketball/fixtures/live"):
            return httpx.Response(200, json={"success": True, "count": 0, "response": []})
        if request.url.path.endswith("/fixtures/by-date"):
            return httpx.Response(200, json={"success": True, "count": 0, "response": []})
        raise AssertionError(f"unexpected extra request: {request.url.path}")

    provider = ApisportOnlineProvider(
        api_key="test-key",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    result = provider.fetch_events()

    assert len(result["events"]) == 1
    assert result["events"][0]["status"] == "live"
    assert result["events"][0]["markets"] == []
    assert all("/fixtures" in path for path in requests)


def test_matches_for_team_normalizes_team_id_and_keeps_upcoming_matches():
    def handler(request):
        if request.url.path.endswith("/football/fixtures/live"):
            return httpx.Response(200, json={"success": True, "count": 0, "response": []})
        if request.url.path.endswith("/football/fixtures"):
            assert request.url.params["teamId"] == "722913"
            return httpx.Response(200, json={"success": True, "count": 1, "response": [{
                "id": 199233,
                "date": "2027-04-12T19:50:00Z",
                "status": {"short": "NS", "elapsed": None},
                "league": {"name": "Test League"},
                "teams": {
                    "home": {"id": 722913, "name": "Home FC"},
                    "away": {"id": 20, "name": "Away FC"},
                },
                "goals": {},
            }]})
        raise AssertionError(f"unexpected request: {request.url.path}")

    provider = ApisportOnlineProvider(
        api_key="test-key",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    matches = provider.matches_for_team("Football", "722913")

    assert len(matches) == 1
    assert matches[0]["home"] == "Home FC"
