"""Test delle transazioni su connessioni indipendenti allo stesso file SQLite."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from time import monotonic

from sqlalchemy import event, select

from museodigitale.modelli import Prenotazione, db

PRENOTAZIONI = "/api/prenotazioni"


def test_begin_immediate_sulla_connessione_della_prenotazione(app, client, crea_visita, dati_prenotazione):
    visita_id = crea_visita()
    traccia = []

    def osserva(connessione, _cursore, istruzione, *_):
        driver = connessione.connection.driver_connection
        traccia.append((driver, driver.in_transaction, istruzione))

    with app.app_context():
        motore = db.engine
    event.listen(motore, "after_cursor_execute", osserva)
    try:
        risposta = client.post(PRENOTAZIONI, json=dati_prenotazione(visita_id))
    finally:
        event.remove(motore, "after_cursor_execute", osserva)

    assert risposta.status_code == 201
    driver, _, inizio = traccia[0]
    assert inizio == "BEGIN IMMEDIATE"
    assert traccia[1][2].startswith("SELECT")
    assert any("FROM orari_museo" in riga[2] for riga in traccia[1:-2])
    assert "FROM voci_listino" in traccia[-3][2]
    assert traccia[-2][2].startswith("INSERT INTO prenotazioni")
    assert traccia[-1][2].startswith("INSERT INTO righe_tariffarie")
    assert all(connessione is driver and in_transazione for connessione, in_transazione, _ in traccia)
    assert not driver.in_transaction


def test_due_richieste_per_ultimo_posto(app, crea_visita, dati_prenotazione):
    visita_id = crea_visita(capienza=1)
    partenza = Barrier(2)
    prima_riserva = Event()
    secondo_tentativo = Event()
    connessioni = set()

    def prima_del_begin(connessione, _cursore, istruzione, *_):
        if istruzione != "BEGIN IMMEDIATE":
            return
        connessioni.add(id(connessione.connection.driver_connection))
        if prima_riserva.is_set():
            secondo_tentativo.set()

    def dopo_il_begin(_connessione, _cursore, istruzione, *_):
        if istruzione == "BEGIN IMMEDIATE" and not prima_riserva.is_set():
            prima_riserva.set()
            assert secondo_tentativo.wait(5), "La seconda richiesta deve tentare BEGIN mentre la prima ha il lock."

    def prenota(nome):
        partenza.wait(timeout=5)
        if nome == "Bruno":
            assert prima_riserva.wait(5)
        with app.test_client() as client:
            return client.post(PRENOTAZIONI, json=dati_prenotazione(visita_id, nome=nome))

    with app.app_context():
        motore = db.engine
    event.listen(motore, "before_cursor_execute", prima_del_begin)
    event.listen(motore, "after_cursor_execute", dopo_il_begin)
    try:
        with ThreadPoolExecutor(max_workers=2) as esecutore:
            risposte = list(esecutore.map(prenota, ["Ada", "Bruno"]))
    finally:
        event.remove(motore, "before_cursor_execute", prima_del_begin)
        event.remove(motore, "after_cursor_execute", dopo_il_begin)

    assert len(connessioni) == 2
    assert sorted(risposta.status_code for risposta in risposte) == [201, 409]
    with app.app_context():
        salvata = db.session.scalars(select(Prenotazione)).one()
        assert salvata.posti == 1


def test_lock_oltre_timeout_e_richiesta_successiva(app, client, crea_visita, dati_prenotazione):
    visita_id = crea_visita(capienza=1)
    with app.app_context():
        motore = db.engine

    def timeout_breve(connessione, _record, _proxy):
        connessione.execute("PRAGMA busy_timeout = 50").close()

    event.listen(motore, "checkout", timeout_breve)
    dati = dati_prenotazione(visita_id)
    try:
        with motore.connect() as blocco:
            blocco.exec_driver_sql("BEGIN IMMEDIATE")
            inizio = monotonic()
            risposta = client.post(PRENOTAZIONI, json=dati)
            assert risposta.status_code == 503
            assert risposta.json["errore"]["codice"] == "database_occupato"
            assert risposta.headers["Retry-After"] == "1"
            assert monotonic() - inizio >= 0.045
            assert blocco.execute(select(Prenotazione.id)).all() == []
            blocco.rollback()
    finally:
        event.remove(motore, "checkout", timeout_breve)

    assert client.post(PRENOTAZIONI, json=dati).status_code == 201


def test_riduzione_capienza_concorrente(app, admin_client, crea_visita, dati_prenotazione):
    amministratore, headers = admin_client
    visita_id = crea_visita(capienza=2)
    partenza = Barrier(2)

    def prenota():
        partenza.wait(timeout=5)
        with app.test_client() as client:
            return client.post(PRENOTAZIONI, json=dati_prenotazione(visita_id, posti=2))

    def riduci():
        partenza.wait(timeout=5)
        return amministratore.patch(f"/api/admin/sessioni/{visita_id}", json={"capienza": 1}, headers=headers)

    with ThreadPoolExecutor(max_workers=2) as esecutore:
        prenotazione = esecutore.submit(prenota)
        modifica = esecutore.submit(riduci)
        esito = (prenotazione.result().status_code, modifica.result().status_code)

    assert esito in {(201, 409), (409, 200)}
    visita = amministratore.get("/api/admin/visite").json[0]
    assert (visita["capienza"], visita["disponibilita"]) == ((2, 0) if esito[0] == 201 else (1, 1))
