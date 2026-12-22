from __future__ import annotations

import csv
import os
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from dotenv import load_dotenv
import httpx

from backend.integrations.apisport_online_provider import (
    ApisportOnlineError,
    ApisportOnlineProvider,
)
from backend.integrations.odds_provider import SportsProviderError

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
DATA = ROOT / "data"
FRONTEND = ROOT / "frontend"

CSV_SCHEMAS: dict[str, list[str]] = {
    "predictions/daily_predictions.csv": ["timestamp", "match_id", "sport", "competition", "market", "selection", "odds", "odds_source", "model_probability", "market_probability", "confidence", "expected_value", "status"],
    "predictions/accumulator_predictions.csv": ["timestamp", "match_id", "sport", "competition", "market", "selection", "odds", "odds_source", "model_probability", "market_probability", "confidence", "expected_value", "status"],
    "history/betting_history.csv": ["timestamp", "slip_id", "mode", "total_odds", "status", "provider"],
    "history/odds_history.csv": ["timestamp", "match_id", "market", "selection", "odds", "odds_source", "verified", "provider_timestamp", "price_changed_at", "read_at"],
    "history/prediction_results.csv": ["timestamp", "match_id", "selection", "outcome", "resolved"],
    "analytics/model_performance.csv": ["timestamp", "sport", "model_version", "status", "accuracy", "precision", "recall", "log_loss", "brier_score"],
    "analytics/prediction_accuracy.csv": ["timestamp", "sport", "resolved", "correct", "accuracy"],
    "settings/user_preferences.csv": ["timestamp", "preferred_mode", "daily_target_odds", "accumulator_target_odds", "supported_sports"],
    "settings/notification_settings.csv": ["timestamp", "enabled", "phone_number", "time", "days", "type"],
}

DEFAULT_SETTINGS = {
    "preferred_mode": "DAILY SURE ODDS",
    "daily_target_odds": 2.80,
    "accumulator_target_odds": 6.75,
    "supported_sports": ["Football", "Basketball", "Tennis"],
}

class SettingsPayload(BaseModel):
    preferred_mode: Literal["DAILY SURE ODDS", "ACCUMULATOR"] = "DAILY SURE ODDS"
    daily_target_odds: float = Field(default=2.80, ge=1.01, le=100)
    accumulator_target_odds: float = Field(default=6.75, ge=3.50, le=6.75)
    supported_sports: list[str] = ["Football", "Basketball"]

class BetSlipPayload(BaseModel):
    mode: Literal["daily", "accumulator"]
    explicit_confirmation: bool = False


class PrepareBetSlipPayload(BaseModel):
    mode: Literal["daily", "accumulator"]


class ConfirmBetSlipPayload(BaseModel):
    slip_id: str
    explicit_confirmation: bool = False


class SavePredictionsPayload(BaseModel):
    mode: Literal["daily", "accumulator"]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def ensure_storage() -> None:
    for relative, headers in CSV_SCHEMAS.items():
        path = DATA / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            with path.open("w", newline="", encoding="utf-8") as handle:
                csv.DictWriter(handle, fieldnames=headers).writeheader()


def append_csv(relative: str, row: dict[str, Any]) -> None:
    path = DATA / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    headers = CSV_SCHEMAS[relative]
    exists = path.exists() and path.stat().st_size > 0
    with path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=headers, extrasaction="ignore")
        if not exists:
            writer.writeheader()
        writer.writerow({key: row.get(key, "") for key in headers})


