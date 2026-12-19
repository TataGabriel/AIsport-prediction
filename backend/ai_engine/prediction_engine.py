SUPPORTED_MARKETS = {"WIN", "DRAW", "BTTS", "GOAL OVER", "GOAL UNDER"}


def market_is_allowed(sport: str, market: str) -> bool:
    if market not in SUPPORTED_MARKETS:
        return False
    if sport == "Basketball":
        return market == "WIN"
    return True


def expected_value(model_probability: float, odds: float) -> float:
    return (model_probability * odds) - 1
