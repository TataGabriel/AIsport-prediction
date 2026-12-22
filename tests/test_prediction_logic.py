from pathlib import Path

from backend import main


def test_disconnected_provider_does_not_generate_predictions(monkeypatch):
    monkeypatch.setenv("SPORTS_API_KEY", "")
    monkeypatch.setenv("APISPORT_KEY", "")
    assert main.eligible_markets() == []
    assert main.daily_prediction(main.DEFAULT_SETTINGS) is None


def test_csv_storage_creates_all_required_files(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DATA", tmp_path / "data")
    main.ensure_storage()
    for relative in main.CSV_SCHEMAS:
        assert (main.DATA / relative).exists()
