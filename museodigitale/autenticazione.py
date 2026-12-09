"""Credenziali, sessione Flask e protezione CSRF del gestionale."""

import secrets

import click
from flask import request, session
from flask.cli import with_appcontext
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from .modelli import Utente, db
from .servizi import ErroreApplicativo, testo_obbligatorio


def leggi_username(dati):
    return testo_obbligatorio(dati, "username", 80).lower()


def nuovo_hash(password):
    """Applica la stessa politica al bootstrap, al cambio password e al reset."""
    if not isinstance(password, str) or not 12 <= len(password) <= 256 or not password.strip():
        raise ErroreApplicativo(400, "dati_non_validi", "La password deve avere da 12 a 256 caratteri.")
    return generate_password_hash(password, method="scrypt")


def account_abilitato(utente):
    return bool(utente and utente.attivo and (
        utente.ruolo != "guida" or (utente.guida is not None and utente.guida.attiva)
    ))


def utente_corrente():
    """Rilegge ruolo, stato e versione dal DB. Il cookie conserva solo identità e versione."""
    identificativo = session.get("utente_id")
    if identificativo is None:
        return None
    utente = db.session.get(Utente, identificativo, populate_existing=True)
    if not account_abilitato(utente) or session.get("versione_sessione") != utente.versione_sessione:
        session.clear()
        return None
    return utente


def token_csrf():
    """Crea un token anche prima del login."""
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


def verifica_csrf():
    ricevuto = request.headers.get("X-CSRF-Token", "")
    atteso = session.get("csrf")
    if not atteso or not secrets.compare_digest(ricevuto.encode("utf-8"), atteso.encode("ascii")):
        raise ErroreApplicativo(403, "csrf_non_valido", "Sessione del modulo non valida. Ricarica la pagina.")


def apri_sessione(utente):
    session.clear()
    session.permanent = True
    session["utente_id"] = utente.id
    session["versione_sessione"] = utente.versione_sessione
    return token_csrf()


def accedi(dati):
    """Verifica le credenziali e rinnova lo stato della sessione."""
    username = leggi_username(dati)
    password = dati.get("password")
    if not isinstance(password, str) or not 1 <= len(password) <= 256:
        raise ErroreApplicativo(400, "dati_non_validi", "Inserisci una password valida.")
    utente = db.session.scalar(select(Utente).where(Utente.username == username))
    if not account_abilitato(utente) or not check_password_hash(utente.password_hash, password):
        raise ErroreApplicativo(401, "credenziali_non_valide", "Username o password errati.")
    apri_sessione(utente)
    return utente


@click.command("crea-admin")
@click.argument("username")
@with_appcontext
def crea_admin(username):
    """Crea un amministratore chiedendo la password in modo interattivo."""
    try:
        username = leggi_username({"username": username})
        password_hash = nuovo_hash(click.prompt("Password", hide_input=True, confirmation_prompt=True))
    except ErroreApplicativo as errore:
        raise click.ClickException(str(errore)) from errore

    db.session.add(Utente(username=username, nome_visualizzato=username, password_hash=password_hash))
    try:
        db.session.commit()
    except IntegrityError as errore:
        db.session.rollback()
        raise click.ClickException("Lo username è già in uso.") from errore
    click.echo(f"Amministratore {username} creato.")
