"""Regressioni per orari, anteprima, registro, panoramica e contatti."""

from datetime import timedelta

from museodigitale import orari
from test_museo_finale import GIORNO, accessi, dati_prenota, esperienza, guida, scrivi, sessione


def _settimana(**modifiche):
    return {"giorni": [
        {**riga, "aperto": riga["apertura"] is not None, **modifiche.get(str(riga["giorno"]), {})}
        for riga in orari.ORARI_INIZIALI
    ]}


def test_limiti_di_apertura_e_ultimo_ingresso(admin_client, ora_fissa):
    client, headers = admin_client
    personalizzati = _settimana(**{"2": {"ultimo_ingresso": "16:30"}})
    assert client.put("/api/admin/orari", json=personalizzati, headers=headers).status_code == 200
    assert client.get("/api/orari").json[0]["aperto"] is False
    autonoma = esperienza(admin_client, "autonoma")
    guidata = esperienza(admin_client, "guidata")
    persona = guida(admin_client)
    assert sessione(admin_client, autonoma["id"], "09:29").json["errore"]["codice"] == "fuori_orario"
    assert sessione(admin_client, autonoma["id"], "16:31").json["errore"]["codice"] == "ultimo_ingresso"
    assert sessione(admin_client, autonoma["id"], "16:30").status_code == 201
    assert sessione(admin_client, guidata["id"], "17:00", guida_id=persona["id"]).status_code == 201
    esito = sessione(admin_client, guidata["id"], "17:01", guida_id=persona["id"])
    assert esito.json["errore"]["codice"] == "fine_fuori_orario"
    chiuso = scrivi(admin_client, "/sessioni", {"visita_id": autonoma["id"], "inizio_locale": "2035-06-04T10:00"})
    assert "04/06/2035 alle 10:00" in chiuso.json["errore"]["messaggio"]


def test_modifica_orari_preserva_sessioni_e_prenotazioni(admin_client, ora_fissa):
    client, headers = admin_client
    visita = esperienza(admin_client, "autonoma")
    orario = sessione(admin_client, visita["id"], "10:00").json
    prenotazione = client.post("/api/prenotazioni", json=dati_prenota(orario["id"])).json
    nuovi = _settimana(**{"2": {"aperto": False}})
    esito = client.put("/api/admin/orari", json=nuovi, headers=headers)
    assert esito.status_code == 200 and esito.json["sessioni_da_verificare"][0]["id"] == orario["id"]
    assert client.get("/api/sessioni?data=" + GIORNO).json["elementi"][0]["disponibilita"] == 38
    assert client.post("/api/prenotazioni/annullamento", json={"codice": prenotazione["codice"], "email": "ada@example.com"}).status_code == 200
    nuovi["giorni"][1] = {**nuovi["giorni"][1], "aperto": True, "apertura": "18:00", "chiusura": "09:30"}
    assert client.put("/api/admin/orari", json=nuovi, headers=headers).status_code == 400
    assert client.get("/api/orari").json[1]["aperto"] is False


def test_anteprima_settimanale_blocca_il_lotto_in_giorno_chiuso(admin_client, ora_fissa):
    client, headers = admin_client
    assert client.put("/api/admin/orari", json=_settimana(), headers=headers).status_code == 200
    visita = esperienza(admin_client, "autonoma")
    dati = {"visita_id": visita["id"], "frequenza": "settimanale", "giorni_settimana": [1, 2],
            "data_iniziale": "2035-06-04", "data_finale": GIORNO, "fasce_orarie": ["10:00", "16:00"]}
    anteprima = scrivi(admin_client, "/programmazioni/anteprima", dati)
    assert anteprima.status_code == 200
    assert len(anteprima.json["sessioni"]) == 2 and len(anteprima.json["problemi"]) == 2
    assert all("04/06/2035" in errore for errore in anteprima.json["problemi"])
    assert scrivi(admin_client, "/programmazioni", dati).status_code == 400
    assert client.get("/api/admin/sessioni").json["elementi"] == []
    assert client.get("/api/admin/programmazioni").json["elementi"] == []


def test_anteprima_mensile_confronta_date_e_nessun_risultato(admin_client, ora_fissa):
    visita = esperienza(admin_client, "autonoma")
    dati = {"visita_id": visita["id"], "frequenza": "mensile", "giorno_mese": 31,
            "data_iniziale": "2035-06-01", "data_finale": "2035-08-31", "fasce_orarie": ["10:00"]}
    risposta = scrivi(admin_client, "/programmazioni/anteprima", dati).json
    assert risposta["sessioni"] == ["2035-07-31T08:00:00Z", "2035-08-31T08:00:00Z"]
    creata = scrivi(admin_client, "/programmazioni", dati)
    assert creata.status_code == 201 and creata.json["create"] == 2
    dati["data_finale"] = "2035-06-30"
    assert scrivi(admin_client, "/programmazioni/anteprima", dati).json["sessioni"] == []
    assert scrivi(admin_client, "/programmazioni", dati).json["errore"]["codice"] == "nessuna_sessione"


