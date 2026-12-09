"""Reset esplicito e transazionale del solo database dimostrativo."""

import json
import sqlite3
from collections import Counter
from datetime import timedelta
from hashlib import sha256
from pathlib import Path
from random import Random

import click
from flask import current_app
from flask.cli import with_appcontext
from sqlalchemy import delete, select
from sqlalchemy.exc import SQLAlchemyError

from . import feedback, servizi
from .dimostrazione import MARCA_RESET, genera_definitivo
from .integrita import controlla_integrita, stampa_integrita
from .migrazione import salva_backup
from .modelli import (
    Feedback, Guida, MostraTemporanea, Prenotazione, Programmazione, RichiestaInformazioni,
    RigaTariffaria, Sessione, Utente, Visita, db,
)

# Ordine di cancellazione dalle tabelle figlie alle tabelle padre.
OPERATIVE = (Feedback, RigaTariffaria, Prenotazione, Sessione, Programmazione, MostraTemporanea,
             Visita, Guida, RichiestaInformazioni)
PRIMO_CONTATTO = "atlante-contatto-1"


def _fotografia():
    """Firma tutte le righe operative per riconoscere solo un reset rimasto intatto."""
    impronta = sha256()
    conteggi = {}
    firma_salvata = None
    for modello in OPERATIVE:
        tabella = modello.__table__
        righe = [dict(riga) for riga in db.session.execute(
            select(tabella).order_by(*tabella.primary_key.columns)
        ).mappings()]
        conteggi[tabella.name] = len(righe)
        # Una tabella nuova e vuota conserva la firma dei dataset già riconosciuti.
        if modello is Feedback and not righe:
            continue
        if modello is RichiestaInformazioni:
            for riga in righe:
                codice = riga["codice_demo"] or ""
                if codice.startswith(MARCA_RESET) or codice == PRIMO_CONTATTO:
                    if codice.startswith(MARCA_RESET):
                        firma_salvata = codice
                    riga["codice_demo"] = PRIMO_CONTATTO
        impronta.update(json.dumps(righe, default=str, sort_keys=True).encode())
    firma = MARCA_RESET + impronta.hexdigest()[:23]
    return conteggi, firma, firma_salvata


def _riepilogo(oggi, riferimento):
    """Conta record e posti residui effettivi nei primi sette e trenta giorni."""
    conteggi, _, _ = _fotografia()
    for tabella, totale in conteggi.items():
        click.echo(f"{tabella}: {totale}")
    indicatori = feedback.panoramica(riferimento, storico_intero=True)
    click.echo(f"Prenotazioni idonee al feedback: {indicatori['prenotazioni_idonee']}.")
    if indicatori["tasso_risposta"] is not None:
        click.echo(f"Tasso di risposta: {indicatori['tasso_risposta']:.2f}%.")
    if indicatori["soddisfazione_media"] is not None:
        click.echo(f"Soddisfazione complessiva: {indicatori['soddisfazione_media']:.2f}/5.")
    formule = Counter(db.session.scalars(select(Prenotazione.formula)))
    annullate = db.session.scalar(select(db.func.count()).select_from(Prenotazione)
                                  .where(Prenotazione.annullata_il.is_not(None)))
    click.echo(f"Prenotazioni annullate: {annullate}")
    for formula, numero in sorted(formule.items()):
        click.echo(f"  {formula}: {numero}")
    fasce = [(servizi.data_locale(s.inizio_utc), s.capienza - n)
             for s, n in db.session.execute(select(Sessione, servizi.posti_attivi_sessione()))]
    storiche = sum(data < oggi for data, _ in fasce)
    odierne = sum(data == oggi for data, _ in fasce)
    click.echo(f"Sessioni storiche: {storiche}, della giornata: {odierne}, future: {len(fasce) - storiche - odierne}.")
    for giorni in (7, 30):
        posti = [liberi for data, liberi in fasce if oggi < data <= oggi + timedelta(days=giorni)]
        click.echo(f"Prossimi {giorni} giorni: {sum(posti)} posti residui su {sum(n > 0 for n in posti)} fasce disponibili.")


