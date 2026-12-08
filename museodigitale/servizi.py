"""Regole applicative e transazioni per visite e prenotazioni."""

import hashlib
import re
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, OperationalError

from .modelli import Prenotazione, Visita, db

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
def scrittura_visite():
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


def _posti_attivi():
    """Conta i posti attivi della visita selezionata dalla query esterna."""
    return (
        select(func.coalesce(func.sum(Prenotazione.posti), 0))
        .where(Prenotazione.visita_id == Visita.id, Prenotazione.annullata_il.is_(None))
        .correlate(Visita)
        .scalar_subquery()
    )


def rappresenta_visita(visita, occupati):
    return {
        "id": visita.id,
        "titolo": visita.titolo,
        "descrizione": visita.descrizione,
        "inizio_utc": data_iso(visita.inizio_utc),
        "capienza": visita.capienza,
        "disponibilita": visita.capienza - occupati,
    }


def elenco_visite(*, solo_future):
    """Legge visite e disponibilità con un'unica query."""
    query = select(Visita, _posti_attivi()).order_by(Visita.inizio_utc, Visita.id)
    if solo_future:
        query = query.where(Visita.inizio_utc > ora_utc())
    return [rappresenta_visita(visita, occupati) for visita, occupati in db.session.execute(query)]


def visita_con_disponibilita(visita_id):
    """Carica una visita e la somma dei posti attivi."""
    riga = db.session.execute(select(Visita, _posti_attivi()).where(Visita.id == visita_id)).one_or_none()
    if riga is None:
        raise ErroreApplicativo(404, "visita_inesistente", "Visita non trovata.")
    return riga


def _codice_hash(codice):
    return hashlib.sha256(codice.encode("ascii")).hexdigest()


def prenota(dati):
    """Conferma i posti solo dopo il commit della prenotazione."""
    visita_id = intero_positivo(dati.get("visita_id"), "visita_id")
    posti = intero_positivo(dati.get("posti"), "posti")
    nome = testo_obbligatorio(dati, "nome", 120)
    email = _email_normalizzata(dati)
    codice = secrets.token_urlsafe(16)

    try:
        with scrittura_visite():
            visita, occupati = visita_con_disponibilita(visita_id)
            adesso = ora_utc()
            if visita.inizio_utc <= adesso:
                raise ErroreApplicativo(409, "visita_iniziata", "La visita è già iniziata.")
            if posti > visita.capienza - occupati:
                raise ErroreApplicativo(
                    409, "posti_insufficienti", "I posti richiesti non sono più disponibili."
                )
            db.session.add(Prenotazione(
                visita_id=visita_id,
                nome=nome,
                email=email,
                posti=posti,
                codice_hash=_codice_hash(codice),
                creata_il=adesso,
            ))
    except IntegrityError as errore:
        # Il vincolo UNIQUE protegge anche da un'eventuale collisione del codice.
        if getattr(errore.orig, "sqlite_errorcode", None) != sqlite3.SQLITE_CONSTRAINT_UNIQUE:
            raise
        raise ErroreApplicativo(
            503, "codice_indisponibile", "Impossibile assegnare un codice. Riprova tra poco."
        ) from errore
    return {"codice": codice, "visita_id": visita_id, "posti": posti}


def annulla(dati):
    """Libera i posti e conserva la prenotazione annullata nello storico."""
    codice = testo_obbligatorio(dati, "codice", 22)
    if not FORMATO_CODICE.fullmatch(codice):
        raise ErroreApplicativo(400, "dati_non_validi", "Il codice deve avere 22 caratteri validi.")
    email = _email_normalizzata(dati)

    with scrittura_visite():
        query = (
            select(Prenotazione, Visita.inizio_utc)
            .join(Visita)
            .where(Prenotazione.codice_hash == _codice_hash(codice), Prenotazione.email == email)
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
