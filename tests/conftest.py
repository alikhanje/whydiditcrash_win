# tests/conftest.py
import pytest

from backend import db, gemini, key_store, metrics


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    path = tmp_path / "data" / "history.db"
    monkeypatch.setattr(db, "DB_PATH", path)
    monkeypatch.setattr(metrics, "METRICS_PATH", path.with_name("metrics.db"))
    monkeypatch.setattr(key_store, "KEY_PATH", path.with_name("gemini.key"))
    monkeypatch.setattr(gemini, "API_URL", "http://127.0.0.1:1")
    return path