def test_panorama_filtra_sessioni_e_conta_un_solo_pacchetto(admin_client, accessi, monkeypatch, ora_fissa):
    client, _ = admin_client
    dati = dati_prenota(accessi["autonoma"]["id"], formula="autonomo_mostra", audioguide=2,
                       sessione_mostra_id=accessi["mostra"]["id"])
    assert client.post("/api/prenotazioni", json=dati).status_code == 201
    percorso = "/api/admin/dashboard"
    assert client.get(percorso + "?periodo=oggi").json["prenotazioni_attive"] == 0
    assert client.get(percorso + "?periodo=7").json["prenotazioni_attive"] == 1
    assert client.get(percorso + "?periodo=30").json["prenotazioni_attive"] == 1
    assert client.get(percorso + "?periodo=personalizzato&da=2035-06-07&a=2035-06-05").status_code == 400
    personalizzato = percorso + f"?periodo=personalizzato&da={GIORNO}&a={GIORNO}"
    tutto = client.get(personalizzato).json
    assert tutto["prenotazioni_attive"] == 1 and tutto["posti_prenotati"] == 2
    assert tutto["posti_totali"] - tutto["posti_disponibili"] == 4
    assert tutto["totale_previsto_cent"] == 4200
    mostra = client.get(personalizzato + "&modalita=mostra&categoria=Mostre+temporanee").json
    assert mostra["prenotazioni_attive"] == 1 and mostra["totale_previsto_cent"] == 4200
    assert mostra["posti_totali"] - mostra["posti_disponibili"] == 2 and mostra["audioguide"] == 0
    assert client.get(personalizzato + "&modalita=guidata").json["prenotazioni_attive"] == 0
    monkeypatch.setattr("museodigitale.servizi.ora_utc", lambda: ora_fissa + timedelta(days=4, hours=8))
    assert client.get(percorso + "?periodo=oggi").json["prenotazioni_attive"] == 1


def test_ricerca_prenotazioni_prima_della_paginazione(admin_client, accessi):
    client, _ = admin_client
    identificativo = accessi["autonoma"]["id"]
    dati = dati_prenota(identificativo, nome="Alè Rossi", email="alessia@example.com", posti=1)
    assert client.post("/api/prenotazioni", json=dati).status_code == 201
    for indice in range(13):
        assert client.post("/api/prenotazioni", json={**dati, "nome": f"Referente {indice}", "email": f"nome{indice}@example.com"}).status_code == 201
    base = "/api/admin/prenotazioni"
    assert not any(riga["nome"] == "Alè Rossi" for riga in client.get(base).json["elementi"])
    for q in ["ALÈ", "ESSIA@EXAMPLE"]:
        filtrate = client.get(base, query_string={"q": q, "stato": "attiva", "formula": "museo_autonomo"})
        assert [riga["nome"] for riga in filtrate.json["elementi"]] == ["Alè Rossi"]
        assert not filtrate.json["ha_altre"]
    assert client.get(base + "?q=%25").json["elementi"] == []


def test_richieste_validazione_antispam_e_autorizzazione(app, admin_client, ora_fissa):
    client, headers = admin_client
    anonimo = app.test_client()
    percorso = "/api/richieste-informazioni"
    dati = {"nome": "Ada Demo", "email": "ada@example.com", "categoria": "gruppi", "messaggio": "<b>Richiesta gruppo</b>"}
    assert anonimo.post(percorso, json={**dati, "messaggio": "a" * 2001}).status_code == 400
    assert anonimo.post(percorso, json={**dati, "sito_web": "bot"}).status_code == 400
    for _ in range(3):
        risposta = anonimo.post(percorso, json=dati)
        assert risposta.status_code == 201 and set(risposta.json) == {"messaggio"}
    assert anonimo.post(percorso, json=dati).status_code == 429
    registro = "/api/admin/richieste-informazioni"
    assert anonimo.get(registro).status_code == 401
    assert anonimo.get(percorso).status_code == 405
    richieste = client.get(registro + "?categoria=gruppi&stato=nuova").json["elementi"]
    assert len(richieste) == 3 and richieste[0]["messaggio"] == dati["messaggio"]
    rotta = registro + "/" + str(richieste[0]["id"])
    assert client.patch(rotta, json={"gestita": True}).status_code == 403
    assert client.patch(rotta, json={"gestita": True}, headers=headers).json["gestita"]
    assert len(client.get(registro + "?stato=gestita").json["elementi"]) == 1
    assert anonimo.get("/api/admin/orari").status_code == 401
    assert client.put("/api/admin/orari", json=_settimana()).status_code == 403
