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


@pytest.fixture
def ora_fissa(monkeypatch):
    from datetime import datetime

    from museodigitale import servizi

    istante = datetime(2035, 6, 1, 10)
    monkeypatch.setattr(servizi, "ora_utc", lambda: istante)
    return istante


@pytest.fixture
def crea_visita(app, ora_fissa):
    from datetime import timedelta

    from museodigitale.modelli import Visita

    def salva(*, capienza=3, scarto_giorni=1, titolo="Sala A"):
        with app.app_context():
            visita = Visita(
                titolo=titolo,
                descrizione="Percorso nel museo",
                inizio_utc=ora_fissa + timedelta(days=scarto_giorni),
                capienza=capienza,
            )
            db.session.add(visita)
            db.session.commit()
            return visita.id

    return salva


@pytest.fixture
def dati_prenotazione():
    def prepara(visita_id, **modifiche):
        dati = {"visita_id": visita_id, "nome": "Ada", "email": "Ada@example.org", "posti": 1}
        dati.update(modifiche)
        return dati

    return prepara
