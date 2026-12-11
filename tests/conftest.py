# tests/conftest.py
import pytest

from backend import db


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    path = tmp_path / "data" / "history.db"
    monkeypatch.setattr(db, "DB_PATH", path)
    return path
