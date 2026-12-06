import pytest

from src import analyzer, database


@pytest.fixture
def test_db(monkeypatch, tmp_path):
    db_path = tmp_path / "checks.db"

    monkeypatch.setattr(database, "DATABASE_URL", None)
    monkeypatch.setattr(database, "DB_PATH", db_path)
    monkeypatch.setattr(analyzer, "DATABASE_URL", None)

    database.init_db()
    return db_path


@pytest.fixture
def client(test_db):
    from src.app import app

    with app.test_client() as client:
        yield client