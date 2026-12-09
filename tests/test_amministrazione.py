"""Autenticazione, visite amministrative e indicatori del museo."""

import pytest
from sqlalchemy import select
from werkzeug.security import check_password_hash

from museodigitale import create_app
from museodigitale.modelli import Amministratore, db

BASE = "/api/admin"
VISITE = BASE + "/visite"
DATI_VISITA = {
    "titolo": "Visita alle collezioni",
    "descrizione": "Collezioni del museo",
    "inizio_locale": "2035-06-05T14:30",
    "capienza": 6,
}


def test_chiave_configurata(tmp_path, monkeypatch):
    monkeypatch.delenv("SECRET_KEY", raising=False)
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        create_app({"DATABASE_PATH": tmp_path / "test.sqlite3"})


def test_cli_hash_e_username_univoco(app, account_admin):
    password = account_admin["password"]
    with app.app_context():
        utente = db.session.scalars(select(Amministratore)).one()
        assert utente.username == "admin"
        assert utente.password_hash.startswith("scrypt:")
        assert check_password_hash(utente.password_hash, password)
    risposta = app.test_cli_runner().invoke(args=["crea-admin", "admin"], input=f"{password}\n{password}\n")
    assert risposta.exit_code != 0
    assert "già in uso" in risposta.output
    assert password not in risposta.output


def test_accesso_protetto_e_logout(client, account_admin):
    pagina = client.get("/admin")
    assert pagina.status_code == 302
    assert pagina.location == "/admin/login"
    assert client.get("/admin/login").status_code == 200
    negata = client.get(BASE + "/dashboard")
    assert negata.status_code == 401
    assert negata.headers["Cache-Control"] == "no-store"
    assert client.post(VISITE, json=DATI_VISITA).status_code == 401
    assert client.post(BASE + "/login", json=account_admin).status_code == 403

    sessione = client.get(BASE + "/sessione")
    assert sessione.json["autenticato"] is False
    assert sessione.headers["Cache-Control"] == "no-store"
    vecchio = sessione.json["csrf"]
    assert client.post(BASE + "/login", json=account_admin, headers={"X-CSRF-Token": "errato"}).status_code == 403
    risposta = client.post(BASE + "/login", json=account_admin, headers={"X-CSRF-Token": vecchio})
    assert risposta.status_code == 200
    nuovo = risposta.json["csrf"]
    assert nuovo != vecchio
    cookie = risposta.headers["Set-Cookie"]
    assert all(attributo in cookie for attributo in ("HttpOnly", "SameSite=Lax", "Expires="))

    assert client.get("/admin").status_code == 200
    assert client.get("/admin/login").location == "/admin"
    assert client.post(BASE + "/logout", headers={"X-CSRF-Token": vecchio}).status_code == 403
    assert client.post(BASE + "/logout", headers={"X-CSRF-Token": nuovo}).status_code == 200
    assert client.get(BASE + "/dashboard").status_code == 401
    assert client.get(BASE + "/sessione").json["csrf"] != nuovo


def test_credenziali_errate_generiche(client, account_admin):
    headers = {"X-CSRF-Token": client.get(BASE + "/sessione").json["csrf"]}
    prima = client.post(BASE + "/login", json={**account_admin, "password": "errata"}, headers=headers)
    seconda = client.post(BASE + "/login", json={**account_admin, "username": "inesistente"}, headers=headers)
    assert prima.status_code == seconda.status_code == 401
    assert prima.json == seconda.json
    assert client.get(BASE + "/sessione").json["autenticato"] is False


def test_creazione_e_modifica_visita(admin_client, ora_fissa):
    client, headers = admin_client
    assert client.post(VISITE, json=DATI_VISITA).status_code == 403

    creata = client.post(VISITE, json=DATI_VISITA, headers=headers)
    assert creata.status_code == 201
    assert creata.json["inizio_utc"] == "2035-06-05T12:30:00Z"
    assert creata.json["disponibilita"] == 6
    url = f"{VISITE}/{creata.json['id']}"
    assert client.patch(url, json={"capienza": 5}).status_code == 403
    modificata = client.patch(url, json={"capienza": 5, "inizio_locale": "2035-12-05T14:30"}, headers=headers)
    assert modificata.status_code == 200
    assert modificata.json["capienza"] == 5
    assert modificata.json["inizio_utc"] == "2035-12-05T13:30:00Z"
    assert modificata.json["titolo"] == DATI_VISITA["titolo"]
    assert client.patch(f"{VISITE}/999", json={"capienza": 5}, headers=headers).status_code == 404


