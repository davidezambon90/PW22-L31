"""Amministrazione degli account e cambio delle credenziali sotto lock SQLite."""

import click
from flask import current_app
from flask.cli import with_appcontext
from sqlalchemy import select
from werkzeug.security import check_password_hash

from . import autenticazione, autorizzazioni, servizi
from .modelli import Guida, Sessione, Utente, db


def rappresenta(utente):
    """Espone il nome della guida dalla relazione e omette sempre le credenziali."""
    return {
        "id": utente.id, "username": utente.username, "ruolo": utente.ruolo, "attivo": utente.attivo,
        "nome_visualizzato": utente.guida.nome if utente.guida else (utente.nome_visualizzato or utente.username),
        "guida_id": utente.guida_id, "guida": utente.guida.nome if utente.guida else None,
    }


def elenco():
    return [rappresenta(utente) for utente in db.session.scalars(select(Utente).order_by(Utente.username))]


def _imposta_ruolo(utente, dati):
    ruolo = dati.get("ruolo", utente.ruolo)
    if not isinstance(ruolo, str) or ruolo not in autorizzazioni.RUOLI:
        raise servizi.ErroreApplicativo(400, "ruolo_non_valido", "Scegli un ruolo previsto.")
    guida_id = dati.get("guida_id", utente.guida_id if ruolo == "guida" else None)
    if ruolo != "guida" and guida_id is not None:
        raise servizi.ErroreApplicativo(400, "guida_non_valida", "Solo un account guida può essere associato a una guida.")
    guida = None
    if ruolo == "guida":
        guida = db.session.get(Guida, servizi.intero_positivo(guida_id, "guida_id"))
        if guida is None or (utente.attivo and not guida.attiva):
            raise servizi.ErroreApplicativo(400, "guida_non_valida", "Seleziona una guida valida e disponibile per l’account.")
        associato = db.session.scalar(select(Utente.id).where(Utente.guida_id == guida_id))
        if associato is not None and associato != utente.id:
            raise servizi.ErroreApplicativo(409, "guida_associata", "La guida è già associata a un account.")
    utente.ruolo = ruolo
    utente.guida = guida
    if guida:
        utente.nome_visualizzato = None
    elif "nome_visualizzato" in dati:
        utente.nome_visualizzato = servizi.testo_obbligatorio(dati, "nome_visualizzato", 120)


def _salva(dati, utente_id, autore=None):
    """Valida tutte le modifiche nella stessa transazione che le rende effettive."""
    campi = {"nome_visualizzato", "ruolo", "attivo", "guida_id", "password"}
    if utente_id is None:
        campi.add("username")
    if not dati or dati.keys() - campi:
        raise servizi.ErroreApplicativo(400, "dati_non_validi", "Invia solo i campi previsti per l’account.")

    if utente_id is None:
        username = autenticazione.leggi_username(dati)
        if db.session.scalar(select(Utente.id).where(Utente.username == username)) is not None:
            raise servizi.ErroreApplicativo(409, "username_in_uso", "Lo username è già in uso.")
        utente = Utente(username=username, ruolo="operatore", attivo=True, versione_sessione=0)
    else:
        utente = db.session.get(Utente, utente_id)
        if utente is None:
            raise servizi.ErroreApplicativo(404, "utente_inesistente", "Account non trovato.")

    attivo = dati.get("attivo", utente.attivo)
    if type(attivo) is not bool:
        raise servizi.ErroreApplicativo(400, "dati_non_validi", "Indica se l’account è attivo.")
    ruolo = dati.get("ruolo", utente.ruolo)
    if autore is not None and autore.id == utente.id:
        if not attivo or ruolo != utente.ruolo or "password" in dati:
            raise servizi.ErroreApplicativo(409, "proprio_account",
                                            "Per la tua password usa il profilo. Il tuo ruolo e stato sono protetti.")
    if utente.ruolo == "amministratore" and utente.attivo and (not attivo or ruolo != "amministratore"):
        altro = db.session.scalar(select(Utente.id).where(
            Utente.id != utente.id, Utente.ruolo == "amministratore", Utente.attivo.is_(True),
        ).limit(1))
        if altro is None:
            raise servizi.ErroreApplicativo(409, "ultimo_amministratore", "Deve restare un amministratore attivo.")

    if utente.attivo and not attivo:
        utente.versione_sessione += 1
    utente.attivo = attivo
    _imposta_ruolo(utente, dati)
    if utente_id is None or "password" in dati:
        utente.password_hash = autenticazione.nuovo_hash(dati.get("password"))
        if utente_id is not None:
            utente.versione_sessione += 1
    db.session.add(utente)
    db.session.flush()
    return rappresenta(utente)


