"""Regole applicative e transazioni per visite e prenotazioni."""

import hashlib
import re
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import case, func, or_, select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import joinedload, selectinload

from .modelli import MostraTemporanea, Prenotazione, RigaTariffaria, Sessione, Visita, db
from .tariffe import (
    CATEGORIE, FORMULA_BASE, FORMULE, TARIFFE_GRATUITE, importi, persone_totali,
    riferimento_preventivo, voce_amministrativa, voci_correnti,
)

FUSO_MUSEO = ZoneInfo("Europe/Rome")
MASSIMO_INTERO_SQLITE = 2**63 - 1
# Mantiene esatti anche i totali dei gruppi rappresentati come numeri JSON.
MASSIMO_PREZZO_CENT = (2**53 - 1) // 40
FORMATO_EMAIL = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
FORMATO_CODICE = re.compile(r"[A-Za-z0-9_-]{22}")
MESSAGGIO_PAGAMENTO = (
    "Prenotazione confermata. Il pagamento verrà effettuato direttamente "
    "alla biglietteria del museo il giorno della visita."
)


class ErroreApplicativo(Exception):
    """Errore da restituire con codice e messaggio JSON."""

    def __init__(self, stato, codice, messaggio):
        super().__init__(messaggio)
        self.stato = stato
        self.codice = codice


def testo_obbligatorio(dati, campo, lunghezza):
    """Estrae una stringa non vuota, con spazi esterni rimossi."""
    valore = dati.get(campo)
    if not isinstance(valore, str) or not 1 <= len(valore.strip()) <= lunghezza:
        raise ErroreApplicativo(
            400, "dati_non_validi", f"Il campo {campo} deve avere da 1 a {lunghezza} caratteri."
        )
    return valore.strip()


def intero_positivo(valore, campo):
    """Accetta interi positivi rappresentabili da SQLite."""
    if type(valore) is not int or not 1 <= valore <= MASSIMO_INTERO_SQLITE:
        raise ErroreApplicativo(
            400, "dati_non_validi", f"Il campo {campo} deve essere un intero positivo valido."
        )
    return valore


def email_normalizzata(dati):
    valore = testo_obbligatorio(dati, "email", 254)
    if not FORMATO_EMAIL.fullmatch(valore):
        raise ErroreApplicativo(400, "dati_non_validi", "Inserisci un indirizzo email valido.")
    return valore.lower()


def ora_utc():
    """SQLite salva gli istanti UTC senza il suffisso del fuso orario."""
    return datetime.now(UTC).replace(tzinfo=None)


def data_iso(istante):
    """Esplicita il fuso UTC nelle risposte API."""
    return istante.isoformat() + "Z"


def data_locale(istante):
    """Ottiene il giorno di calendario a Roma da una data UTC SQLite."""
    return istante.replace(tzinfo=UTC).astimezone(FUSO_MUSEO).date()


def leggi_data(valore):
    """Accetta una data di calendario nel formato usato dai campi HTML."""
    try:
        giorno = date.fromisoformat(valore)
        if giorno.isoformat() != valore:
            raise ValueError
        return giorno
    except (ValueError, TypeError) as errore:
        raise ErroreApplicativo(400, "dati_non_validi", "Usa una data nel formato AAAA-MM-GG.") from errore


def prenotazioni_della_sessione(sessione_id):
    """Una prenotazione occupa posti in entrambi gli accessi del pacchetto."""
    return or_(Prenotazione.sessione_id == sessione_id, Prenotazione.sessione_mostra_id == sessione_id)


@contextmanager
def transazione_scrittura():
    """Riserva la scrittura prima delle letture che decidono la disponibilità."""
    try:
        # La sessione conserva questa connessione fino al commit o al rollback.
        connessione = db.session.connection()
        connessione.exec_driver_sql("BEGIN IMMEDIATE")
        yield
        db.session.commit()
    except OperationalError as errore:
        db.session.rollback()
        codice_sqlite = getattr(errore.orig, "sqlite_errorcode", 0)
        if (codice_sqlite & 0xFF) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            raise ErroreApplicativo(
                503, "database_occupato", "Database temporaneamente occupato. Riprova tra poco."
            ) from errore
        raise
    except Exception:
        db.session.rollback()
        raise


