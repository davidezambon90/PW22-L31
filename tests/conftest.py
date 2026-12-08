"""Configurazione di test con un file SQLite isolato per ogni prova."""

import pytest

from museodigitale import create_app
from museodigitale.modelli import OrarioMuseo, db
from museodigitale.tariffe import inizializza_listino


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
        inizializza_listino(db.session.connection())
        # I test preesistenti isolano capienze, date e guide dagli orari di apertura.
        db.session.add_all(OrarioMuseo(giorno=g, apertura="00:00", chiusura="23:59") for g in range(1, 8))
        db.session.commit()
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

    from museodigitale.modelli import Sessione, Visita

    def salva(*, capienza=3, scarto_giorni=1, titolo="Sala A"):
        with app.app_context():
            visita = Visita(titolo=titolo, descrizione="Percorso nel museo")
            sessione = Sessione(
                visita=visita,
                inizio_utc=ora_fissa + timedelta(days=scarto_giorni),
                capienza=capienza,
            )
            db.session.add(sessione)
            db.session.commit()
            return sessione.id

    return salva


@pytest.fixture
def dati_prenotazione():
    def prepara(visita_id, **modifiche):
        dati = {"visita_id": visita_id, "nome": "Ada", "email": "Ada@example.org", "posti": 1}
        dati.update(modifiche)
        return dati

    return prepara


@pytest.fixture
def password_admin():
    return "password-prototipo-di-test"


@pytest.fixture
def account_admin(app, password_admin):
    runner = app.test_cli_runner()
    risposta = runner.invoke(args=["crea-admin", " Admin "], input=f"{password_admin}\n{password_admin}\n")
    assert risposta.exit_code == 0, risposta.output
    return {"username": "ADMIN", "password": password_admin}


@pytest.fixture
def admin_client(client, account_admin):
    csrf = client.get("/api/admin/sessione").json["csrf"]
    risposta = client.post("/api/admin/login", json=account_admin, headers={"X-CSRF-Token": csrf})
    assert risposta.status_code == 200
    return client, {"X-CSRF-Token": risposta.json["csrf"]}
