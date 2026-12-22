from backend.services import odds_service


def test_odds_service_returns_only_verified_provider_markets(monkeypatch):
    monkeypatch.setattr(
        odds_service,
        "refresh_provider_odds",
        lambda force=False: {
            "events": [{
                "id": "123",
                "sport": "Football",
                "markets": [
                    {"market": "WIN", "selection": "WIN home", "odds": 1.182},
                    {"market": "WIN", "selection": "WIN away", "odds": None},
                ],
            }],
            "source": "apisport-online",
            "provider": "apisport-online",
            "status": "CONNECTED",
            "verified": True,
            "provider_timestamp": "2026-12-22T20:00:00+01:00",
            "timezone": "Africa/Douala",
            "message": "Provider odds refreshed",
            "sport_status": {},
            "limitations": [],
        },
    )

    assert odds_service.format_decimal_odds(1.181818) == "1.182"
    assert odds_service.get_market_odds("123", "WIN", "WIN home") == 1.182
    assert odds_service.get_market_odds("123", "DRAW", "DRAW") is None
    assert len(odds_service.get_markets("123")) == 1
