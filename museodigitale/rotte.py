"""Pagine HTML e API JSON di MuseoDigitale."""

from flask import Blueprint, jsonify, redirect, render_template, request, session, url_for
from werkzeug.exceptions import HTTPException

from . import autenticazione, servizi

pagine = Blueprint("pagine", __name__)
api = Blueprint("api", __name__, url_prefix="/api")
admin = Blueprint("admin", __name__, url_prefix="/admin")
api.register_blueprint(admin)


def corpo_json():
    """Accetta richieste JSON con un oggetto come corpo."""
    if not request.is_json:
        raise servizi.ErroreApplicativo(415, "formato_non_valido", "Invia un oggetto JSON.")
    dati = request.get_json(silent=True)
    if not isinstance(dati, dict):
        raise servizi.ErroreApplicativo(400, "dati_non_validi", "Il corpo deve essere un oggetto JSON valido.")
    return dati


@api.errorhandler(servizi.ErroreApplicativo)
def errore_applicativo(errore):
    risposta = jsonify(errore={"codice": errore.codice, "messaggio": str(errore)})
    if errore.stato == 503:
        risposta.headers["Retry-After"] = "1"
    return risposta, errore.stato


@api.app_errorhandler(HTTPException)
def errore_http(errore):
    """Conserva lo stato HTTP e gli header anche per gli errori di instradamento."""
    if not request.path.startswith("/api/"):
        return errore
    messaggi = {
        404: "Endpoint non trovato.",
        405: "Metodo HTTP non consentito.",
        413: "La richiesta supera la dimensione consentita.",
    }
    risposta = errore.get_response()
    risposta.set_data(jsonify(errore={
        "codice": f"http_{errore.code}",
        "messaggio": messaggi.get(errore.code, "Impossibile completare la richiesta."),
    }).get_data())
    risposta.content_type = "application/json"
    return risposta


@pagine.get("/")
def catalogo():
    """Mostra la pagina pubblica del museo."""
    return render_template("catalogo.html")


@api.get("/visite")
def visite_pubbliche():
    return jsonify(servizi.elenco_visite(solo_future=True))


@api.post("/prenotazioni")
def crea_prenotazione():
    risposta = jsonify(servizi.prenota(corpo_json()))
    risposta.headers["Cache-Control"] = "no-store"
    return risposta, 201


@api.post("/prenotazioni/annullamento")
def annulla_prenotazione():
    servizi.annulla(corpo_json())
    return jsonify(annullata=True)


@pagine.get("/admin/login")
def pagina_login():
    if autenticazione.amministratore_attivo():
        return redirect(url_for("pagine.amministrazione"))
    return render_template("login.html")


@pagine.get("/admin")
def amministrazione():
    if not autenticazione.amministratore_attivo():
        return redirect(url_for("pagine.pagina_login"))
    return render_template("amministrazione.html")


@pagine.after_request
def cache_pagine(risposta):
    if request.path in {"/admin", "/admin/login"}:
        risposta.headers["Cache-Control"] = "no-store"
    return risposta


@admin.before_request
def verifica_accesso_admin():
    """Protegge le API amministrative e richiede il token per i metodi di scrittura."""
    pubblici = {"api.admin.sessione", "api.admin.login"}
    if request.endpoint not in pubblici and not autenticazione.amministratore_attivo():
        raise servizi.ErroreApplicativo(401, "accesso_richiesto", "Accedi come amministratore.")
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        autenticazione.verifica_csrf()


@admin.after_request
def cache_admin(risposta):
    risposta.headers["Cache-Control"] = "no-store"
    return risposta


@admin.get("/sessione")
def sessione():
    return jsonify(autenticato=autenticazione.amministratore_attivo(), csrf=autenticazione.token_csrf())


@admin.post("/login")
def login():
    return jsonify(autenticato=True, csrf=autenticazione.accedi(corpo_json()))


@admin.post("/logout")
def logout():
    session.clear()
    return jsonify(autenticato=False)


@admin.get("/visite")
def visite_admin():
    return jsonify(servizi.elenco_visite(solo_future=False))


@admin.post("/visite")
def nuova_visita():
    return jsonify(servizi.crea_visita(corpo_json())), 201


@admin.patch("/visite/<int:visita_id>")
def aggiorna_visita(visita_id):
    servizi.intero_positivo(visita_id, "visita_id")
    return jsonify(servizi.modifica_visita(visita_id, corpo_json()))


@admin.get("/visite/<int:visita_id>/prenotazioni")
def prenotazioni_admin(visita_id):
    servizi.intero_positivo(visita_id, "visita_id")
    return jsonify(servizi.elenco_prenotazioni(visita_id))


@admin.get("/dashboard")
def dashboard():
    return jsonify(servizi.indicatori_dashboard())