def aggiorna_prezzo(codice, dati):
    """Modifica soltanto il listino corrente. Il blueprint admin controlla sessione e CSRF."""
    prezzo = dati.get("prezzo_cent")
    if dati.keys() != {"prezzo_cent"} or type(prezzo) is not int or abs(prezzo) > MASSIMO_PREZZO_CENT:
        raise ErroreApplicativo(400, "importo_non_valido", "Indica un importo valido in centesimi interi.")
    with transazione_scrittura():
        voci = voci_correnti()
        if codice not in voci:
            raise ErroreApplicativo(404, "tariffa_inesistente", "Voce del listino non trovata.")
        if prezzo < 0:
            raise ErroreApplicativo(400, "importo_non_valido", "L’importo deve essere non negativo.")
        if codice in TARIFFE_GRATUITE and prezzo != 0:
            raise ErroreApplicativo(400, "importo_non_valido", "La tariffa gratuita deve restare pari a zero.")
        voce = voci[codice]
        voce.prezzo_cent = prezzo
        return voce_amministrativa(voce)


def posti_attivi_sessione():
    """Conta i posti attivi della sessione selezionata dalla query esterna."""
    return (
        select(func.coalesce(func.sum(Prenotazione.posti), 0))
        .where(prenotazioni_della_sessione(Sessione.id), Prenotazione.annullata_il.is_(None))
        .correlate(Sessione)
        .scalar_subquery()
    )


def rappresenta_appuntamento_legacy(sessione, occupati):
    """Mantiene il formato degli endpoint precedenti basati sugli appuntamenti."""
    return {
        "id": sessione.id,
        "titolo": sessione.visita.titolo,
        "descrizione": sessione.visita.descrizione,
        "inizio_utc": data_iso(sessione.inizio_utc),
        "capienza": sessione.capienza,
        "disponibilita": sessione.capienza - occupati,
    }


def elenco_appuntamenti_legacy(*, solo_future):
    """Legge visite e disponibilità con un'unica query."""
    adesso = ora_utc()
    query = select(Sessione, posti_attivi_sessione()).options(joinedload(Sessione.visita)).order_by(Sessione.inizio_utc, Sessione.id)
    if solo_future:
        query = query.where(Sessione.inizio_utc > adesso)
    risultati = []
    for visita, occupati in db.session.execute(query):
        dati = rappresenta_appuntamento_legacy(visita, occupati)
        if not solo_future:
            dati["modificabile"] = visita.inizio_utc > adesso
        risultati.append(dati)
    return risultati


def sessione_con_disponibilita(sessione_id):
    """Carica una sessione e la somma dei posti attivi."""
    riga = db.session.execute(select(Sessione, posti_attivi_sessione()).options(joinedload(Sessione.visita)).where(Sessione.id == sessione_id)).one_or_none()
    if riga is None:
        raise ErroreApplicativo(404, "visita_inesistente", "Visita non trovata.")
    return riga


def hash_codice(codice):
    return hashlib.sha256(codice.encode("ascii")).hexdigest()


def abbinabili(museo, mostra):
    """L’accesso alla mostra segue il percorso museale nello stesso giorno di Roma."""
    if museo.visita.modalita not in {"autonoma", "guidata"} or mostra.visita.modalita != "mostra":
        return False
    if data_locale(museo.inizio_utc) != data_locale(mostra.inizio_utc):
        return False
    margine = 15 if museo.visita.modalita == "guidata" else 0
    return mostra.inizio_utc - museo.inizio_utc >= timedelta(minutes=museo.durata_minuti + margine)


def _verifica_accesso(sessione, occupati, posti):
    if sessione.inizio_utc <= ora_utc():
        raise ErroreApplicativo(409, "visita_iniziata", "La visita è già iniziata.")
    if sessione.ereditata:
        raise ErroreApplicativo(409, "sessione_storica", "Questa sessione appartiene allo storico.")
    if sessione.visita.modalita == "mostra":
        periodo = db.session.scalar(select(MostraTemporanea).where(MostraTemporanea.visita_id == sessione.visita_id))
        giorno = data_locale(sessione.inizio_utc)
        if periodo is None or not periodo.data_inizio <= giorno <= periodo.data_fine:
            raise ErroreApplicativo(409, "mostra_non_prenotabile", "La fascia è fuori dal periodo della mostra.")
    if posti > sessione.capienza - occupati:
        raise ErroreApplicativo(409, "posti_insufficienti", "I posti richiesti non sono più disponibili.")



