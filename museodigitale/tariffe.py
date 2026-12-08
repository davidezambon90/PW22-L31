"""Listino dimostrativo di Museo Atlante e calcolo in centesimi."""

CATEGORIE = {
    "intero": ("Intero", "Tariffa ordinaria", 1200),
    "over65": ("Ridotto over 65", "Visitatori con più di 65 anni", 900),
    "studente": ("Studente", "Studenti 15–25 anni e studenti universitari", 700),
    "junior": ("Junior", "Bambini e ragazzi da 6 a 14 anni", 400),
    "gratuito": ("Gratuito", "Bambini da 0 a 5 anni, persone con disabilità e un accompagnatore, membri ICOM", 0),
}
FAMIGLIA = {"etichetta": "Biglietto famiglia", "prezzo_cent": 2800, "intero": 2, "junior": 2}
SOLO_MOSTRA = 1000
PREZZO_AUDIOGUIDA = 200
SUPPLEMENTI = {
    "guida": ("Supplemento visita guidata", 600),
    "mostra_abbinata": ("Supplemento mostra abbinata", 700),
    "sconto_pacchetto": ("Sconto pacchetto guidata + mostra", -100),
}
FORMULE = {
    "museo_autonomo": ("Museo – visita autonoma", "autonoma", False, ()),
    "museo_guidato": ("Museo – visita guidata", "guidata", False, ("guida",)),
    "solo_mostra": ("Solo mostra temporanea", "mostra", False, ()),
    "autonomo_mostra": ("Museo autonomo + mostra temporanea", "autonoma", True, ("mostra_abbinata",)),
    "guidato_mostra": ("Museo guidato + mostra temporanea", "guidata", True, ("guida", "mostra_abbinata", "sconto_pacchetto")),
}
FORMULA_BASE = {"autonoma": "museo_autonomo", "guidata": "museo_guidato", "mostra": "solo_mostra"}


def listino():
    """Espone categorie e formule. I prezzi delle formule sono riferiti alla tariffa intera."""
    return {
        "categorie": [
            {"id": codice, "etichetta": etichetta, "requisiti": requisiti, "prezzo_cent": prezzo}
            for codice, (etichetta, requisiti, prezzo) in CATEGORIE.items()
        ],
        "famiglia": FAMIGLIA,
        "supplementi": [
            {"id": codice, "etichetta": etichetta, "prezzo_cent": prezzo}
            for codice, (etichetta, prezzo) in SUPPLEMENTI.items()
        ],
        "formule": [
            {"id": codice, "etichetta": etichetta, "modalita": modalita, "combinata": combinata,
             "prezzo_persona_cent": prezzo_intero(codice), "audioguide": modalita == "autonoma"}
            for codice, (etichetta, modalita, combinata, _) in FORMULE.items()
        ],
        "prezzo_audioguida_cent": PREZZO_AUDIOGUIDA,
    }


def prezzo_intero(formula):
    if formula == "solo_mostra":
        return SOLO_MOSTRA
    return CATEGORIE["intero"][2] + sum(SUPPLEMENTI[codice][1] for codice in FORMULE[formula][3])


def _riga(codice, etichetta, quantita, prezzo_unitario_cent):
    return {"codice": codice, "etichetta": etichetta, "quantita": quantita, "prezzo_unitario_cent": prezzo_unitario_cent}


def importi(formula, posti, audioguide, quantita=None, famiglia=False):
    """Compone il listino storico usando le quantità già validate dal servizio."""
    quantita = {"intero": posti} if quantita is None else quantita.copy()
    righe = []
    if formula == "solo_mostra":
        righe.append(_riga("solo_mostra", "Ingresso alla mostra", posti, SOLO_MOSTRA))
    else:
        if famiglia:
            righe.append(_riga("famiglia", FAMIGLIA["etichetta"], 1, FAMIGLIA["prezzo_cent"]))
            for categoria in ("intero", "junior"):
                quantita[categoria] -= FAMIGLIA[categoria]
        for codice, (etichetta, _, prezzo) in CATEGORIE.items():
            if quantita.get(codice, 0):
                righe.append(_riga(codice, etichetta, quantita[codice], prezzo))
        for codice in FORMULE[formula][3]:
            etichetta, prezzo = SUPPLEMENTI[codice]
            righe.append(_riga(codice, etichetta, posti, prezzo))

    totale_accessi = sum(riga["quantita"] * riga["prezzo_unitario_cent"] for riga in righe)
    uniforme = formula == "solo_mostra" or (not famiglia and sum(q > 0 for q in quantita.values()) == 1)
    if audioguide:
        righe.append(_riga("audioguida", "Audioguida fisica", audioguide, PREZZO_AUDIOGUIDA))
    return {
        "prezzo_persona_cent": totale_accessi // posti if uniforme else None,
        "prezzo_audioguida_cent": PREZZO_AUDIOGUIDA if FORMULE[formula][1] == "autonoma" else 0,
        "totale_cent": totale_accessi + audioguide * PREZZO_AUDIOGUIDA,
        "dettaglio_tariffe": righe,
    }
