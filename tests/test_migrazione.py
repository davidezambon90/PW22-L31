"""Migrazione di una copia SQLite con lo schema precedente e prenotazioni reali di test."""

import hashlib
import sqlite3
from contextlib import closing

from sqlalchemy import select

from museodigitale import create_app
from museodigitale.modelli import Amministratore, Prenotazione, Sessione, Visita, db

CODICE = "a" * 22


def crea_legacy(percorso, *, inconsistente=False):
    """Riproduce colonne, indici e vincoli rilevanti dell'ultima versione precedente."""
    with closing(sqlite3.connect(percorso)) as connessione, connessione:
        connessione.executescript("""
            CREATE TABLE visite (
                id INTEGER PRIMARY KEY, titolo VARCHAR(120) NOT NULL,
                descrizione VARCHAR(2000) NOT NULL, inizio_utc DATETIME NOT NULL,
                capienza INTEGER NOT NULL CHECK(typeof(capienza) = 'integer' AND capienza > 0)
            );
            CREATE INDEX ix_visite_inizio_utc ON visite(inizio_utc);
            CREATE TABLE prenotazioni (
                id INTEGER PRIMARY KEY, visita_id INTEGER NOT NULL REFERENCES visite(id) ON DELETE RESTRICT,
                nome VARCHAR(120) NOT NULL, email VARCHAR(254) NOT NULL,
                posti INTEGER NOT NULL CHECK(typeof(posti) = 'integer' AND posti > 0),
                codice_hash VARCHAR(64) NOT NULL UNIQUE, creata_il DATETIME NOT NULL,
                annullata_il DATETIME
            );
            CREATE INDEX ix_prenotazioni_visita_annullamento ON prenotazioni(visita_id, annullata_il);
            CREATE TABLE amministratori (
                id INTEGER PRIMARY KEY, username VARCHAR(80) NOT NULL UNIQUE,
                password_hash VARCHAR(255) NOT NULL
            );
            INSERT INTO visite VALUES (21, 'Rotte', 'Carte nautiche', '2099-12-20 09:00:00.000000', 8);
            INSERT INTO amministratori VALUES (9, 'titolare', 'hash-preesistente');
        """)
        annullata = "2026-12-01 10:00:00.000000"
        attiva = (80, 999 if inconsistente else 21, "Ada", "ada@example.org", 3,
                  hashlib.sha256(CODICE.encode()).hexdigest(), annullata, None)
        storica = (81, 21, "Bruno", "bruno@example.org", 2, "f" * 64, annullata, annullata)
        connessione.executemany("INSERT INTO prenotazioni VALUES (?, ?, ?, ?, ?, ?, ?, ?)", [attiva, storica])


def test_migrazione_con_backup_id_e_codici(tmp_path):
    percorso = tmp_path / "museo.sqlite3"
    crea_legacy(percorso)
    app = create_app({"DATABASE_PATH": percorso, "SECRET_KEY": "chiave-riservata-ai-test"})
    runner = app.test_cli_runner()

    assert "migrate-db" in runner.invoke(args=["init-db"]).output
    risposta = runner.invoke(args=["migrate-db"])
    assert risposta.exit_code == 0, (risposta.output, risposta.exception)
    backup, = tmp_path.glob("museo.backup-*.sqlite3")
    with closing(sqlite3.connect(backup)) as connessione:
        assert connessione.execute("SELECT visita_id FROM prenotazioni ORDER BY id").fetchall() == [(21,), (21,)]
    assert "già aggiornato" in runner.invoke(args=["migrate-db"]).output
    assert len(list(tmp_path.glob("museo.backup-*.sqlite3"))) == 1

    with app.app_context():
        visita = db.session.get(Visita, 21)
        sessione = db.session.get(Sessione, 21)
        assert sessione.visita_id == visita.id and sessione.capienza == 8
        attiva, annullata = db.session.scalars(select(Prenotazione).order_by(Prenotazione.id)).all()
        assert (attiva.id, attiva.sessione_id, attiva.posti, attiva.annullata_il) == (80, 21, 3, None)
        assert annullata.id == 81 and annullata.annullata_il is not None
        assert db.session.get(Amministratore, 9).password_hash == "hash-preesistente"
    client = app.test_client()
    assert client.get("/api/visite").json[0]["disponibilita"] == 5
    assert client.post("/api/prenotazioni/annullamento", json={"codice": CODICE, "email": "ada@example.org"}).status_code == 200
    assert client.get("/api/visite").json[0]["disponibilita"] == 8


