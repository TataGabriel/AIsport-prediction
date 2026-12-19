from backend.main import refresh_odds as refresh_provider_odds


def refresh_odds() -> dict:
    state = refresh_provider_odds()
    return {"events": state["events"], "source": state["source"], "verified": state["verified"]}
