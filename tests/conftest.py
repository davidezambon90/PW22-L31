"""Configurazione di test con un file SQLite isolato per ogni prova."""

import pytest

from museodigitale import create_app
from museodigitale.modelli import db


@pytest.fixture
def app(tmp_path):
    app = create_app(
        {
            "TESTING": True,
            "DATABASE_PATH": tmp_path / "test.sqlite3",
            "SECRET_KEY": "chiave-riservata-ai-test",
        }
    )
    with app.app_context():
        db.create_all()
    yield app
    with app.app_context():
        db.engine.dispose()


@pytest.fixture
def client(app):
    return app.test_client()
