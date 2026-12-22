# All match data here is SIMULATED, for offline testing only.
from datetime import date
import pytest
import prediction_service as s
G = [(2, 1)] * 5

def test_time():
    assert s.cameroon_to_utc(date(2026, 12, 22), "21:00").hour == 20
    assert s.utc_to_cameroon("2026-12-22T20:00:00Z").hour == 21
def test_dates():
    t = date(2026, 12, 21)
    for x in ("tomorrow", "22/12/2026", "December 22, 2026"):
        assert s.parse_date(x, t) == date(2026, 12, 22)
def test_filter_and_selection():
    m = [{"competition": "La Liga"}, {"competition": "NBA"}]
    assert len(s.filter_competition(m, None)) == 2
    assert s.filter_competition(m, "nba") == [m[1]]
    with pytest.raises(ValueError): s.select_match(m, 3)
def test_predictions():
    r = s.predict("Football", G, G)["markets"]
    assert abs(r["WIN home"] + r["DRAW"] + r["WIN away"] - 1) < 0.001
    assert s.predict("Basketball", [(110, 100)] * 5, [(100, 110)] * 5)["markets"]["WIN home"] > 0.5
def test_missing_and_live():
    assert s.predict("Football", [], G)["prediction"] is None
    assert s.predict("Football", G, G, "live")["prediction"] is None
