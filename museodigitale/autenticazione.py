"""Credenziali, sessione Flask e protezione CSRF dell'amministrazione."""

import secrets

import click
from flask import request, session
from flask.cli import with_appcontext
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from .modelli import Amministratore, db
from .servizi import ErroreApplicativo, testo_obbligatorio


def _username(dati):
    return testo_obbligatorio(dati, "username", 80).lower()


def amministratore_attivo():
    """Legge l'identità salvata nel cookie firmato da Flask dopo il login."""
    return "amministratore_id" in session


def token_csrf():
    """Crea un token per i moduli della sessione, anche prima del login."""
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


def verifica_csrf():
    """Verifica il token inviato dal frontend prima di una scrittura."""
    ricevuto = request.headers.get("X-CSRF-Token", "")
    atteso = session.get("csrf")
    if not atteso or not secrets.compare_digest(ricevuto.encode("utf-8"), atteso.encode("ascii")):
        raise ErroreApplicativo(403, "csrf_non_valido", "Sessione del modulo non valida. Ricarica la pagina.")


def accedi(dati):
    """Verifica la password e rinnova lo stato della sessione."""
    username = _username(dati)
    password = dati.get("password")
    if not isinstance(password, str) or not 1 <= len(password) <= 256:
        raise ErroreApplicativo(400, "dati_non_validi", "Inserisci una password valida.")
    amministratore = db.session.scalar(select(Amministratore).where(Amministratore.username == username))
    if amministratore is None or not check_password_hash(amministratore.password_hash, password):
        raise ErroreApplicativo(401, "credenziali_non_valide", "Username o password errati.")

    session.clear()
    session.permanent = True
    session["amministratore_id"] = amministratore.id
    return token_csrf()


@click.command("crea-admin")
@click.argument("username")
@with_appcontext
def crea_admin(username):
    """Crea un amministratore chiedendo la password in modo interattivo."""
    try:
        username = _username({"username": username})
    except ErroreApplicativo as errore:
        raise click.ClickException(str(errore)) from errore

    password = click.prompt("Password", hide_input=True, confirmation_prompt=True)
    if not 12 <= len(password) <= 256 or not password.strip():
        raise click.ClickException("La password deve avere da 12 a 256 caratteri.")

    db.session.add(Amministratore(
        username=username,
        password_hash=generate_password_hash(password, method="scrypt"),
    ))
    try:
        db.session.commit()
    except IntegrityError as errore:
        db.session.rollback()
        raise click.ClickException("Lo username è già in uso.") from errore
    click.echo(f"Amministratore {username} creato.")
