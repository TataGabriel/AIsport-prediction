from datetime import date

import pytest

from backend.services.prediction_service import (
    cameroon_to_utc,
    filter_competition,
    predict,
    select_match,
    utc_to_cameroon,
)


GAMES = [(2, 1)] * 5


def test_pre_match_model_keeps_three_market_total():
    result = predict("Football", GAMES, GAMES)
    markets = result["markets"]
    assert abs(markets["WIN home"] + markets["DRAW"] + markets["WIN away"] - 1) < 0.001


def test_pre_match_model_requires_sample_size():
    assert predict("Football", [], GAMES)["prediction"] is None
    assert predict("Football", GAMES, GAMES, "live")["prediction"] is None


def test_basketball_model_returns_single_winner_pair():
    markets = predict(
        "Basketball",
        [(110, 100)] * 5,
        [(100, 110)] * 5,
    )["markets"]
    assert abs(markets["WIN home"] + markets["WIN away"] - 1) < 0.001
    assert markets["WIN home"] > 0.5


def test_cameroon_helpers_and_match_selection():
    assert cameroon_to_utc(date(2026, 12, 22), "21:00").hour == 20
    assert utc_to_cameroon("2026-12-22T20:00:00Z").hour == 21
    matches = [{"competition": "La Liga"}, {"competition": "NBA"}]
    assert filter_competition(matches, "nba") == [matches[1]]
    with pytest.raises(ValueError):
        select_match(matches, 3)
