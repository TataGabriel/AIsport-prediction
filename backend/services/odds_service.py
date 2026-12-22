"""Odds feed access for backend services.

This service delegates all network access to the selected provider in backend.main.
It never accepts or creates odds unless the provider returned them.
"""
from __future__ import annotations

from typing import Any

from backend.main import refresh_odds as refresh_provider_odds


def refresh_odds(force: bool = False) -> dict[str, Any]:
    state = refresh_provider_odds(force=force)
    return {
        "events": state["events"],
        "source": state["source"],
        "provider": state["provider"],
        "status": state["status"],
        "verified": state["verified"],
        "provider_timestamp": state["provider_timestamp"],
        "timezone": state.get("timezone"),
        "message": state["message"],
        "sport_status": state["sport_status"],
        "limitations": state.get("limitations", []),
    }


def get_events(sport: str | None = None, force: bool = False) -> list[dict[str, Any]]:
    state = refresh_odds(force=force)
    if not state["verified"]:
        return []
    events = state["events"]
    if sport:
        sport_name = sport.strip().lower()
        return [
            event
            for event in events
            if str(event.get("sport", "")).lower() == sport_name
        ]
    return events


def find_event(match_id: str, force: bool = False) -> dict[str, Any] | None:
    for event in get_events(force=force):
        if str(event.get("id")) == str(match_id):
            return event
    return None


def get_markets(match_id: str, force: bool = False) -> list[dict[str, Any]]:
    event = find_event(match_id, force=force)
    if event is None:
        return []
    return [
        market
        for market in event.get("markets", [])
        if isinstance(market, dict)
        and isinstance(market.get("odds"), (int, float))
        and float(market["odds"]) > 1
        and market.get("selection")
    ]


def get_market_odds(
    match_id: str,
    market_name: str,
    selection: str,
    force: bool = False,
) -> float | None:
    for market in get_markets(match_id, force=force):
        if (
            str(market.get("market", "")).strip().lower()
            == market_name.strip().lower()
            and str(market.get("selection", "")).strip().lower()
            == selection.strip().lower()
        ):
            return round(float(market["odds"]), 3)
    return None


def format_decimal_odds(value: Any) -> str:
    try:
        odds = float(value)
    except (TypeError, ValueError):
        return "—"
    if odds <= 1:
        return "—"
    return f"{odds:.3f}"