@pytest.mark.parametrize(("campi", "errore"), [
    ({"inizio_locale": "2035-03-25T02:30"}, "orario_non_valido"),
    ({"inizio_locale": "2035-10-28T02:30"}, "orario_non_valido"),
    ({"inizio_locale": "2035-06-01T10:00"}, "dati_non_validi"),
    ({"inizio_locale": "2035-09-31T12:00"}, "dati_non_validi"),
    ({"inizio_locale": "2035-06-05T14:30+02:00"}, "dati_non_validi"),
    ({"titolo": "   "}, "dati_non_validi"),
    ({"capienza": True}, "dati_non_validi"),
    ({"id": 1}, "dati_non_validi"),
])
def test_visita_non_valida(admin_client, ora_fissa, campi, errore):
    client, headers = admin_client
    risposta = client.post(VISITE, json={**DATI_VISITA, **campi}, headers=headers)
    assert risposta.status_code == 400
    assert risposta.json["errore"]["codice"] == errore
    assert client.get(VISITE).json == []


def test_modifica_con_prenotazioni_attive(admin_client, crea_visita, dati_prenotazione):
    client, headers = admin_client
    visita_id = crea_visita(capienza=5)
    storico_id = crea_visita(scarto_giorni=0)
    assert client.post("/api/prenotazioni", json=dati_prenotazione(visita_id, posti=3)).status_code == 201

    url = f"{VISITE}/{visita_id}"
    assert client.patch(url, json={"capienza": 2}, headers=headers).status_code == 409
    assert client.patch(url, json={"inizio_locale": "2035-06-05T11:00"}, headers=headers).status_code == 409
    modificata = client.patch(
        url, json={"capienza": 3, "titolo": "Nuovo titolo", "inizio_locale": "2035-06-02T12:00"}, headers=headers
    )
    assert modificata.status_code == 200
    assert modificata.json["disponibilita"] == 0
    assert client.patch(f"{VISITE}/{storico_id}", json={"capienza": 4}, headers=headers).status_code == 409
    assert [(visita["id"], visita["modificabile"]) for visita in client.get(VISITE).json] == [
        (storico_id, False), (visita_id, True),
    ]


def test_storico_e_dashboard(admin_client, crea_visita, dati_prenotazione):
    client, _ = admin_client
    assert client.get(BASE + "/dashboard").json == {
        "visite_future": 0, "prenotazioni_attive": 0, "posti_prenotati": 0, "posti_totali": 0, "tasso_occupazione": None,
        "totale_previsto_cent": 0, "audioguide": 0, "posti_disponibili": 0, "per_fascia": [],
        "feedback_ricevuti": 0, "soddisfazione_media": None,
    }
    crea_visita(scarto_giorni=-1, capienza=10)
    futura = crea_visita(capienza=8)
    crea_visita(capienza=2)
    attiva = client.post("/api/prenotazioni", json=dati_prenotazione(futura, posti=2))
    altra = client.post("/api/prenotazioni", json=dati_prenotazione(futura, posti=3))
    assert attiva.status_code == altra.status_code == 201
    assert client.get(BASE + "/dashboard").json["tasso_occupazione"] == 50.0

    annullata = client.post(
        "/api/prenotazioni/annullamento", json={"codice": altra.json["codice"], "email": "ada@example.org"}
    )
    assert annullata.status_code == 200
    prenotazioni = client.get(f"{VISITE}/{futura}/prenotazioni")
    assert prenotazioni.status_code == 200
    assert prenotazioni.headers["Cache-Control"] == "no-store"
    for riga, stato, posti in zip(prenotazioni.json, ["annullata", "attiva"], [3, 2], strict=True):
        assert riga["stato"] == stato
        assert riga["posti"] == posti
        assert riga["email"] == "ada@example.org"
        assert "codice" not in riga and "codice_hash" not in riga
    assert client.get(BASE + "/dashboard").json == {
        "visite_future": 2, "prenotazioni_attive": 1, "posti_prenotati": 2, "posti_totali": 10, "tasso_occupazione": 20.0,
        "totale_previsto_cent": 2400, "audioguide": 0, "posti_disponibili": 8,
        "per_fascia": [{"ora": "12:00", "prenotazioni": 1}],
        "feedback_ricevuti": 0, "soddisfazione_media": None,
    }
    assert client.get(f"{VISITE}/999/prenotazioni").status_code == 404