def verifica_accesso_prenotabile(sessione, occupati, posti):
    """Applica disponibilità e orari correnti alla singola fascia."""
    from .orari import verifica_apertura

    _verifica_accesso(sessione, occupati, posti)
    verifica_apertura(sessione.inizio_utc, sessione.durata_minuti, sessione.visita.modalita)


def verifica_abbinamento(museo, mostra):
    """Applica la relazione temporale e gli orari correnti a entrambi gli accessi."""
    from .orari import verifica_apertura

    if not abbinabili(museo, mostra):
        raise ErroreApplicativo(409, "fasce_incompatibili", "Scegli una fascia della mostra compatibile nello stesso giorno.")
    for accesso in (museo, mostra):
        verifica_apertura(accesso.inizio_utc, accesso.durata_minuti, accesso.visita.modalita)


def coppia_prenotabile(museo, mostra, occupati_museo, occupati_mostra):
    """Il catalogo usa gli stessi controlli della conferma per un posto minimo."""
    try:
        verifica_abbinamento(museo, mostra)
        _verifica_accesso(museo, occupati_museo, 1)
        _verifica_accesso(mostra, occupati_mostra, 1)
    except ErroreApplicativo:
        return False
    return True


def dettaglio_accesso(sessione):
    """Identifica l’accesso nel riepilogo pubblico e nel gestionale."""
    return {
        "id": sessione.id, "titolo": sessione.visita.titolo,
        "inizio_utc": data_iso(sessione.inizio_utc), "modalita": sessione.visita.modalita,
        "durata_minuti": sessione.durata_minuti,
    }


def _partecipanti(dati):
    """Deriva i posti dalle categorie. I client precedenti possono inviare il solo totale."""
    if "quantita_tariffe" not in dati:
        posti = intero_positivo(dati.get("posti"), "posti")
        quantita = {"intero": posti}
    else:
        quantita = dati["quantita_tariffe"]
        if (not isinstance(quantita, dict) or quantita.keys() - CATEGORIE.keys()
                or any(type(q) is not int or not 0 <= q <= 10 for q in quantita.values())):
            raise ErroreApplicativo(400, "tariffe_non_valide", "Indica quantità intere per le categorie previste.")
        posti = persone_totali(quantita)
        if "posti" in dati and (type(dati["posti"]) is not int or dati["posti"] != posti):
            raise ErroreApplicativo(400, "tariffe_non_valide", "Il totale dei posti deve coincidere con le quantità.")
    if not 1 <= posti <= 10:
        raise ErroreApplicativo(400, "dati_non_validi", "Una prenotazione comprende da 1 a 10 persone.")
    return posti, quantita


def verifica_accompagnamento(quantita, posti, accompagnamento):
    """Controlla che bambini e junior abbiano un adulto nel gruppo."""
    if type(accompagnamento) is not bool:
        raise ErroreApplicativo(400, "dati_non_validi", "Conferma la presenza di un accompagnatore adulto.")
    minori = quantita.get("bambini", 0) + quantita.get("junior", 0)
    if minori and not quantita.get("famiglia"):
        if minori == posti:
            raise ErroreApplicativo(400, "accompagnamento_richiesto", "Includi un biglietto per l’adulto accompagnatore.")
        if not accompagnamento:
            raise ErroreApplicativo(400, "accompagnamento_richiesto", "Conferma la presenza di un adulto per bambini e junior.")


