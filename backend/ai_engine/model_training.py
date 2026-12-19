from pathlib import Path


def training_plan(sport: str, dataset: str | Path) -> dict[str, str]:
    path = Path(dataset)
    if not path.exists():
        return {"sport": sport, "status": "blocked", "reason": "Historical dataset is missing; no model will be trained or claimed."}
    return {"sport": sport, "status": "ready", "reason": "Run cleaning, cross-validation, calibration and holdout evaluation before saving a Joblib model."}