def salva(dati, utente_id=None):
    with servizi.transazione_scrittura():
        # Un amministratore appena declassato da un'altra richiesta non può più scrivere.
        autore = autenticazione.utente_corrente()
        autorizzazioni.verifica(autore, "aggiorna_utente" if utente_id is not None else "nuovo_utente")
        return _salva(dati, utente_id, autore)


def cambia_password(dati):
    if dati.keys() != {"password_attuale", "nuova_password", "conferma_password"}:
        raise servizi.ErroreApplicativo(400, "dati_non_validi", "Indica la password attuale e conferma quella nuova.")
    nuova = dati["nuova_password"]
    if nuova != dati["conferma_password"]:
        raise servizi.ErroreApplicativo(400, "dati_non_validi", "Le nuove password non coincidono.")
    attuale = dati["password_attuale"]
    with servizi.transazione_scrittura():
        utente = autenticazione.utente_corrente()
        autorizzazioni.verifica(utente, "cambia_password")
        if not isinstance(attuale, str) or not 1 <= len(attuale) <= 256 or not check_password_hash(utente.password_hash, attuale):
            raise servizi.ErroreApplicativo(400, "password_errata", "La password attuale non è corretta.")
        utente.password_hash = autenticazione.nuovo_hash(nuova)
        utente.versione_sessione += 1
    return autenticazione.apri_sessione(utente)


@click.command("crea-utenti-demo")
@with_appcontext
def crea_utenti_demo():
    """Crea due account demo esplicitamente, con associazione scelta da una guida libera."""
    if not current_app.config["MUSEO_AMBIENTE_DEMO"]:
        raise click.ClickException("Comando autorizzato solo con MUSEO_AMBIENTE_DEMO=1.")
    nomi = ("operatore-demo", "guida-demo")
    if db.session.scalar(select(Utente.id).where(Utente.username.in_(nomi)).limit(1)) is not None:
        raise click.ClickException("Uno degli username dimostrativi è già in uso.")
    password_operatore = click.prompt("Password operatore-demo", hide_input=True, confirmation_prompt=True)
    password_guida = click.prompt("Password guida-demo", hide_input=True, confirmation_prompt=True)
    try:
        with servizi.transazione_scrittura():
            guida = db.session.scalar(select(Guida).where(
                Guida.attiva.is_(True),
                ~select(Utente.id).where(Utente.guida_id == Guida.id).exists(),
                select(Sessione.id).where(Sessione.guida_id == Guida.id,
                                          Sessione.inizio_utc > servizi.ora_utc()).exists(),
            ).order_by(Guida.id).limit(1))
            if guida is None:
                raise click.ClickException("Serve una guida attiva libera con appuntamenti futuri nel dataset.")
            _salva({"username": nomi[0], "nome_visualizzato": "Operatore dimostrativo",
                    "ruolo": "operatore", "password": password_operatore}, None)
            _salva({"username": nomi[1], "ruolo": "guida", "guida_id": guida.id, "password": password_guida}, None)
            nome_guida = guida.nome
    except servizi.ErroreApplicativo as errore:
        raise click.ClickException(str(errore)) from errore
    click.echo(f"Account creati: {nomi[0]} e {nomi[1]} ({nome_guida}).")