def _calcola_prenotazione(dati, sessione_id):
    posti, quantita = _partecipanti(dati)
    principale, occupati = sessione_con_disponibilita(sessione_id)
    modalita = principale.visita.modalita
    formula = dati.get("formula", FORMULA_BASE[modalita])
    if not isinstance(formula, str) or formula not in FORMULE or FORMULE[formula][1] != modalita:
        raise ErroreApplicativo(400, "formula_non_valida", "La formula non corrisponde alla sessione.")
    if dati.get("famiglia", False) is not False:
        raise ErroreApplicativo(400, "tariffe_non_valide", "Seleziona Famiglia 2+2 nelle quantità dei biglietti.")
    verifica_accompagnamento(quantita, posti, dati.get("accompagnamento", False))
    if modalita == "mostra" and quantita.get("intero", 0) != posti:
        raise ErroreApplicativo(400, "tariffe_non_valide", "L’ingresso alla sola mostra ha una tariffa unica.")
    audioguide = dati.get("audioguide", 0)
    if type(audioguide) is not int or not 0 <= audioguide <= posti or (audioguide and modalita != "autonoma"):
        raise ErroreApplicativo(400, "audioguide_non_valide", "Scegli da zero a un dispositivo per persona, solo per la visita autonoma.")
    verifica_accesso_prenotabile(principale, occupati, posti)
    accessi = [dettaglio_accesso(principale)]
    mostra_id = dati.get("sessione_mostra_id")
    if FORMULE[formula][2]:
        mostra_id = intero_positivo(mostra_id, "sessione_mostra_id")
        mostra, occupati_mostra = sessione_con_disponibilita(mostra_id)
        verifica_abbinamento(principale, mostra)
        _verifica_accesso(mostra, occupati_mostra, posti)
        accessi.append(dettaglio_accesso(mostra))
    elif mostra_id is not None:
        raise ErroreApplicativo(400, "formula_non_valida", "La formula selezionata prevede un solo accesso.")

    riepilogo = {
        "formula": formula, "etichetta_formula": FORMULE[formula][0], "posti": posti,
        "audioguide": audioguide, "accessi": accessi, **importi(voci_correnti(), formula, posti, audioguide, quantita),
    }
    riepilogo["riferimento_preventivo"] = riferimento_preventivo(riepilogo["dettaglio_tariffe"])
    return riepilogo, mostra_id


def preventivo(dati):
    """Mostra il totale previsto senza riservare posti."""
    riepilogo, _ = _calcola_prenotazione(dati, intero_positivo(dati.get("sessione_id"), "sessione_id"))
    return riepilogo


def righe_da_riepilogo(riepilogo):
    """Copia le righe nel database insieme alla prenotazione, nella stessa transazione."""
    return [
        RigaTariffaria(posizione=posizione, **riga)
        for posizione, riga in enumerate(riepilogo["dettaglio_tariffe"], start=1)
    ]


def prenota(dati):
    """Ricalcola disponibilità e totale e conferma entrambi gli accessi con un solo commit."""
    campo = "sessione_id" if "sessione_id" in dati else "visita_id"
    sessione_id = intero_positivo(dati.get(campo), campo)
    if "sessione_id" in dati and "visita_id" in dati:
        raise ErroreApplicativo(400, "dati_non_validi", "Invia un solo identificativo della sessione.")
    nome = testo_obbligatorio(dati, "nome", 120)
    email = email_normalizzata(dati)
    codice = secrets.token_urlsafe(16)

    try:
        with transazione_scrittura():
            riepilogo, mostra_id = _calcola_prenotazione(dati, sessione_id)
            totale = dati.get("totale_cent", riepilogo["totale_cent"])
            riferimento = dati.get("riferimento_preventivo", riepilogo["riferimento_preventivo"])
            if (type(totale) is not int or totale != riepilogo["totale_cent"]
                    or riferimento != riepilogo["riferimento_preventivo"]):
                raise ErroreApplicativo(409, "totale_modificato", "Il totale è cambiato. Aggiorna il riepilogo.")
            db.session.add(Prenotazione(
                sessione_id=sessione_id, sessione_mostra_id=mostra_id,
                nome=nome, email=email, codice_hash=hash_codice(codice), creata_il=ora_utc(),
                righe_tariffarie=righe_da_riepilogo(riepilogo),
                **{campo: riepilogo[campo] for campo in (
                    "formula", "posti", "audioguide", "prezzo_persona_cent", "prezzo_audioguida_cent", "totale_cent",
                )},
            ))
    except IntegrityError as errore:
        if getattr(errore.orig, "sqlite_errorcode", None) != sqlite3.SQLITE_CONSTRAINT_UNIQUE:
            raise
        raise ErroreApplicativo(
            503, "codice_indisponibile", "Impossibile assegnare un codice. Riprova tra poco."
        ) from errore
    return {"codice": codice, campo: sessione_id, **riepilogo, "messaggio_pagamento": MESSAGGIO_PAGAMENTO}


def credenziali_prenotazione(dati):
    """Prepara la stessa coppia codice ed email per feedback e annullamento."""
    codice = testo_obbligatorio(dati, "codice", 22)
    if not FORMATO_CODICE.fullmatch(codice):
        raise ErroreApplicativo(400, "dati_non_validi", "Il codice deve avere 22 caratteri validi.")
    return hash_codice(codice), email_normalizzata(dati)


