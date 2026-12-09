"""Casi d'uso del catalogo, della prenotazione e dell'annullamento."""

import hashlib

import pytest
from sqlalchemy import select

from museodigitale import servizi
from museodigitale.modelli import Prenotazione, db

PRENOTAZIONI = "/api/prenotazioni"
ANNULLAMENTO = PRENOTAZIONI + "/annullamento"


def test_catalogo_futuro_ordinato(client, crea_visita):
    tardi = crea_visita(scarto_giorni=2)
    presto = crea_visita(scarto_giorni=1)
    crea_visita(scarto_giorni=-1)
    risposta = client.get("/api/visite")
    assert risposta.status_code == 200
    assert [visita["id"] for visita in risposta.json] == [presto, tardi]
    assert risposta.json[0] == {
        "id": presto,
        "titolo": "Sala A",
        "descrizione": "Percorso nel museo",
        "inizio_utc": "2035-06-02T10:00:00Z",
        "capienza": 3,
        "disponibilita": 3,
    }


def test_prenota_piu_posti_e_ultimo_posto(app, client, crea_visita, dati_prenotazione):
    visita_id = crea_visita()
    due_posti = client.post(PRENOTAZIONI, json=dati_prenotazione(visita_id, posti=2))
    ultimo = client.post(PRENOTAZIONI, json=dati_prenotazione(visita_id))
    assert due_posti.status_code == ultimo.status_code == 201
    assert due_posti.headers["Cache-Control"] == "no-store"
    assert due_posti.json["posti"] == 2
    assert due_posti.json["visita_id"] == visita_id
    codice = due_posti.json["codice"]
    assert len(codice) == 22
    assert codice != ultimo.json["codice"]
    assert client.get("/api/visite").json[0]["disponibilita"] == 0
    with app.app_context():
        salvate = db.session.scalars(select(Prenotazione).order_by(Prenotazione.id)).all()
        assert [prenotazione.posti for prenotazione in salvate] == [2, 1]
        assert salvate[0].codice_hash == hashlib.sha256(codice.encode()).hexdigest()
        assert salvate[0].email == "ada@example.org"


@pytest.mark.parametrize("modifiche", [
    {"nome": None},
    {"nome": "  "},
    {"email": "non-valida"},
    {"visita_id": "1"},
    {"visita_id": 2**64},
    {"posti": 0},
    {"posti": -1},
    {"posti": 1.5},
    {"posti": True},
])
def test_prenotazione_input_non_validi(client, crea_visita, dati_prenotazione, modifiche):
    dati = dati_prenotazione(crea_visita())
    dati.update(modifiche)
    risposta = client.post(PRENOTAZIONI, json=dati)
    assert risposta.status_code == 400
    assert risposta.json["errore"]["codice"] == "dati_non_validi"


def test_formato_json_e_richieste_grandi(client):
    assert client.post(PRENOTAZIONI, data="posti=1").status_code == 415
    assert client.post(PRENOTAZIONI, data="{", content_type="application/json").status_code == 400
    assert client.post(PRENOTAZIONI, json=[]).status_code == 400
    grande = client.post(PRENOTAZIONI, json={"nome": "a" * 17_000})
    assert grande.status_code == 413
    assert grande.json["errore"]["codice"] == "http_413"


def test_visita_inesistente_passata_o_piena(client, crea_visita, dati_prenotazione):
    passata = crea_visita(scarto_giorni=0)
    futura = crea_visita(capienza=1)
    assert client.post(PRENOTAZIONI, json=dati_prenotazione(999)).status_code == 404
    assert client.post(PRENOTAZIONI, json=dati_prenotazione(passata)).status_code == 409
    risposta = client.post(PRENOTAZIONI, json=dati_prenotazione(futura, posti=2))
    assert risposta.status_code == 409
    assert risposta.json["errore"]["codice"] == "posti_insufficienti"
    assert client.get("/api/visite").json[0]["disponibilita"] == 1


def test_annulla_e_libera_i_posti(app, client, crea_visita, dati_prenotazione):
    visita_id = crea_visita()
    riservata = client.post(PRENOTAZIONI, json=dati_prenotazione(visita_id, posti=2)).json
    dati = {"codice": riservata["codice"], "email": " ADA@EXAMPLE.ORG "}
    assert client.get("/api/visite").json[0]["disponibilita"] == 1
    assert client.post(ANNULLAMENTO, json=dati).json == {"annullata": True}
    assert client.post(ANNULLAMENTO, json=dati).status_code == 200
    assert client.get("/api/visite").json[0]["disponibilita"] == 3
    with app.app_context():
        prenotazione = db.session.scalars(select(Prenotazione)).one()
        assert prenotazione.annullata_il is not None


def test_annullamento_credenziali_errate(client, crea_visita, dati_prenotazione):
    codice = client.post(PRENOTAZIONI, json=dati_prenotazione(crea_visita())).json["codice"]
    errata = client.post(ANNULLAMENTO, json={"codice": codice, "email": "altra@example.org"})
    altro_codice = ("b" if codice[0] == "a" else "a") + codice[1:]
    inesistente = client.post(ANNULLAMENTO, json={"codice": altro_codice, "email": "ada@example.org"})
    assert errata.status_code == inesistente.status_code == 404
    assert errata.json == inesistente.json


def test_annullamento_dopo_inizio(client, crea_visita, dati_prenotazione, ora_fissa, monkeypatch):
    from datetime import timedelta

    visita_id = crea_visita()
    prima = client.post(PRENOTAZIONI, json=dati_prenotazione(visita_id)).json
    seconda = client.post(PRENOTAZIONI, json=dati_prenotazione(visita_id)).json
    gia_annullata = {"codice": seconda["codice"], "email": "ada@example.org"}
    assert client.post(ANNULLAMENTO, json=gia_annullata).status_code == 200
    monkeypatch.setattr(servizi, "ora_utc", lambda: ora_fissa + timedelta(days=1))
    attiva = {"codice": prima["codice"], "email": "ada@example.org"}
    assert client.post(ANNULLAMENTO, json=attiva).status_code == 409
    assert client.post(ANNULLAMENTO, json=gia_annullata).status_code == 200


def test_collisione_codice_con_rollback(client, crea_visita, dati_prenotazione, monkeypatch):
    monkeypatch.setattr(servizi.secrets, "token_urlsafe", lambda _: "c" * 22)
    visita_id = crea_visita()
    assert client.post(PRENOTAZIONI, json=dati_prenotazione(visita_id)).status_code == 201
    risposta = client.post(PRENOTAZIONI, json=dati_prenotazione(visita_id))
    assert risposta.status_code == 503
    assert risposta.json["errore"]["codice"] == "codice_indisponibile"
    assert client.get("/api/visite").json[0]["disponibilita"] == 2