@click.command("reset-demo")
@click.option("--seed", type=int, default=42, show_default=True, help="Seed della distribuzione pseudocasuale.")
@click.option("--data-riferimento", metavar="AAAA-MM-GG", help="Data locale dello scenario, per impostazione predefinita oggi a Roma.")
@click.option("--tutti-dati-operativi", is_flag=True, help="Includi anche i record manuali, con una seconda conferma.")
@with_appcontext
def reset_demo(seed, data_riferimento, tutti_dati_operativi):
    """Salva un backup e rigenera il dataset demo dopo conferma esplicita."""
    if not current_app.config["MUSEO_AMBIENTE_DEMO"]:
        raise click.ClickException("Reset autorizzato solo con MUSEO_AMBIENTE_DEMO=1.")
    percorso = Path(db.engine.url.database)
    if not percorso.is_file():
        raise click.ClickException(f"Database assente: {percorso}. Esegui init-db.")
    backup = None
    try:
        oggi = servizi.leggi_data(data_riferimento) if data_riferimento else servizi.data_locale(servizi.ora_utc())
        if not 2 <= oggi.year <= 9998:
            raise click.ClickException("Data di riferimento fuori intervallo.")
        db.session.connection().exec_driver_sql("BEGIN")
        conteggi, firma, firma_salvata = _fotografia()
        db.session.rollback()
        click.echo(f"Database: {percorso}")
        click.echo("Record operativi presenti (le guide associate a un account saranno conservate):")
        for tabella, totale in conteggi.items():
            click.echo(f"  {tabella}: {totale}")
        if any(conteggi.values()) and firma != firma_salvata and not tutti_dati_operativi:
            raise click.ClickException("Dati manuali, modificati o di origine incerta. Nessuna eliminazione. "
                                       "Per un reset completo scegli esplicitamente --tutti-dati-operativi.")
        click.confirm("Confermi il reset del database indicato?", abort=True)
        if tutti_dati_operativi:
            conferma = click.prompt("Scrivi ELIMINA TUTTI I DATI OPERATIVI per confermare")
            if conferma != "ELIMINA TUTTI I DATI OPERATIVI":
                raise click.Abort()
        with servizi.transazione_scrittura():
            if _fotografia() != (conteggi, firma, firma_salvata):
                raise click.ClickException("I dati operativi sono cambiati durante la conferma. Ripeti il comando.")
            backup = salva_backup(percorso)
            click.echo(f"Backup SQLite: {backup}")
            # Mantiene le stesse righe Guida per gli account, attivi e disattivati.
            associate = select(Utente.guida_id).where(Utente.guida_id.is_not(None))
            guide = list(db.session.scalars(select(Guida).where(Guida.id.in_(associate)).order_by(Guida.id)))
            for modello in OPERATIVE:
                istruzione = delete(modello)
                if modello is Guida:
                    istruzione = istruzione.where(Guida.id.not_in(associate))
                db.session.execute(istruzione)
            if guide:
                click.echo(f"Profili guida associati conservati: {len(guide)}.")
            riferimento = genera_definitivo(oggi, Random(seed), Random(f"feedback:{seed}"), guide_conservate=guide)
            errori, legacy = controlla_integrita(riferimento_feedback=riferimento)
            stampa_integrita(errori, legacy)
            if errori:
                raise click.ClickException("Rigenerazione annullata. I dati precedenti sono stati conservati.")
            contatto = db.session.scalar(select(RichiestaInformazioni).where(RichiestaInformazioni.codice_demo == PRIMO_CONTATTO))
            contatto.codice_demo = _fotografia()[1]
            _riepilogo(oggi, riferimento)
        click.echo(f"Dataset rigenerato. Seed {seed}, data di riferimento {oggi}.")
    except (servizi.ErroreApplicativo, SQLAlchemyError, OSError, sqlite3.Error) as errore:
        raise click.ClickException(f"Rigenerazione interrotta. Dati precedenti conservati. {errore}") from errore
