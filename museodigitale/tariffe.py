"""Listino corrente da SQLite e calcolo delle righe di prenotazione."""

from hashlib import sha256
from json import dumps

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.sqlite import insert

from .modelli import VoceListino, db

CATEGORIE = {
    "intero": "Intero",
    "over65": "Ridotto senior",
    "studente": "Studente",
    "junior": "Junior",
    "bambini": "Bambini",
    "gratuito": "Ingresso gratuito",
    "famiglia": "Famiglia 2+2",
}
FAMIGLIA = {"etichetta": CATEGORIE["famiglia"], "intero": 2, "junior": 2}
PERSONE_PER_BIGLIETTO = {"famiglia": FAMIGLIA["intero"] + FAMIGLIA["junior"]}
TARIFFE_GRATUITE = {"bambini", "gratuito"}
REQUISITI_GRATUITA = "Persone con disabilità, un accompagnatore avente diritto e membri ICOM."
SUPPLEMENTI = ("guida", "mostra_abbinata")
PER_PRENOTAZIONE = {"guida"}
SCONTO_STORICO = "sconto_pacchetto"

FORMULE = {
    "museo_autonomo": ("Museo – visita autonoma", "autonoma", False, ()),
    "museo_guidato": ("Museo – visita guidata", "guidata", False, ("guida",)),
    "solo_mostra": ("Solo mostra temporanea", "mostra", False, ()),
    "autonomo_mostra": ("Museo autonomo + mostra temporanea", "autonoma", True, ("mostra_abbinata",)),
    "guidato_mostra": ("Museo guidato + mostra temporanea", "guidata", True, ("guida", "mostra_abbinata")),
}
FORMULA_BASE = {"autonoma": "museo_autonomo", "guidata": "museo_guidato", "mostra": "solo_mostra"}


def inizializza_listino(connessione):
    """Le cifre iniziali valgono solo per le righe mancanti, mai per il calcolo."""
    voci_iniziali = (
        ("intero", "Tariffa ordinaria", 1200),
        ("over65", "Visitatori con più di 65 anni", 900),
        ("studente", "Studenti 15–25 anni e studenti universitari", 700),
        ("junior", "Bambini e ragazzi da 6 a 14 anni", 400),
        ("bambini", "Da 0 a 5 anni, ingresso gratuito con adulto accompagnatore", 0),
        ("gratuito", REQUISITI_GRATUITA, 0),
        ("famiglia", "Due adulti e due junior da 6 a 14 anni", 2800),
        ("solo_mostra", "Ingresso alla sola mostra temporanea", 1000),
        ("guida", "Supplemento visita guidata", 600),
        ("mostra_abbinata", "Supplemento mostra abbinata", 700),
        ("audioguida", "Audioguida fisica", 200),
    )
    istruzione = insert(VoceListino).on_conflict_do_nothing(index_elements=["codice"])
    connessione.execute(istruzione, [
        {"codice": codice, "descrizione": descrizione, "prezzo_cent": prezzo}
        for codice, descrizione, prezzo in voci_iniziali
    ])

    # Ritira lo sconto dal listino corrente: le righe storiche sono indipendenti.
    connessione.execute(delete(VoceListino).where(VoceListino.codice == SCONTO_STORICO))

    # Aggiorna solo le diciture iniziali dei vecchi listini. Le righe storiche restano intatte.
    connessione.execute(update(VoceListino).where(
        VoceListino.codice == "gratuito",
        VoceListino.descrizione.in_((
            "Bambini da 0 a 5 anni, persone con disabilità e un accompagnatore, membri ICOM",
            "Persone con disabilità e un accompagnatore avente diritto, membri ICOM",
        )),
    ).values(descrizione=REQUISITI_GRATUITA))
    connessione.execute(update(VoceListino).where(
        VoceListino.codice == "famiglia",
        VoceListino.descrizione == "Biglietto famiglia per due interi e due junior",
    ).values(descrizione="Due adulti e due junior da 6 a 14 anni"))


def persone_totali(quantita):
    """Ogni biglietto individuale vale un posto, ogni famiglia ne vale quattro."""
    return sum(numero * PERSONE_PER_BIGLIETTO.get(codice, 1) for codice, numero in quantita.items())


def voci_correnti():
    """Un'unica lettura SQLite per una fotografia coerente degli importi correnti."""
    voci = {voce.codice: voce for voce in db.session.scalars(select(VoceListino))}
    codici = (*CATEGORIE, "solo_mostra", *SUPPLEMENTI, "audioguida")
    return {codice: voci[codice] for codice in codici}


def _unita(codice):
    if codice in PER_PRENOTAZIONE:
        return "prenotazione"
    return {"audioguida": "dispositivo", "famiglia": "pacchetto famiglia"}.get(codice, "persona")