def identifica_prenotazione(credenziali):
    """Cerca la prenotazione senza distinguere quale credenziale non corrisponde."""
    codice, email = credenziali
    prenotazione = db.session.scalar(select(Prenotazione).where(
        Prenotazione.codice_hash == codice, Prenotazione.email == email,
    ))
    if prenotazione is None:
        raise ErroreApplicativo(404, "prenotazione_inesistente", "Codice o email non corrispondenti.")
    return prenotazione


def annulla(dati):
    """Libera i posti e conserva la prenotazione annullata nello storico."""
    credenziali = credenziali_prenotazione(dati)
    with transazione_scrittura():
        prenotazione = identifica_prenotazione(credenziali)
        if prenotazione.annullata_il is not None:
            return
        adesso = ora_utc()
        if db.session.get(Sessione, prenotazione.sessione_id).inizio_utc <= adesso:
            raise ErroreApplicativo(409, "visita_iniziata", "La visita è già iniziata.")
        prenotazione.annullata_il = adesso


def interpreta_orario(dati):
    """Converte un orario di Roma in UTC, rifiutando salti e ripetizioni dell'ora."""
    valore = testo_obbligatorio(dati, "inizio_locale", 16)
    try:
        locale = datetime.strptime(valore, "%Y-%m-%dT%H:%M")
        if locale.isoformat(timespec="minutes") != valore:
            raise ValueError
        candidati = {
            locale.replace(tzinfo=FUSO_MUSEO, fold=fold).astimezone(UTC)
            for fold in (0, 1)
        }
        validi = [
            istante for istante in candidati
            if istante.astimezone(FUSO_MUSEO).replace(tzinfo=None) == locale
        ]
    except (ValueError, OverflowError) as errore:
        raise ErroreApplicativo(400, "dati_non_validi", "Usa una data e un orario validi.") from errore

    if len(validi) != 1:
        raise ErroreApplicativo(
            400, "orario_non_valido", "L'orario è ambiguo o inesistente a causa del cambio dell'ora."
        )
    return validi[0].replace(tzinfo=None)


def _campi_appuntamento_legacy(dati, *, parziale):
    """Estrae i campi ammessi per la creazione o la modifica di una visita."""
    ammessi = {"titolo", "descrizione", "inizio_locale", "capienza"}
    if not dati or dati.keys() - ammessi:
        raise ErroreApplicativo(400, "dati_non_validi", "Invia i campi previsti per la visita.")

    valori = {}
    if "titolo" in dati or not parziale:
        valori["titolo"] = testo_obbligatorio(dati, "titolo", 120)
    if "descrizione" in dati or not parziale:
        valori["descrizione"] = testo_obbligatorio(dati, "descrizione", 2000)
    if "inizio_locale" in dati or not parziale:
        valori["inizio_utc"] = interpreta_orario(dati)
    if "capienza" in dati or not parziale:
        valori["capienza"] = intero_positivo(dati.get("capienza"), "capienza")
    return valori


def crea_appuntamento_legacy(dati):
    """Salva un appuntamento futuro e restituisce la sua disponibilità iniziale."""
    from .orari import verifica_apertura

    valori = _campi_appuntamento_legacy(dati, parziale=False)
    with transazione_scrittura():
        if valori["inizio_utc"] <= ora_utc():
            raise ErroreApplicativo(400, "dati_non_validi", "Inserisci una data futura.")
        verifica_apertura(valori["inizio_utc"], 75, "autonoma")
        tipo = Visita(
            titolo=valori["titolo"], descrizione=valori["descrizione"],
            capienza_predefinita=valori["capienza"],
        )
        sessione = Sessione(visita=tipo, inizio_utc=valori["inizio_utc"], capienza=valori["capienza"])
        db.session.add(sessione)
        db.session.flush()
        return rappresenta_appuntamento_legacy(sessione, occupati=0)


