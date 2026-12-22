"""Shared pre-match and live sports prediction model."""
from __future__ import annotations

import logging
import math
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path


CAMEROON = timezone(timedelta(hours=1), "Africa/Douala")
MIN_GAMES = 5
Path(__file__).with_name("logs").mkdir(exist_ok=True)
logging.basicConfig(
    filename=Path(__file__).with_name("logs") / "service.log",
    level=logging.INFO,
)


def parse_date(text: str, today: date | None = None) -> date:
    today = today or datetime.now(CAMEROON).date()
    value = text.strip().lower()
    if value == "today":
        return today
    if value == "tomorrow":
        return today + timedelta(days=1)
    for fmt in ("%d/%m/%Y", "%B %d, %Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text.strip(), fmt).date()
        except ValueError:
            pass
    raise ValueError(f"Unrecognised date: {text!r}")


def cameroon_to_utc(day: date, hhmm: str) -> datetime:
    if not re.fullmatch(r"\d{1,2}:\d{2}", hhmm.strip()):
        raise ValueError("Use HH:MM")
    hour, minute = map(int, hhmm.split(":"))
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=CAMEROON).astimezone(
        timezone.utc
    )


def utc_to_cameroon(stamp: str) -> datetime:
    value = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    if value.tzinfo is None:
        raise ValueError("Timestamp has no timezone")
    return value.astimezone(CAMEROON)


def filter_competition(matches: list[dict], name: str | None) -> list[dict]:
    if not name:
        return matches
    needle = name.strip().lower()
    return [match for match in matches if needle in match["competition"].lower()]


def select_match(matches: list[dict], number: int) -> dict:
    if not 1 <= number <= len(matches):
        raise ValueError("Invalid match selection")
    return matches[number - 1]


def _avg(games: list[tuple[int, int]], index: int) -> float:
    return sum(game[index] for game in games) / len(games)


def predict(
    sport: str,
    home: list[tuple[int, int]],
    away: list[tuple[int, int]],
    status: str = "scheduled",
) -> dict:
    if sport not in ("Football", "Basketball"):
        raise ValueError("Unsupported sport")
    if status != "scheduled":
        return {
            "prediction": None,
            "reason": "Model is pre-match only; it ignores live score and clock.",
        }
    if len(home) < MIN_GAMES or len(away) < MIN_GAMES:
        return {
            "prediction": None,
            "reason": f"Need {MIN_GAMES} past games per team.",
        }

    expected_home = (_avg(home, 0) + _avg(away, 1)) / 2
    expected_away = (_avg(away, 0) + _avg(home, 1)) / 2
    if sport == "Football":
        pmf = lambda lam: [
            math.exp(-lam) * lam**goals / math.factorial(goals)
            for goals in range(11)
        ]
        grid = [
            (home_goals, away_goals, home_pmf * away_pmf)
            for home_goals, home_pmf in enumerate(pmf(expected_home))
            for away_goals, away_pmf in enumerate(pmf(expected_away))
        ]
        total = sum(probability for *_unused, probability in grid)

        def probability(predicate) -> float:
            return round(
                sum(
                    probability
                    for home_goals, away_goals, probability in grid
                    if predicate(home_goals, away_goals)
                )
                / total,
                4,
            )

        markets = {
            "WIN home": probability(lambda home_goals, away_goals: home_goals > away_goals),
            "DRAW": probability(lambda home_goals, away_goals: home_goals == away_goals),
            "WIN away": probability(lambda home_goals, away_goals: home_goals < away_goals),
            "BTTS yes": probability(
                lambda home_goals, away_goals: home_goals > 0 and away_goals > 0
            ),
        }
        for line in range(6):
            markets[f"GOAL OVER {line}.5"] = probability(
                lambda home_goals, away_goals: home_goals + away_goals > line
            )
            markets[f"GOAL UNDER {line}.5"] = probability(
                lambda home_goals, away_goals: home_goals + away_goals <= line
            )
    else:
        win_probability = 0.5 * (
            1
            + math.erf(
                (expected_home - expected_away) / (12 * math.sqrt(2))
            )
        )
        markets = {
            "WIN home": round(win_probability, 4),
            "WIN away": round(1 - win_probability, 4),
        }

    logging.info(
        "prediction sport=%s expected=%.2f-%.2f",
        sport,
        expected_home,
        expected_away,
    )
    return {
        "label": "MODEL PREDICTION",
        "expected_score": [round(expected_home, 2), round(expected_away, 2)],
        "markets": markets,
        "sample_sizes": [len(home), len(away)],
        "uncertainties": [
            "Uncalibrated, not backtested",
            "No injuries, lineups, home advantage or opponent strength",
        ],
    }


