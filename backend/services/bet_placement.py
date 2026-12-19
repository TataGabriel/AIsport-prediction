def place_bet(*_args, **_kwargs) -> dict[str, object]:
    return {"placed": False, "status": "manual-review-required", "reason": "No officially authorized bet-placement integration is configured."}
