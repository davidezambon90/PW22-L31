"""Migrazioni esplicite delle versioni SQLite del museo."""

import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

import click
from flask.cli import with_appcontext
from sqlalchemy import inspect
from sqlalchemy.exc import SQLAlchemyError

from .modelli import Feedback, OrarioMuseo, RichiestaInformazioni, RigaTariffaria, VoceListino, db
from .orari import inizializza_orari
from .tariffe import inizializza_listino


def schema_precedente(connessione):
    """Individua la prima tappa di migrazione necessaria."""
    ispettore = inspect(connessione)
    if not ispettore.has_table("visite"):
        return None
    colonne = {campo["name"] for campo in ispettore.get_columns("visite")}
    if "inizio_utc" in colonne:
        return "appuntamenti"
    if "modalita" not in colonne:
        return "sessioni"
    if not all(ispettore.has_table(tabella) for tabella in ("orari_museo", "richieste_informazioni")):
        return "servizi"
    if not ispettore.has_table("righe_tariffarie"):
        return "tariffe"
    if not ispettore.has_table("voci_listino"):
        return "listino"
    if _account_precedenti(connessione):
        return "utenti"
    if not ispettore.has_table("feedback"):
        return "feedback"
    return None


def _account_precedenti(connessione):
    ispettore = inspect(connessione)
    return (ispettore.has_table("amministratori") and
            "ruolo" not in {campo["name"] for campo in ispettore.get_columns("amministratori")})


def _estendi_account(connessione):
    """Aggiunge le colonne RBAC senza rinumerare gli account né riscrivere gli hash."""
    if not _account_precedenti(connessione):
        return
    for istruzione in (
        "ALTER TABLE amministratori ADD COLUMN nome_visualizzato VARCHAR(120)",
        "ALTER TABLE amministratori ADD COLUMN ruolo VARCHAR(16) NOT NULL DEFAULT 'amministratore' "
        "CHECK(ruolo IN ('amministratore', 'operatore', 'guida'))",
        "ALTER TABLE amministratori ADD COLUMN attivo BOOLEAN NOT NULL DEFAULT 1",
        "ALTER TABLE amministratori ADD COLUMN versione_sessione INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE amministratori ADD COLUMN guida_id INTEGER REFERENCES guide(id) ON DELETE RESTRICT "
        "CHECK((ruolo = 'guida' AND guida_id IS NOT NULL) OR (ruolo <> 'guida' AND guida_id IS NULL))",
        "CREATE UNIQUE INDEX ux_utenti_guida ON amministratori(guida_id)",
    ):
        connessione.exec_driver_sql(istruzione)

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
        INSERT INTO visite (id, titolo, descrizione, categoria, durata_minuti, capienza_predefinita, modalita)
        SELECT id, titolo, descrizione, 'Patrimonio marittimo', 60, capienza, 'guidata'
        FROM visite_legacy
    """)
    connessione.exec_driver_sql("""
        INSERT INTO sessioni (id, visita_id, inizio_utc, capienza, durata_minuti, ereditata)
        SELECT id, id, inizio_utc, capienza, 60, 1 FROM visite_legacy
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


def _estendi_schema(connessione):
    """Aggiunge i servizi museali conservando ID, hash e valori delle righe esistenti."""
    db.metadata.tables["guide"].create(connessione)
    db.metadata.tables["mostre_temporanee"].create(connessione)
    istruzioni = (
        "ALTER TABLE visite ADD COLUMN modalita VARCHAR(12) NOT NULL DEFAULT 'autonoma'",
        "UPDATE visite SET modalita = 'guidata'",
        "ALTER TABLE programmazioni ADD COLUMN durata_minuti INTEGER NOT NULL DEFAULT 75",
        "ALTER TABLE programmazioni ADD COLUMN guida_id INTEGER REFERENCES guide(id) ON DELETE RESTRICT",
        "ALTER TABLE sessioni ADD COLUMN durata_minuti INTEGER NOT NULL DEFAULT 75",
        "ALTER TABLE sessioni ADD COLUMN guida_id INTEGER REFERENCES guide(id) ON DELETE RESTRICT",
        "ALTER TABLE sessioni ADD COLUMN ereditata BOOLEAN NOT NULL DEFAULT 0",
        "UPDATE programmazioni SET durata_minuti = (SELECT durata_minuti FROM visite WHERE id = visita_id)",
        "UPDATE sessioni SET ereditata = 1, durata_minuti = (SELECT durata_minuti FROM visite WHERE id = visita_id)",
        "ALTER TABLE prenotazioni ADD COLUMN sessione_mostra_id INTEGER REFERENCES sessioni(id) ON DELETE RESTRICT",
        "ALTER TABLE prenotazioni ADD COLUMN formula VARCHAR(28) NOT NULL DEFAULT 'storica'",
        "ALTER TABLE prenotazioni ADD COLUMN audioguide INTEGER NOT NULL DEFAULT 0 CHECK(audioguide BETWEEN 0 AND posti)",
        "ALTER TABLE prenotazioni ADD COLUMN prezzo_persona_cent INTEGER",
        "ALTER TABLE prenotazioni ADD COLUMN prezzo_audioguida_cent INTEGER",
        "ALTER TABLE prenotazioni ADD COLUMN totale_cent INTEGER",
        "CREATE INDEX ix_sessioni_guida_inizio ON sessioni(guida_id, inizio_utc)",
        "CREATE INDEX ix_prenotazioni_mostra_annullamento ON prenotazioni(sessione_mostra_id, annullata_il)",
    )
    for istruzione in istruzioni:
        connessione.exec_driver_sql(istruzione)
    if connessione.exec_driver_sql("PRAGMA foreign_key_check").first():
        raise click.ClickException("Migrazione interrotta per chiavi esterne incoerenti.")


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
            versione = schema_precedente(connessione)
            if not versione:
                tabelle = set(inspect(connessione).get_table_names())
                if set(db.metadata.tables) <= tabelle:
                    click.echo("Schema già aggiornato.")
                    return
                raise click.ClickException("Schema non riconosciuto. Verifica il file SQLite.")
            destinazione = salva_backup(percorso)
            if versione == "appuntamenti":
                _converti_schema(connessione)
            elif versione == "sessioni":
                _estendi_schema(connessione)
            _estendi_account(connessione)
            if versione not in {"tariffe", "listino", "utenti", "feedback"}:
                OrarioMuseo.__table__.create(connessione, checkfirst=True)
                RichiestaInformazioni.__table__.create(connessione, checkfirst=True)
                inizializza_orari(connessione)
            # Gli ordini anteriori alla biglietteria restano senza righe ricostruite.
            if versione != "feedback":
                RigaTariffaria.__table__.create(connessione, checkfirst=True)
                VoceListino.__table__.create(connessione, checkfirst=True)
                inizializza_listino(connessione)
            Feedback.__table__.create(connessione, checkfirst=True)
            if connessione.exec_driver_sql("PRAGMA foreign_key_check").first():
                raise click.ClickException(f"Chiavi esterne incoerenti. Backup disponibile in {destinazione}.")
    except (SQLAlchemyError, OSError, sqlite3.Error) as errore:
        nota = f" Backup disponibile in {destinazione}." if destinazione else ""
        raise click.ClickException(f"Migrazione interrotta. Il database precedente è conservato.{nota}") from errore
    click.echo(f"Migrazione completata. Backup SQLite: {destinazione}")