def voce_amministrativa(voce):
    """Le etichette delle categorie coincidono con quelle del sito pubblico."""
    etichetta = CATEGORIE.get(voce.codice, voce.descrizione)
    return {
        "codice": voce.codice, "etichetta": etichetta, "descrizione": voce.descrizione,
        "prezzo_cent": voce.prezzo_cent, "unita": _unita(voce.codice),
    }


def listino(*, per_pagina=False):
    """Espone categorie e formule. I prezzi delle formule si riferiscono alla tariffa intera."""
    voci = voci_correnti()
    risultato = {
        "categorie": [
            {"id": codice, "etichetta": etichetta, "requisiti": voci[codice].descrizione,
             "prezzo_cent": voci[codice].prezzo_cent, "unita": _unita(codice),
             "persone": PERSONE_PER_BIGLIETTO.get(codice, 1)}
            for codice, etichetta in CATEGORIE.items()
        ],
        "famiglia": {**FAMIGLIA, "prezzo_cent": voci["famiglia"].prezzo_cent},
        "supplementi": [
            {"id": codice, "etichetta": voci[codice].descrizione, "prezzo_cent": voci[codice].prezzo_cent, "unita": _unita(codice)}
            for codice in SUPPLEMENTI
        ],
        "formule": [
            {"id": codice, "etichetta": etichetta, "modalita": modalita, "combinata": combinata,
             "prezzo_persona_cent": _intero(voci, codice),
             "quota_prenotazione_cent": sum(voci[c].prezzo_cent for c in supplementi if c in PER_PRENOTAZIONE),
             "audioguide": modalita == "autonoma"}
            for codice, (etichetta, modalita, combinata, supplementi) in FORMULE.items()
        ],
        "prezzo_audioguida_cent": voci["audioguida"].prezzo_cent,
    }
    if per_pagina:
        # La pagina separa gli ingressi dai servizi usando gli stessi importi di preventivo e API.
        risultato["biglietti"] = [
            *risultato["categorie"], {
                "etichetta": "Solo mostra temporanea", "prezzo_cent": voci["solo_mostra"].prezzo_cent,
                "unita": _unita("solo_mostra"),
            },
        ]
        risultato["servizi_aggiuntivi"] = [
            {
                "etichetta": voci["audioguida"].descrizione, "requisiti": "Facoltativa durante la visita autonoma.",
                "prezzo_cent": voci["audioguida"].prezzo_cent, "unita": _unita("audioguida"),
            },
            *risultato["supplementi"],
        ]
    return risultato


def _intero(voci, formula):
    if formula == "solo_mostra":
        return voci["solo_mostra"].prezzo_cent
    return voci["intero"].prezzo_cent + sum(voci[codice].prezzo_cent for codice in FORMULE[formula][3] if codice not in PER_PRENOTAZIONE)


def _riga(codice, etichetta, quantita, prezzo_unitario_cent):
    return {"codice": codice, "etichetta": etichetta, "quantita": quantita, "prezzo_unitario_cent": prezzo_unitario_cent}


def importi(voci, formula, posti, audioguide, quantita):
    """Compone il listino storico usando le quantità già validate dal servizio."""
    prezzo_audioguida = voci["audioguida"].prezzo_cent
    righe = []
    if formula == "solo_mostra":
        righe.append(_riga("solo_mostra", voci["solo_mostra"].descrizione, posti, voci["solo_mostra"].prezzo_cent))
    else:
        for codice, etichetta in CATEGORIE.items():
            if quantita.get(codice, 0):
                righe.append(_riga(codice, etichetta, quantita[codice], voci[codice].prezzo_cent))
        for codice in FORMULE[formula][3]:
            voce = voci[codice]
            righe.append(_riga(codice, voce.descrizione, 1 if codice in PER_PRENOTAZIONE else posti, voce.prezzo_cent))

    totale_accessi = sum(riga["quantita"] * riga["prezzo_unitario_cent"] for riga in righe)
    uniforme = formula == "solo_mostra" or (not quantita.get("famiglia") and sum(q > 0 for q in quantita.values()) == 1)
    if audioguide:
        righe.append(_riga("audioguida", "Audioguida fisica", audioguide, prezzo_audioguida))
    return {
        "prezzo_persona_cent": (
            totale_accessi // posti if uniforme and (posti == 1 or not any(c in PER_PRENOTAZIONE for c in FORMULE[formula][3]))
            else None
        ),
        "prezzo_audioguida_cent": prezzo_audioguida if FORMULE[formula][1] == "autonoma" else 0,
        "totale_cent": totale_accessi + audioguide * prezzo_audioguida,
        "dettaglio_tariffe": righe,
    }


def riferimento_preventivo(righe):
    """Rileva anche due variazioni che si compensano e lasciano lo stesso totale."""
    valori = [(riga["codice"], riga["quantita"], riga["prezzo_unitario_cent"]) for riga in righe]
    return sha256(dumps(valori).encode("utf-8")).hexdigest()
