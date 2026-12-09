"""Verifiche di sola lettura per calendario, capienza, storico tariffario e feedback."""

from collections import Counter
from datetime import timedelta

import click
from flask.cli import with_appcontext
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from . import feedback, orari, servizi, tariffe
from .modelli import CAMPI_PUNTEGGIO, Feedback, Guida, MostraTemporanea, Prenotazione, Sessione, db


def _controlla_sessioni(sessioni, mostre, errori, legacy):
    """Controlla orari locali, capienza dichiarata e turni delle guide."""
    orari_settimanali = orari.settimana()
    guide = {guida.id for guida in db.session.scalars(select(Guida))}
    fasce = set()
    fine_turni = {}
    for sessione in sessioni.values():
        identificativo = f"Sessione {sessione.id}"
        if sessione.visita is None:
            continue  # La chiave mancante è già segnalata dal controllo SQLite.
        modalita = sessione.visita.modalita
        giorno = servizi.data_locale(sessione.inizio_utc)
        chiave = (sessione.visita_id, sessione.inizio_utc)
        if chiave in fasce:
            errori.append(f"{identificativo}: fascia duplicata.")
        fasce.add(chiave)

        esiti = legacy if sessione.ereditata else errori
        orario = orari_settimanali.get(giorno.isoweekday())
        errore = (orari._errore_apertura(sessione.inizio_utc, sessione.durata_minuti, modalita, orario)
                  if orario else ("orario_mancante", "orario non configurato"))
        if errore:
            esiti.append(f"{identificativo}: {errore[1]}.")
        if modalita == "mostra":
            mostra = mostre.get(sessione.visita_id)
            if mostra is None or not mostra.data_inizio <= giorno <= mostra.data_fine:
                esiti.append(f"{identificativo}: fuori dal periodo della mostra.")
        if modalita == "guidata" and sessione.guida_id not in guide:
            esiti.append(f"{identificativo}: guida non assegnata.")
        if sessione.guida_id is not None:
            termine, precedente = fine_turni.get(sessione.guida_id, (sessione.inizio_utc, None))
            if sessione.inizio_utc < termine:
                errori.append(f"{identificativo}: sovrapposta alla sessione {precedente} per la guida {sessione.guida_id}.")
            fine = sessione.inizio_utc + timedelta(minutes=sessione.durata_minuti)
            if fine > termine:
                fine_turni[sessione.guida_id] = (fine, sessione.id)


def _verifica_righe(ordine):
    """Usa esclusivamente gli importi salvati, anche per ordini con vecchie tariffe."""
    righe = ordine.righe_tariffarie
    if not righe:
        return ["righe tariffarie mancanti"]
    problemi = []
    per_codice = {riga.codice: riga for riga in righe}
    if len(per_codice) != len(righe):
        problemi.append("voci tariffarie duplicate")
    if sum(riga.quantita * riga.prezzo_unitario_cent for riga in righe) != ordine.totale_cent:
        problemi.append("totale diverso dalla somma delle righe")
    modalita, supplementi = tariffe.FORMULE[ordine.formula][1], tariffe.FORMULE[ordine.formula][3]
    ingressi = {"solo_mostra"} if modalita == "mostra" else tariffe.CATEGORIE.keys()
    quantita = {codice: riga.quantita for codice, riga in per_codice.items() if codice in ingressi}
    ammessi = set(ingressi) | set(supplementi) | ({"audioguida"} if modalita == "autonoma" else set())
    # Il vecchio sconto è facoltativo nello storico e appartiene soltanto alla formula guidata + mostra.
    if ordine.formula == "guidato_mostra" and tariffe.SCONTO_STORICO in per_codice:
        ammessi.add(tariffe.SCONTO_STORICO)
        sconto = per_codice[tariffe.SCONTO_STORICO]
        if sconto.quantita not in {1, ordine.posti} or sconto.prezzo_unitario_cent > 0:
            problemi.append("riga dello sconto storico incoerente")
    if per_codice.keys() - ammessi or tariffe.persone_totali(quantita) != ordine.posti:
        problemi.append("voci di ingresso o conteggio partecipanti incoerenti")
    if any(per_codice[c].prezzo_unitario_cent != 0 for c in tariffe.TARIFFE_GRATUITE & per_codice.keys()):
        problemi.append("tariffa gratuita diversa da zero")
    for codice in supplementi:
        riga = per_codice.get(codice)
        attese = {ordine.posti}
        if codice in tariffe.PER_PRENOTAZIONE:
            # Le righe non registrano la versione tariffaria: la vecchia guida era per persona.
            attese = {1, ordine.posti}
        if riga is None or riga.quantita not in attese:
            problemi.append(f"quantità incoerente per {codice}")
    audio = per_codice.get("audioguida")
    if (audio.quantita if audio else 0) != ordine.audioguide:
        problemi.append("quantità audioguide incoerente")
    return problemi


