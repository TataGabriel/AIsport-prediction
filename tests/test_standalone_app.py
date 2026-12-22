import json
from pathlib import Path
import app

def load(n): return json.loads((Path(__file__).parents[1] / "samples" / n).read_text())["response"]

def test_real_samples_parse():
    assert len(app.parse(load("football_live.json"))) == 2
    assert len(app.parse(load("basketball_live.json"))) == 18
    assert app.parse(load("football_live.json"))[1]["kickoff"].strftime("%d %H:%M") == "22 00:00"
def test_bad_record_skipped():
    assert app.parse([{}, {"date": "x"}]) == []

def test_team_matches_from_real_live_sample():
    live = app.parse(load("football_live.json"))
    away = live[0]["away_id"]
    label, m = app.team_matches(away, live, [], live[0]["kickoff"])[0]
    text = app.team_line(away, label, m)
    assert "[Live] Away vs Chapelton Maroons FC" in text and "21/12/2026 23:05" in text

def test_alias_and_ranking():  # simulated names
    assert app.search_term(" Internazionale ") == "Inter"
    names = [{"name": "FC Stockholm Internazionale"}, {"name": "Inter Miami"}, {"name": "Inter"}]
    assert app.rank(names, "Inter")[0]["name"] == "Inter"

def test_lookup_falls_back_to_words(monkeypatch):  # simulated search results
    assert app.search_term("Internazionale Milona") == "Inter"
    monkeypatch.setattr(app, "find_teams", lambda sport, t: [{"id": 1, "name": "Lazio"}] if t == "Lazio" else [])
    assert app.lookup_teams("football", "SS Lazio")[0]["name"] == "Lazio"

def test_odds_layout_simulated():  # made-up records in two plausible layouts, not provider data
    m = {"home": "A", "away": "B"}
    nested = [{"bookmakers": [{"name": "1xBet", "bets": [
        {"name": "Match Winner", "values": [{"value": "Home", "odd": "1.50"}, {"value": "Draw", "odd": "4"}]},
        {"name": "Goals Over/Under", "values": [{"value": "Over 2.5", "odd": "1.8"}]}]}]}]
    book, rows = app.choose_book(app.extract(nested))
    text = "\n".join(app.layout(rows, m, "football"))
    assert book == "1xBet" and "W1) 1/2" in text and "DRAW: 3/1" in text and "2.5: Over 4/5" in text
    flat = [{"bookmaker": "X", "market": "Both Teams To Score", "selection": "Yes", "odds": 1.7}]
    assert "Yes 7/10" in "\n".join(app.layout(app.extract(flat), m, "football"))

def test_real_odds_records():
    data = json.loads((Path(__file__).parents[1] / "samples" / "odds_feed.json").read_text())
    text = "\n".join(app.layout(app.from_feed(data), {"home": "A", "away": "B"}, "football"))
    assert "W1) 2/11" in text and "DRAW: 7/2" in text and "W2) 28/1" in text and "13.5" not in text
