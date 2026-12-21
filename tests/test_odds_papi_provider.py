from datetime import datetime, timedelta, timezone

import httpx

from backend.integrations.odds_papi_provider import OddsPapiProvider


def iso(dt):
    return dt.isoformat().replace('+00:00', 'Z')


def test_odds_papi_normalizes_fixture_and_1xbet_markets():
    kickoff = iso(datetime.now(timezone.utc) + timedelta(hours=2))
    updated = iso(datetime.now(timezone.utc) - timedelta(minutes=1))

    def handler(request):
        if request.url.path.endswith('/fixtures'):
            return httpx.Response(200, json={"fixtures": [{
                "fixtureId": "fx-1", "sportName": "Tennis", "startTime": kickoff,
                "participant1Name": "Home Player", "participant2Name": "Away Player",
                "tournamentName": "Test Open", "statusName": "Pre-Game",
            }]})
        return httpx.Response(200, json={"processedAt": updated, "bookmakerOdds": {"1xbet": {"markets": [{
            "name": "Match Winner", "outcomes": [{"name": "Home Player", "price": "1.90"}, {"name": "Away Player", "price": "2.10"}],
        }]}}})

    provider = OddsPapiProvider(api_key='test-key', client=httpx.Client(transport=httpx.MockTransport(handler)))
    result = provider.fetch_events()
    assert result['odds_verified'] is True
    assert result['supported_sports'] == ['Tennis']
    assert result['events'][0]['competition'] == 'Test Open'
    assert {m['selection'] for m in result['events'][0]['markets']} == {'Home Player', 'Away Player'}


def test_odds_papi_missing_key_is_explicit():
    provider = OddsPapiProvider(api_key='')
    assert provider.configured is False


def test_odds_papi_classifies_live_status_id():
    now = datetime.now(timezone.utc)
    kickoff = now - timedelta(minutes=30)
    assert OddsPapiProvider._event_status(
        {'statusId': 1, 'statusName': 'Live'}, kickoff, now
    ) == 'live'


def test_odds_papi_uses_future_kickoff_for_scheduled_fixture():
    now = datetime.now(timezone.utc)
    kickoff = now + timedelta(hours=3)
    assert OddsPapiProvider._event_status({}, kickoff, now) == 'scheduled'


def test_odds_papi_drops_finished_fixture_even_if_kickoff_is_future():
    now = datetime.now(timezone.utc)
    kickoff = now + timedelta(hours=3)
    assert OddsPapiProvider._event_status(
        {'statusName': 'Postponed'}, kickoff, now
    ) is None


def test_odds_papi_displays_cameroon_time():
    provider = OddsPapiProvider(api_key='test-key', display_timezone='Africa/Douala')
    assert provider.display_timestamp('2026-12-21T20:00:00Z') == '2026-12-21T21:00:00+01:00'