def modifica_appuntamento_legacy(visita_id, dati):
    """Controlla lo stato e i posti già occupati prima di aggiornare la visita."""
    from .orari import verifica_apertura

    valori = _campi_appuntamento_legacy(dati, parziale=True)
    with transazione_scrittura():
        visita, occupati = sessione_con_disponibilita(visita_id)
        if visita.visita.modalita != "autonoma":
            raise ErroreApplicativo(409, "sessione_specializzata", "Modifica questa sessione dal calendario del gestionale.")
        verifica_modifica_sessione(visita, occupati, valori)
        inizio = valori.get("inizio_utc", visita.inizio_utc)
        if inizio != visita.inizio_utc:
            verifica_apertura(inizio, visita.durata_minuti, visita.visita.modalita)
        campi_comuni = valori.keys() & {"titolo", "descrizione"}
        if campi_comuni:
            totale = db.session.scalar(select(func.count()).where(Sessione.visita_id == visita.visita_id))
            if totale > 1:
                raise ErroreApplicativo(409, "visita_condivisa", "Modifica i campi comuni dalla tipologia di visita.")
            for campo in campi_comuni:
                setattr(visita.visita, campo, valori.pop(campo))
        aggiorna_sessione(visita, valori)
        return rappresenta_appuntamento_legacy(visita, occupati)


def rappresenta_prenotazione(prenotazione, *, economica=True):
    """Separa i dati operativi dagli importi riservati all’amministratore."""
    accessi = [dettaglio_accesso(db.session.get(Sessione, prenotazione.sessione_id))]
    if prenotazione.sessione_mostra_id:
        accessi.append(dettaglio_accesso(db.session.get(Sessione, prenotazione.sessione_mostra_id)))
    dati = {
        "id": prenotazione.id, "nome": prenotazione.nome, "email": prenotazione.email,
        "posti": prenotazione.posti, "formula": prenotazione.formula, "audioguide": prenotazione.audioguide,
        "etichetta_formula": FORMULE.get(prenotazione.formula, ("Storica",))[0],
        "accessi": accessi, "tariffe_legacy": not prenotazione.righe_tariffarie,
        "stato": "annullata" if prenotazione.annullata_il else "attiva",
        "creata_il": data_iso(prenotazione.creata_il),
    }
    if economica:
        dati.update(
            totale_cent=prenotazione.totale_cent, prezzo_persona_cent=prenotazione.prezzo_persona_cent,
            prezzo_audioguida_cent=prenotazione.prezzo_audioguida_cent,
            dettaglio_tariffe=[riga.rappresenta() for riga in prenotazione.righe_tariffarie],
        )
    else:
        categorie = {**CATEGORIE, "solo_mostra": "Solo mostra"}
        dati["biglietti"] = [
            {"codice": riga.codice, "etichetta": categorie[riga.codice], "quantita": riga.quantita}
            for riga in prenotazione.righe_tariffarie if riga.codice in categorie
        ]
    return dati


def elenco_prenotazioni(sessione_id, *, economica=True):
    """Restituisce anche le prenotazioni che abbinano una mostra."""
    if db.session.get(Sessione, sessione_id) is None:
        raise ErroreApplicativo(404, "visita_inesistente", "Visita non trovata.")
    query = select(Prenotazione).options(selectinload(Prenotazione.righe_tariffarie))
    query = query.where(prenotazioni_della_sessione(sessione_id))
    query = query.order_by(Prenotazione.creata_il.desc(), Prenotazione.id.desc())
    return [rappresenta_prenotazione(p, economica=economica) for p in db.session.scalars(query)]


def _sessioni_panorama(periodo, da, a, modalita, categoria):
    from .pianificazione import limiti_giorno

    adesso = ora_utc()
    oggi = data_locale(adesso)
    query = select(Sessione.id, Sessione.inizio_utc, Sessione.capienza).join(Visita)
    intervalli = {"oggi": 1, "7": 7, "30": 30}
    if periodo in intervalli:
        ultimo = oggi + timedelta(days=intervalli[periodo] - 1)
        da, a = oggi.isoformat(), ultimo.isoformat()
    elif periodo == "personalizzato":
        inizio, fine = leggi_data(da), leggi_data(a)
        if fine < inizio:
            raise ErroreApplicativo(400, "periodo_non_valido", "La data finale deve seguire quella iniziale.")
    elif periodo == "futuro":
        return _filtra_tipo(query.where(Sessione.inizio_utc > adesso), modalita, categoria)
    else:
        raise ErroreApplicativo(400, "periodo_non_valido", "Scegli un periodo della panoramica.")
    query = query.where(Sessione.inizio_utc >= limiti_giorno(da)[0], Sessione.inizio_utc < limiti_giorno(a)[1])
    return _filtra_tipo(query, modalita, categoria)


