"""Verifiche di avvio e dei principali vincoli SQLite."""

from datetime import datetime

import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

from museodigitale import create_app
from museodigitale.modelli import Amministratore, Prenotazione, Sessione, Visita, db


def test_inizializzazione_ripetibile(tmp_path):
    percorso = tmp_path / "istanza" / "museo.sqlite3"
    app = create_app({"DATABASE_PATH": percorso, "SECRET_KEY": "chiave-riservata-ai-test"})
    runner = app.test_cli_runner()

    assert runner.invoke(args=["init-db"]).exit_code == 0
    assert runner.invoke(args=["init-db"]).exit_code == 0
    assert percorso.is_file()
    with app.app_context():
        assert set(inspect(db.engine).get_table_names()) == {
            "amministratori", "feedback", "guide", "mostre_temporanee", "orari_museo", "prenotazioni",
            "programmazioni", "richieste_informazioni", "righe_tariffarie", "sessioni", "visite", "voci_listino"
        }
        db.engine.dispose()


def test_pagina_iniziale(client):
    risposta = client.get("/")
    assert risposta.status_code == 200
    assert "MuseoDigitale" in risposta.text


@pytest.mark.parametrize("capienza", [0, -1, 1.5])
def test_capienza_non_valida(app, capienza):
    with app.app_context():
        db.session.add(Sessione(
            visita=Visita(titolo="Sala A", descrizione="Percorso"), inizio_utc=datetime(2030, 3, 10),
            capienza=capienza,
        ))
        with pytest.raises(IntegrityError, match="capienza_positiva"):
            db.session.commit()
        db.session.rollback()


def _prenotazione(visita_id, posti=1):
    return Prenotazione(
        sessione_id=visita_id, nome="Ada", email="ada@example.org", posti=posti,
        codice_hash="a" * 64, creata_il=datetime(2030, 3, 1),
    )


def test_chiave_esterna_su_connessioni_distinte(app):
    with app.app_context():
        with db.engine.connect() as prima, db.engine.connect() as seconda:
            for connessione in (prima, seconda):
                assert connessione.exec_driver_sql("PRAGMA foreign_keys").scalar_one() == 1
        db.session.add(_prenotazione(visita_id=99))
        with pytest.raises(IntegrityError, match="FOREIGN KEY"):
            db.session.commit()
        db.session.rollback()


def test_posti_e_codice_vincolati(app):
    with app.app_context():
        visita = Sessione(
            visita=Visita(titolo="Sala A", descrizione="Percorso"), inizio_utc=datetime(2030, 3, 10),
            capienza=3,
        )
        db.session.add(visita)
        db.session.commit()
        visita_id = visita.id
        db.session.add(_prenotazione(visita_id, posti=0))
        with pytest.raises(IntegrityError, match="posti_positivi"):
            db.session.commit()
        db.session.rollback()
        db.session.add(_prenotazione(visita_id))
        db.session.commit()
        db.session.add(_prenotazione(visita_id))
        with pytest.raises(IntegrityError, match="prenotazioni.codice_hash"):
            db.session.commit()
        db.session.rollback()
        db.session.delete(visita)
        with pytest.raises(IntegrityError, match="FOREIGN KEY"):
            db.session.commit()
        db.session.rollback()


def test_username_univoco(app):
    with app.app_context():
        db.session.add_all([
            Amministratore(username="admin", password_hash="hash-a"),
            Amministratore(username="admin", password_hash="hash-b"),
        ])
        with pytest.raises(IntegrityError, match="amministratori.username"):
            db.session.commit()
        db.session.rollback()
