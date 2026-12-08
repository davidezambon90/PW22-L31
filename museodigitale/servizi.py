"""Regole applicative e transazioni per visite e prenotazioni."""

import hashlib
import re
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import and_, func, select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import joinedload

from .modelli import Prenotazione, Sessione, Visita, db

FUSO_MUSEO = ZoneInfo("Europe/Rome")
MASSIMO_INTERO_SQLITE = 2**63 - 1
FORMATO_EMAIL = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
FORMATO_CODICE = re.compile(r"[A-Za-z0-9_-]{22}")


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


def _email_normalizzata(dati):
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


def posti_attivi_sessione():
    """Conta i posti attivi della sessione selezionata dalla query esterna."""
    return (
        select(func.coalesce(func.sum(Prenotazione.posti), 0))
        .where(Prenotazione.sessione_id == Sessione.id, Prenotazione.annullata_il.is_(None))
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
    riga = db.session.execute(select(Sessione, posti_attivi_sessione()).where(Sessione.id == sessione_id)).one_or_none()
    if riga is None:
        raise ErroreApplicativo(404, "visita_inesistente", "Visita non trovata.")
    return riga


def hash_codice(codice):
    return hashlib.sha256(codice.encode("ascii")).hexdigest()


def prenota(dati):
    """Conferma i posti solo dopo il commit della prenotazione."""
    # Il vecchio campo visita_id indicava un appuntamento, oggi chiamato sessione.
    campo = "sessione_id" if "sessione_id" in dati else "visita_id"
    sessione_id = intero_positivo(dati.get(campo), campo)
    if "sessione_id" in dati and "visita_id" in dati:
        raise ErroreApplicativo(400, "dati_non_validi", "Invia un solo identificativo della sessione.")
    posti = intero_positivo(dati.get("posti"), "posti")
    nome = testo_obbligatorio(dati, "nome", 120)
    email = _email_normalizzata(dati)
    codice = secrets.token_urlsafe(16)

    try:
        with transazione_scrittura():
            sessione, occupati = sessione_con_disponibilita(sessione_id)
            adesso = ora_utc()
            if sessione.inizio_utc <= adesso:
                raise ErroreApplicativo(409, "visita_iniziata", "La visita è già iniziata.")
            if posti > sessione.capienza - occupati:
                raise ErroreApplicativo(
                    409, "posti_insufficienti", "I posti richiesti non sono più disponibili."
                )
            db.session.add(Prenotazione(
                sessione_id=sessione_id,
                nome=nome,
                email=email,
                posti=posti,
                codice_hash=hash_codice(codice),
                creata_il=adesso,
            ))
    except IntegrityError as errore:
        # Il vincolo UNIQUE protegge anche da un'eventuale collisione del codice.
        if getattr(errore.orig, "sqlite_errorcode", None) != sqlite3.SQLITE_CONSTRAINT_UNIQUE:
            raise
        raise ErroreApplicativo(
            503, "codice_indisponibile", "Impossibile assegnare un codice. Riprova tra poco."
        ) from errore
    return {"codice": codice, campo: sessione_id, "posti": posti}


def annulla(dati):
    """Libera i posti e conserva la prenotazione annullata nello storico."""
    codice = testo_obbligatorio(dati, "codice", 22)
    if not FORMATO_CODICE.fullmatch(codice):
        raise ErroreApplicativo(400, "dati_non_validi", "Il codice deve avere 22 caratteri validi.")
    email = _email_normalizzata(dati)

    with transazione_scrittura():
        query = (
            select(Prenotazione, Sessione.inizio_utc)
            .join(Sessione)
            .where(Prenotazione.codice_hash == hash_codice(codice), Prenotazione.email == email)
        )
        riga = db.session.execute(query).one_or_none()
        if riga is None:
            raise ErroreApplicativo(404, "prenotazione_inesistente", "Codice o email non corrispondenti.")
        prenotazione, inizio = riga
        if prenotazione.annullata_il is not None:
            return
        adesso = ora_utc()
        if inizio <= adesso:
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
    valori = _campi_appuntamento_legacy(dati, parziale=False)
    with transazione_scrittura():
        if valori["inizio_utc"] <= ora_utc():
            raise ErroreApplicativo(400, "dati_non_validi", "Inserisci una data futura.")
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
    valori = _campi_appuntamento_legacy(dati, parziale=True)
    with transazione_scrittura():
        visita, occupati = sessione_con_disponibilita(visita_id)
        verifica_modifica_sessione(visita, occupati, valori)
        campi_comuni = valori.keys() & {"titolo", "descrizione"}
        if campi_comuni:
            totale = db.session.scalar(select(func.count()).where(Sessione.visita_id == visita.visita_id))
            if totale > 1:
                raise ErroreApplicativo(409, "visita_condivisa", "Modifica i campi comuni dalla tipologia di visita.")
            for campo in campi_comuni:
                setattr(visita.visita, campo, valori.pop(campo))
        aggiorna_sessione(visita, valori)
        return rappresenta_appuntamento_legacy(visita, occupati)


def elenco_prenotazioni(sessione_id):
    """Restituisce le prenotazioni attive e annullate per una sessione."""
    if db.session.get(Sessione, sessione_id) is None:
        raise ErroreApplicativo(404, "visita_inesistente", "Visita non trovata.")
    query = (
        select(Prenotazione)
        .where(Prenotazione.sessione_id == sessione_id)
        .order_by(Prenotazione.creata_il.desc(), Prenotazione.id.desc())
    )
    return [
        {
            "id": prenotazione.id,
            "nome": prenotazione.nome,
            "email": prenotazione.email,
            "posti": prenotazione.posti,
            "stato": "annullata" if prenotazione.annullata_il else "attiva",
            "creata_il": data_iso(prenotazione.creata_il),
        }
        for prenotazione in db.session.scalars(query)
    ]


def indicatori_dashboard():
    """Calcola gli indicatori delle visite future da un'unica lettura SQLite."""
    query = (
        select(Sessione.capienza, func.count(Prenotazione.id), func.coalesce(func.sum(Prenotazione.posti), 0))
        .outerjoin(Prenotazione, and_(
            Prenotazione.sessione_id == Sessione.id,
            Prenotazione.annullata_il.is_(None),
        ))
        .where(Sessione.inizio_utc > ora_utc())
        .group_by(Sessione.id, Sessione.capienza)
    )
    righe = db.session.execute(query).all()
    capienza = sum(riga[0] for riga in righe)
    posti = sum(riga[2] for riga in righe)
    return {
        "visite_future": len(righe),
        "prenotazioni_attive": sum(riga[1] for riga in righe),
        "posti_prenotati": posti,
        "posti_totali": capienza,
        "tasso_occupazione": round(posti / capienza * 100, 1) if capienza else None,
    }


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
