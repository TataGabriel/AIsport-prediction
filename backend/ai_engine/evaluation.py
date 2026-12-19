from dataclasses import dataclass
from pathlib import Path


@dataclass
class ModelReadiness:
    status: str
    message: str


def assess_readiness(dataset_path: str | Path) -> ModelReadiness:
    path = Path(dataset_path)
    if not path.exists() or path.stat().st_size == 0:
        return ModelReadiness("NOT TRAINED", "No legitimate historical dataset is configured; no model performance claim is available.")
    return ModelReadiness("READY FOR TRAINING", "Dataset detected. Run validation, calibration and holdout evaluation before production predictions.")