def test_migrazione_incoerente_annulla_le_modifiche(tmp_path):
    percorso = tmp_path / "museo.sqlite3"
    crea_legacy(percorso, inconsistente=True)
    app = create_app({"DATABASE_PATH": percorso, "SECRET_KEY": "chiave-riservata-ai-test"})
    risposta = app.test_cli_runner().invoke(args=["migrate-db"])
    assert risposta.exit_code != 0
    assert "database precedente è conservato" in risposta.output
    assert len(list(tmp_path.glob("museo.backup-*.sqlite3"))) == 1
    with closing(sqlite3.connect(percorso)) as connessione:
        assert connessione.execute("SELECT COUNT(*) FROM prenotazioni").fetchone()[0] == 2
        assert not connessione.execute("SELECT name FROM sqlite_master WHERE name='sessioni'").fetchall()


def test_migrazione_schema_sessioni_preserva_programmazione_e_importi_ignoti(tmp_path):
    from pathlib import Path

    percorso = tmp_path / "versione_precedente.sqlite3"
    schema = Path(__file__).with_name("dati") / "schema_1d74686.sql"
    hash_codice = hashlib.sha256(CODICE.encode()).hexdigest()
    with closing(sqlite3.connect(percorso)) as connessione, connessione:
        connessione.executescript(schema.read_text())
        connessione.execute("INSERT INTO visite VALUES (21, 'Rotte', 'Carte', 'Cartografia', 80, 31, NULL)")
        connessione.execute("""
            INSERT INTO programmazioni
            VALUES (25, 21, '2099-12-20', '2099-12-20', 'singola', '[]', NULL, '["10:00"]', 31)
        """)
        connessione.execute("INSERT INTO sessioni VALUES (41, 21, 25, '2099-12-20 09:00:00.000000', 31)")
        connessione.execute("INSERT INTO amministratori VALUES (9, 'titolare', 'hash-preesistente')")
        for identificativo, stato, digest in [(11, None, hash_codice), (12, "2035-06-01 11:00:00", "f" * 64)]:
            connessione.execute("INSERT INTO prenotazioni VALUES (?, 41, 'Ada', 'ada@example.org', 2, ?, '2035-06-01 10:00:00', ?)",
                                (identificativo, digest, stato))

    app = create_app({"DATABASE_PATH": percorso, "SECRET_KEY": "chiave-riservata-ai-test"})
    runner = app.test_cli_runner()
    assert "migrate-db" in runner.invoke(args=["init-db"]).output
    esito = runner.invoke(args=["migrate-db"])
    assert esito.exit_code == 0, (esito.output, esito.exception)
    assert "già aggiornato" in runner.invoke(args=["migrate-db"]).output
    with app.app_context():
        sessione = db.session.get(Sessione, 41)
        assert sessione.programmazione_id == 25 and sessione.ereditata
        assert sessione.capienza == 31 and sessione.durata_minuti == 80
        assert db.session.get(Amministratore, 9).password_hash == "hash-preesistente"
        attiva, cancellata = db.session.scalars(select(Prenotazione).order_by(Prenotazione.id)).all()
        assert attiva.codice_hash == hash_codice and attiva.annullata_il is None
        assert cancellata.annullata_il is not None
        assert all(p.formula == "storica" and p.audioguide == 0 and p.totale_cent is None for p in (attiva, cancellata))
    copia, = tmp_path.glob("versione_precedente.backup-*.sqlite3")
    with closing(sqlite3.connect(copia)) as connessione:
        assert len(connessione.execute("SELECT id FROM prenotazioni").fetchall()) == 2
        assert "formula" not in {riga[1] for riga in connessione.execute("PRAGMA table_info(prenotazioni)")}
    client = app.test_client()
    assert client.get("/api/esperienze/21/date").json == []
    assert client.post("/api/prenotazioni/annullamento", json={"codice": CODICE, "email": "ada@example.org"}).status_code == 200