QUARTER_LEFT = {
    "Q1": 0.875,
    "Q2": 0.625,
    "HT": 0.5,
    "Q3": 0.375,
    "Q4": 0.125,
}


def _remaining(sport: str, status: str, elapsed: int | None) -> float | None:
    if sport == "Basketball":
        return QUARTER_LEFT.get(status)
    if status == "HT":
        return 0.5
    if status not in ("1H", "2H") or elapsed is None:
        return None
    minute = min(elapsed, 45) if status == "1H" else max(elapsed, 45)
    return max(90 - minute, 3) / 90


def predict_live(
    sport: str,
    home: list[tuple[int, int]],
    away: list[tuple[int, int]],
    score: tuple[int, int],
    status: str,
    elapsed: int | None = None,
) -> dict:
    if len(home) < MIN_GAMES or len(away) < MIN_GAMES:
        return {
            "prediction": None,
            "reason": f"Need {MIN_GAMES} past games per team.",
        }
    remaining = _remaining(sport, status, elapsed)
    if remaining is None or None in score:
        return {
            "prediction": None,
            "reason": f"Cannot judge time or score (status {status}).",
        }

    now_home, now_away = score
    added_home = (
        (_avg(home, 0) + _avg(away, 1)) / 2
    ) * remaining
    added_away = (
        (_avg(away, 0) + _avg(home, 1)) / 2
    ) * remaining
    if sport == "Football":
        pmf = lambda lam: [
            math.exp(-lam) * lam**goals / math.factorial(goals)
            for goals in range(11)
        ]
        grid = [
            (now_home + home_goals, now_away + away_goals, home_pmf * away_pmf)
            for home_goals, home_pmf in enumerate(pmf(added_home))
            for away_goals, away_pmf in enumerate(pmf(added_away))
        ]
        total = sum(probability for *_unused, probability in grid)

        def probability(predicate) -> float:
            return round(
                sum(
                    probability
                    for home_goals, away_goals, probability in grid
                    if predicate(home_goals, away_goals)
                )
                / total,
                4,
            )

        markets = {
            "WIN home": probability(lambda home_goals, away_goals: home_goals > away_goals),
            "DRAW": probability(lambda home_goals, away_goals: home_goals == away_goals),
            "WIN away": probability(lambda home_goals, away_goals: home_goals < away_goals),
            "BTTS yes": probability(
                lambda home_goals, away_goals: home_goals > 0 and away_goals > 0
            ),
        }
        for line in range(max(6, now_home + now_away + 3)):
            markets[f"GOAL OVER {line}.5"] = probability(
                lambda home_goals, away_goals: home_goals + away_goals > line
            )
            markets[f"GOAL UNDER {line}.5"] = probability(
                lambda home_goals, away_goals: home_goals + away_goals <= line
            )
    else:
        margin = now_home - now_away + added_home - added_away
        win_probability = 0.5 * (
            1
            + math.erf(
                margin / (12 * math.sqrt(remaining) * math.sqrt(2))
            )
        )
        markets = {
            "WIN home": round(win_probability, 4),
            "WIN away": round(1 - win_probability, 4),
        }

    return {
        "label": "LIVE MODEL PREDICTION",
        "expected_score": [
            round(now_home + added_home, 2),
            round(now_away + added_away, 2),
        ],
        "markets": markets,
        "uncertainties": [
            "Uncalibrated, not backtested",
            "Ignores red cards, fouls, injuries and momentum",
            "Game time is approximate",
        ],
    }


def best_pick(markets: dict[str, float], odds: dict[str, float]):
    """Return one suitable market above 60%, below 90%, with available odds."""
    likely = {
        name: probability
        for name, probability in markets.items()
        if 0.60 < probability < 0.90
    }
    priced = {
        name: probability
        for name, probability in likely.items()
        if odds.get(name, 0) >= 1.25
    }
    if priced:
        name = max(priced, key=lambda market: priced[market] * odds[market])
    elif likely and not odds:
        name = max(likely, key=likely.get)
    else:
        return None
    return name, likely[name], odds.get(name)


def form(name: str, games: list[tuple[int, int]]) -> str:
    if name.startswith("BTTS"):
        test = (
            lambda scored, conceded: (scored > 0 and conceded > 0)
            == name.endswith("yes")
        )
    elif name.startswith("GOAL"):
        _unused, side, line = name.split()
        test = lambda scored, conceded: (
            scored + conceded > float(line)
        ) == (side == "OVER")
    elif name == "DRAW":
        test = lambda scored, conceded: scored == conceded
    else:
        test = lambda scored, conceded: scored > conceded
    return f"{sum(test(*game) for game in games)}/{len(games)}"
