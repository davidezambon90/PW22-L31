"""Regole del questionario, indicatori, permessi e persistenza SQLite."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta
from threading import Barrier

import pytest
from sqlalchemy import event, select
from sqlalchemy.exc import IntegrityError

from museodigitale import servizi
from museodigitale.modelli import CAMPI_PUNTEGGIO, Feedback, Guida, Prenotazione, Sessione, Visita, db

from test_ruoli import accedi, crea

VERIFICA = "/api/feedback/verifica"
INVIO = "/api/feedback"
ADMIN = "/api/admin/feedback"
PUNTEGGI = dict.fromkeys(CAMPI_PUNTEGGIO, 4)


@pytest.fixture
def ordine(app, ora_fissa):
    """Prepara ordini storici senza modificare le regole pubbliche di prenotazione."""
    def salva(*, fine=None, fine_mostra=None, annullato=False):
        with app.app_context():
            numero = (db.session.scalar(select(db.func.max(Prenotazione.id))) or 0) + 1
            codice = f"{numero:022d}"
            fine = fine if fine is not None else ora_fissa - timedelta(days=1)
            sessione = Sessione(visita=Visita(titolo="Atlanti", descrizione="Collezione"),
                               inizio_utc=fine - timedelta(hours=1), durata_minuti=60, capienza=20)
            db.session.add(sessione)
            mostra = None
            if fine_mostra is not None:
                mostra = Sessione(visita=Visita(titolo="Cartografia", descrizione="Esposizione", modalita="mostra"),
                                 inizio_utc=fine_mostra - timedelta(minutes=45), durata_minuti=45, capienza=20)
                db.session.add(mostra)
            db.session.flush()
            acquisto = Prenotazione(
                sessione_id=sessione.id, sessione_mostra_id=mostra.id if mostra else None,
                formula="autonomo_mostra" if mostra else "storica",
                nome="Nome riservato", email="referente@example.org", codice_hash=servizi.hash_codice(codice), posti=3,
                creata_il=sessione.inizio_utc - timedelta(days=2),
                annullata_il=sessione.inizio_utc - timedelta(days=1) if annullato else None,
            )
            db.session.add(acquisto)
            db.session.flush()
            risultato = acquisto.id, {"codice": codice, "email": acquisto.email}, sessione.visita_id, mostra.visita_id if mostra else None
            db.session.commit()
            return risultato
    return salva


def test_identificazione_e_invio(client, app, ordine):
    identificativo, accesso, *_ = ordine()
    esito = client.post(VERIFICA, json={**accesso, "email": " Referente@EXAMPLE.org "})
    assert esito.status_code == 200 and esito.headers["Cache-Control"] == "no-store"
    assert esito.json == {"esperienze": ["Atlanti"], "formula": "Prenotazione storica", "data_visita": "2035-05-31"}
    assert client.post(INVIO, json={**accesso, **PUNTEGGI, "prenotazione_id": 999}).status_code == 201
    with app.app_context():
        feedback = db.session.scalar(select(Feedback))
        assert feedback.prenotazione_id == identificativo and feedback.note is None
        assert {campo: getattr(feedback, campo) for campo in CAMPI_PUNTEGGIO} == PUNTEGGI
    for percorso in (VERIFICA, INVIO):
        duplicato = client.post(percorso, json={**accesso, **PUNTEGGI})
        assert duplicato.status_code == 409 and duplicato.headers["Cache-Control"] == "no-store"
        assert duplicato.json["errore"]["codice"] == "feedback_gia_inviato"


def test_credenziali_errate_generiche(client, ordine):
    _, accesso, *_ = ordine()
    errate = [
        {**accesso, "email": "altro@example.org"},
        {**accesso, "codice": "B" * 22},
        {"email": "nessuno@example.org", "codice": "a" * 22},
        {**accesso, "codice": "corto"},
    ]
    errori = [client.post(percorso, json={**PUNTEGGI, **dati})
              for percorso in (VERIFICA, INVIO) for dati in errate]
    assert all(esito.status_code == 404 for esito in errori)
    assert all(esito.json == errori[0].json for esito in errori)


@pytest.mark.parametrize("minuti,mostra,annullato,codice", [
    (120, None, False, "attivita_non_concluse"),
    (10, None, False, "attivita_non_concluse"),
    (-60, 1, False, "attivita_non_concluse"),
    (-60, None, True, "prenotazione_annullata"),
])
def test_idoneita_per_entrambi_gli_endpoint(client, ordine, ora_fissa, minuti, mostra, annullato, codice):
    _, accesso, *_ = ordine(
        fine=ora_fissa + timedelta(minutes=minuti), annullato=annullato,
        fine_mostra=ora_fissa + timedelta(minutes=mostra) if mostra is not None else None,
    )
    for percorso in (VERIFICA, INVIO):
        esito = client.post(percorso, json={**accesso, **PUNTEGGI})
        assert esito.status_code == 409 and esito.json["errore"]["codice"] == codice


def test_combinata_al_termine_del_secondo_accesso(client, ordine, ora_fissa):
    _, accesso, *_ = ordine(fine_mostra=ora_fissa)
    riepilogo = client.post(VERIFICA, json=accesso)
    assert riepilogo.json["esperienze"] == ["Atlanti", "Cartografia"]
    assert riepilogo.json["data_visita"] == "2035-06-01"
    assert client.post(INVIO, json={**accesso, **PUNTEGGI}).status_code == 201


@pytest.mark.parametrize("valore", [None, 0, 6, 2.5, 3.0, "4", True])
def test_punteggi_non_validi(client, ordine, valore):
    _, accesso, *_ = ordine()
    risposte = {**accesso, **PUNTEGGI}
    if valore is None:
        del risposte["punteggio_orari"]
    else:
        risposte["punteggio_orari"] = valore
    esito = client.post(INVIO, json=risposte)
    assert esito.status_code == 400 and esito.json["errore"]["codice"] == "punteggi_non_validi"


def test_limite_osservazioni(client, app, ordine):
    _, accesso, *_ = ordine()
    dati = {**accesso, **PUNTEGGI}
    for nota in ("à" * 1001, 42):
        esito = client.post(INVIO, json={**dati, "note": nota})
        assert esito.status_code == 400 and esito.json["errore"]["codice"] == "note_non_valide"
    assert client.post(INVIO, json={**dati, "note": "à" * 1000}).status_code == 201
    with app.app_context():
        assert db.session.scalar(select(Feedback.note)) == "à" * 1000


def test_invio_concorrente(app, ordine):
    _, accesso, *_ = ordine()
    partenza = Barrier(2)
    connessioni = set()

    def osserva(connessione, _cursore, istruzione, *_):
        if istruzione == "BEGIN IMMEDIATE":
            connessioni.add(id(connessione.connection.driver_connection))
            partenza.wait(timeout=5)

    def invia(_):
        with app.test_client() as client:
            return client.post(INVIO, json={**accesso, **PUNTEGGI})

    with app.app_context():
        motore = db.engine
    event.listen(motore, "before_cursor_execute", osserva)
    try:
        with ThreadPoolExecutor(max_workers=2) as esecutore:
            esiti = list(esecutore.map(invia, range(2)))
    finally:
        event.remove(motore, "before_cursor_execute", osserva)
    assert len(connessioni) == 2
    assert sorted(esito.status_code for esito in esiti) == [201, 409]
    with app.app_context():
        assert db.session.scalar(select(db.func.count(Feedback.id))) == 1


@pytest.mark.parametrize("modifiche", [
    {"punteggio_accoglienza": 0}, {"punteggio_orari": 3.5}, {"note": "a" * 1001}, {"prenotazione_id": 999},
])
def test_vincoli_sqlite(app, ordine, ora_fissa, modifiche):
    identificativo, *_ = ordine()
    with app.app_context(), pytest.raises(IntegrityError):
        db.session.add(Feedback(**{**PUNTEGGI, "prenotazione_id": identificativo, "creato_il": ora_fissa, **modifiche}))
        db.session.commit()


def test_vincolo_unico_sqlite(client, app, ordine, ora_fissa):
    identificativo, accesso, *_ = ordine()
    assert client.post(INVIO, json={**accesso, **PUNTEGGI}).status_code == 201
    with app.app_context(), pytest.raises(IntegrityError):
        db.session.add(Feedback(prenotazione_id=identificativo, creato_il=ora_fissa, **PUNTEGGI))
        db.session.commit()


def test_indicatori_filtri_e_coorte(admin_client, ordine, ora_fissa, monkeypatch):
    client, _ = admin_client
    # In UTC è ancora il 25 maggio, a Roma l'ultimo accesso finisce il 26.
    _, accesso, museo, mostra = ordine(fine=datetime(2035, 5, 25, 20), fine_mostra=datetime(2035, 5, 25, 22, 30))
    assert client.post(INVIO, json={**accesso, **PUNTEGGI, "punteggio_complessivo": 5, "note": "Nota sintetica"}).status_code == 201
    _, accesso, *_ = ordine()
    monkeypatch.setattr(servizi, "ora_utc", lambda: ora_fissa + timedelta(minutes=10))
    assert client.post(INVIO, json={**accesso, **PUNTEGGI, "punteggio_complessivo": 2}).status_code == 201
    ordine(fine=ora_fissa - timedelta(days=3))
    ordine(fine=ora_fissa - timedelta(days=2), annullato=True)
    ordine(fine=ora_fissa + timedelta(hours=2))
    ordine(fine=ora_fissa - timedelta(days=45))
    tutti = client.get(ADMIN).json
    assert tutti["indicatori"] == {
        "feedback_ricevuti": 2, "soddisfazione_media": 3.5, "percentuale_positive": 50.0,
        "prenotazioni_idonee": 3, "prenotazioni_con_feedback": 2, "tasso_risposta": 66.67,
    }
    assert tutti["medie"]["punteggio_prenotazione"] == 4
    assert tutti["medie"]["punteggio_complessivo"] == 3.5
    assert tutti["distribuzione"] == {"1": 0, "2": 1, "3": 0, "4": 0, "5": 1}
    elenco = tutti["elenco"]["elementi"]
    assert [riga["note"] for riga in elenco] == [None, "Nota sintetica"]
    assert set(elenco[1]) == {"data_visita", "creato_il", "formula", "esperienze", "punteggi", "note"}
    assert elenco[1]["data_visita"] == "2035-05-26"
    assert client.get(ADMIN, query_string={"periodo": 90}).json["indicatori"]["prenotazioni_idonee"] == 4
    assert client.get(ADMIN, query_string={"periodo": 7}).json["indicatori"] == tutti["indicatori"]
    for esperienza in (museo, mostra):
        combinati = client.get(ADMIN, query_string={"esperienza": esperienza}).json
        assert combinati["indicatori"]["feedback_ricevuti"] == 1
        assert combinati["indicatori"]["prenotazioni_idonee"] == 1
        assert combinati["indicatori"]["tasso_risposta"] == 100
    giorno = client.get(ADMIN, query_string={
        "periodo": "personalizzato", "da": "2035-05-26", "a": "2035-05-26", "formula": "autonomo_mostra",
    }).json
    assert giorno["indicatori"]["feedback_ricevuti"] == 1
    solo_note = client.get(ADMIN, query_string={"solo_note": 1}).json
    assert solo_note["indicatori"] == tutti["indicatori"]
    assert solo_note["elenco"]["elementi"] == elenco[1:]
    voto = client.get(ADMIN, query_string={"punteggio": 5}).json
    assert voto["indicatori"]["feedback_ricevuti"] == 1
    assert voto["indicatori"]["tasso_risposta"] == tutti["indicatori"]["tasso_risposta"]
    assert voto["distribuzione"] == {"1": 0, "2": 0, "3": 0, "4": 0, "5": 1}
    vuoto = client.get(ADMIN, query_string={"formula": "museo_guidato"}).json
    assert vuoto["indicatori"]["tasso_risposta"] is None
    assert vuoto["indicatori"]["soddisfazione_media"] is None


def test_paginazione_feed(admin_client, ordine):
    client, _ = admin_client
    for _ in range(11):
        _, accesso, *_ = ordine()
        assert client.post(INVIO, json={**accesso, **PUNTEGGI, "note": accesso["codice"][-2:]}).status_code == 201
    prima = client.get(ADMIN).json["elenco"]
    ultima = client.get(ADMIN, query_string={"pagina": 2}).json["elenco"]
    assert prima["ha_altre"] and len(prima["elementi"]) == 10 and prima["elementi"][0]["note"] == "11"
    assert not ultima["ha_altre"] and [riga["note"] for riga in ultima["elementi"]] == ["01"]


@pytest.mark.parametrize("filtro", [
    {"periodo": "ieri"}, {"periodo": "personalizzato"}, {"formula": "ignota"}, {"esperienza": "abc"},
    {"pagina": 0}, {"punteggio": 6}, {"periodo": "personalizzato", "da": "2035-06-01", "a": "2035-05-01"},
])
def test_filtri_non_validi(admin_client, filtro):
    client, _ = admin_client
    assert client.get(ADMIN, query_string=filtro).status_code == 400


def test_ruoli_e_riservatezza(app, admin_client, ordine):
    admin, _ = admin_client
    _, accesso, *_ = ordine()
    assert admin.post(INVIO, json={**accesso, **PUNTEGGI, "note": "Osservazione riservata"}).status_code == 201
    assert app.test_client().get(ADMIN).status_code == 401
    assert b'data-vista="feedback"' in admin.get("/admin").data
    assert admin.get(ADMIN).json["elenco"]["elementi"][0]["note"] == "Osservazione riservata"
    crea(admin_client, "operatore", "operatore")
    with app.app_context():
        guida = Guida(nome="Guida di prova")
        db.session.add(guida)
        db.session.flush()
        guida_id = guida.id
        db.session.commit()
    crea(admin_client, "guida", "guida", guida_id=guida_id)
    for ruolo in ("operatore", "guida"):
        client = app.test_client()
        accedi(client, ruolo)
        assert client.get(ADMIN).status_code == 403
        assert b'data-vista="feedback"' not in client.get("/admin", follow_redirects=True).data
        panoramica = client.get("/api/admin/dashboard")
        if ruolo == "guida":
            assert panoramica.status_code == 403
        else:
            assert panoramica.json["feedback_ricevuti"] == 1
            assert panoramica.json["soddisfazione_media"] == 4
            assert "totale_previsto_cent" not in panoramica.json
            assert "punteggio_qualita_prezzo" not in panoramica.text
            assert "Osservazione riservata" not in panoramica.text


def test_migrazione_aggiunge_solo_feedback(app, ordine, account_admin):
    ordine()
    percorso = app.config["DATABASE_PATH"]

    def dati(connessione):
        nomi = connessione.execute("SELECT name FROM sqlite_master WHERE type='table' AND name <> 'feedback'").fetchall()
        return {nome: connessione.execute(f"SELECT * FROM {nome} ORDER BY rowid").fetchall() for nome, in nomi}

    with closing(sqlite3.connect(percorso)) as connessione, connessione:
        connessione.execute("DROP TABLE feedback")
        prima = dati(connessione)
    runner = app.test_cli_runner()
    assert runner.invoke(args=["init-db"]).exit_code == 1
    esito = runner.invoke(args=["migrate-db"])
    assert esito.exit_code == 0, (esito.output, esito.exception)
    backup, = percorso.parent.glob("*.backup-*.sqlite3")
    with closing(sqlite3.connect(backup)) as connessione:
        assert dati(connessione) == prima
        assert connessione.execute("SELECT name FROM sqlite_master WHERE name='feedback'").fetchall() == []
    with closing(sqlite3.connect(percorso)) as connessione:
        assert dati(connessione) == prima
        assert connessione.execute("SELECT * FROM feedback").fetchall() == []
        assert connessione.execute("PRAGMA foreign_key_check").fetchall() == []
    assert "Schema già aggiornato" in runner.invoke(args=["migrate-db"]).output
    assert list(percorso.parent.glob("*.backup-*.sqlite3")) == [backup]


def test_integrita_segnala_feedback_incoerente(app, ordine, ora_fissa):
    identificativo, *_ = ordine(annullato=True, fine=ora_fissa + timedelta(hours=1))
    with app.app_context():
        db.session.add(Feedback(prenotazione_id=identificativo, creato_il=ora_fissa, **PUNTEGGI))
        db.session.commit()
    controllo = app.test_cli_runner().invoke(args=["verifica-dati"])
    assert controllo.exit_code != 0
    assert "Feedback 1: prenotazione annullata" in controllo.output
    assert "Feedback 1: compilato prima del termine degli accessi" in controllo.output


@pytest.mark.parametrize("ruolo", ["amministratore", "operatore"])
def test_periodo_soddisfazione_indipendente_e_filtri_condivisi(app, admin_client, ordine, ora_fissa, ruolo):
    admin, _ = admin_client
    for giorni, voto in ((1, 5), (15, 3), (60, 2), (120, 2)):
        fine = ora_fissa - timedelta(days=giorni)
        _, accesso, museo, mostra = ordine(fine=fine, fine_mostra=fine + timedelta(hours=2) if giorni == 1 else None)
        if mostra:
            with app.app_context():
                db.session.get(Visita, museo).categoria = "Rotte"
                db.session.get(Visita, mostra).categoria = "Mappe"
                db.session.commit()
        esito = admin.post(INVIO, json={**accesso, **PUNTEGGI, "punteggio_complessivo": voto})
        assert esito.status_code == 201
    client = admin
    if ruolo == "operatore":
        crea(admin_client, "operatore", "operatore")
        client = app.test_client()
        accedi(client, "operatore")
    for periodo, totale in (("7", 1), ("30", 2), ("90", 3), ("storico", 4)):
        dati = client.get("/api/admin/dashboard", query_string={"periodo": "futuro", "periodo_soddisfazione": periodo}).json
        assert dati["visite_future"] == 0 and dati["feedback_ricevuti"] == totale
        assert ("totale_previsto_cent" in dati) == (ruolo == "amministratore")
    for filtri, attesi in (({"modalita": "mostra", "categoria": "Mappe"}, 1),
                           ({"modalita": "mostra", "categoria": "Rotte"}, 0)):
        dati = client.get("/api/admin/dashboard", query_string=filtri).json
        assert dati["feedback_ricevuti"] == attesi
        assert dati["soddisfazione_media"] == (5 if attesi else None)
    assert client.get("/api/admin/dashboard?periodo_soddisfazione=ignoto").status_code == 400
