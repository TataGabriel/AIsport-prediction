from .evaluation import ModelReadiness


def readiness(dataset_path: str = "data/basketball_history.csv") -> ModelReadiness:
    return __import__("backend.ai_engine.evaluation", fromlist=["assess_readiness"]).assess_readiness(dataset_path)