def read_rows(relative: str) -> list[dict[str, str]]:
    path = DATA / relative
    if not path.exists():
        return []
    with path.open("r", newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def load_settings() -> dict[str, Any]:
    rows = read_rows("settings/user_preferences.csv")
    if not rows:
        return DEFAULT_SETTINGS.copy()
    latest = rows[-1]
    accumulator_target = float(latest.get("accumulator_target_odds") or DEFAULT_SETTINGS["accumulator_target_odds"])
    accumulator_target = max(3.50, min(6.75, accumulator_target))
    return {
        "preferred_mode": latest.get("preferred_mode") or DEFAULT_SETTINGS["preferred_mode"],
        "daily_target_odds": float(latest.get("daily_target_odds") or DEFAULT_SETTINGS["daily_target_odds"]),
        "accumulator_target_odds": accumulator_target,
        "supported_sports": (latest.get("supported_sports") or "Football,Basketball").split(","),
    }


def sports_provider():
    provider = os.getenv("SPORTS_API_PROVIDER", "apisport-online").strip().lower()
    timeout = float(os.getenv("SPORTS_API_TIMEOUT_SECONDS", "10"))
    max_age = int(os.getenv("SPORTS_API_MAX_AGE_SECONDS", "600"))
    if provider in {"apisport-online", "apisport"}:
        return ApisportOnlineProvider(
            api_key=os.getenv("APISPORT_KEY", ""),
            base_url=os.getenv("APISPORT_BASE_URL", "https://api.apisport.online/api/v1"),
            timeout_seconds=timeout,
            max_age_seconds=max_age,
        )
    raise SportsProviderError(
        f"Unsupported SPORTS_API_PROVIDER: {provider}. Use apisport-online."
    )


_odds_cache: dict[str, Any] = {"expires_at": 0.0, "state": None}


def refresh_odds(force: bool = False) -> dict[str, Any]:
    cache_ttl = float(os.getenv("SPORTS_API_CACHE_SECONDS", "43200"))
    error_ttl = min(cache_ttl, 300.0)
    now = time.monotonic()
    if not force and _odds_cache["state"] is not None and now < float(_odds_cache["expires_at"]):
        return dict(_odds_cache["state"])

    try:
        live = sports_provider()
    except SportsProviderError as exc:
        provider_name = "apisport-online"
        state = {"events": [], "source": provider_name, "provider": provider_name, "status": "ERROR", "live_connector_configured": False, "odds_delay": "Unavailable", "supported_sports": ["Football", "Basketball", "Tennis"], "last_updated": None, "provider_timestamp": None, "message": str(exc), "fallback": None, "verified": False, "sport_status": {}}
        _odds_cache["expires_at"] = time.monotonic() + error_ttl
        _odds_cache["state"] = state
        return dict(state)
    configured = bool(getattr(live, "configured", False))
    if not configured:
        supported = list(getattr(live, "supported_sports", ["Football", "Basketball", "Tennis"]))
        message = f"{live.name} API key is missing"
        state = {"events": [], "source": live.name, "provider": live.name, "status": "NOT CONFIGURED", "live_connector_configured": False, "odds_delay": "Not applicable", "supported_sports": supported, "last_updated": None, "provider_timestamp": None, "message": message, "fallback": None, "verified": False, "sport_status": {sport: {"status": "NOT_CONFIGURED", "message": message, "error": message} for sport in supported}}
        _odds_cache["expires_at"] = time.monotonic() + error_ttl
        _odds_cache["state"] = state
        return dict(state)
    try:
        result = live.fetch_events()
        sport_status = result.get("sport_status", {})
        verified = bool(result.get("odds_verified"))
        status_messages = [f"{sport}: {details.get('message')}" for sport, details in sport_status.items() if details.get("message")]
        state = {"events": result.get("events", []), "source": result.get("source", live.name), "provider": live.name, "status": "CONNECTED" if verified else "PARTIAL", "live_connector_configured": True, "odds_delay": "Current provider feed", "supported_sports": result.get("supported_sports", []), "last_updated": result.get("provider_timestamp"), "provider_timestamp": result.get("provider_timestamp"), "message": (f"Verified provider odds received from {live.name}. " if verified else f"{live.name} feed refreshed; no usable provider odds are currently available. ") + "; ".join(status_messages), "fallback": None, "verified": verified, "sport_status": sport_status, "limitations": result.get("limitations", [])}
        _odds_cache["expires_at"] = time.monotonic() + cache_ttl
        _odds_cache["state"] = state
        return dict(state)
    except (SportsProviderError, ApisportOnlineError) as exc:
        quota_exceeded = "quota" in str(exc).lower() or "rate limit" in str(exc).lower()
        state = {"events": [], "source": live.name, "provider": live.name, "status": "QUOTA_EXCEEDED" if quota_exceeded else "ERROR", "live_connector_configured": True, "odds_delay": "Request limit reached" if quota_exceeded else "Unavailable", "supported_sports": list(getattr(live, "supported_sports", ["Football", "Basketball", "Tennis"])), "last_updated": None, "provider_timestamp": None, "message": str(exc), "fallback": None, "verified": False, "sport_status": {}}
        _odds_cache["expires_at"] = time.monotonic() + error_ttl
        _odds_cache["state"] = state
        return dict(state)


provider_state: dict[str, Any] = {"source": "Not checked", "provider": "Not checked", "status": "LOADING", "verified": False, "events": [], "supported_sports": ["Football", "Basketball", "Tennis"], "sport_status": {}}


def enrich_market(event: dict[str, Any], market: dict[str, Any]) -> dict[str, Any]:
    odds = float(market["odds"])
    model_probability = market.get("probability")
    implied = round(1 / odds, 4)
    expected_value = round((float(model_probability) * odds) - 1, 4) if model_probability is not None else None
    source = market.get("odds_source") or provider_state["source"]
    return {
        **market,
        "match_id": event["id"],
        "match": f"{event['home']} vs {event['away']}",
        "sport": event["sport"],
        "competition": event["competition"],
        "kickoff": event["kickoff"],
        "odds_source": source,
        "odds_timestamp": event["last_updated"],
        "market_probability": implied,
        "expected_value": expected_value,
        "odds_verified": bool(provider_state["verified"]),
        "confidence": round(float(model_probability), 4) if model_probability is not None else None,
        "provider_timestamp": market.get("provider_timestamp") or event["last_updated"],
        "price_changed_at": market.get("changed_at"),
        "read_at": market.get("read_at"),
    }


def eligible_markets() -> list[dict[str, Any]]:
    global provider_state
    state = refresh_odds()
    provider_state = state
    if not state["verified"]:
        return []
    result = []
    for event in state["events"]:
        for market in event["markets"]:
            item = enrich_market(event, market)
            item["odds_source"] = state["source"]
            item["odds_verified"] = bool(state["verified"])
            if state["verified"] and item.get("probability") is None:
                continue
            result.append(item)
    return result


def daily_prediction(settings: dict[str, Any]) -> dict[str, Any] | None:
    target = settings["daily_target_odds"]
    options = [
        market
        for market in eligible_markets()
        if market["probability"] is not None
        and 0.60 < float(market["probability"]) < 0.90
        and float(market["odds"]) >= 1.25
    ]
    if not options:
        return None
    options.sort(key=lambda m: (abs(m["odds"] - target), -(m["expected_value"] or 0)))
    selected = options[0]
    reasoning = f"Selected only from verified {provider_state['source']} provider odds."
    return {**selected, "reasoning": reasoning}


def accumulator(settings: dict[str, Any]) -> dict[str, Any] | None:
    target = settings["accumulator_target_odds"]
    candidates = sorted(
        [
            market
            for market in eligible_markets()
            if market["probability"] is not None
            and 0.60 < float(market["probability"]) < 0.90
            and float(market["odds"]) >= 1.25
        ],
        key=lambda market: market["probability"] * market["odds"],
        reverse=True,
    )
    selected: list[dict[str, Any]] = []
    combined = 1.0
    seen = set()
    for candidate in candidates:
        if candidate["match_id"] in seen:
            continue
        selected.append(candidate)
        seen.add(candidate["match_id"])
        combined *= candidate["odds"]
        if combined >= target:
            break
    if combined < target or len(selected) < 2:
        return None
    probability = 1.0
    for item in selected:
        probability *= item["probability"]
    live_verified = bool(selected and all(item.get("odds_verified") for item in selected))
    return {
        "selections": selected,
        "combined_odds": round(combined, 3),
        "combined_probability": round(probability, 4),
        "odds_source": selected[0]["odds_source"] if selected else provider_state["source"],
        "odds_timestamp": provider_state["last_updated"],
        "provider_timestamp": provider_state["provider_timestamp"],
    }


def save_prediction(prediction: dict[str, Any], relative: str) -> None:
    append_csv(relative, {
        "timestamp": now_iso(), "match_id": prediction["match_id"], "sport": prediction["sport"], "competition": prediction["competition"],
        "market": prediction["market"], "selection": prediction["selection"], "odds": prediction["odds"], "odds_source": prediction["odds_source"],
        "model_probability": prediction["probability"], "market_probability": prediction["market_probability"], "confidence": prediction["confidence"],
        "expected_value": prediction["expected_value"], "status": "unresolved",
    })
    append_csv("history/odds_history.csv", {
        "timestamp": now_iso(),
        "match_id": prediction["match_id"],
        "market": prediction["market"],
        "selection": prediction["selection"],
        "odds": prediction["odds"],
        "odds_source": prediction["odds_source"],
        "verified": "true" if prediction.get("odds_verified") else "false",
        "provider_timestamp": prediction.get("provider_timestamp") or "",
        "price_changed_at": prediction.get("price_changed_at") or "",
        "read_at": prediction.get("read_at") or "",
    })


app = FastAPI(title="AI Sports Predictor", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

@app.on_event("startup")
def startup() -> None:
    ensure_storage()

@app.get("/api/health")
def health() -> dict[str, Any]:
    state = refresh_odds()
    return {
        "status": state["status"],
        "provider": state["provider"],
        "provider_status": state["status"],
        "live_connector_configured": state["live_connector_configured"],
        "supported_sports": state["supported_sports"],
        "odds_delay": state["odds_delay"],
        "last_updated": state["last_updated"],
        "odds_status": "provider odds verified" if state["status"] == "CONNECTED" else "unavailable",
        "odds_verified": bool(state["verified"]),
        "provider_timestamp": state["provider_timestamp"],
        "timezone": state.get("timezone", os.getenv("SPORTS_TIMEZONE", "Africa/Douala")),
        "message": state["message"],
        "fallback": state["fallback"],
        "sport_status": state["sport_status"],
        "timestamp": now_iso(),
    }

@app.post("/api/refresh")
def refresh_provider() -> dict[str, Any]:
    _odds_cache["expires_at"] = 0.0
    _odds_cache["state"] = None
    return refresh_odds()

@app.get("/api/overview")
def overview() -> dict[str, Any]:
    settings = load_settings()
    state = refresh_odds()
    daily = daily_prediction(settings)
    acc = accumulator(settings)
    predictions = read_rows("predictions/daily_predictions.csv") + read_rows("predictions/accumulator_predictions.csv")
    resolved = [row for row in read_rows("history/prediction_results.csv") if row.get("resolved") == "true"]
    correct = sum(row.get("correct") == "true" for row in resolved)
    performance_rows = read_rows("analytics/model_performance.csv")
    return {
        "settings": settings, "daily": daily, "accumulator": acc, "events": state["events"],
        "stats": {"total_predictions": len(predictions), "accuracy": round(correct / len(resolved) * 100, 1) if resolved else None, "correct": correct, "incorrect": len(resolved) - correct, "average_odds": round(sum(float(r["odds"]) for r in predictions) / len(predictions), 3) if predictions else None},
        "model": {"status": "NOT TRAINED", "version": "unavailable", "message": "No historical training dataset is configured. Predictions are disabled as live claims until a legitimate dataset and completed training run are available.", "performance": performance_rows[-1] if performance_rows else None},
        "integration": {
            "odds": {
                "status": "Live" if state["status"] == "CONNECTED" else ("Loading" if state["status"] == "LOADING" else ("Monthly quota reached" if state["status"] == "QUOTA_EXCEEDED" else "Not live")),
                "detail": state["message"],
                "last_updated": state["last_updated"],
                "provider": state["provider"],
                "odds_delay": state["odds_delay"],
                "provider_timestamp": state["provider_timestamp"],
                "fallback": state["fallback"],
                "sport_status": state["sport_status"],
            },
            "xbet": {"status": "NOT PLACED", "detail": "Odds only. Automatic bet placement remains disabled."},
            "whatsapp": {"status": "NOT CONFIGURED", "detail": "Add WhatsApp Cloud API values in environment settings"},
        },
        "provider": state["provider"],
        "provider_status": state["status"],
        "odds_verified": bool(state["verified"]),
        "live_connector_configured": state["live_connector_configured"],
        "odds_delay": state["odds_delay"],
        "last_updated": state["last_updated"],
        "provider_timestamp": state["provider_timestamp"],
        "timezone": state.get("timezone", os.getenv("SPORTS_TIMEZONE", "Africa/Douala")),
        "message": state["message"],
        "fallback": state["fallback"],
        "sport_status": state["sport_status"],
    }

@app.get("/api/events")
def events() -> dict[str, Any]:
    state = refresh_odds()
    return {
        "events": state["events"],
        "source": state["source"],
        "provider": state["provider"],
        "status": state["status"],
        "fallback": state["fallback"],
        "sport_status": state["sport_status"],
        "timestamp": now_iso(),
        "provider_timestamp": state["provider_timestamp"],
        "timezone": state.get("timezone", os.getenv("SPORTS_TIMEZONE", "Africa/Douala")),
    }

@app.get("/api/search/teams")
def search_teams(sport: str, q: str) -> dict[str, Any]:
    if sport.lower() not in {"football", "basketball"}:
        raise HTTPException(status_code=400, detail="Sport must be football or basketball")
    provider = sports_provider()
    if not provider.configured:
        raise HTTPException(status_code=503, detail="APISPORT_KEY is missing")
    if not hasattr(provider, "search_teams"):
        raise HTTPException(status_code=503, detail="Team search is unavailable")
    try:
        teams = provider.search_teams(sport.title(), q)
    except ApisportOnlineError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {"teams": teams, "timezone": os.getenv("SPORTS_TIMEZONE", "Africa/Douala")}

@app.get("/api/search/matches")
def search_matches(sport: str, team_id: str | None = None) -> dict[str, Any]:
    if sport.lower() not in {"football", "basketball"}:
        raise HTTPException(status_code=400, detail="Sport must be football or basketball")
    provider = sports_provider()
    if not provider.configured:
        raise HTTPException(status_code=503, detail="APISPORT_KEY is missing")
    try:
        matches = provider.matches_for_team(sport.title(), team_id) if team_id else [
            event for event in refresh_odds()["events"] if event["sport"].lower() == sport.lower()
        ]
    except ApisportOnlineError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {
        "matches": matches,
        "timezone": os.getenv("SPORTS_TIMEZONE", "Africa/Douala"),
    }

@app.get("/api/predictions/daily")
def get_daily_prediction(save: bool = False) -> dict[str, Any]:
    prediction = daily_prediction(load_settings())
    if not prediction:
        return {"prediction": None, "message": "No eligible selection meets the configured target, tolerance and minimum probability."}
    if save:
        save_prediction(prediction, "predictions/daily_predictions.csv")
    return {"prediction": prediction}

@app.get("/api/predictions/accumulator")
def get_accumulator(save: bool = False) -> dict[str, Any]:
    result = accumulator(load_settings())
    if not result:
        return {"accumulator": None, "message": "No accumulator meets the configured combined target with unique matches."}
    if save:
        for item in result["selections"]:
            save_prediction(item, "predictions/accumulator_predictions.csv")
    return {"accumulator": result}

@app.get("/api/settings")
def get_settings() -> dict[str, Any]:
    return load_settings()

@app.put("/api/settings")
def update_settings(payload: SettingsPayload) -> dict[str, Any]:
    value = payload.model_dump()
    value["accumulator_target_odds"] = max(3.50, min(6.75, value["accumulator_target_odds"]))
    append_csv("settings/user_preferences.csv", {"timestamp": now_iso(), **value, "supported_sports": ",".join(value["supported_sports"])})
    return {"settings": value, "saved_at": now_iso()}

@app.post("/api/betslip")
def create_betslip(payload: BetSlipPayload) -> dict[str, Any]:
    settings = load_settings()
    refresh_state = refresh_odds(force=True)
    provider_state.update(refresh_state)
    selected = daily_prediction(settings) if payload.mode == "daily" else accumulator(settings)
    if not selected:
        raise HTTPException(status_code=409, detail="No eligible selection is currently available.")
    if payload.mode == "daily":
        selections = [selected]
        total_odds = selected["odds"]
    else:
        selections = selected["selections"]
        total_odds = selected["combined_odds"]
    slip_id = f"slip-{uuid.uuid4().hex[:8]}"
    append_csv("history/betting_history.csv", {"timestamp": now_iso(), "slip_id": slip_id, "mode": payload.mode, "total_odds": total_odds, "status": "manual-review-required", "provider": provider_state["source"]})
    return {"slip_id": slip_id, "status": "manual-review-required", "placed": False, "message": "No bet was placed. Review the refreshed manual slip and confirm separately through an officially authorized betting flow.", "selections": selections, "total_odds": total_odds, "explicit_confirmation_received": payload.explicit_confirmation}


@app.post("/api/predictions/save")
def save_predictions(payload: SavePredictionsPayload) -> dict[str, Any]:
    settings = load_settings()
    selected = daily_prediction(settings) if payload.mode == "daily" else accumulator(settings)
    if not selected:
        return {
            "status": "PREDICTIONS_READY",
            "saved": False,
            "placed": False,
            "message": "No verified predictions were available to save.",
        }
    if payload.mode == "daily":
        save_prediction(selected, "predictions/daily_predictions.csv")
    else:
        for item in selected["selections"]:
            save_prediction(item, "predictions/accumulator_predictions.csv")
    return {
        "status": "PREDICTIONS_READY",
        "saved": True,
        "placed": False,
        "message": "Your predictions were saved. No bet was placed.",
    }


pending_bet_slips: dict[str, dict[str, Any]] = {}


def find_current_selection(state: dict[str, Any], match_id: str, market: str, selection: str) -> dict[str, Any] | None:
    for event in state["events"]:
        if event.get("id") != match_id:
            continue
        if event.get("status") != "scheduled":
            return None
        kickoff = parse_timestamp(event.get("kickoff"))
        if kickoff is not None and kickoff <= datetime.now(timezone.utc):
            return None
        for market_item in event.get("markets", []):
            if market_item.get("market") == market and str(market_item.get("selection")) == str(selection):
                return market_item
    return None


@app.post("/api/betslip/prepare")
def prepare_betslip(payload: PrepareBetSlipPayload) -> dict[str, Any]:
    state = refresh_odds(force=True)
    provider_state.update(state)
    if state["status"] != "CONNECTED":
        return {
            "slip_id": None,
            "status": "MATCH_UNAVAILABLE",
            "placed": False,
            "message": "Current odds could not be verified. No bet slip or prediction can be placed.",
            "selections": [],
            "total_odds": None,
        }

    settings = load_settings()
    selected = daily_prediction(settings) if payload.mode == "daily" else accumulator(settings)
    if not selected:
        return {
            "slip_id": None,
            "status": "MATCH_UNAVAILABLE",
            "placed": False,
            "message": "No eligible selection is currently available.",
            "selections": [],
            "total_odds": None,
        }

    selections = [selected] if payload.mode == "daily" else selected["selections"]
    total_odds = selections[0]["odds"] if payload.mode == "daily" else round(__import__("math").prod(float(item["odds"]) for item in selections), 3)
    slip_id = f"slip-{uuid.uuid4().hex[:8]}"
    placement_api = os.getenv("XBET_PLACEMENT_API_URL", "").strip()
    status = "BET_SLIP_READY" if placement_api else "MANUAL_SLIP_ONLY"
    pending_bet_slips[slip_id] = {
        "mode": payload.mode,
        "selections": selections,
        "total_odds": total_odds,
        "status": "AWAITING_FINAL_CONFIRMATION" if placement_api else status,
        "idempotency_key": f"bet-{uuid.uuid4().hex}",
        "result": None,
    }
    append_csv("history/betting_history.csv", {
        "timestamp": now_iso(),
        "slip_id": slip_id,
        "mode": payload.mode,
        "total_odds": total_odds,
        "status": status.lower(),
        "provider": provider_state.get("provider", "Unknown"),
    })
    return {
        "slip_id": slip_id,
        "status": status,
        "placed": False,
        "message": (
            "Automatic bet placement is unavailable. This is a manual bet slip. No bet was placed."
            if not placement_api
            else "I have refreshed the selections and odds. Do you explicitly confirm that you want to submit this bet?"
        ),
        "selections": selections,
        "total_odds": total_odds,
        "provider": provider_state.get("provider", "Unknown"),
        "feed": "Provider freshness is validated server-side",
        "official_1xbet_url": "https://1xbet.com/",
    }


@app.post("/api/betslip/confirm")
def confirm_betslip(payload: ConfirmBetSlipPayload) -> dict[str, Any]:
    pending = pending_bet_slips.get(payload.slip_id)
    if not pending:
        raise HTTPException(status_code=404, detail="Bet slip not found.")

    if pending["status"] in {"PLACED_SUCCESSFULLY", "PLACEMENT_FAILED", "CANCELLED"}:
        return pending["result"] or {
            "slip_id": payload.slip_id,
            "status": pending["status"],
            "placed": False,
            "message": "This slip has already been processed. No additional submission was sent.",
        }

    if not payload.explicit_confirmation:
        pending["status"] = "CANCELLED"
        pending["result"] = {
            "slip_id": payload.slip_id,
            "status": "CANCELLED",
            "placed": False,
            "message": "No bet was placed. Final confirmation was not explicitly received.",
        }
        return pending["result"]

    state = refresh_odds(force=True)
    provider_state.update(state)
    if state["status"] != "CONNECTED":
        pending["status"] = "MATCH_UNAVAILABLE"
        pending["result"] = {
            "slip_id": payload.slip_id,
            "status": "MATCH_UNAVAILABLE",
            "placed": False,
            "message": "Current odds could not be verified. No bet was placed.",
        }
        return pending["result"]

    for selection in pending["selections"]:
        current = find_current_selection(
            state,
            selection["match_id"],
            selection["market"],
            selection["selection"],
        )
        if current is None:
            pending["status"] = "MATCH_UNAVAILABLE"
            pending["result"] = {
                "slip_id": payload.slip_id,
                "status": "MATCH_UNAVAILABLE",
                "placed": False,
                "message": "A match or market is suspended, cancelled, missing or expired. No bet was placed.",
            }
            return pending["result"]
        if float(current["odds"]) != float(selection["odds"]):
            pending["status"] = "ODDS_CHANGED"
            pending["result"] = {
                "slip_id": payload.slip_id,
                "status": "ODDS_CHANGED",
                "placed": False,
                "message": "Odds changed after the slip was displayed. Review the refreshed odds before confirming again.",
            }
            return pending["result"]

    placement_api = os.getenv("XBET_PLACEMENT_API_URL", "").strip()
    if not placement_api:
        pending["status"] = "MANUAL_SLIP_ONLY"
        pending["result"] = {
            "slip_id": payload.slip_id,
            "status": "MANUAL_SLIP_ONLY",
            "placed": False,
            "message": "Automatic bet placement is unavailable. This is a manual bet slip. No bet was placed.",
            "official_1xbet_url": "https://1xbet.com/",
        }
        return pending["result"]

    api_key = os.getenv("XBET_PLACEMENT_API_KEY", "").strip()
    if not api_key:
        pending["status"] = "PLACEMENT_FAILED"
        pending["result"] = {
            "slip_id": payload.slip_id,
            "status": "PLACEMENT_FAILED",
            "placed": False,
            "message": "Authorized placement credentials are unavailable. No bet was placed.",
        }
        return pending["result"]

    pending["status"] = "SUBMITTING"
    headers = {"X-Api-Key": api_key, "Idempotency-Key": pending["idempotency_key"], "Content-Type": "application/json"}
    body = {"selections": pending["selections"], "total_odds": pending["total_odds"]}
    try:
        response = httpx.post(
            placement_api,
            headers=headers,
            json=body,
            timeout=float(os.getenv("SPORTS_API_TIMEOUT_SECONDS", "10")),
        )
        response_payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        pending["status"] = "PLACEMENT_FAILED"
        pending["result"] = {
            "slip_id": payload.slip_id,
            "status": "PLACEMENT_FAILED",
            "placed": False,
            "message": "The authorized placement API could not be reached. No confirmed bet placement.",
        }
        return pending["result"]

    if not isinstance(response_payload, dict):
        response_payload = {}
    confirmed = response.status_code in {200, 201, 202} and (
        response_payload.get("placed") is True
        or response_payload.get("status") in {"placed", "success", "confirmed"}
    )
    if confirmed:
        pending["status"] = "PLACED_SUCCESSFULLY"
        pending["result"] = {
            "slip_id": payload.slip_id,
            "status": "PLACED_SUCCESSFULLY",
            "placed": True,
            "message": "The authorized API confirmed the bet placement.",
            "api_result": response_payload,
        }
    else:
        pending["status"] = "PLACEMENT_FAILED"
        pending["result"] = {
            "slip_id": payload.slip_id,
            "status": "PLACEMENT_FAILED",
            "placed": False,
            "message": "The authorized API did not confirm a successful transaction.",
            "api_result": response_payload,
        }
    return pending["result"]

@app.get("/api/export/{file_key}")
def export_csv(file_key: str) -> FileResponse:
    allowed = {"daily": "predictions/daily_predictions.csv", "accumulator": "predictions/accumulator_predictions.csv", "odds": "history/odds_history.csv", "history": "history/betting_history.csv", "performance": "analytics/model_performance.csv", "settings": "settings/user_preferences.csv"}
    relative = allowed.get(file_key)
    if not relative:
        raise HTTPException(status_code=404, detail="Unknown export")
    ensure_storage()
    return FileResponse(DATA / relative, media_type="text/csv", filename=Path(relative).name)

@app.post("/api/model/retrain")
def retrain_model() -> dict[str, Any]:
    return {"status": "not-started", "message": "Training was not started because no legitimate historical dataset is configured. Add a source and run the training pipeline before making model claims."}

app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")
