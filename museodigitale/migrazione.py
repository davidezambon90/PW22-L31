"""Migrazione esplicita dal modello di appuntamenti a visite e sessioni."""

import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

import click
from flask.cli import with_appcontext
from sqlalchemy import inspect
from sqlalchemy.exc import SQLAlchemyError

from .modelli import db


def schema_precedente(connessione):
    """Riconosce il vecchio modello dalle colonne della tabella visite."""
    ispettore = inspect(connessione)
    return ispettore.has_table("visite") and any(
        campo["name"] == "inizio_utc" for campo in ispettore.get_columns("visite")
    )


def salva_backup(percorso):
    """Copia SQLite in modo coerente, includendo eventuali dati nel WAL."""
    data = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    with NamedTemporaryFile(
        prefix=f"{percorso.stem}.backup-{data}-", suffix=".sqlite3",
        dir=percorso.parent, delete=False,
    ) as file:
        destinazione = Path(file.name)
    try:
        # La connessione di migrazione ha già riservato la scrittura.
        with closing(sqlite3.connect(percorso)) as sorgente:
            with closing(sqlite3.connect(destinazione)) as backup:
                sorgente.backup(backup)
    except (OSError, sqlite3.Error):
        destinazione.unlink(missing_ok=True)
        raise
    return destinazione


def _converti_schema(connessione):
    """Crea le nuove tabelle e copia gli ID dai record precedenti."""
    connessione.exec_driver_sql("ALTER TABLE prenotazioni RENAME TO prenotazioni_legacy")
    connessione.exec_driver_sql("ALTER TABLE visite RENAME TO visite_legacy")
    db.metadata.create_all(connessione)
    connessione.exec_driver_sql("""
        INSERT INTO visite (id, titolo, descrizione, categoria, durata_minuti, capienza_predefinita)
        SELECT id, titolo, descrizione, 'Patrimonio marittimo', 60, capienza
        FROM visite_legacy
    """)
    connessione.exec_driver_sql("""
        INSERT INTO sessioni (id, visita_id, inizio_utc, capienza)
        SELECT id, id, inizio_utc, capienza FROM visite_legacy
    """)
    connessione.exec_driver_sql("""
        INSERT INTO prenotazioni
            (id, sessione_id, nome, email, posti, codice_hash, creata_il, annullata_il)
        SELECT id, visita_id, nome, email, posti, codice_hash, creata_il, annullata_il
        FROM prenotazioni_legacy
    """)
    if connessione.exec_driver_sql("PRAGMA foreign_key_check").first():
        raise click.ClickException("Migrazione interrotta per chiavi esterne incoerenti.")
    connessione.exec_driver_sql("DROP TABLE prenotazioni_legacy")
    connessione.exec_driver_sql("DROP TABLE visite_legacy")


@click.command("migrate-db")
@with_appcontext
def migra_db():
    """Salva un backup e converte il database precedente in un'unica transazione."""
    percorso = Path(db.engine.url.database)
    if not percorso.is_file():
        raise click.ClickException("Database assente. Per un'installazione nuova usa init-db.")
    destinazione = None
    try:
        with db.engine.begin() as connessione:
            connessione.exec_driver_sql("BEGIN IMMEDIATE")
            if not schema_precedente(connessione):
                tabelle = set(inspect(connessione).get_table_names())
                if set(db.metadata.tables) <= tabelle:
                    click.echo("Schema già aggiornato.")
                    return
                raise click.ClickException("Schema non riconosciuto. Verifica il file SQLite.")
            destinazione = salva_backup(percorso)
            _converti_schema(connessione)
    except (SQLAlchemyError, OSError, sqlite3.Error) as errore:
        nota = f" Backup disponibile in {destinazione}." if destinazione else ""
        raise click.ClickException(f"Migrazione interrotta. Il database precedente è conservato.{nota}") from errore
    click.echo(f"Migrazione completata. Backup SQLite: {destinazione}")
