"""Verifica isolamento dei ruoli, protezione degli account e compatibilità SQLite."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import timedelta
from threading import Barrier

from sqlalchemy import select
from werkzeug.security import generate_password_hash

from museodigitale import autorizzazioni, migrazione, servizi
from museodigitale.modelli import Guida, Sessione, Utente, Visita, db

BASE = "/api/admin"
PASSWORD = "password-di-prova-ruoli"


def accedi(client, username, password=PASSWORD):
    token = client.get(BASE + "/sessione").json["csrf"]
    risposta = client.post(BASE + "/login", json={"username": username, "password": password},
                           headers={"X-CSRF-Token": token})
    assert risposta.status_code == 200, risposta.json
    return {"X-CSRF-Token": risposta.json["csrf"]}


def crea(admin, username, ruolo, **altri):
    client, headers = admin
    esito = client.post(BASE + "/utenti", headers=headers, json={
        "username": username, "nome_visualizzato": "Nome " + username, "ruolo": ruolo, "password": PASSWORD, **altri,
    })
    assert esito.status_code == 201, esito.json
    return esito.json


def crea_guide(app, ora_fissa):
    with app.app_context():
        visita = Visita(titolo="Atlanti", descrizione="Un itinerario", modalita="guidata")
        guide = [Guida(nome="Guida A"), Guida(nome="Guida B")]
        db.session.add_all(guide)
        db.session.flush()
        sessioni = [Sessione(visita=visita, guida_id=g.id, inizio_utc=ora_fissa + timedelta(days=giorno),
                             capienza=15, durata_minuti=60)
                    for giorno, g in ((1, guide[0]), (2, guide[1]), (-1, guide[0]))]
        db.session.add_all(sessioni)
        db.session.commit()
        return [g.id for g in guide], [s.id for s in sessioni]


def test_matrice_copre_tutte_le_api_riservate(app):
    nomi = {r.endpoint.rsplit(".", 1)[-1] for r in app.url_map.iter_rules()
            if r.endpoint.startswith("api.admin.")} - {"sessione", "login"}
    assert nomi == set.union(*autorizzazioni.PERMESSI.values())


def test_operatore_operativo_e_api_senza_importi(app, admin_client, crea_visita, dati_prenotazione):
    admin, _ = admin_client
    crea(admin_client, "operatore", "operatore")
    visitatore = app.test_client()
    id_sessione = crea_visita()
    ordine = visitatore.post("/api/prenotazioni", json=dati_prenotazione(id_sessione))
    assert ordine.status_code == 201
    annullato = visitatore.post("/api/prenotazioni", json=dati_prenotazione(id_sessione))
    assert visitatore.post("/api/prenotazioni/annullamento", json={
        "codice": annullato.json["codice"], "email": "ada@example.org",
    }).status_code == 200
    assert admin.get(BASE + "/dashboard").json["totale_previsto_cent"] == 1200

    operatore = app.test_client()
    headers = accedi(operatore, "operatore")
    html = operatore.get("/admin").get_data(as_text=True)
    for elemento in ("vista-utenti", "vista-tariffe", "totale_previsto_cent",
                     "form-guida", "Salva orari", "Importo previsto"):
        assert elemento not in html
    assert 'data-vista="informazioni"' in html and 'id="vista-informazioni"' in html
    assert visitatore.post("/api/richieste-informazioni", json={
        "nome": "Ada", "email": "ada@example.org", "categoria": "gruppi", "messaggio": "Informazioni per il gruppo."
    }).status_code == 201
    url = BASE + "/richieste-informazioni"
    elenco = operatore.get(url, query_string={"categoria": "gruppi", "stato": "nuova", "pagina": 1})
    assert elenco.status_code == 200 and elenco.json["totale"] == 1
    richiesta, = elenco.json["elementi"]
    assert richiesta["email"] == "ada@example.org" and richiesta["messaggio"] == "Informazioni per il gruppo."
    dettaglio = f"{url}/{richiesta['id']}"
    assert operatore.patch(dettaglio, json={"gestita": True}).status_code == 403
    assert operatore.patch(dettaglio, headers=headers, json={"gestita": True}).status_code == 200
    assert operatore.get(url, query_string={"stato": "nuova"}).json["totale"] == 0
    assert admin.get(url, query_string={"stato": "gestita"}).json["elementi"][0]["id"] == richiesta["id"]
    assert "Prenotazioni annullate" in html
    assert "Area operativa" in html and "Amministrazione" not in html
    assert 'id="guida-dettaglio"' in html
    operativi = ["/dashboard", "/visite", "/sessioni", "/esperienze", "/guide", "/mostre", "/orari",
                 "/programmazioni", "/prenotazioni", f"/visite/{id_sessione}/prenotazioni",
                 f"/sessioni/{id_sessione}/prenotazioni", "/audioguide?data=2035-06-02"]
    for percorso in operativi:
        esito = operatore.get(BASE + percorso)
        assert esito.status_code == 200, (percorso, esito.json)
        assert "_cent" not in esito.get_data(as_text=True), percorso
    assert operatore.get(BASE + "/dashboard").json["prenotazioni_annullate"] == 1
    biglietti = operatore.get(BASE + "/prenotazioni").json["elementi"][0]["biglietti"]
    assert biglietti == [{"codice": "intero", "etichetta": "Intero", "quantita": 1}]
    assert operatore.get("/api/listino").status_code == 200

    for metodo, percorso in [("GET", "/utenti"), ("POST", "/utenti"), ("PATCH", "/utenti/1"),
                              ("GET", "/tariffe"), ("PATCH", "/tariffe/intero"),
                              ("POST", "/guide"), ("PATCH", "/guide/1"), ("PUT", "/orari")]:
        assert operatore.open(BASE + percorso, method=metodo, headers=headers, json={}).status_code == 403
    assert operatore.get("/admin/appuntamenti").status_code == 403
    visita = operatore.post(BASE + "/esperienze", headers=headers, json={
        "titolo": "Percorso A", "descrizione": "Mappe e rotte", "modalita": "autonoma",
    })
    assert visita.status_code == 201
    dati = {"visita_id": visita.json["id"], "frequenza": "singola", "data_iniziale": "2035-06-04", "fasce_orarie": ["10:00"]}
    assert operatore.post(BASE + "/programmazioni", json=dati).status_code == 403
    regola = operatore.post(BASE + "/programmazioni", headers=headers, json=dati)
    assert regola.status_code == 201, regola.json
    assert operatore.patch(BASE + f"/programmazioni/{regola.json['id']}",
                           headers=headers, json={"fasce_orarie": ["11:00"]}).status_code == 200


def test_guida_isolata_e_validazione_associazione(app, admin_client, ora_fissa, dati_prenotazione):
    (guida_a, guida_b), (sessione_a, sessione_b, passata) = crea_guide(app, ora_fissa)
    admin, headers = admin_client
    account = crea(admin_client, "guida", "guida", guida_id=guida_a)
    assert account["nome_visualizzato"] == "Guida A"
    assert "password" not in str(admin.get(BASE + "/utenti").json)
    for ruolo, id_guida, codice in [("guida", None, 400), ("guida", 999, 400), ("guida", guida_a, 409),
                                   ("operatore", guida_b, 400), ("amministratore", guida_b, 400)]:
        assert admin.post(BASE + "/utenti", headers=headers, json={
            "username": "altro", "ruolo": ruolo, "guida_id": id_guida, "password": PASSWORD,
        }).status_code == codice
    assert app.test_client().post("/api/prenotazioni", json=dati_prenotazione(sessione_a, posti=3)).status_code == 201
    guida = app.test_client()
    token = accedi(guida, "guida")
    assert guida.get("/admin").location == "/admin/appuntamenti"
    assert "I miei appuntamenti" in guida.get("/admin/appuntamenti").get_data(as_text=True)
    assert "Area guida" in guida.get("/admin/appuntamenti").get_data(as_text=True)
    for periodo, id_attesi in [("oggi", []), ("7", [sessione_a]), ("30", [sessione_a]), ("storico", [passata])]:
        esito = guida.get(BASE + "/appuntamenti", query_string={"periodo": periodo, "guida_id": guida_b})
        assert [x["id"] for x in esito.json["appuntamenti"]] == id_attesi
        assert all(k not in esito.get_data(as_text=True) for k in ("email", "codice", "_cent", "Ada"))
    assert guida.get(BASE + "/appuntamenti").json["partecipanti"] == 3
    for percorso in ("/dashboard", "/guide", "/prenotazioni", f"/sessioni/{sessione_b}/prenotazioni",
                      "/orari", "/visite", "/utenti", "/tariffe", "/sessioni", "/richieste-informazioni"):
        assert guida.get(BASE + percorso).status_code == 403
    assert guida.get(BASE + f"/appuntamenti/{sessione_b}").status_code == 404
    assert guida.patch(BASE + "/richieste-informazioni/1", headers=token, json={"gestita": True}).status_code == 403
    assert guida.patch(BASE + f"/sessioni/{sessione_a}", headers=token, json={"capienza": 17}).status_code == 403
    assert admin.patch(BASE + f"/guide/{guida_a}", headers=headers, json={"attiva": False}).status_code == 409
    servizi_ora = ora_fissa + timedelta(days=3)
    # Dopo le visite il profilo resta nello storico, ma la disattivazione revoca l’accesso.
    with app.app_context():
        for id_sessione in (sessione_a, passata):
            db.session.get(Sessione, id_sessione).inizio_utc = servizi_ora - timedelta(days=5 + id_sessione)
        db.session.commit()
    assert admin.patch(BASE + f"/guide/{guida_a}", headers=headers, json={"attiva": False}).status_code == 200
    assert guida.get(BASE + "/appuntamenti").status_code == 401
    with app.app_context():
        assert db.session.get(Sessione, passata).guida_id == db.session.get(Utente, account["id"]).guida_id


def test_ruolo_corrente_password_e_revoca(app, admin_client):
    admin, headers = admin_client
    account = crea(admin_client, "operatore", "operatore")
    url = BASE + f"/utenti/{account['id']}"
    operatore, seconda = app.test_client(), app.test_client()
    token = accedi(operatore, "operatore")
    accedi(seconda, "operatore")
    assert admin.patch(url, headers=headers, json={"ruolo": "amministratore"}).status_code == 200
    assert operatore.get(BASE + "/utenti").status_code == 200
    assert admin.patch(url, headers=headers, json={"ruolo": "operatore"}).status_code == 200
    assert operatore.get(BASE + "/utenti").status_code == 403
    dati = {"password_attuale": PASSWORD, "nuova_password": "altra-password-lunga", "conferma_password": "altra-password-lunga"}
    rotta = BASE + "/profilo/password"
    assert operatore.post(rotta, json=dati).status_code == 403
    assert operatore.post(rotta, headers=token, json={**dati, "password_attuale": "errata"}).status_code == 400
    assert operatore.post(rotta, headers=token, json={**dati, "conferma_password": "diversa"}).status_code == 400
    assert operatore.post(rotta, headers=token, json=dati).status_code == 200
    assert operatore.get(BASE + "/dashboard").status_code == 200
    assert seconda.get(BASE + "/dashboard").status_code == 401
    assert admin.patch(url, headers=headers, json={"password": PASSWORD}).status_code == 200
    assert operatore.get(BASE + "/dashboard").status_code == 401
    accedi(operatore, "operatore")
    assert admin.patch(url, headers=headers, json={"attivo": False}).status_code == 200
    assert operatore.get(BASE + "/dashboard").status_code == 401
    login = app.test_client()
    csrf = login.get(BASE + "/sessione").json["csrf"]
    assert login.post(BASE + "/login", json={"username": "operatore", "password": PASSWORD},
                      headers={"X-CSRF-Token": csrf}).status_code == 401
    assert admin.patch(url, headers=headers, json={"attivo": True}).status_code == 200
    assert operatore.get(BASE + "/dashboard").status_code == 401


def test_protezione_amministratore_e_revoca_concorrente(app, admin_client):
    admin, headers = admin_client
    primo = admin.get(BASE + "/sessione").json["utente"]["id"]
    for modifica in ({"attivo": False}, {"ruolo": "operatore"}, {"password": PASSWORD}):
        assert admin.patch(BASE + f"/utenti/{primo}", headers=headers, json=modifica).status_code == 409
    secondo = crea(admin_client, "secondo", "amministratore")["id"]
    barriera = Barrier(2)

    def revoca(utente):
        client, token, obiettivo = utente
        barriera.wait(timeout=5)
        return client.patch(BASE + f"/utenti/{obiettivo}", headers=token, json={"attivo": False}).status_code

    altro = app.test_client()
    altro_token = accedi(altro, "secondo")
    with ThreadPoolExecutor(max_workers=2) as esecuzione:
        esiti = list(esecuzione.map(revoca, [(admin, headers, secondo), (altro, altro_token, primo)]))
    assert sorted(esiti) == [200, 401]
    with app.app_context():
        assert len(list(db.session.scalars(select(Utente).where(Utente.attivo.is_(True))))) == 1


def test_migrazione_account_sullo_schema_corrente(app, monkeypatch):
    percorso = app.config["DATABASE_PATH"]
    digest = generate_password_hash(PASSWORD, method="scrypt")
    with closing(sqlite3.connect(percorso)) as copia, copia:
        copia.execute("DROP TABLE amministratori")
        copia.execute("CREATE TABLE amministratori(id INTEGER PRIMARY KEY, username TEXT UNIQUE, password_hash TEXT)")
        copia.execute("INSERT INTO amministratori VALUES (9, 'titolare', ?)", (digest,))
    runner = app.test_cli_runner()
    assert runner.invoke(args=["init-db"]).exit_code != 0
    estendi = migrazione._estendi_account

    def interrompi(connessione):
        estendi(connessione)
        raise sqlite3.OperationalError("Interruzione simulata dopo le modifiche RBAC")

    with monkeypatch.context() as modifiche:
        modifiche.setattr(migrazione, "_estendi_account", interrompi)
        assert runner.invoke(args=["migrate-db"]).exit_code != 0
    with closing(sqlite3.connect(percorso)) as copia:
        assert [riga[1] for riga in copia.execute("PRAGMA table_info(amministratori)")] == [
            "id", "username", "password_hash",
        ]
    assert len(list(percorso.parent.glob("*.backup-*.sqlite3"))) == 1
    esito = runner.invoke(args=["migrate-db"])
    assert esito.exit_code == 0, (esito.output, esito.exception)
    assert "già aggiornato" in runner.invoke(args=["migrate-db"]).output
    backup = list(percorso.parent.glob("*.backup-*.sqlite3"))
    assert len(backup) == 2
    for file in backup:
        with closing(sqlite3.connect(file)) as copia:
            assert copia.execute("SELECT * FROM amministratori").fetchall() == [(9, "titolare", digest)]
    assert runner.invoke(args=["init-db"]).exit_code == 0
    client = app.test_client()
    accedi(client, "titolare")
    assert client.get(BASE + "/sessione").json["utente"]["ruolo"] == "amministratore"


def test_utenti_demo_e_reset_conservano_la_guida(app, ora_fissa):
    runner = app.test_cli_runner()
    assert runner.invoke(args=["crea-utenti-demo"]).exit_code != 0
    app.config["MUSEO_AMBIENTE_DEMO"] = True
    args = ["reset-demo", "--data-riferimento", "2035-06-01"]
    assert runner.invoke(args=args, input="y\n").exit_code == 0
    esito = runner.invoke(args=["crea-utenti-demo"], input=(PASSWORD + "\n") * 4)
    assert esito.exit_code == 0, (esito.output, esito.exception)
    assert PASSWORD not in esito.output
    assert runner.invoke(args=["crea-utenti-demo"]).exit_code != 0
    guida = app.test_client()
    accedi(guida, "guida-demo")
    prima = guida.get(BASE + "/sessione").json["utente"]
    with app.app_context():
        utente = db.session.get(Utente, prima["id"])
        # Un nome modificato non deve far scegliere una guida omonima o ricreata dal seed.
        utente.guida.nome = "Profilo da conservare"
        db.session.commit()
    assert runner.invoke(args=args, input="y\n").exit_code != 0
    reset = runner.invoke(args=[*args, "--tutti-dati-operativi"], input="y\nELIMINA TUTTI I DATI OPERATIVI\n")
    assert reset.exit_code == 0 and "0 incongruenze" in reset.output
    dopo = guida.get(BASE + "/sessione").json["utente"]
    assert prima["id"] == dopo["id"] and prima["guida_id"] == dopo["guida_id"]
    assert dopo["nome_visualizzato"] == "Profilo da conservare"
    assert guida.get(BASE + "/appuntamenti?periodo=30").json["visite"] > 0
    assert runner.invoke(args=["verifica-dati"]).exit_code == 0
