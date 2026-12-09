"""Contratto delle esperienze e casi di pianificazione nel fuso di Roma."""

import pytest

BASE = "/api/admin"
DATI_TIPO = {
    "titolo": "Rotte del Mediterraneo",
    "descrizione": "Esplorazione di carte e portolani.",
    "categoria": "Cartografia",
    "durata_minuti": 75,
    "capienza_predefinita": 3,
}


@pytest.fixture
def esperienza(admin_client, ora_fissa):
    client, headers = admin_client
    risposta = client.post(BASE + "/esperienze", json=DATI_TIPO, headers=headers)
    assert risposta.status_code == 201
    return risposta.json


def _programma(admin_client, esperienza, **campi):
    client, headers = admin_client
    dati = {
        "visita_id": esperienza["id"],
        "frequenza": "singola",
        "data_iniziale": "2035-06-05",
        "fasce_orarie": ["10:00", "14:30"],
        **campi,
    }
    return client.post(BASE + "/programmazioni", json=dati, headers=headers)


def test_piu_fasce_e_capienze_indipendenti(admin_client, esperienza, dati_prenotazione):
    client, _ = admin_client
    visita_id = esperienza["id"]
    risposta = _programma(admin_client, esperienza, fasce_orarie=["14:30", "10:00", "14:30"])
    assert risposta.status_code == 201, risposta.json
    assert risposta.json["create"] == 2

    rotta = f"/api/esperienze/{visita_id}"
    assert client.get(rotta + "/date").json == ["2035-06-05"]
    sessioni = client.get(rotta + "/sessioni?data=2035-06-05").json["elementi"]
    assert [s["inizio_utc"] for s in sessioni] == ["2035-06-05T08:00:00Z", "2035-06-05T12:30:00Z"]
    dati = dati_prenotazione(sessioni[0]["id"], posti=3)
    dati["sessione_id"] = dati.pop("visita_id")
    prenotata = client.post("/api/prenotazioni", json=dati)
    assert prenotata.status_code == 201
    assert prenotata.json["sessione_id"] == sessioni[0]["id"]
    assert client.post("/api/prenotazioni", json=dati).status_code == 409
    assert [s["disponibilita"] for s in client.get(rotta + "/sessioni").json["elementi"]] == [0, 3]
    assert client.get(rotta + "/sessioni?data=2035-06-06").json["elementi"] == []


def test_settimanale_e_rigenerazione(admin_client, esperienza):
    client, headers = admin_client
    risposta = _programma(admin_client, esperienza, frequenza="settimanale",
                          data_iniziale="2035-06-04", data_finale="2035-06-17",
                          giorni_settimana=[1, 4], fasce_orarie=["15:00"])
    assert risposta.status_code == 201
    assert risposta.json["create"] == 4
    giornate = client.get(f"/api/esperienze/{esperienza['id']}/date").json
    assert giornate == ["2035-06-04", "2035-06-07", "2035-06-11", "2035-06-14"]
    regola = f"{BASE}/programmazioni/{risposta.json['id']}"
    rigenerata = client.post(regola + "/genera", headers=headers)
    assert rigenerata.json == {"create": 0, "gia_presenti": 4, "trascorse": 0}


def test_mensile_salta_i_mesi_senza_giorno(admin_client, esperienza):
    client, _ = admin_client
    risposta = _programma(admin_client, esperienza, frequenza="mensile", giorno_mese=31,
                          data_iniziale="2035-06-01", data_finale="2035-09-30")
    assert risposta.status_code == 201
    assert risposta.json["create"] == 4
    assert client.get(f"/api/esperienze/{esperienza['id']}/date").json == ["2035-07-31", "2035-08-31"]


@pytest.mark.parametrize("data", ["2035-10-28", "2036-03-30"])
def test_cambio_ora_blocca_tutta_la_regola(admin_client, esperienza, data):
    client, _ = admin_client
    risposta = _programma(admin_client, esperienza, data_iniziale=data, fasce_orarie=["02:30", "12:00"])
    assert risposta.status_code == 400
    assert risposta.json["errore"]["codice"] == "orario_non_valido"
    assert client.get(BASE + "/programmazioni").json["elementi"] == []
    assert client.get(BASE + "/sessioni").json["elementi"] == []


def test_limite_sessioni_nessuna_scrittura(admin_client, esperienza):
    client, _ = admin_client
    risposta = _programma(admin_client, esperienza, frequenza="settimanale",
                          data_finale="2036-04-01", giorni_settimana=list(range(1, 8)))
    assert risposta.status_code == 400
    assert risposta.json["errore"]["codice"] == "limite_sessioni"
    assert client.get(BASE + "/programmazioni").json["elementi"] == []