def _controlla_prenotazioni(sessioni, errori, legacy):
    occupati = Counter()
    query = select(Prenotazione).options(selectinload(Prenotazione.righe_tariffarie)).order_by(Prenotazione.id)
    for ordine in db.session.scalars(query):
        identificativo = f"Prenotazione {ordine.id}"
        principale = sessioni.get(ordine.sessione_id)
        mostra = sessioni.get(ordine.sessione_mostra_id)
        if principale is None or principale.visita is None:
            continue
        if ordine.annullata_il is None:
            occupati[principale.id] += ordine.posti
            if mostra:
                occupati[mostra.id] += ordine.posti
        storica = ordine.formula == "storica"
        esiti = legacy if storica else errori
        if not 1 <= ordine.posti <= 10:
            esiti.append(f"{identificativo}: numero partecipanti non valido.")
        if (ordine.creata_il >= principale.inizio_utc or
                (ordine.annullata_il is not None and
                 not ordine.creata_il <= ordine.annullata_il < principale.inizio_utc)):
            esiti.append(f"{identificativo}: date di creazione o annullamento incoerenti.")
        if storica:
            legacy.append(f"{identificativo}: ordine legacy senza listino completo.")
            continue
        formula = tariffe.FORMULE.get(ordine.formula)
        if (formula is None or formula[1] != principale.visita.modalita
                or formula[2] != bool(mostra)
                or (mostra and (mostra.visita is None or not servizi.abbinabili(principale, mostra)))):
            errori.append(f"{identificativo}: formula o abbinamento incompatibile.")
            continue
        for problema in _verifica_righe(ordine):
            errori.append(f"{identificativo}: {problema}.")
    for sessione in sessioni.values():
        if occupati[sessione.id] > sessione.capienza:
            errori.append(f"Sessione {sessione.id}: capienza superata ({occupati[sessione.id]}/{sessione.capienza}).")


def _controlla_feedback(sessioni, errori, riferimento):
    """Verifica le regole del questionario e la compatibilità con gli accessi registrati."""
    prenotazioni_risposte = set()
    for risposta, ordine in db.session.execute(
        select(Feedback, Prenotazione).outerjoin(Prenotazione, Prenotazione.id == Feedback.prenotazione_id)
    ):
        identificativo = f"Feedback {risposta.id}"
        if risposta.prenotazione_id in prenotazioni_risposte:
            errori.append(f"{identificativo}: prenotazione già valutata.")
        prenotazioni_risposte.add(risposta.prenotazione_id)
        punteggi = (getattr(risposta, campo) for campo in CAMPI_PUNTEGGIO)
        if any(type(valore) is not int or not 1 <= valore <= 5 for valore in punteggi):
            errori.append(f"{identificativo}: punteggio non valido.")
        if risposta.note is not None and (len(risposta.note) > 1000 or "\0" in risposta.note):
            errori.append(f"{identificativo}: osservazioni non valide.")
        if ordine is None:
            continue  # La chiave mancante è già segnalata da SQLite.
        if ordine.annullata_il is not None:
            errori.append(f"{identificativo}: prenotazione annullata.")
        accessi = [sessioni.get(ordine.sessione_id)]
        if ordine.sessione_mostra_id is not None:
            accessi.append(sessioni.get(ordine.sessione_mostra_id))
        if all(accessi) and risposta.creato_il < feedback.termine_accessi(*accessi):
            errori.append(f"{identificativo}: compilato prima del termine degli accessi.")
        if riferimento is not None and risposta.creato_il > riferimento:
            errori.append(f"{identificativo}: compilato dopo l'istante di riferimento.")


def controlla_integrita(*, riferimento_feedback=None):
    """Restituisce violazioni e osservazioni legacy senza scrivere sul database."""
    errori = [
        f"{tabella}, record {record}: riferimento mancante a {destinazione}."
        for tabella, record, destinazione, _ in db.session.connection().exec_driver_sql("PRAGMA foreign_key_check")
    ]
    legacy = []
    mostre = list(db.session.scalars(select(MostraTemporanea).order_by(MostraTemporanea.data_inizio, MostraTemporanea.id)))
    precedente = None
    for mostra in mostre:
        if precedente and mostra.data_inizio <= precedente.data_fine:
            errori.append(f"Mostre {precedente.id} e {mostra.id}: periodi sovrapposti.")
        if precedente is None or mostra.data_fine > precedente.data_fine:
            precedente = mostra
    sessioni = {s.id: s for s in db.session.scalars(select(Sessione).order_by(Sessione.inizio_utc, Sessione.id))}
    _controlla_sessioni(sessioni, {mostra.visita_id: mostra for mostra in mostre}, errori, legacy)
    _controlla_prenotazioni(sessioni, errori, legacy)
    _controlla_feedback(sessioni, errori, riferimento_feedback)
    return errori, legacy


def stampa_integrita(errori, legacy):
    for errore in errori:
        click.echo(f"Errore: {errore}")
    for avviso in legacy:
        click.echo(f"Legacy: {avviso}")
    click.echo(f"Integrità: {len(errori)} incongruenze, {len(legacy)} osservazioni legacy.")


@click.command("verifica-dati")
@with_appcontext
def verifica_dati():
    """Controlla il database SQLite senza modificarlo."""
    # Una singola fotografia SQLite anche se un altro processo aggiorna il database.
    db.session.connection().exec_driver_sql("BEGIN")
    errori, legacy = controlla_integrita()
    stampa_integrita(errori, legacy)
    if errori:
        raise click.ClickException("Verifica di integrità fallita.")
