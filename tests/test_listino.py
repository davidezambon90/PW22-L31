"""Listino amministrabile, preventivi aggiornati e storico indipendente."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import sqlite3

import pytest
from sqlalchemy import select

from museodigitale import migrazione
from museodigitale.modelli import Prenotazione, VoceListino, db

API = "/api/admin/tariffe"


def modifica(admin, codice, prezzo):
    client, headers = admin
    return client.patch(f"{API}/{codice}", json={"prezzo_cent": prezzo}, headers=headers)


def test_listino_persistente_e_protetto(app, client, admin_client):
    anonimo = app.test_client()
    assert anonimo.get(API).status_code == 401
    assert anonimo.patch(f"{API}/intero", json={"prezzo_cent": 1400}).status_code == 401
    assert client.patch(f"{API}/intero", json={"prezzo_cent": 1400}).status_code == 403
    attesi = {
        "intero": 1200, "over65": 900, "studente": 700, "junior": 400, "bambini": 0, "gratuito": 0, "famiglia": 2800,
        "solo_mostra": 1000, "guida": 600, "mostra_abbinata": 700, "audioguida": 200,
    }
    assert {v["codice"]: v["prezzo_cent"] for v in client.get(API).json} == attesi
    assert modifica(admin_client, "intero", 1400).status_code == 200
    assert app.test_cli_runner().invoke(args=["init-db"]).exit_code == 0
    assert b"14,00" in anonimo.get("/").data
    assert anonimo.get("/api/listino").json["formule"][0]["prezzo_persona_cent"] == 1400


@pytest.mark.parametrize(("codice", "prezzo", "atteso"), [
    ("intero", -1, 400), ("intero", True, 400), ("intero", 10.5, 400), ("intero", "100", 400),
    ("intero", 2**63, 400), ("sconto_pacchetto", 1, 404), ("mostra_abbinata", -1, 400),
    ("gratuito", 1, 400), ("bambini", 1, 400), ("inesistente", 100, 404),
])
def test_validazione_listino(admin_client, codice, prezzo, atteso):
    assert modifica(admin_client, codice, prezzo).status_code == atteso


def test_supplementi_personalizzabili_indipendentemente(admin_client):
    assert modifica(admin_client, "guida", 0).status_code == 200
    assert modifica(admin_client, "mostra_abbinata", 0).status_code == 200
    client, _ = admin_client
    listino = client.get("/api/listino").json
    assert {v["id"]: v["prezzo_cent"] for v in listino["supplementi"]} == {"guida": 0, "mostra_abbinata": 0}
    assert listino["prezzo_audioguida_cent"] == 200


def test_preventivo_storico_e_aggiornamento_concorrente(app, admin_client, crea_visita):
    client, _ = admin_client
    sessione_id = crea_visita(capienza=10)
    dati = {"sessione_id": sessione_id, "nome": "Ada", "email": "ada@example.org", "posti": 1}
    prima = client.post("/api/preventivo", json=dati).json
    salva = {**dati, "totale_cent": 1200, "riferimento_preventivo": prima["riferimento_preventivo"]}
    esito = client.post("/api/prenotazioni", json=salva)
    assert esito.status_code == 201
    assert modifica(admin_client, "intero", 1400).status_code == 200

    def tenta(_):
        with app.test_client() as visitatore:
            return visitatore.post("/api/prenotazioni", json=salva).status_code

    with ThreadPoolExecutor(max_workers=2) as esecutore:
        assert list(esecutore.map(tenta, range(2))) == [409, 409]
    nuovo = client.post("/api/preventivo", json=dati).json
    assert nuovo["totale_cent"] == 1400
    salva.update(totale_cent=1400, riferimento_preventivo=nuovo["riferimento_preventivo"])
    assert client.post("/api/prenotazioni", json=salva).status_code == 201
    with app.app_context():
        ordini = db.session.scalars(select(Prenotazione).order_by(Prenotazione.id)).all()
        assert [p.totale_cent for p in ordini] == [1200, 1400]
        assert [p.righe_tariffarie[0].prezzo_unitario_cent for p in ordini] == [1200, 1400]


def test_famiglia_e_gruppo_misto_con_nuovi_importi(admin_client, crea_visita):
    client, _ = admin_client
    for codice, prezzo in (("famiglia", 3150), ("intero", 1400), ("studente", 800), ("audioguida", 250)):
        assert modifica(admin_client, codice, prezzo).status_code == 200
    dati = {
        "sessione_id": crea_visita(capienza=10), "audioguide": 1,
        "quantita_tariffe": {"famiglia": 1, "intero": 1, "studente": 1, "gratuito": 1},
    }
    esito = client.post("/api/preventivo", json=dati)
    assert esito.status_code == 200
    assert esito.json["posti"] == 7 and esito.json["totale_cent"] == 5600


@pytest.mark.parametrize("descrizione_precedente", [
    "Persone con disabilità e un accompagnatore avente diritto, membri ICOM",
    "Bambini da 0 a 5 anni, persone con disabilità e un accompagnatore, membri ICOM",
])
def test_ingresso_gratuito_corrente_e_storico(app, admin_client, crea_visita, descrizione_precedente):
    client, _ = admin_client
    dati = {"sessione_id": crea_visita(capienza=3), "quantita_tariffe": {"gratuito": 1},
            "nome": "Ada", "email": "ada@example.org"}
    assert client.post("/api/prenotazioni", json=dati).status_code == 201
    with app.app_context():
        db.session.get(VoceListino, "gratuito").descrizione = descrizione_precedente
        storico = db.session.scalar(select(Prenotazione)).righe_tariffarie[0]
        storico.etichetta = "Gratuità"
        db.session.get(VoceListino, "intero").prezzo_cent = 1450
        db.session.commit()

    for _ in range(2):
        assert app.test_cli_runner().invoke(args=["init-db"]).exit_code == 0
    elenco = client.get("/api/listino").json["categorie"]
    gratuito = next(voce for voce in elenco if voce["id"] == "gratuito")
    descrizione = "Persone con disabilità, un accompagnatore avente diritto e membri ICOM."
    assert gratuito["etichetta"] == "Ingresso gratuito" and gratuito["requisiti"] == descrizione
    assert gratuito["prezzo_cent"] == 0 and gratuito["unita"] == "persona"
    voci_admin = {voce["codice"]: voce for voce in client.get(API).json}
    assert voci_admin["gratuito"]["etichetta"] == "Ingresso gratuito"
    assert voci_admin["gratuito"]["descrizione"] == descrizione
    assert voci_admin["intero"]["prezzo_cent"] == 1450
    for rotta, stato in (("/api/preventivo", 200), ("/api/prenotazioni", 201)):
        esito = client.post(rotta, json=dati)
        assert esito.status_code == stato and esito.json["totale_cent"] == 0
        assert esito.json["dettaglio_tariffe"][0]["etichetta"] == "Ingresso gratuito"
    with app.app_context():
        storico = db.session.scalar(select(Prenotazione).order_by(Prenotazione.id)).righe_tariffarie[0]
        assert storico.etichetta == "Gratuità" and storico.prezzo_unitario_cent == 0


def test_migrazione_listino_rollback_e_idempotenza(app, crea_visita, client, monkeypatch):
    dati = {"sessione_id": crea_visita(), "nome": "Ada", "email": "ada@example.org", "posti": 1}
    assert client.post("/api/prenotazioni", json=dati).status_code == 201
    percorso = app.config["DATABASE_PATH"]
    with closing(sqlite3.connect(percorso)) as copia, copia:
        copia.execute("DROP TABLE voci_listino")
        storico = copia.execute("SELECT * FROM righe_tariffarie").fetchall()

    def interruzione(_):
        raise sqlite3.OperationalError("Interruzione simulata dopo la creazione della tabella")

    runner = app.test_cli_runner()
    with monkeypatch.context() as modifiche:
        modifiche.setattr(migrazione, "inizializza_listino", interruzione)
        assert runner.invoke(args=["migrate-db"]).exit_code == 1
    with closing(sqlite3.connect(percorso)) as copia:
        assert not copia.execute("SELECT name FROM sqlite_master WHERE name='voci_listino'").fetchall()
    assert runner.invoke(args=["migrate-db"]).exit_code == 0
    with app.app_context():
        db.session.get(VoceListino, "intero").prezzo_cent = 1400
        db.session.commit()
    assert "già aggiornato" in runner.invoke(args=["migrate-db"]).output
    for backup in percorso.parent.glob("test.backup-*.sqlite3"):
        with closing(sqlite3.connect(backup)) as copia:
            assert copia.execute("SELECT * FROM righe_tariffarie").fetchall() == storico
    with closing(sqlite3.connect(percorso)) as copia:
        assert copia.execute("SELECT * FROM righe_tariffarie").fetchall() == storico
        assert copia.execute("SELECT prezzo_cent FROM voci_listino WHERE codice='intero'").fetchone() == (1400,)


def test_conferma_legacy_con_campi_preventivo_facoltativi(client, crea_visita):
    dati = {"sessione_id": crea_visita(capienza=10), "nome": "Ada", "email": "ada@example.com", "posti": 1}
    preventivo = client.post("/api/preventivo", json=dati).json
    totale, riferimento = preventivo["totale_cent"], preventivo["riferimento_preventivo"]
    for campi in ({}, {"totale_cent": totale}, {"riferimento_preventivo": riferimento},
                  {"totale_cent": totale, "riferimento_preventivo": riferimento}):
        esito = client.post("/api/prenotazioni", json={**dati, **campi})
        assert esito.status_code == 201 and esito.json["totale_cent"] == totale
    for campi in ({"totale_cent": totale + 1}, {"riferimento_preventivo": "obsoleto"}):
        esito = client.post("/api/prenotazioni", json={**dati, **campi})
        assert esito.status_code == 409 and esito.json["errore"]["codice"] == "totale_modificato"
