"""Listino corrente da SQLite e calcolo delle righe di prenotazione."""

from hashlib import sha256
from json import dumps

from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert

from .modelli import VoceListino, db

CATEGORIE = {
    "intero": "Intero",
    "over65": "Ridotto over 65",
    "studente": "Studente",
    "junior": "Junior",
    "gratuito": "Gratuito",
}
FAMIGLIA = {"etichetta": "Biglietto famiglia", "intero": 2, "junior": 2}
SUPPLEMENTI = ("guida", "mostra_abbinata", "sconto_pacchetto")

FORMULE = {
    "museo_autonomo": ("Museo – visita autonoma", "autonoma", False, ()),
    "museo_guidato": ("Museo – visita guidata", "guidata", False, ("guida",)),
    "solo_mostra": ("Solo mostra temporanea", "mostra", False, ()),
    "autonomo_mostra": ("Museo autonomo + mostra temporanea", "autonoma", True, ("mostra_abbinata",)),
    "guidato_mostra": ("Museo guidato + mostra temporanea", "guidata", True, ("guida", "mostra_abbinata", "sconto_pacchetto")),
}
FORMULA_BASE = {"autonoma": "museo_autonomo", "guidata": "museo_guidato", "mostra": "solo_mostra"}


def inizializza_listino(connessione):
    """Le cifre iniziali valgono solo per le righe mancanti, mai per il calcolo."""
    voci_iniziali = (
        ("intero", "Tariffa ordinaria", 1200),
        ("over65", "Visitatori con più di 65 anni", 900),
        ("studente", "Studenti 15–25 anni e studenti universitari", 700),
        ("junior", "Bambini e ragazzi da 6 a 14 anni", 400),
        ("gratuito", "Bambini da 0 a 5 anni, persone con disabilità e un accompagnatore, membri ICOM", 0),
        ("famiglia", "Biglietto famiglia per due interi e due junior", 2800),
        ("solo_mostra", "Ingresso alla sola mostra temporanea", 1000),
        ("guida", "Supplemento visita guidata", 600),
        ("mostra_abbinata", "Supplemento mostra abbinata", 700),
        ("sconto_pacchetto", "Sconto pacchetto guidata + mostra", -100),
        ("audioguida", "Audioguida fisica", 200),
    )
    istruzione = insert(VoceListino).on_conflict_do_nothing(index_elements=["codice"])
    connessione.execute(istruzione, [
        {"codice": codice, "descrizione": descrizione, "prezzo_cent": prezzo}
        for codice, descrizione, prezzo in voci_iniziali
    ])


def voci_correnti():
    """Un'unica lettura SQLite per una fotografia coerente degli importi correnti."""
    voci = {voce.codice: voce for voce in db.session.scalars(select(VoceListino))}
    codici = (*CATEGORIE, "famiglia", "solo_mostra", *SUPPLEMENTI, "audioguida")
    return {codice: voci[codice] for codice in codici}


def voce_amministrativa(voce):
    """Le etichette delle categorie coincidono con quelle del sito pubblico."""
    etichetta = CATEGORIE.get(voce.codice, voce.descrizione)
    if voce.codice == "famiglia":
        etichetta = FAMIGLIA["etichetta"]
    return {
        "codice": voce.codice, "etichetta": etichetta, "descrizione": voce.descrizione,
        "prezzo_cent": voce.prezzo_cent,
    }


def listino():
    """Espone categorie e formule. I prezzi delle formule si riferiscono alla tariffa intera."""
    voci = voci_correnti()
    return {
        "categorie": [
            {"id": codice, "etichetta": etichetta, "requisiti": voci[codice].descrizione,
             "prezzo_cent": voci[codice].prezzo_cent}
            for codice, etichetta in CATEGORIE.items()
        ],
        "famiglia": {**FAMIGLIA, "prezzo_cent": voci["famiglia"].prezzo_cent},
        "supplementi": [
            {"id": codice, "etichetta": voci[codice].descrizione, "prezzo_cent": voci[codice].prezzo_cent}
            for codice in SUPPLEMENTI
        ],
        "formule": [
            {"id": codice, "etichetta": etichetta, "modalita": modalita, "combinata": combinata,
             "prezzo_persona_cent": _intero(voci, codice), "audioguide": modalita == "autonoma"}
            for codice, (etichetta, modalita, combinata, _) in FORMULE.items()
        ],
        "prezzo_audioguida_cent": voci["audioguida"].prezzo_cent,
    }


def _intero(voci, formula):
    if formula == "solo_mostra":
        return voci["solo_mostra"].prezzo_cent
    return voci["intero"].prezzo_cent + sum(voci[codice].prezzo_cent for codice in FORMULE[formula][3])


def _riga(codice, etichetta, quantita, prezzo_unitario_cent):
    return {"codice": codice, "etichetta": etichetta, "quantita": quantita, "prezzo_unitario_cent": prezzo_unitario_cent}


def importi(voci, formula, posti, audioguide, quantita, famiglia):
    """Compone il listino storico usando le quantità già validate dal servizio."""
    quantita = quantita.copy()
    prezzo_audioguida = voci["audioguida"].prezzo_cent
    righe = []
    if formula == "solo_mostra":
        righe.append(_riga("solo_mostra", voci["solo_mostra"].descrizione, posti, voci["solo_mostra"].prezzo_cent))
    else:
        if famiglia:
            righe.append(_riga("famiglia", FAMIGLIA["etichetta"], 1, voci["famiglia"].prezzo_cent))
            for categoria in ("intero", "junior"):
                quantita[categoria] -= FAMIGLIA[categoria]
        for codice, etichetta in CATEGORIE.items():
            if quantita.get(codice, 0):
                righe.append(_riga(codice, etichetta, quantita[codice], voci[codice].prezzo_cent))
        for codice in FORMULE[formula][3]:
            voce = voci[codice]
            righe.append(_riga(codice, voce.descrizione, posti, voce.prezzo_cent))

    totale_accessi = sum(riga["quantita"] * riga["prezzo_unitario_cent"] for riga in righe)
    uniforme = formula == "solo_mostra" or (not famiglia and sum(q > 0 for q in quantita.values()) == 1)
    if audioguide:
        righe.append(_riga("audioguida", "Audioguida fisica", audioguide, prezzo_audioguida))
    return {
        "prezzo_persona_cent": totale_accessi // posti if uniforme else None,
        "prezzo_audioguida_cent": prezzo_audioguida if FORMULE[formula][1] == "autonoma" else 0,
        "totale_cent": totale_accessi + audioguide * prezzo_audioguida,
        "dettaglio_tariffe": righe,
    }


def riferimento_preventivo(righe):
    """Rileva anche due variazioni che si compensano e lasciano lo stesso totale."""
    valori = [(riga["codice"], riga["quantita"], riga["prezzo_unitario_cent"]) for riga in righe]
    return sha256(dumps(valori).encode("utf-8")).hexdigest()
