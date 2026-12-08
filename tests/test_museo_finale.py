"""Regole museali e concorrenza per sessioni, guide, mostre e pacchetti."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

import pytest
from sqlalchemy import func, select

from museodigitale import servizi
from museodigitale.modelli import Prenotazione, Sessione, VoceListino, db

BASE = "/api/admin"
GIORNO = "2035-06-05"


def scrivi(admin, rotta, dati, metodo="post"):
    client, headers = admin
    return getattr(client, metodo)(BASE + rotta, json=dati, headers=headers)


def guida(admin, nome="Ada Riva"):
    return scrivi(admin, "/guide", {"nome": nome}).json


def esperienza(admin, modo):
    return scrivi(admin, "/esperienze", {
        "titolo": "Atlante " + modo, "descrizione": "Collezione del museo", "modalita": modo,
    }).json


def mostra(admin, inizio=GIORNO, fine=GIORNO, capienza=20):
    return scrivi(admin, "/mostre", {
        "titolo": "Mare e carte", "descrizione": "Percorso espositivo", "data_inizio": inizio,
        "data_fine": fine, "capienza_predefinita": capienza,
    })


def sessione(admin, visita_id, ora, **campi):
    return scrivi(admin, "/sessioni", {
        "visita_id": visita_id, "inizio_locale": f"{GIORNO}T{ora}", **campi,
    })


def dati_prenota(sessione_id, **campi):
    return {"sessione_id": sessione_id, "nome": "Ada Demo", "email": "ada@example.com", "posti": 2, **campi}


@pytest.fixture
def accessi(admin_client, ora_fissa):
    autonoma = esperienza(admin_client, "autonoma")
    guidata = esperienza(admin_client, "guidata")
    esposta = mostra(admin_client).json
    persona = guida(admin_client)
    return {
        "autonoma": sessione(admin_client, autonoma["id"], "09:30").json,
        "guidata": sessione(admin_client, guidata["id"], "10:00", guida_id=persona["id"], durata_minuti=70).json,
        "anticipata": sessione(admin_client, esposta["visita_id"], "11:24").json,
        "mostra": sessione(admin_client, esposta["visita_id"], "11:25", capienza=4).json,
    }


def test_guidata_capienza_e_gruppi(admin_client, ora_fissa):
    client, _ = admin_client
    visita = esperienza(admin_client, "guidata")
    persona = guida(admin_client)
    assert visita["capienza_predefinita"] == 15
    assert sessione(admin_client, visita["id"], "10:00").status_code == 400
    assert sessione(admin_client, visita["id"], "10:00", guida_id=persona["id"], capienza=21).status_code == 400
    esito = sessione(admin_client, visita["id"], "10:00", guida_id=persona["id"], capienza=20, durata_minuti=95)
    assert esito.status_code == 201 and esito.json["durata_minuti"] == 95
    for posti, atteso in ((10, 201), (9, 201), (2, 409), (1, 201), (11, 400)):
        dati = dati_prenota(esito.json["id"], posti=posti, formula="museo_guidato")
        assert client.post("/api/prenotazioni", json=dati).status_code == atteso


def test_sovrapposizione_consecutivita_e_modifica(admin_client, ora_fissa):
    visita = esperienza(admin_client, "guidata")
    persona = guida(admin_client)
    assert sessione(admin_client, visita["id"], "10:00", guida_id=persona["id"], durata_minuti=90).status_code == 201
    assert sessione(admin_client, visita["id"], "11:29", guida_id=persona["id"]).status_code == 409
    consecutiva = sessione(admin_client, visita["id"], "11:30", guida_id=persona["id"])
    assert consecutiva.status_code == 201
    assert scrivi(admin_client, f"/sessioni/{consecutiva.json['id']}", {
        "inizio_locale": GIORNO + "T11:00",
    }, "patch").status_code == 409
    assert scrivi(admin_client, f"/guide/{persona['id']}", {"attiva": False}, "patch").status_code == 409
    altra = guida(admin_client, "Iris Velieri")
    disattivata = scrivi(admin_client, f"/guide/{altra['id']}", {"attiva": False}, "patch")
    assert disattivata.status_code == 200 and not disattivata.json["attiva"]
    assert sessione(admin_client, visita["id"], "14:30", guida_id=altra["id"]).status_code == 400


def test_ricorrenza_in_conflitto_annulla_intero_lotto(admin_client, ora_fissa):
    client, _ = admin_client
    visita = esperienza(admin_client, "guidata")
    persona = guida(admin_client)
    dati = {
        "visita_id": visita["id"], "guida_id": persona["id"], "durata_minuti": 60,
        "data_iniziale": GIORNO, "fasce_orarie": ["10:00", "10:30"],
    }
    assert scrivi(admin_client, "/programmazioni", dati).status_code == 409
    assert client.get(BASE + "/programmazioni").json["elementi"] == []
    assert client.get(BASE + "/sessioni").json["elementi"] == []
    dati["fasce_orarie"] = ["10:00", "11:00"]
    assert scrivi(admin_client, "/programmazioni", dati).json["create"] == 2


def test_guida_concorrente(app, admin_client, account_admin, ora_fissa):
    visita = esperienza(admin_client, "guidata")
    persona = guida(admin_client)
    partenza = Barrier(2)

    def prova(ora):
        with app.test_client() as client:
            csrf = client.get(BASE + "/sessione").json["csrf"]
            autenticata = client.post(BASE + "/login", json=account_admin, headers={"X-CSRF-Token": csrf})
            headers = {"X-CSRF-Token": autenticata.json["csrf"]}
            partenza.wait(timeout=10)
            return sessione((client, headers), visita["id"], ora, guida_id=persona["id"]).status_code

    with ThreadPoolExecutor(max_workers=2) as esecutore:
        assert sorted(esecutore.map(prova, ["10:00", "10:30"])) == [201, 409]


def test_mostre_periodi_inclusivi(admin_client, ora_fissa):
    prima = mostra(admin_client, GIORNO, "2035-06-08")
    assert prima.status_code == 201
    assert mostra(admin_client, "2035-06-08", "2035-06-11").status_code == 409
    assert mostra(admin_client, "2035-06-09", "2035-06-11").status_code == 201
    assert sessione(admin_client, prima.json["visita_id"], "13:00").status_code == 201
    assert scrivi(admin_client, f"/mostre/{prima.json['id']}", {"data_inizio": "2035-06-06"}, "patch").status_code == 409


@pytest.mark.parametrize(("modo", "formula", "audio", "totale"), [
    ("autonoma", "museo_autonomo", 0, 2400), ("autonoma", "museo_autonomo", 2, 2800),
    ("guidata", "museo_guidato", 0, 3000), ("mostra", "solo_mostra", 0, 2000),
    ("autonoma", "autonomo_mostra", 2, 4200), ("guidata", "guidato_mostra", 0, 4400),
])
def test_formule_prezzi_e_storico(app, client, accessi, modo, formula, audio, totale):
    dati = dati_prenota(accessi[modo]["id"], formula=formula, audioguide=audio)
    if formula in {"autonomo_mostra", "guidato_mostra"}:
        dati["sessione_mostra_id"] = accessi["mostra"]["id"]
    preventivo = client.post("/api/preventivo", json=dati)
    assert preventivo.status_code == 200 and preventivo.json["totale_cent"] == totale
    assert client.post("/api/prenotazioni", json={**dati, "totale_cent": 1}).status_code == 409
    conferma = client.post("/api/prenotazioni", json={**dati, "totale_cent": totale})
    assert conferma.status_code == 201 and conferma.json["totale_cent"] == totale
    assert "biglietteria" in conferma.json["messaggio_pagamento"]
    with app.app_context():
        codice = "solo_mostra" if modo == "mostra" else "intero"
        db.session.get(VoceListino, codice).prezzo_cent = 9999
        db.session.commit()
    assert client.post("/api/preventivo", json=dati).json["totale_cent"] != totale
    with app.app_context():
        salvata = db.session.scalars(select(Prenotazione)).one()
        assert salvata.totale_cent == totale
        assert salvata.prezzo_persona_cent != 9999
        assert servizi.rappresenta_prenotazione(salvata)["dettaglio_tariffe"] == conferma.json["dettaglio_tariffe"]


def test_audioguide_e_marginazione(client, accessi):
    assert client.post("/api/preventivo", json=dati_prenota(accessi["autonoma"]["id"], audioguide=3)).status_code == 400
    assert client.post("/api/preventivo", json=dati_prenota(accessi["guidata"]["id"], audioguide=1)).status_code == 400
    assert client.post("/api/preventivo", json=dati_prenota(accessi["mostra"]["id"], audioguide=1)).status_code == 400
    url = f"/api/sessioni/{accessi['guidata']['id']}/abbinamenti"
    assert [s["id"] for s in client.get(url).json] == [accessi["mostra"]["id"]]
    dati = dati_prenota(accessi["guidata"]["id"], formula="guidato_mostra", sessione_mostra_id=accessi["anticipata"]["id"])
    assert client.post("/api/prenotazioni", json=dati).status_code == 409


def test_atomicita_concorrenza_e_annullamento(app, client, accessi):
    museo, esposta = accessi["autonoma"], accessi["mostra"]
    dati = dati_prenota(
        museo["id"], formula="autonomo_mostra", sessione_mostra_id=esposta["id"], posti=4,
        quantita_tariffe={"famiglia": 1},
    )
    partenza = Barrier(2)

    def tenta(_):
        with app.test_client() as visitatore:
            partenza.wait(timeout=10)
            return visitatore.post("/api/prenotazioni", json=dati)

    with ThreadPoolExecutor(max_workers=2) as esecutore:
        risposte = list(esecutore.map(tenta, [1, 2]))
    assert sorted(r.status_code for r in risposte) == [201, 409]
    confermata = next(r.json for r in risposte if r.status_code == 201)
    assert confermata["totale_cent"] == 5600 and len(confermata["accessi"]) == 2
    with app.app_context():
        assert db.session.scalar(select(func.count()).select_from(Prenotazione)) == 1
        assert servizi.sessione_con_disponibilita(museo["id"])[1] == 4
        assert servizi.sessione_con_disponibilita(esposta["id"])[1] == 4
    annullata = client.post("/api/prenotazioni/annullamento", json={"codice": confermata["codice"], "email": dati["email"]})
    assert annullata.status_code == 200
    with app.app_context():
        assert servizi.sessione_con_disponibilita(museo["id"])[1] == 0
        assert servizi.sessione_con_disponibilita(esposta["id"])[1] == 0
        assert db.session.scalars(select(Prenotazione)).one().righe_tariffarie[0].codice == "famiglia"


def test_filtri_e_audioguide(admin_client, accessi):
    client, _ = admin_client
    dati = dati_prenota(accessi["autonoma"]["id"], formula="autonomo_mostra", audioguide=2,
                       sessione_mostra_id=accessi["mostra"]["id"])
    assert client.post("/api/prenotazioni", json=dati).status_code == 201
    query = f"?da={GIORNO}&a={GIORNO}&stato=attiva&formula=autonomo_mostra&sessione_id={accessi['mostra']['id']}"
    prenotazioni = client.get(BASE + "/prenotazioni" + query).json["elementi"]
    assert len(prenotazioni) == 1 and len(prenotazioni[0]["accessi"]) == 2
    assert client.get(BASE + "/audioguide?data=" + GIORNO).json["totale"] == 2
    assert client.get(BASE + "/dashboard").json["totale_previsto_cent"] == 4200
    assert client.get(BASE + "/dashboard").json["posti_prenotati"] == 2
    assert len(client.get(f"/api/sessioni?data={GIORNO}&modalita=mostra").json["elementi"]) == 2
    assert client.get(BASE + "/sessioni?modalita=guidata&stato=disponibile").json["elementi"][0]["id"] == accessi["guidata"]["id"]


def test_sicurezza_nuove_rotte(app, admin_client):
    anonimo = app.test_client()
    for rotta in ("/guide", "/mostre", "/prenotazioni", "/audioguide"):
        assert anonimo.get(BASE + rotta).status_code == 401
    client, _ = admin_client
    assert client.post(BASE + "/guide", json={"nome": "Ada"}).status_code == 403


def test_catalogo_indica_pacchetto_solo_se_la_mostra_e_accessibile(client, accessi):
    url = f"/api/sessioni?data={GIORNO}&modalita=guidata"
    assert client.get(url).json["elementi"][0]["formule_applicabili"] == ["museo_guidato", "guidato_mostra"]
    assert client.post("/api/prenotazioni", json=dati_prenota(accessi["mostra"]["id"], posti=4)).status_code == 201
    assert client.get(url).json["elementi"][0]["formule_applicabili"] == ["museo_guidato"]


def test_listino_pubblico(client):
    dati = client.get("/api/listino").json
    assert {r["id"]: r["prezzo_cent"] for r in dati["categorie"]} == {
        "intero": 1200, "over65": 900, "studente": 700, "junior": 400, "bambini": 0, "gratuito": 0, "famiglia": 2800,
    }
    assert next(r for r in dati["categorie"] if r["id"] == "famiglia")["persone"] == 4


def test_gratuita_supplementi_e_posti(client, accessi):
    dati = dati_prenota(accessi["guidata"]["id"], formula="guidato_mostra", sessione_mostra_id=accessi["mostra"]["id"],
                       posti=4, quantita_tariffe={"gratuito": 4})
    esito = client.post("/api/prenotazioni", json=dati)
    assert esito.status_code == 201 and esito.json["totale_cent"] == 3400
    assert [r["prezzo_unitario_cent"] for r in esito.json["dettaglio_tariffe"]] == [0, 600, 700]
    assert client.post("/api/prenotazioni", json=dati).json["errore"]["codice"] == "posti_insufficienti"


def test_due_famiglie_e_tariffe_aggiuntive(client, accessi):
    dati = {
        "sessione_id": accessi["autonoma"]["id"],
        "quantita_tariffe": {"famiglia": 2, "studente": 1, "over65": 1},
        "audioguide": 3,
    }
    esito = client.post("/api/preventivo", json=dati)
    assert esito.status_code == 200 and esito.json["posti"] == 10 and esito.json["totale_cent"] == 7800
    righe = {r["codice"]: r for r in esito.json["dettaglio_tariffe"]}
    assert righe["famiglia"]["quantita"] == 2
    assert not ({"intero", "junior"} & righe.keys())
    assert esito.json["prezzo_persona_cent"] is None


@pytest.mark.parametrize("campi", [
    {"quantita_tariffe": {"intero": True}}, {"quantita_tariffe": {"over65": -1}},
    {"quantita_tariffe": {"studente": 1.5}}, {"quantita_tariffe": {"inesistente": 2}},
    {"quantita_tariffe": {"intero": 2}, "posti": 3},
    {"quantita_tariffe": {"junior": 6, "intero": 5}}, {"quantita_tariffe": {}},
    {"quantita_tariffe": {"intero": 2, "junior": 2}, "famiglia": 2},
    {"quantita_tariffe": {"intero": 2, "junior": 2}, "famiglia": True, "accompagnamento": True},
    {"quantita_tariffe": {"famiglia": 3}},
    {"quantita_tariffe": {"famiglia": 1}, "posti": 1},
])
def test_composizioni_non_valide(client, accessi, campi):
    dati = {"sessione_id": accessi["autonoma"]["id"], **campi}
    assert client.post("/api/preventivo", json=dati).status_code == 400


def test_sola_mostra_tariffa_unica(client, accessi):
    dati = {"sessione_id": accessi["mostra"]["id"], "quantita_tariffe": {"gratuito": 1}}
    assert client.post("/api/preventivo", json=dati).status_code == 400
    dati["quantita_tariffe"] = {"intero": 1}
    assert client.post("/api/preventivo", json=dati).json["totale_cent"] == 1000


def test_stati_mostre_e_archivio(app, admin_client, accessi, ora_fissa, monkeypatch):
    client, _ = admin_client
    assert mostra(admin_client, "2035-05-01", "2035-05-15").status_code == 201
    assert mostra(admin_client, "2035-06-01", "2035-06-03").status_code == 201
    stati = {m["data_inizio"]: m["stato"] for m in client.get("/api/mostre").json}
    assert stati == {"2035-05-01": "archivio", "2035-06-01": "in_corso", GIORNO: "prossima"}
    monkeypatch.setattr(servizi, "ora_utc", lambda: ora_fissa + timedelta(days=4, hours=11, minutes=59))
    assert client.get("/api/mostre?data=" + GIORNO).json[0]["stato"] == "in_corso"
    monkeypatch.setattr(servizi, "ora_utc", lambda: ora_fissa + timedelta(days=5))
    assert client.get("/api/mostre?data=" + GIORNO).json[0]["stato"] == "archivio"
    assert client.post("/api/prenotazioni", json=dati_prenota(accessi["mostra"]["id"])).status_code == 409
    # Anche una fascia fuori periodo inserita fuori dall'app non può essere venduta.
    with app.app_context():
        db.session.get(Sessione, accessi["mostra"]["id"]).inizio_utc = ora_fissa + timedelta(days=6)
        db.session.commit()
    assert client.post("/api/preventivo", json=dati_prenota(accessi["mostra"]["id"])).json["errore"]["codice"] == "mostra_non_prenotabile"


def test_pacchetto_aggiornato_stesso_totale_richiede_riconferma(admin_client, accessi):
    client, headers = admin_client
    dati = dati_prenota(accessi["guidata"]["id"], formula="guidato_mostra", sessione_mostra_id=accessi["mostra"]["id"])
    prima = client.post("/api/preventivo", json=dati).json
    assert client.patch("/api/admin/tariffe/guida", json={"prezzo_cent": 700}, headers=headers).status_code == 200
    nuovo = client.post("/api/preventivo", json=dati).json
    assert nuovo["totale_cent"] == 4500
    assert client.patch("/api/admin/tariffe/mostra_abbinata", json={"prezzo_cent": 650}, headers=headers).status_code == 200
    dati["totale_cent"] = prima["totale_cent"]
    dati["riferimento_preventivo"] = prima["riferimento_preventivo"]
    assert client.post("/api/prenotazioni", json=dati).status_code == 409
    altro = client.post("/api/preventivo", json=dati).json
    assert altro["totale_cent"] == prima["totale_cent"] == 4400
    dati["riferimento_preventivo"] = altro["riferimento_preventivo"]
    assert client.post("/api/prenotazioni", json=dati).status_code == 201


@pytest.mark.parametrize(("famiglie", "interi", "junior", "posti", "totale"), [
    (1, 0, 0, 4, 2800), (2, 0, 0, 8, 5600), (1, 1, 0, 5, 4000),
    (2, 1, 0, 9, 6800), (2, 2, 0, 10, 8000), (0, 2, 2, 4, 3200),
    (0, 4, 4, 8, 6400),
])
def test_famiglia_selezionata_e_biglietti_individuali(client, accessi, famiglie, interi, junior, posti, totale):
    dati = {"sessione_id": accessi["autonoma"]["id"], "accompagnamento": True,
            "quantita_tariffe": {"famiglia": famiglie, "intero": interi, "junior": junior}}
    esito = client.post("/api/preventivo", json=dati)
    assert esito.status_code == 200 and esito.json["totale_cent"] == totale and esito.json["posti"] == posti
    righe = {r["codice"]: r["quantita"] for r in esito.json["dettaglio_tariffe"]}
    assert righe.get("famiglia", 0) == famiglie and righe.get("junior", 0) == junior


@pytest.mark.parametrize("prezzo", [3200, 3500])
def test_famiglia_ordinata_anche_se_non_conveniente(admin_client, accessi, prezzo):
    client, headers = admin_client
    assert client.patch("/api/admin/tariffe/famiglia", json={"prezzo_cent": prezzo}, headers=headers).status_code == 200
    dati = {"sessione_id": accessi["autonoma"]["id"], "quantita_tariffe": {"famiglia": 2}}
    esito = client.post("/api/preventivo", json=dati)
    assert esito.json["totale_cent"] == prezzo * 2
    assert esito.json["dettaglio_tariffe"][0]["codice"] == "famiglia"


@pytest.mark.parametrize("categoria", ["bambini", "junior"])
def test_minori_accompagnati(client, accessi, categoria):
    dati = {"sessione_id": accessi["autonoma"]["id"], "quantita_tariffe": {categoria: 1, "gratuito": 1}}
    assert client.post("/api/preventivo", json=dati).json["errore"]["codice"] == "accompagnamento_richiesto"
    senza_adulto = {**dati, "quantita_tariffe": {categoria: 2}, "accompagnamento": True}
    assert client.post("/api/preventivo", json=senza_adulto).json["errore"]["codice"] == "accompagnamento_richiesto"
    assert client.post("/api/preventivo", json={**dati, "accompagnamento": "sì"}).status_code == 400
    esito = client.post("/api/preventivo", json={**dati, "accompagnamento": True})
    assert esito.json["posti"] == 2
    assert esito.json["totale_cent"] == (400 if categoria == "junior" else 0)
    dati["quantita_tariffe"]["famiglia"] = 1
    assert client.post("/api/preventivo", json=dati).json["posti"] == 6


def test_famiglia_non_entra_con_tre_posti_o_in_sola_mostra(client, crea_visita, accessi):
    dati = {"sessione_id": crea_visita(capienza=3), "quantita_tariffe": {"famiglia": 1}}
    assert client.post("/api/preventivo", json=dati).json["errore"]["codice"] == "posti_insufficienti"
    dati["sessione_id"] = accessi["mostra"]["id"]
    assert client.post("/api/preventivo", json=dati).status_code == 400


@pytest.mark.parametrize(("posti", "totale"), [(1, 1800), (2, 3000), (4, 5400), (10, 12600)])
def test_guida_una_volta(client, accessi, posti, totale):
    dati = {"sessione_id": accessi["guidata"]["id"], "posti": posti}
    esito = client.post("/api/preventivo", json=dati).json
    assert esito["totale_cent"] == totale
    assert next(r for r in esito["dettaglio_tariffe"] if r["codice"] == "guida")["quantita"] == 1


def test_abbinamenti_inversi_e_mostra_senza_fascia(client, accessi):
    for nome, esposta in [("mostra", {"autonoma", "guidata"}), ("anticipata", {"autonoma"})]:
        url = f"/api/sessioni/{accessi[nome]['id']}/abbinamenti"
        assert {s["modalita"] for s in client.get(url).json} == esposta
    guida = accessi["guidata"]
    dati = {"data": GIORNO, "mostra_id": accessi["mostra"]["visita_id"]}
    risposta = client.get(f"/api/esperienze/{guida['visita_id']}/sessioni", query_string=dati)
    assert [s["id"] for s in risposta.json["elementi"]] == [guida["id"]]
    client.post("/api/prenotazioni", json=dati_prenota(accessi["mostra"]["id"], posti=4))
    assert client.get(f"/api/sessioni/{accessi['mostra']['id']}/abbinamenti").json == []
    assert client.get(f"/api/esperienze/{guida['visita_id']}/sessioni", query_string=dati).json["elementi"] == []


def test_abbinamento_incompatibile_dopo_cambio_apertura(admin_client, accessi):
    client, headers = admin_client
    orari = client.get("/api/admin/orari").json["giorni"]
    martedi = next(g for g in orari if g["giorno"] == 2)
    martedi.update(apertura="12:00")
    aggiornati = [{k: g[k] for k in ("giorno", "aperto", "apertura", "chiusura", "ultimo_ingresso")} for g in orari]
    assert client.put("/api/admin/orari", json={"giorni": aggiornati}, headers=headers).status_code == 200
    assert client.get(f"/api/sessioni/{accessi['mostra']['id']}/abbinamenti").json == []
    dati = dati_prenota(accessi["autonoma"]["id"], formula="autonomo_mostra", sessione_mostra_id=accessi["mostra"]["id"])
    assert client.post("/api/prenotazioni", json=dati).json["errore"]["codice"] == "fuori_orario"


def test_calendario_esaurimento_e_abbinamento(client, accessi):
    guida = accessi["guidata"]
    base = f"/api/esperienze/{guida['visita_id']}"
    filtri = {"prenotabili": 1, "formula": "guidato_mostra"}
    date = base + "/date"
    assert client.get(date, query_string=filtri).json == [GIORNO]
    assert client.get(date, query_string={**filtri, "sessione_mostra_id": accessi["anticipata"]["id"]}).json == []
    assert client.post("/api/prenotazioni", json=dati_prenota(accessi["mostra"]["id"], posti=4)).status_code == 201
    assert client.get(date, query_string=filtri).json == []
    assert client.get(base + "/sessioni", query_string={**filtri, "data": GIORNO}).json["elementi"] == []
    assert client.get(date, query_string={"prenotabili": 1}).json == [GIORNO]
    mostra = f"/api/esperienze/{accessi['mostra']['visita_id']}/date"
    assert client.get(mostra, query_string={"prenotabili": 1}).json == [GIORNO]


def test_calendario_esclude_giorno_chiuso(app, client, accessi):
    from museodigitale.modelli import OrarioMuseo

    with app.app_context():
        chiusura = db.session.get(OrarioMuseo, 2)
        chiusura.apertura = chiusura.chiusura = None
        db.session.commit()
    base = f"/api/esperienze/{accessi['autonoma']['visita_id']}"
    assert client.get(base + "/date").json == [GIORNO]
    assert client.get(base + "/date?prenotabili=1").json == []
    assert client.get(base + "/sessioni?prenotabili=1&data=" + GIORNO).json["elementi"] == []


def test_calendario_usa_giorno_di_roma_ed_esclude_passate(app, client, ora_fissa):
    from museodigitale.modelli import Visita

    with app.app_context():
        visita = Visita(titolo="Visita serale", descrizione="Sessione dopo la mezzanotte locale")
        passata = Sessione(visita=visita, inizio_utc=ora_fissa - timedelta(hours=1), capienza=2)
        futura = Sessione(visita=visita, inizio_utc=ora_fissa + timedelta(hours=12, minutes=10), capienza=2)
        db.session.add_all([passata, futura])
        db.session.commit()
        base = f"/api/esperienze/{visita.id}"
        futura_id = futura.id
    assert client.get(base + "/date?prenotabili=1").json == ["2035-06-02"]
    assert [s["id"] for s in client.get(base + "/sessioni?prenotabili=1&data=2035-06-02").json["elementi"]] == [futura_id]

@pytest.mark.parametrize(("biglietti", "posti", "totale"), [
    ({"intero": 1}, 1, 2500), ({"famiglia": 1}, 4, 6200), ({"famiglia": 2}, 8, 11800),
])
def test_guidata_con_mostra_senza_sconto(app, client, accessi, biglietti, posti, totale):
    with app.app_context():
        db.session.get(Sessione, accessi["mostra"]["id"]).capienza = 10
        db.session.commit()
    dati = dati_prenota(accessi["guidata"]["id"], formula="guidato_mostra",
                       sessione_mostra_id=accessi["mostra"]["id"], posti=posti, quantita_tariffe=biglietti)
    preventivo = client.post("/api/preventivo", json=dati).json
    assert preventivo["totale_cent"] == totale
    esito = client.post("/api/prenotazioni", json={
        **dati, "totale_cent": totale, "riferimento_preventivo": preventivo["riferimento_preventivo"],
    })
    assert esito.status_code == 201 and esito.json["totale_cent"] == totale
    assert [(r["codice"], r["quantita"]) for r in esito.json["dettaglio_tariffe"]][1:] == [
        ("guida", 1), ("mostra_abbinata", posti),
    ]


def test_aggiornamento_listino_conserva_sconto_storico(app, admin_client, accessi):
    from museodigitale.modelli import RigaTariffaria

    client, headers = admin_client
    dati = dati_prenota(accessi["guidata"]["id"], formula="guidato_mostra", sessione_mostra_id=accessi["mostra"]["id"])
    assert client.post("/api/prenotazioni", json=dati).status_code == 201
    with app.app_context():
        ordine = db.session.scalar(select(Prenotazione))
        ordine.totale_cent -= 200
        ordine.righe_tariffarie.append(RigaTariffaria(
            posizione=4, codice="sconto_pacchetto", etichetta="Sconto storico", quantita=2, prezzo_unitario_cent=-100,
        ))
        db.session.add(VoceListino(codice="sconto_pacchetto", descrizione="Vecchio sconto", prezzo_cent=-100))
        db.session.get(VoceListino, "guida").prezzo_cent = 820
        db.session.commit()
        storico = (ordine.totale_cent, [r.rappresenta() for r in ordine.righe_tariffarie])
    runner = app.test_cli_runner()
    for _ in range(2):
        assert runner.invoke(args=["init-db"]).exit_code == 0
    assert "0 incongruenze" in runner.invoke(args=["verifica-dati"]).output
    with app.app_context():
        ordine = db.session.scalar(select(Prenotazione))
        assert (ordine.totale_cent, [r.rappresenta() for r in ordine.righe_tariffarie]) == storico
        assert db.session.get(VoceListino, "sconto_pacchetto") is None
        assert db.session.get(VoceListino, "guida").prezzo_cent == 820
    assert client.patch("/api/admin/tariffe/sconto_pacchetto", json={"prezzo_cent": -100}, headers=headers).status_code == 404
    assert client.post("/api/preventivo", json=dati).json["totale_cent"] == 4620