def test_duplicati_modifica_e_cambio_regola(admin_client, esperienza, dati_prenotazione):
    client, headers = admin_client
    risposta = _programma(admin_client, esperienza)
    sessione, altra = client.get(BASE + "/sessioni").json["elementi"]
    regola = f"{BASE}/programmazioni/{risposta.json['id']}"
    puntuale = {"visita_id": esperienza["id"], "inizio_locale": "2035-06-05T10:00"}
    assert client.post(BASE + "/sessioni", json=puntuale, headers=headers).status_code == 409
    url = f"{BASE}/sessioni/{sessione['id']}"
    assert client.patch(url, json={"inizio_locale": "2035-06-05T14:30"}, headers=headers).status_code == 409
    assert client.post("/api/prenotazioni", json=dati_prenotazione(sessione["id"], posti=2)).status_code == 201
    assert client.patch(url, json={"capienza": 1}, headers=headers).status_code == 409
    assert client.patch(url, json={"inizio_locale": "2035-06-05T16:00"}, headers=headers).status_code == 409
    assert client.patch(url, json={"capienza": 2}, headers=headers).status_code == 200
    assert client.patch(regola, json={"fasce_orarie": ["15:00"], "capienza": 12}, headers=headers).status_code == 200
    assert len(client.get(BASE + "/sessioni").json["elementi"]) == 2
    assert client.post(regola + "/genera", headers=headers).json["create"] == 1
    sessioni = client.get(BASE + "/sessioni").json["elementi"]
    assert [(s["id"], s["capienza"]) for s in sessioni[:2]] == [(sessione["id"], 2), (altra["id"], 3)]
    assert sessioni[2]["capienza"] == 12
    assert client.get(url + "/prenotazioni").json[0]["posti"] == 2


def test_catalogo_filtri_e_paginazione(admin_client, esperienza):
    client, headers = admin_client
    for numero in range(7):
        assert client.post(BASE + "/esperienze", json={**DATI_TIPO, "titolo": f"Percorso {numero}"},
                           headers=headers).status_code == 201
    assert _programma(admin_client, esperienza).status_code == 201
    assert len(client.get("/api/esperienze").json["elementi"]) == 6
    assert client.get("/api/esperienze").json["ha_altre"] is True
    assert len(client.get("/api/esperienze?pagina=2").json["elementi"]) == 2
    assert client.get("/api/esperienze?pagina=0").status_code == 400
    assert client.get("/api/esperienze?data=2035-06-05").json["elementi"] == [esperienza]
    assert client.get("/api/esperienze?categoria=Scienza").json["elementi"] == []
    assert client.get("/api/esperienze?q=MEDIterraneo").json["elementi"] == [esperienza]
    assert client.get("/api/esperienze?q=%25").json["elementi"] == []


def test_protezione_nuovi_endpoint(client, admin_client, esperienza):
    app = client.application
    anonimo = app.test_client()
    for path in ("/esperienze", "/sessioni", "/programmazioni", "/sessioni/1/prenotazioni"):
        assert anonimo.get(BASE + path).status_code == 401
    assert client.post(BASE + "/programmazioni", json={"visita_id": esperienza["id"]}).status_code == 403


def test_sessione_singola_e_filtro_giorno_locale(admin_client, esperienza):
    client, headers = admin_client
    visita_id = esperienza["id"]
    risposta = client.post(BASE + "/sessioni", json={
        "visita_id": visita_id, "inizio_locale": "2035-06-05T00:30",
    }, headers=headers)
    assert risposta.status_code == 201
    assert risposta.json["capienza"] == esperienza["capienza_predefinita"]
    assert risposta.json["inizio_utc"] == "2035-06-04T22:30:00Z"
    assert risposta.json["data_locale"] == "2035-06-05"
    assert risposta.json["programmazione_id"] is None
    filtro = f"{BASE}/sessioni?visita_id={visita_id}&data=2035-06-05"
    assert client.get(filtro).json["elementi"] == [risposta.json]
    assert client.get(f"/api/esperienze/{visita_id}/sessioni?data=2035-06-04").json["elementi"] == []


def test_metadati_paginati_e_compatibilita_pagina_fuori_intervallo(client, crea_visita):
    for numero in range(7):
        crea_visita(titolo=f"Atlante {numero}")
    crea_visita(titolo="Altra esperienza")
    for pagina, numero, altre in ((1, 6, True), (2, 1, False), (3, 0, False)):
        risposta = client.get("/api/esperienze", query_string={"q": "Atlante", "pagina": pagina})
        assert risposta.status_code == 200
        dati = risposta.json
        assert (dati["totale"], dati["pagine"], dati["per_pagina"]) == (7, 2, 6)
        assert (dati["pagina"], len(dati["elementi"]), dati["ha_altre"]) == (pagina, numero, altre)
    vuoto = client.get("/api/esperienze?q=Assente").json
    assert (vuoto["totale"], vuoto["pagine"], vuoto["elementi"]) == (0, 0, [])