def _filtra_tipo(query, modalita, categoria):
    if modalita:
        if modalita not in {"autonoma", "guidata", "mostra"}:
            raise ErroreApplicativo(400, "modalita_non_valida", "Scegli una modalità del museo.")
        query = query.where(Visita.modalita == modalita)
    if categoria:
        query = query.where(Visita.categoria == categoria)
    return query


def indicatori_dashboard(periodo="futuro", da=None, a=None, modalita="", categoria="", *, economica=True):
    """Conta ordini e importi una volta e attribuisce i posti a ogni accesso selezionato."""
    selezione = _sessioni_panorama(periodo, da, a, modalita, categoria).subquery()
    # La lettura SQLite mantiene la stessa fotografia per indicatori e conteggi per fascia.
    db.session.connection().exec_driver_sql("BEGIN")
    id_sessioni = select(selezione.c.id)
    primaria = Prenotazione.sessione_id.in_(id_sessioni)
    secondaria = Prenotazione.sessione_mostra_id.in_(id_sessioni)
    query = select(
        func.count(), func.coalesce(func.sum(Prenotazione.posti), 0),
        func.coalesce(func.sum(case((primaria, Prenotazione.audioguide), else_=0)), 0),
    ).where(or_(primaria, secondaria), Prenotazione.annullata_il.is_(None))
    if economica:
        query = query.add_columns(func.coalesce(func.sum(Prenotazione.totale_cent), 0))
    prenotazioni, partecipanti, audioguide, *totale = db.session.execute(query).one()
    attive = select(func.count()).where(
        prenotazioni_della_sessione(Sessione.id), Prenotazione.annullata_il.is_(None),
    ).correlate(Sessione).scalar_subquery()
    righe = db.session.execute(
        select(Sessione.inizio_utc, Sessione.capienza, posti_attivi_sessione(), attive).where(Sessione.id.in_(id_sessioni))
    ).all()
    capienza = sum(riga[1] for riga in righe)
    accessi = sum(riga[2] for riga in righe)
    fasce = {}
    for istante, _, _, conteggio in righe:
        ora = istante.replace(tzinfo=UTC).astimezone(FUSO_MUSEO).strftime("%H:%M")
        fasce[ora] = fasce.get(ora, 0) + conteggio
    dati = {
        "visite_future": len(righe), "prenotazioni_attive": prenotazioni,
        "posti_prenotati": partecipanti, "posti_totali": capienza, "posti_disponibili": capienza - accessi,
        "tasso_occupazione": round(accessi / capienza * 100, 1) if capienza else None,
        "audioguide": audioguide,
        "per_fascia": [{"ora": ora, "prenotazioni": fasce[ora]} for ora in sorted(fasce) if fasce[ora]],
    }

    if economica:
        dati["totale_previsto_cent"] = totale[0]
    else:
        dati["prenotazioni_annullate"] = db.session.scalar(select(func.count()).where(
            or_(primaria, secondaria), Prenotazione.annullata_il.is_not(None),
        ))
    return dati


def aggiorna_sessione(sessione, valori):
    """Applica le modifiche dopo aver escluso appuntamenti duplicati."""
    inizio = valori.get("inizio_utc", sessione.inizio_utc)
    if inizio != sessione.inizio_utc:
        duplicata = db.session.scalar(select(Sessione.id).where(
            Sessione.visita_id == sessione.visita_id, Sessione.inizio_utc == inizio
        ))
        if duplicata is not None:
            raise ErroreApplicativo(409, "sessione_duplicata", "Una sessione esiste già a questo orario.")
    for campo, valore in valori.items():
        setattr(sessione, campo, valore)


def verifica_modifica_sessione(sessione, occupati, valori):
    """Tutela lo storico e i posti già confermati durante una modifica."""
    adesso = ora_utc()
    inizio = valori.get("inizio_utc", sessione.inizio_utc)
    if sessione.inizio_utc <= adesso:
        raise ErroreApplicativo(409, "visita_iniziata", "Una visita già iniziata resta nello storico.")
    if inizio <= adesso:
        raise ErroreApplicativo(400, "dati_non_validi", "Inserisci una data futura.")
    if occupati and inizio != sessione.inizio_utc:
        raise ErroreApplicativo(409, "visita_prenotata", "Ci sono prenotazioni attive per questo orario.")
    if valori.get("capienza", sessione.capienza) < occupati:
        raise ErroreApplicativo(409, "capienza_insufficiente", "La capienza è inferiore ai posti già prenotati.")