def test_migrazione_servizi_preserva_le_tabelle_e_i_codici(tmp_path):
    from pathlib import Path

    percorso = tmp_path / "servizi.sqlite3"
    schema = Path(__file__).with_name("dati") / "schema_417d5c0.sql"
    with closing(sqlite3.connect(percorso)) as connessione, connessione:
        connessione.executescript(schema.read_text())
        connessione.execute("""
            INSERT INTO visite (id,titolo,descrizione,categoria,durata_minuti,capienza_predefinita,modalita)
            VALUES (5,'Collezione','Carte','Storia',75,40,'autonoma')
        """)
        connessione.execute("""
            INSERT INTO programmazioni
            (id,visita_id,data_iniziale,data_finale,frequenza,giorni_settimana,fasce_orarie,capienza,durata_minuti)
            VALUES (4,5,'2099-12-20','2099-12-20','singola','[]','["10:00"]',40,75)
        """)
        connessione.execute("""
            INSERT INTO sessioni (id,visita_id,programmazione_id,inizio_utc,capienza,durata_minuti)
            VALUES (6,5,4,'2099-12-20 09:00:00.000000',40,75)
        """)
        connessione.execute("INSERT INTO amministratori VALUES (9, 'titolare', 'hash-preesistente')")
        connessione.execute("""
            INSERT INTO prenotazioni
            (id,sessione_id,nome,email,posti,codice_hash,creata_il,formula,audioguide,prezzo_persona_cent,
             prezzo_audioguida_cent,totale_cent)
            VALUES (2,6,'Ada','ada@example.org',1,?,'2026-12-01 10:00','museo_autonomo',1,1200,200,1400)
        """, (hashlib.sha256(CODICE.encode()).hexdigest(),))
        tabelle = ["amministratori", "visite", "sessioni", "prenotazioni", "programmazioni"]
        contenuti = [connessione.execute(f"SELECT {'id, username, password_hash' if tabella == 'amministratori' else '*'} FROM {tabella}").fetchall() for tabella in tabelle]
    app = create_app({"DATABASE_PATH": percorso, "SECRET_KEY": "chiave-riservata-ai-test"})
    runner = app.test_cli_runner()
    assert "migrate-db" in runner.invoke(args=["init-db"]).output
    esito = runner.invoke(args=["migrate-db"])
    assert esito.exit_code == 0, (esito.output, esito.exception)
    assert "già aggiornato" in runner.invoke(args=["migrate-db"]).output
    backup, = tmp_path.glob("servizi.backup-*.sqlite3")
    for database in [percorso, backup]:
        with closing(sqlite3.connect(database)) as connessione:
            assert [connessione.execute(f"SELECT {'id, username, password_hash' if tabella == 'amministratori' else '*'} FROM {tabella}").fetchall() for tabella in tabelle] == contenuti
    client = app.test_client()
    assert client.get("/api/orari").json[0]["aperto"] is False
    assert client.post("/api/prenotazioni/annullamento", json={"codice": CODICE, "email": "ada@example.org"}).status_code == 200


def test_migrazione_biglietteria_preserva_righe_e_backup(app, admin_client, crea_visita, ora_fissa):
    client, _ = admin_client
    sessione_id = crea_visita()
    with app.app_context():
        originale = Prenotazione(
            sessione_id=sessione_id, nome="Ada", email="ada@example.org", posti=1,
            formula="museo_autonomo", totale_cent=1350, prezzo_persona_cent=1350,
            codice_hash=hashlib.sha256(CODICE.encode()).hexdigest(), creata_il=ora_fissa,
        )
        db.session.add(originale)
        db.session.commit()
        percorso = app.config["DATABASE_PATH"]

    # Lo schema cdca7e5 precede sia le righe storiche sia il listino modificabile.
    with closing(sqlite3.connect(percorso)) as copia, copia:
        copia.execute("DROP TABLE righe_tariffarie")
        copia.execute("DROP TABLE voci_listino")
        tabelle = ["amministratori", "orari_museo", "richieste_informazioni", "visite", "sessioni", "prenotazioni"]
        prima = {tabella: copia.execute(f"SELECT * FROM {tabella}").fetchall() for tabella in tabelle}

    runner = app.test_cli_runner()
    assert "migrate-db" in runner.invoke(args=["init-db"]).output
    esito = runner.invoke(args=["migrate-db"])
    assert esito.exit_code == 0, (esito.output, esito.exception)
    assert "già aggiornato" in runner.invoke(args=["migrate-db"]).output
    backup, = percorso.parent.glob("test.backup-*.sqlite3")
    for database in [percorso, backup]:
        with closing(sqlite3.connect(database)) as copia:
            assert {t: copia.execute(f"SELECT * FROM {t}").fetchall() for t in tabelle} == prima
    risultato = client.get("/api/admin/prenotazioni").json["elementi"][0]
    assert risultato["tariffe_legacy"] and risultato["dettaglio_tariffe"] == []
    assert risultato["totale_cent"] == risultato["prezzo_persona_cent"] == 1350
    assert client.post("/api/prenotazioni/annullamento", json={"codice": CODICE, "email": "ada@example.org"}).status_code == 200
