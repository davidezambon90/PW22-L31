"""Configurazione e avvio di MuseoDigitale."""

import os
import sqlite3
from datetime import timedelta
from pathlib import Path

import click
from flask import Flask
from flask.cli import with_appcontext
from sqlalchemy import URL, event

from .tariffe import inizializza_listino
from .migrazione import migra_db, schema_precedente
from .modelli import db
from .orari import inizializza_orari


def _abilita_chiavi_esterne(connessione, _record):
    """SQLite richiede l'attivazione delle chiavi esterne su ogni connessione."""
    connessione.execute("PRAGMA foreign_keys = ON").close()
    connessione.create_function("casefold", 1, str.casefold, deterministic=True)


def create_app(config=None):
    """Configura Flask, il file SQLite e i comandi da terminale."""
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        DATABASE_PATH=os.environ.get("DATABASE_PATH")
        or str(Path(app.instance_path) / "museo.sqlite3"),
        SQLITE_TIMEOUT=3.0,
        MUSEO_AMBIENTE_DEMO=os.environ.get("MUSEO_AMBIENTE_DEMO") == "1",
        SECRET_KEY=os.environ.get("SECRET_KEY"),
        MAX_CONTENT_LENGTH=16 * 1024,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("SESSION_COOKIE_SECURE") == "1",
        PERMANENT_SESSION_LIFETIME=timedelta(hours=2),
        SESSION_REFRESH_EACH_REQUEST=False,
    )
    if config:
        app.config.update(config)
    if not app.config["SECRET_KEY"]:
        raise RuntimeError("Imposta la variabile SECRET_KEY prima di avviare MuseoDigitale.")

    percorso = Path(app.config["DATABASE_PATH"]).expanduser().resolve()
    percorso.parent.mkdir(parents=True, exist_ok=True)
    app.config["SQLALCHEMY_DATABASE_URI"] = URL.create("sqlite", database=str(percorso))
    # Il driver lascia al servizio il controllo del BEGIN IMMEDIATE delle scritture.
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
        # Le eccezioni SQL non devono registrare email o credenziali nei log.
        "hide_parameters": True,
        "connect_args": {
            "autocommit": sqlite3.LEGACY_TRANSACTION_CONTROL,
            "timeout": app.config["SQLITE_TIMEOUT"],
        }
    }

    db.init_app(app)
    with app.app_context():
        event.listen(db.engine, "connect", _abilita_chiavi_esterne)

    from .autenticazione import crea_admin
    from .dimostrazione import carica_demo
    from .integrita import verifica_dati
    from .reset_demo import reset_demo
    from .rotte import api, pagine
    from .utenti import crea_utenti_demo

    app.register_blueprint(pagine)
    app.register_blueprint(api)
    app.cli.add_command(inizializza_db)
    app.cli.add_command(migra_db)
    app.cli.add_command(crea_admin)
    app.cli.add_command(crea_utenti_demo)
    app.cli.add_command(carica_demo)
    app.cli.add_command(reset_demo)
    app.cli.add_command(verifica_dati)
    return app


@click.command("init-db")
@with_appcontext
def inizializza_db():
    """Crea le tabelle mancanti a partire dai modelli."""
    with db.engine.begin() as connessione:
        connessione.exec_driver_sql("BEGIN IMMEDIATE")
        if schema_precedente(connessione):
            raise click.ClickException("Schema precedente rilevato. Esegui prima migrate-db.")
        db.metadata.create_all(connessione)
        inizializza_orari(connessione)
        inizializza_listino(connessione)
    click.echo("Schema SQLite inizializzato.")
